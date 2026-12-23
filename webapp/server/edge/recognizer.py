"""Khối nhận dạng: ảnh thô -> biển số + độ tin cậy.

Gồm đúng bước 3, 4 và 5 của pipeline sáu bước trong báo cáo W3-4:
  3. phát hiện vùng biển số   - YOLO26n xuất NCNN
  4. đọc ký tự               - CRNN+CTC xuất ONNX (plate_ocr.OnnxOCR), ảnh biển được NẮN THẲNG
                               trước (server/edge/deskew.py)
  5. hậu xử lý và kiểm tra hợp lệ - plate_ocr.format_plate + ba chốt chặn, và ĐỌC 3-5 LẦN
     cho mỗi xe rồi lấy đa số ở read_frames()

Model nạp một lần khi khởi động, không nạp lại mỗi lượt xe (đúng băng ③ của Hình 3).
Không đổi model: vẫn gọi plate_ocr.OnnxOCR với đầu vào như lúc huấn luyện. Những gì tệp này
thêm đều nằm NGOÀI model: nắn ảnh biển, chọn box nào đem đi đọc, đọc bao nhiêu lần, bỏ phiếu.

Hàm read()/read_frames() CHẠY TRONG LUỒNG RIÊNG, không gọi trực tiếp từ vòng lặp sự kiện.
"""
import hashlib
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from . import config
from .deskew import deskew_plate, enhance_contrast

_log = print

# Các cách xử lý ảnh biển cho từng lần đọc. Lần đọc thứ k của cùng một khung dùng VARIANTS[k].
# (tên, nới vùng cắt, nắn thẳng, tăng tương phản)
VARIANTS = [
    ("nan_thang", 0.06, True, False),
    ("anh_goc", 0.06, False, False),
    ("nan_thang_rong", 0.10, True, False),
    ("nan_thang_clahe", 0.06, True, True),
    ("anh_goc_rong", 0.10, False, False),
]


def pad_canvas(img, k: float, fill: int = 110):
    """Đặt ảnh vào giữa một nền xám to gấp k lần (mỗi chiều), trả (nền, (lệch x, lệch y)).
    Detector thu cả nền về cùng imgsz nên biển trong ảnh nhỏ đi k lần."""
    h, w = img.shape[:2]
    H, W = int(round(h * k)), int(round(w * k))
    canvas = np.full((H, W) + img.shape[2:], fill, dtype=img.dtype)
    oy, ox = (H - h) // 2, (W - w) // 2
    canvas[oy:oy + h, ox:ox + w] = img
    return canvas, (ox, oy)


def _ensure_plate_ocr_path():
    """Đảm bảo tìm thấy webapp/plate_ocr.py ngay cả khi chạy server từ thư mục khác."""
    if "plate_ocr" in sys.modules:
        return
    webapp_dir = str(Path(__file__).resolve().parents[2])
    if webapp_dir not in sys.path:
        sys.path.insert(0, webapp_dir)


@dataclass
class Reading:
    plate: str | None = None          # biển được NHẬN, hoặc None nếu trượt chốt chặn
    text: str = ""                    # chuỗi đọc được, giữ cả khi trượt (để bỏ phiếu và để người trực xem)
    conf: float = 0.0                 # độ tin cậy OCR
    det_conf: float = 0.0             # độ tin cậy của bộ phát hiện
    agree: float = 0.0                # độ đồng thuận giữa 3 phiếu cắt dòng trong MỘT lần đọc
    valid: bool = False               # đúng khuôn biển Việt Nam
    readable: bool = False            # đã được nhận
    reason: str = ""                  # vì sao không đọc được
    box: tuple | None = None          # (x1, y1, x2, y2) trong ảnh gốc
    crop: np.ndarray | None = None    # ảnh biển đã cắt (và nắn), để lưu làm bằng chứng
    frames_read: int = 0              # số LẦN ĐỌC đã thực hiện cho lượt xe này
    boxes_tried: int = 0              # số box đã thử trong lần đọc thắng
    decided_by: str = ""              # vd "3/3 lần đọc đồng thuận"
    variant: str = ""                 # cách xử lý ảnh của lần đọc này (VARIANTS)
    deskew: dict = field(default_factory=dict)   # thông tin nắn thẳng
    votes: list = field(default_factory=list)    # chuỗi đọc được ở từng lần (để ghi log)
    ms: dict = field(default_factory=dict)       # thời gian từng chặng
    cands: list | None = field(default=None, repr=False)   # box đã phát hiện, dùng lại giữa các lần đọc


