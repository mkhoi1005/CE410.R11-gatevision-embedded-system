"""Nắn thẳng ảnh biển số đã cắt trước khi đưa vào OCR (chạy trên Raspberry Pi 4).

Camera ở cổng hay chụp xe hơi chéo, nên biển trong khung thường bị:
  - XOAY (cả biển nghiêng một góc so với phương ngang), và
  - XIÊN (chụp từ bên cạnh: dòng chữ vẫn ngang nhưng nét dọc của ký tự bị nghiêng).
Bộ OCR CRNN cắt biển thành 2 dòng theo chiều cao, nên biển xoay vài độ là đường cắt đã
chạm vào ký tự và đọc sai. Hàm `deskew_plate()` trả lại ảnh biển đã nắn thẳng:

  1. Nếu thấy rõ viền biển là một tứ giác lồi chiếm phần lớn ảnh cắt -> biến đổi phối cảnh
     (warpPerspective) về hình chữ nhật. Xử lý được cả xoay lẫn xiên trong một bước.
  2. Nếu không thấy viền -> ước lượng góc XOAY bằng hình chiếu ngang của các nét chữ
     (góc đúng là góc làm các dòng chữ "sắc" nhất), xoay lại; rồi ước lượng độ XIÊN bằng
     hình chiếu dọc (khoảng trống giữa các ký tự sắc nhất), nắn lại.

Chỉ dùng OpenCV + NumPy, mỗi lần gọi tốn khoảng 1-3 ms trên Pi 4 với ảnh cắt cỡ biển số.
Không đụng tới model: ảnh ra có cùng kiểu (BGR, uint8) với ảnh vào.
"""
from __future__ import annotations

import cv2
import numpy as np

# Ảnh phân tích được thu nhỏ về chiều rộng này cho nhanh (kết quả áp lại lên ảnh gốc).
_WORK_W = 160
MAX_ANGLE = 25.0        # chỉ nắn trong khoảng ±25 độ; ngoài khoảng này coi là ước lượng sai
MIN_ANGLE = 1.0         # nghiêng ít hơn thế thì bỏ qua, tránh làm mờ ảnh vô ích
MAX_SHEAR = 0.35        # tan của góc xiên tối đa (~19 độ)
MIN_SHEAR = 0.04


def _gray(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img


def _text_mask(gray):
    """Mặt nạ nét chữ (255 = chữ). Tự chọn chiều sáng/tối: chữ luôn là phần ít điểm ảnh hơn."""
    g = cv2.GaussianBlur(gray, (3, 3), 0)
    _, m = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if cv2.countNonZero(m) > m.size // 2:
        m = 255 - m
    return m


def _profile_score(mask, axis):
    """Độ "sắc" của hình chiếu: phương sai của tổng điểm ảnh theo hàng (axis=1) hoặc cột (axis=0)."""
    p = mask.sum(axis=axis, dtype=np.float64)
    return float(np.var(p))


def _rotate(img, angle, border=cv2.BORDER_REPLICATE):
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=border)


def _shear(img, k, border=cv2.BORDER_REPLICATE):
    """Xiên ngang: x' = x + k*(y - h/2). k > 0 kéo phần dưới sang phải."""
    h, w = img.shape[:2]
    M = np.float32([[1, k, -k * h / 2.0], [0, 1, 0]])
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=border)


def estimate_angle(gray) -> float:
    """Góc (độ) cần xoay ảnh (ngược chiều kim đồng hồ là dương, theo quy ước OpenCV) để dòng chữ nằm ngang."""
    h, w = gray.shape[:2]
    s = _WORK_W / float(w)
    small = cv2.resize(gray, (_WORK_W, max(int(round(h * s)), 8)), interpolation=cv2.INTER_AREA)
    mask = _text_mask(small)

    def score(a):
        return _profile_score(_rotate(mask, a, cv2.BORDER_CONSTANT), axis=1)

    coarse = np.arange(-MAX_ANGLE, MAX_ANGLE + 0.01, 2.0)
    best = max(coarse, key=score)
    fine = np.arange(best - 2.0, best + 2.01, 0.5)
    return float(max(fine, key=score))


def estimate_shear(gray) -> float:
    """Hệ số xiên k (dùng cho _shear) làm các nét dọc của ký tự thẳng đứng."""
    h, w = gray.shape[:2]
    s = _WORK_W / float(w)
    small = cv2.resize(gray, (_WORK_W, max(int(round(h * s)), 8)), interpolation=cv2.INTER_AREA)
    mask = _text_mask(small)

    def score(k):
        return _profile_score(_shear(mask, k, cv2.BORDER_CONSTANT), axis=0)

    coarse = np.arange(-MAX_SHEAR, MAX_SHEAR + 1e-6, 0.05)
    best = max(coarse, key=score)
    fine = np.arange(best - 0.05, best + 0.05 + 1e-6, 0.01)
    return float(max(fine, key=score))