class Recognizer:
    def __init__(self):
        self._det = None
        self._ocr = None
        self.last_zoom = 1.0      # mức thu nhỏ của lần phát hiện gần nhất (1 = ảnh gốc)

    # ------------------------------------------------------------ nạp model
    def load(self):
        if self._det is not None:
            return
        t = time.perf_counter()
        from ultralytics import YOLO
        _ensure_plate_ocr_path()
        from plate_ocr import OnnxOCR

        det_path, ocr_path = config.det_model(), config.ocr_model()
        if not det_path.exists():
            raise FileNotFoundError(f"không thấy model phát hiện: {det_path}")
        if not ocr_path.exists():
            raise FileNotFoundError(f"không thấy model OCR: {ocr_path}")
        self._det = YOLO(str(det_path), task="detect")
        self._ocr = OnnxOCR(str(ocr_path), threads=config.AI_THREADS)
        # chạy không một lượt cho model ấm, tránh lượt xe đầu tiên bị chậm bất thường
        self._det.predict(np.zeros((config.DET_IMGSZ[0], config.DET_IMGSZ[1], 3), np.uint8),
                          imgsz=config.DET_IMGSZ, conf=config.DET_CONF, device="cpu", verbose=False)
        self._ocr(np.zeros((112, 128, 3), np.uint8), votes=1)
        _log(f"[ai] đã nạp model trong {time.perf_counter() - t:.1f}s "
             f"(det={det_path.name}, ocr={ocr_path.name}, imgsz={config.DET_IMGSZ}, conf={config.DET_CONF}, "
             f"đọc {config.READS_MIN}-{config.READS_MAX} lần/xe, nắn thẳng={'bật' if config.DESKEW else 'tắt'})")

    # ------------------------------------------------------------ cắt biển
    @staticmethod
    def _crop(img, xyxy, margin):
        h, w = img.shape[:2]
        x1, y1, x2, y2 = xyxy
        mx, my = (x2 - x1) * margin, (y2 - y1) * margin
        return img[int(max(y1 - my, 0)):int(min(y2 + my, h)),
                   int(max(x1 - mx, 0)):int(min(x2 + mx, w))]

    # ------------------------------------------------------------ bước 3
    def _detect(self, img_bgr):
        """Trả về danh sách (box, det_conf) đã xếp theo thứ tự sẽ đem đi OCR.

        Không thấy box nào thì thử lại trên ảnh đã thu nhỏ (config.DET_ZOOM_OUT)."""
        boxes, confs = self._predict(img_bgr)
        self.last_zoom = 1.0
        if not len(boxes):
            for k in config.DET_ZOOM_OUT:
                canvas, (ox, oy) = pad_canvas(img_bgr, k)
                boxes, confs = self._predict(canvas)
                if len(boxes):
                    h, w = img_bgr.shape[:2]
                    boxes = boxes - np.array([ox, oy, ox, oy], dtype=boxes.dtype)
                    boxes[:, [0, 2]] = boxes[:, [0, 2]].clip(0, w)
                    boxes[:, [1, 3]] = boxes[:, [1, 3]].clip(0, h)
                    keep = (boxes[:, 2] - boxes[:, 0] > 4) & (boxes[:, 3] - boxes[:, 1] > 4)
                    boxes, confs = boxes[keep], confs[keep]
                if len(boxes):
                    self.last_zoom = k
                    _log(f"[ai] không thấy biển ở ảnh gốc, thấy sau khi thu nhỏ x{k:g}")
                    break
        if not len(boxes):
            return []
        if config.DET_PICK == "conf":
            order = np.argsort(-confs)
        else:   # "area": xe đang dừng sát thanh chắn thì biển của nó to nhất khung
            area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
            order = np.argsort(-area)
        return [(tuple(float(v) for v in boxes[k]), float(confs[k])) for k in order]

    def _predict(self, img_bgr):
        r = self._det.predict(img_bgr, imgsz=config.DET_IMGSZ, conf=config.DET_CONF,
                              device="cpu", verbose=False)[0]
        if not len(r.boxes):
            return np.zeros((0, 4), np.float32), np.zeros((0,), np.float32)
        return r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy()

    # ------------------------------------------------------------ bước 4 + 5 trên một box
    def _prepare(self, img_bgr, box, variant: int):
        """Cắt vùng biển theo cách xử lý thứ `variant` và (nếu bật) nắn thẳng."""
        name, margin, do_deskew, do_clahe = VARIANTS[variant % len(VARIANTS)]
        crop = self._crop(img_bgr, box, margin)
        info = {"method": "none"}
        if crop.size and do_deskew and config.DESKEW:
            crop, info = deskew_plate(crop)
        if crop.size and do_clahe:
            crop = enhance_contrast(crop)
        return crop, name, info

    def _read_box(self, img_bgr, box, det_conf, variant: int = 0) -> Reading:
        out = Reading(box=box, det_conf=det_conf)
        out.crop, out.variant, out.deskew = self._prepare(img_bgr, box, variant)
        if out.crop.size == 0:
            out.reason = "vùng biển số cắt ra rỗng"
            return out

        res = self._ocr(out.crop, votes=config.OCR_VOTES)
        out.conf = float(res.get("conf", 0.0))
        out.agree = float(res.get("agree", 1.0))
        out.valid = bool(res.get("valid", False))
        out.text = res.get("text") or res.get("raw") or ""

        # Ba chốt chặn. Trượt là chuyển người trực, KHÔNG tự mở chắn.
        # Lưu ý của nhóm AI trong alpr_pipeline.py: điểm tin cậy cao KHÔNG bảo đảm đọc đúng
        # (từng sai với conf 0,999), nên `valid` và `agree` mới là hai chốt gánh chính.
        if config.OCR_REQUIRE_VALID and not out.valid:
            out.reason = f"chuỗi đọc được không đúng khuôn biển Việt Nam ({out.text!r})"
        elif out.conf < config.OCR_MIN_CONF:
            out.reason = f"độ tin cậy {out.conf:.2f} dưới ngưỡng {config.OCR_MIN_CONF:.2f}"
        elif out.agree < config.OCR_MIN_AGREE:
            out.reason = f"ba phiếu cắt dòng không thống nhất (agree={out.agree:.2f})"
        else:
            out.plate = out.text
            out.readable = True
        return out

    # ------------------------------------------------------------ một lần đọc
    def read(self, img_bgr, variant: int = 0, cands=None) -> Reading:
        """MỘT lần đọc trên MỘT khung. Chạy đồng bộ, tốn CPU - gọi qua asyncio.to_thread.

        `cands` là kết quả phát hiện đã có của khung này (để các lần đọc sau khỏi chạy lại
        detector). Thử lần lượt tối đa DET_MAX_BOXES box; box nào qua đủ ba chốt chặn thì lấy
        ngay. Không box nào qua thì trả về box có độ tin cậy cao nhất, kèm lý do.
        """
        self.load()
        t0 = time.perf_counter()
        if cands is None:
            cands = self._detect(img_bgr)
        t1 = time.perf_counter()
        det_ms = round((t1 - t0) * 1000, 1)

        if not cands:
            out = Reading(reason="không thấy biển số trong khung ảnh", frames_read=1, cands=[])
            out.ms = {"detect": det_ms, "ocr": 0.0}
            return out

        best = None
        for i, (box, dc) in enumerate(cands[:max(config.DET_MAX_BOXES, 1)], start=1):
            out = self._read_box(img_bgr, box, dc, variant)
            out.boxes_tried = i
            if out.readable:
                best = out
                break
            if best is None or out.conf > best.conf:
                best = out
        best.frames_read = 1
        best.cands = cands
        best.ms = {"detect": det_ms, "ocr": round((time.perf_counter() - t1) * 1000, 1)}
        return best

    # ------------------------------------------------------------ 3-5 lần đọc cho một xe
    def read_frames(self, frames) -> tuple[Reading, "np.ndarray"]:
        """Đọc biển 3-5 lần cho MỘT lượt xe rồi lấy đa số. Trả về (kết quả, khung đã quyết định).

        Mỗi lần đọc là một cặp (khung, cách xử lý ảnh biển - xem VARIANTS). Khung giống hệt
        nhau chỉ tính một lần. Mọi khung được đọc một lần trước, sau đó lần đọc kế tiếp ưu
        tiên khung đã từng cho ra chuỗi hợp lệ, để
        khung hỏng (xe khác, mờ, không có biển) không chiếm hết lượt đọc.

        Dừng sớm khi đã đọc đủ READS_MIN lần và có kết luận, hoặc khi chắc chắn không thể đạt
        đồng thuận nữa. Không đạt đồng thuận -> trả về kết quả KHÔNG nhận (plate=None), nghiệp vụ
        sẽ giữ chắn (HOLD/UNREADABLE) chờ người trực, tức là KHÔNG cho xe qua.
        """
        frames = [f for f in frames if f is not None][:max(config.MAX_FRAMES, 1)]
        if not config.MULTIFRAME:
            frames = frames[:1]
        frames = _unique(frames)
        if not frames:
            return Reading(reason="không có khung ảnh nào giải mã được"), None

        n_frames = len(frames)
        cands: list = [None] * n_frames        # kết quả phát hiện đã có của từng khung
        n_reads = [0] * n_frames               # số lần đã đọc trên từng khung
        promising = [False] * n_frames         # khung đã từng đọc ra chuỗi đúng khuôn
        dead = [False] * n_frames              # khung không có biển / đã dùng hết cách xử lý
        reads: list[tuple[int, Reading]] = []

        while len(reads) < config.READS_MAX:
            live = [i for i in range(n_frames) if not dead[i]]
            if not live:
                break
            # mỗi khung được đọc ít nhất một lần trước; sau đó ưu tiên khung đã ra chuỗi hợp lệ
            i = min(live, key=lambda k: (0 if n_reads[k] == 0 else (1 if promising[k] else 2),
                                         n_reads[k], k))
            r = self.read(frames[i], variant=n_reads[i], cands=cands[i])
            if cands[i] is None:
                cands[i] = r.cands
            n_reads[i] += 1
            reads.append((i, r))
            if r.valid and r.text:
                promising[i] = True
            if not r.cands or n_reads[i] >= len(VARIANTS):
                dead[i] = True

            if len(reads) >= config.READS_MIN:
                verdict = _decide([x for _, x in reads], config.READS_MAX - len(reads))
                if verdict is not None:
                    break

        rs = [x for _, x in reads]
        win = _decide(rs, 0, final=True)
        votes = [x.text or "-" for x in rs]
        if win is not None and win[0] == "accept":
            _, text, group = win
            best = max(group, key=lambda x: (x.agree, x.conf))
            idx = next(i for i, x in reads if x is best)
            best.plate, best.readable, best.reason = text, True, ""
            best.conf = float(np.mean([x.conf for x in group]))
            best.decided_by = f"{len(group)}/{len(rs)} lần đọc đồng thuận"
        else:
            best = max(rs, key=lambda x: (x.valid, x.conf))
            idx = next(i for i, x in reads if x is best)
            best.plate, best.readable = None, False
            best.reason = (win[1] if win else "") or best.reason or "không đọc được biển số"
            best.decided_by = f"{len(rs)} lần đọc, không đồng thuận"
        best.frames_read = len(rs)
        best.votes = votes
        best.ms = _sum_ms(rs)
        return best, frames[idx]


def _decide(reads, remaining: int, final: bool = False):
    """Bỏ phiếu giữa các lần đọc.

    Trả về ("accept", biển, nhóm_lần_đọc), ("reject", lý_do) khi đã có kết luận, hoặc None
    khi cần đọc thêm (chỉ khi final=False).
    """
    need = config.READ_MIN_AGREE
    votes = [r for r in reads if r.valid and r.text]
    cnt = Counter(r.text for r in votes)
    if cnt:
        text, n = cnt.most_common(1)[0]
        rival = max((c for t, c in cnt.items() if t != text), default=0)
    else:
        text, n, rival = "", 0, 0
    total = len(reads)

    if n >= need and n * 2 > total and rival <= 1:
        group = [r for r in votes if r.text == text]
        if max(r.conf for r in group) < config.OCR_MIN_CONF:
            return ("reject", f"{n} lần đọc ra {text!r} nhưng độ tin cậy dưới ngưỡng {config.OCR_MIN_CONF:.2f}")
        if not any(r.readable for r in group):
            return ("reject", f"{n} lần đọc ra {text!r} nhưng không lần nào qua đủ ba chốt chặn")
        return ("accept", text, group)

    # Đọc thêm cũng không thể đạt -> kết luận luôn, khỏi tốn CPU
    best_possible = n + remaining
    impossible = best_possible < need or (rival >= 2) or (n + remaining) * 2 <= total + remaining
    if final or impossible:
        if not cnt:
            return ("reject", f"{total} lần đọc không lần nào ra chuỗi đúng khuôn biển Việt Nam")
        if len(cnt) > 1:
            return ("reject", "các lần đọc ra kết quả khác nhau: " +
                    ", ".join(f"{t!r}x{c}" for t, c in cnt.most_common()))
        return ("reject", f"chỉ {n}/{total} lần đọc ra {text!r}, cần ít nhất {need}")
    return None


def _unique(frames):
    """Bỏ khung trùng (cùng nội dung điểm ảnh): khung lặp lại không phải phiếu độc lập."""
    seen, out = set(), []
    for f in frames:
        h = hashlib.blake2b(np.ascontiguousarray(f).tobytes(), digest_size=16).digest()
        if h not in seen:
            seen.add(h)
            out.append(f)
    return out


def _sum_ms(reads) -> dict:
    return {"detect": round(sum(r.ms.get("detect", 0.0) for r in reads), 1),
            "ocr": round(sum(r.ms.get("ocr", 0.0) for r in reads), 1)}


recognizer = Recognizer()


def decode_jpeg(data: bytes):
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("không giải mã được ảnh JPEG")
    return img


def decode_files(paths):
    """Đọc các tệp ảnh đã ghi trong thư mục chờ. Tệp lỗi thì bỏ qua, không làm sập cả lượt."""
    out = []
    for p in paths:
        try:
            img = cv2.imread(str(p), cv2.IMREAD_COLOR)
            if img is None:
                raise ValueError("cv2.imread trả về None")
            out.append(img)
        except Exception as e:
            _log(f"[ai] bỏ qua khung {p}: {e}")
    return out