def _order_quad(pts):
    pts = pts.reshape(4, 2).astype(np.float32)
    s, d = pts.sum(1), np.diff(pts, axis=1).ravel()
    return np.float32([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]])


def find_plate_quad(gray, min_area_ratio=0.45):
    """Tìm 4 góc viền biển (TL, TR, BR, BL) trong ảnh cắt, hoặc None nếu không chắc."""
    h, w = gray.shape[:2]
    g = cv2.GaussianBlur(gray, (5, 5), 0)
    _, m = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))   # lấp chữ đen trên nền sáng
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    c = max(cnts, key=cv2.contourArea)
    area = cv2.contourArea(c)
    if area < min_area_ratio * w * h or area > 0.97 * w * h:
        return None                       # quá nhỏ (không phải viền biển) hoặc chính là cả khung
    peri = cv2.arcLength(c, True)
    for eps in (0.02, 0.03, 0.04, 0.05):
        approx = cv2.approxPolyDP(c, eps * peri, True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            q = _order_quad(approx)
            # tứ giác quá méo (một góc < 55 độ) thì không tin
            for i in range(4):
                a, b, cc = q[i - 1], q[i], q[(i + 1) % 4]
                v1, v2 = a - b, cc - b
                cosang = float(np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-6))
                if abs(cosang) > 0.57:
                    return None
            return q
    return None


def _quad_skew_deg(q) -> float:
    """Độ lệch lớn nhất (độ) của 4 cạnh tứ giác so với hình chữ nhật thẳng."""
    tl, tr, br, bl = q
    dev = []
    for a, b in ((tl, tr), (bl, br)):           # cạnh ngang
        dev.append(abs(np.degrees(np.arctan2(b[1] - a[1], b[0] - a[0]))))
    for a, b in ((tl, bl), (tr, br)):           # cạnh dọc
        dev.append(abs(np.degrees(np.arctan2(b[0] - a[0], b[1] - a[1]))))
    return float(max(dev))


def _warp_quad(img, q, pad=0.06):
    """Đưa tứ giác viền biển về hình chữ nhật, GIỮ thêm `pad` mỗi phía như lúc cắt biển,
    vì bộ OCR được huấn luyện với ảnh cắt có nới 6% (plate_ocr.CROP_MARGIN)."""
    tl, tr, br, bl = q
    w = int(round(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl))))
    h = int(round(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr))))
    if w < 16 or h < 8:
        return None
    pw, ph = w * pad, h * pad
    dst = np.float32([[pw, ph], [pw + w - 1, ph], [pw + w - 1, ph + h - 1], [pw, ph + h - 1]])
    M = cv2.getPerspectiveTransform(q, dst)
    size = (int(round(w + 2 * pw)), int(round(h + 2 * ph)))
    return cv2.warpPerspective(img, M, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def deskew_plate(crop, *, use_quad=True, use_shear=True):
    """Nắn thẳng ảnh biển số đã cắt. Trả về (ảnh_đã_nắn, thông_tin).

    `thông_tin` = {"method": "quad" | "rotate" | "none", "angle": độ, "shear": k} để ghi log.
    Ảnh lỗi / quá nhỏ thì trả nguyên ảnh vào, không bao giờ ném lỗi làm hỏng lượt xe.
    """
    info = {"method": "none", "angle": 0.0, "shear": 0.0}
    if crop is None or crop.size == 0 or min(crop.shape[:2]) < 8:
        return crop, info
    try:
        gray = _gray(crop)
        if use_quad:
            q = find_plate_quad(gray)
            # Viền biển đã gần như chữ nhật thẳng thì không cần biến đổi phối cảnh
            if q is not None and _quad_skew_deg(q) >= MIN_ANGLE * 2:
                out = _warp_quad(crop, q)
                if out is not None:
                    info.update(method="quad", angle=round(_quad_skew_deg(q), 1))
                    return out, info

        out = crop
        angle = estimate_angle(gray)
        if MIN_ANGLE <= abs(angle) < MAX_ANGLE:
            out = _rotate(out, angle)
            info.update(method="rotate", angle=round(angle, 1))
        if use_shear:
            k = estimate_shear(_gray(out))
            if MIN_SHEAR <= abs(k) < MAX_SHEAR:
                out = _shear(out, k)
                info.update(method="rotate", shear=round(k, 2))
        return out, info
    except Exception:          # nắn thất bại thì dùng ảnh gốc: an toàn hơn là làm hỏng lượt xe
        return crop, info


def enhance_contrast(img):
    """Cân bằng sáng cục bộ (CLAHE) cho ảnh thiếu sáng / ngược sáng. Giữ kiểu BGR uint8."""
    g = _gray(img)
    g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(g)
    return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
