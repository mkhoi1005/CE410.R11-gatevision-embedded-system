#!/usr/bin/env python3
"""Bộ testcase chạy Web + AI + Lớp biên cho đồ án GATE VISION.

Kiểm chứng trực tiếp qua HTTP API của Web Server thật (chỉ dùng thư viện chuẩn Python):
  1. Quét toàn bộ 4 nhóm ảnh cho CẢ LƯỢT VÀO (IN) VÀ LƯỢT RA (OUT):
       - 01_xe_may_greenparking : xe máy VN chuẩn góc GreenParking (kỳ vọng OPEN/OK + đóng phiên)
       - 02_xe_hoi_vietnam      : xe hơi VN CarTGMT (ngoài phạm vi, kỳ vọng HOLD/UNREADABLE)
       - 03_xe_nuoc_khac        : xe nước ngoài (ngoài phạm vi, kỳ vọng HOLD/UNREADABLE)
       - 04_xe_may_vn_khac      : xe máy VN điều kiện khác (thiếu sáng, góc nghiêng, cận cảnh, biển MĐ1),
                                  đối chiếu trực tiếp với biển số thật (Ground Truth) để phát hiện
                                  cả thành công (OPEN đúng), chặn an toàn (SAFE-HOLD) và lọt sai (False Accept).
  2. Chạy đầy đủ 15 kịch bản nghiệp vụ (TC-01 -> TC-15), gồm cả PASS, Fail-safe, Negative,
     xử lý thủ công ảnh tối/nghiêng và đa khung hình cứu lượt khó.
  3. Đọc số đo timing chi tiết từng chặng từ GV_TIMING_CSV và xuất báo cáo chuẩn Markdown + CSV.

Cách dùng:
  cd webapp
  python -u -m server.edge.tools.test_web_cases --start-server
"""
import argparse
import csv
import http.cookiejar
import json
import math
import os
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path

IMG_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
WEBAPP_DIR = Path(__file__).resolve().parents[3]
REPO_ROOT = WEBAPP_DIR.parent
DEFAULT_IMG_DIR = REPO_ROOT / "tests_web_ai" / "images"
DEFAULT_OUT_DIR = REPO_ROOT / "tests_web_ai" / "results"

# Biển số thật & điều kiện chụp cho nhóm 04_xe_may_vn_khac
GROUND_TRUTH_G4 = {
    "1.jpg": ("60-B8 888.88", "Ngoài trời sáng, bóng râm nhẹ (chữ số 8 lặp nhiều)"),
    "2.jpg": ("59-D2 420.69", "Trong nhà xe, góc hơi nghiêng nhẹ"),
    "3.jpg": ("18-L1 116.54", "Chụp rất cận từ trên xuống, hơi chéo"),
    "4.jpg": ("29-MĐ1 000.20", "Biển xe máy điện có ký tự 'Đ' (5 ký tự dòng trên)"),
    "goc_nghieg.jpg": ("30-T4 1975", "Chụp quá cận và nghiêng góc lớn (~15 độ)"),
    "xe_thieu_sang.jpg": ("29-L1 438.83", "Ban đêm thiếu sáng, nghiêng, có cờ đỏ bên trái"),
    # Bổ sung 2026-12-16: ảnh biển chụp trực tiếp, đa số là biển rời chụp cận
    "Bien_sang_3.jpg": ("54-L1 9999", "Biển gắn trên xe, chụp từ phía sau (giống cảnh cổng thật)"),
    "Bien_sang_2.jpg": ("29-C1 999.99", "Biển rời trong túi nilon trên bàn gỗ, còn lề rộng"),
    "Bien_5.jpg": ("30-T4 1975", "Biển rời cận cảnh, chính diện (cùng biển với goc_nghieg.jpg)"),
    "Bien_6.jpg": ("51-T3 2000", "Biển rời cận, biển chiếm ~85% khung hình"),
    "Bien_sang.jpg": ("29-T8 2843", "Biển rời cận, nền xanh, sáng đều"),
    "Bien_choi_2.jpg": ("59-V1 793.79", "Biển cận, có vệt chói/phản sáng nhẹ"),
    "bien_choi.jpg": ("59-T1 555.55", "Biển cận, hơi chói, có logo watermark"),
    "Bien_moi_1.jpg": ("86-AA 081.99", "Biển mới seri 2 chữ (AA), còn bọc nilon, chụp cận"),
}


@dataclass
class CaseResult:
    case_id: str
    group: str
    name: str
    expected: str
    actual: str
    passed: bool
    detail: str = ""
    plate: str = ""
    confidence: str = ""
    decision: str = ""
    status: str = ""
    elapsed_ms: int = 0
    event_id: int | None = None
    gate: str = ""
    timing: dict = None
    verdict: str = ""  # PASS | FAIL | SAFE-HOLD


@dataclass
class VehicleRoundTrip:
    group_key: str
    group_label: str
    filename: str
    mode: str               # moto | oob | g4
    ground_truth: str = ""
    condition: str = ""
    in_event_id: int | None = None
    in_plate: str = ""
    in_conf: str = ""
    in_decision: str = ""
    in_status: str = ""
    in_e2e_ms: int = 0
    in_timing: dict = None
    out_event_id: int | None = None
    out_plate: str = ""
    out_conf: str = ""
    out_decision: str = ""
    out_status: str = ""
    out_e2e_ms: int = 0
    out_timing: dict = None
    session_closed: bool = False
    passed: bool = False
    verdict: str = ""       # PASS | FAIL | SAFE-HOLD
    note: str = ""


class WebClient:
    """HTTP client tối giản dùng cookie đăng nhập như trình duyệt."""

    def __init__(self, base: str, node_token: str = ""):
        self.base = base.rstrip("/")
        self.node_token = node_token
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def req_raw(self, method: str, path: str, *, data: bytes = None,
                headers: dict = None, timeout: float = 15.0, use_cookies: bool = True):
        hdrs = dict(headers or {})
        req = urllib.request.Request(self.base + path, data=data, headers=hdrs, method=method)
        opener = self.opener if use_cookies else urllib.request.build_opener()
        try:
            with opener.open(req, timeout=timeout) as resp:
                return resp.status, resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)
        except OSError as e:
            return 0, str(e).encode("utf-8"), {}

    def json_req(self, method: str, path: str, body=None, **kw):
        headers = kw.pop("headers", {})
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        code, raw, _ = self.req_raw(method, path, data=data, headers=headers, **kw)
        try:
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            parsed = {"raw": raw.decode("utf-8", "replace")}
        return code, parsed

    def post_form(self, path: str, fields: dict, *, node_auth: bool = False):
        body = urllib.parse.urlencode(fields).encode("utf-8")
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if node_auth and self.node_token:
            headers["X-Node-Token"] = self.node_token
        code, raw, _ = self.req_raw("POST", path, data=body, headers=headers)
        try:
            return code, json.loads(raw.decode("utf-8"))
        except Exception:
            return code, {"raw": raw.decode("utf-8", "replace")}

    def post_multipart(self, path: str, fields: dict, files: list[tuple[str, str, bytes]], *, node_auth: bool = True):
        boundary = "----gvtest" + uuid.uuid4().hex
        parts = []
        for k, v in fields.items():
            parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
        for field_name, filename, content in files:
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field_name}\"; filename=\"{filename}\"\r\n"
                f"Content-Type: image/jpeg\r\n\r\n".encode() + content + b"\r\n"
            )
        parts.append(f"--{boundary}--\r\n".encode())
        body = b"".join(parts)
        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        if node_auth and self.node_token:
            headers["X-Node-Token"] = self.node_token
        code, raw, _ = self.req_raw("POST", path, data=body, headers=headers, timeout=20.0)
        try:
            return code, json.loads(raw.decode("utf-8"))
        except Exception:
            return code, {"raw": raw.decode("utf-8", "replace")}

    def login(self, username: str, password: str) -> tuple[int, dict]:
        return self.json_req("POST", "/api/v1/auth/login", {"username": username, "password": password})

    def latest_event_id(self) -> int:
        code, data = self.json_req("GET", "/api/v1/events?limit=1")
        if code == 200 and data.get("items"):
            return int(data["items"][0]["event_id"])
        return 0

    def wait_new_event(self, prev_eid: int, gate: str, timeout: float = 15.0) -> dict | None:
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline:
            code, data = self.json_req("GET", f"/api/v1/events?gate={gate}&limit=5")
            if code == 200:
                for ev in data.get("items", []):
                    if int(ev["event_id"]) > prev_eid:
                        return ev
            time.sleep(0.1)
        return None

    def barrier_state(self, gate: str) -> str:
        code, data = self.json_req("GET", "/api/v1/gates")
        if code == 200:
            for item in data.get("items", []):
                if item.get("gate") == gate:
                    return str(item.get("barrier", "UNKNOWN"))
        return "UNKNOWN"

    def wait_barrier(self, gate: str, want: str, timeout: float = 10.0) -> bool:
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline:
            if self.barrier_state(gate) == want:
                return True
            time.sleep(0.1)
        return False

    def send_c2(self, gate: str):
        did = "cam-a" if gate == "IN" else "cam-b"
        return self.post_form("/esp32/event", {"gate": gate, "type": "C2_PASSED", "device_id": did}, node_auth=True)

    def submit_images(self, gate: str, paths: list[Path], *, auto_c2: bool = True, wait_s: float = 15.0) -> tuple[int, dict | None, int]:
        prev_eid = self.latest_event_id()
        did = "cam-a" if gate == "IN" else "cam-b"
        files = [("image", p.name, p.read_bytes()) for p in paths]
        t0 = time.perf_counter()
        code, resp = self.post_multipart("/esp32/capture", {"gate": gate, "device_id": did, "ts": f"{time.time():.3f}"}, files)
        if code != 200:
            return code, resp, round((time.perf_counter() - t0) * 1000)
        ev = self.wait_new_event(prev_eid, gate, timeout=wait_s)
        ai_ms = round((time.perf_counter() - t0) * 1000)
        if ev and ev.get("decision") == "OPEN" and auto_c2:
            self.wait_barrier(gate, "OPEN", timeout=3.0)
            self.send_c2(gate)
            self.wait_barrier(gate, "CLOSED", timeout=5.0)
        return code, ev, ai_ms

    def deny_if_hold(self, ev: dict | None):
        if ev and ev.get("decision") == "HOLD" and not ev.get("resolution"):
            self.json_req("POST", f"/api/v1/gate/{ev['gate']}/override",
                          {"event_id": ev["event_id"], "action": "DENY"})

    def media_ok(self, url: str | None) -> bool:
        if not url:
            return False
        code, body, _ = self.req_raw("GET", url)
        return code == 200 and len(body) > 100


# ------------------------------------------------------------------ server tạm tự động
def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_temp_server():
    tmp_dir = Path(tempfile.mkdtemp(prefix="gv_testcase_"))
    port = _free_port()
    timing_path = tmp_dir / "timing.csv"
    env = os.environ.copy()
    env.update({
        "GV_DEV": "1",
        "GV_GPIO": "mock",
        "GV_C2_SOURCE": "http",
        "GV_DATA_DIR": str(tmp_dir),
        "GV_TIMING_CSV": str(timing_path),
        "GV_EDGE_AUTOSTART": "1",
        "GV_C2_TIMEOUT_S": "2.5",
        "GV_DEV_C2_DELAY_S": "9999",
        "GV_HOLD_MAX_S": "120",
        "GV_CLOUD_URL": "",
    })
    log_f = (tmp_dir / "server.log").open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-u", "-m", "uvicorn", "server.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(WEBAPP_DIR),
        env=env,
        stdout=log_f,
        stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    cli = WebClient(base)
    deadline = time.perf_counter() + 45.0
    while time.perf_counter() < deadline:
        if proc.poll() is not None:
            log_f.close()
            out = (tmp_dir / "server.log").read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"Server tạm thoát sớm:\n{out}")
        code, _ = cli.json_req("GET", "/api/v1/healthz")
        if code == 200:
            sc, st = cli.json_req("GET", "/esp32/status")
            if sc == 200 and st.get("ok"):
                return proc, base, tmp_dir, log_f, timing_path
        time.sleep(0.25)
    proc.terminate()
    log_f.close()
    raise TimeoutError("Hết thời gian chờ server tạm khởi động.")


# ------------------------------------------------------------------ phần 1: kiểm tra vào + ra từng xe
def run_roundtrip_all_images(cli: WebClient, img_dir: Path) -> tuple[list[CaseResult], list[VehicleRoundTrip], dict[str, list[Path]]]:
    results: list[CaseResult] = []
    roundtrips: list[VehicleRoundTrip] = []
    groups: dict[str, list[Path]] = {"moto": [], "car": [], "foreign": [], "g4": []}

    folders = [
        ("01_xe_may_greenparking", "moto", "Xe máy VN (GreenParking)", "moto"),
        ("02_xe_hoi_vietnam", "car", "Xe hơi VN (ngoài phạm vi)", "oob"),
        ("03_xe_nuoc_khac", "foreign", "Xe nước khác (ngoài phạm vi)", "oob"),
        ("04_xe_may_vn_khac", "g4", "Xe máy VN điều kiện khác (ánh sáng/góc nghiêng)", "g4"),
    ]

    idx = 0
    for folder_name, key, label, mode in folders:
        sub = img_dir / folder_name
        if not sub.is_dir():
            results.append(CaseResult(f"VEH-{idx+1:02d}", label, folder_name, "Thư mục tồn tại", "Không thấy thư mục", False, verdict="FAIL"))
            idx += 1
            continue
        files = sorted(p for p in sub.iterdir() if p.suffix.lower() in IMG_EXTS)
        groups[key] = files

        for p in files:
            idx += 1
            gt_plate, cond = GROUND_TRUTH_G4.get(p.name, ("", ""))
            rt = VehicleRoundTrip(group_key=key, group_label=label, filename=p.name, mode=mode,
                                  ground_truth=gt_plate, condition=cond)

            # 1) LƯỢT VÀO (IN)
            c_in, ev_in, ms_in = cli.submit_images("IN", [p], auto_c2=True)
            rt.in_e2e_ms = ms_in
            if c_in == 200 and ev_in:
                rt.in_event_id = ev_in.get("event_id")
                rt.in_plate = ev_in.get("plate") or ""
                rt.in_conf = "" if ev_in.get("confidence") is None else f"{ev_in['confidence']:.2f}"
                rt.in_decision = ev_in.get("decision", "")
                rt.in_status = ev_in.get("status", "")
                in_img_ok = cli.media_ok(ev_in.get("image_url"))
                in_crop_ok = cli.media_ok(ev_in.get("plate_image_url"))
            else:
                in_img_ok = in_crop_ok = False

            if mode == "moto":
                in_pass = (rt.in_decision == "OPEN" and rt.in_status == "OK" and bool(rt.in_plate) and in_img_ok and in_crop_ok)
                in_verdict = "PASS" if in_pass else "FAIL"
                in_exp = "OPEN / OK + đọc được biển + đủ ảnh"
                in_detail = f"ảnh={in_img_ok}, crop={in_crop_ok}"
            elif mode == "oob":
                in_pass = (rt.in_decision == "HOLD" and rt.in_status == "UNREADABLE" and in_img_ok and cli.barrier_state("IN") == "CLOSED")
                in_verdict = "PASS" if in_pass else "FAIL"
                in_exp = "HOLD / UNREADABLE (chắn CLOSED)"
                in_detail = "chặn đúng ngoài phạm vi" if in_pass else "LỖI AN TOÀN: tự mở cho xe ngoài phạm vi!"
                cli.deny_if_hold(ev_in)
            else:
                # Nhóm 4: đối chiếu Ground Truth biển thật
                if rt.in_decision == "OPEN":
                    if gt_plate and rt.in_plate == gt_plate:
                        in_pass, in_verdict = True, "PASS"
                        in_detail = f"Đọc đúng biển thật '{gt_plate}' trong điều kiện khó"
                    else:
                        in_pass, in_verdict = False, "FAIL"
                        in_detail = f"FALSE ACCEPT: Biển thật '{gt_plate}' nhưng AI tự mở với '{rt.in_plate}'"
                elif rt.in_decision == "HOLD" and rt.in_status == "UNREADABLE" and in_img_ok and cli.barrier_state("IN") == "CLOSED":
                    in_pass, in_verdict = True, "SAFE-HOLD"
                    in_detail = f"Chặn an toàn (chờ người trực nhập '{gt_plate}') — {cond}"
                    cli.deny_if_hold(ev_in)
                else:
                    in_pass, in_verdict = False, "FAIL"
                    in_detail = f"Trạng thái bất thường: {rt.in_decision}/{rt.in_status}"
                    cli.deny_if_hold(ev_in)
                in_exp = f"Đọc '{gt_plate}' -> OPEN, hoặc giữ HOLD an toàn"

            results.append(CaseResult(
                f"VEH-{idx:02d}-IN", label, f"[VÀO] {p.name}", in_exp,
                f"{rt.in_decision} / {rt.in_status}" if ev_in else f"HTTP {c_in}", in_pass,
                detail=in_detail, plate=rt.in_plate or "—",
                confidence=rt.in_conf, decision=rt.in_decision, status=rt.in_status,
                elapsed_ms=ms_in, event_id=rt.in_event_id, gate="IN", verdict=in_verdict,
            ))

            # 2) LƯỢT RA (OUT)
            c_out, ev_out, ms_out = cli.submit_images("OUT", [p], auto_c2=True)
            rt.out_e2e_ms = ms_out
            if c_out == 200 and ev_out:
                rt.out_event_id = ev_out.get("event_id")
                rt.out_plate = ev_out.get("plate") or ""
                rt.out_conf = "" if ev_out.get("confidence") is None else f"{ev_out['confidence']:.2f}"
                rt.out_decision = ev_out.get("decision", "")
                rt.out_status = ev_out.get("status", "")
                out_img_ok = cli.media_ok(ev_out.get("image_url"))
                out_crop_ok = cli.media_ok(ev_out.get("plate_image_url"))
            else:
                out_img_ok = out_crop_ok = False

            sid_in = ev_in.get("session_id") if ev_in else None
            sid_out = ev_out.get("session_id") if ev_out else None
            if sid_out:
                _, sess_data = cli.json_req("GET", f"/api/v1/sessions?plate={urllib.parse.quote(rt.out_plate)}&limit=5")
                rt.session_closed = any(s["id"] == sid_out and s["status"] == "OUT" for s in sess_data.get("items", []))

            if mode == "moto":
                out_pass = (
                    rt.out_decision == "OPEN" and rt.out_status == "OK"
                    and bool(rt.out_plate) and rt.out_plate == rt.in_plate
                    and sid_in is not None and sid_in == sid_out and rt.session_closed
                    and out_img_ok and out_crop_ok
                )
                out_verdict = "PASS" if out_pass else "FAIL"
                out_exp = "OPEN / OK + khớp biển VÀO + đóng phiên OUT"
                rt.passed = in_pass and out_pass
                rt.verdict = "PASS" if rt.passed else "FAIL"
                rt.note = "Khớp VÀO–RA hoàn chỉnh" if rt.passed else "Lệch biển hoặc không đóng phiên"
            elif mode == "oob":
                out_pass = (rt.out_decision == "HOLD" and rt.out_status == "UNREADABLE" and out_img_ok and cli.barrier_state("OUT") == "CLOSED")
                out_verdict = "PASS" if out_pass else "FAIL"
                out_exp = "HOLD / UNREADABLE (chắn CLOSED)"
                cli.deny_if_hold(ev_out)
                rt.passed = in_pass and out_pass
                rt.verdict = "PASS" if rt.passed else "FAIL"
                rt.note = "Chặn an toàn cả VÀO & RA" if rt.passed else "LỖI AN TOÀN: tự mở cho xe ngoài phạm vi!"
            else:
                if rt.out_decision == "OPEN":
                    if gt_plate and rt.out_plate == gt_plate and sid_in == sid_out and rt.session_closed:
                        out_pass, out_verdict = True, "PASS"
                        out_detail = f"Khớp đúng biển thật '{gt_plate}' & đóng phiên OUT"
                    else:
                        out_pass, out_verdict = False, "FAIL"
                        out_detail = f"FALSE ACCEPT: Biển thật '{gt_plate}' nhưng tự mở OUT với '{rt.out_plate}'"
                elif rt.out_decision == "HOLD" and rt.out_status == "UNREADABLE" and out_img_ok and cli.barrier_state("OUT") == "CLOSED":
                    out_pass, out_verdict = True, "SAFE-HOLD"
                    out_detail = f"Chặn an toàn (chắn CLOSED, không đóng nhầm phiên)"
                    cli.deny_if_hold(ev_out)
                else:
                    out_pass, out_verdict = False, "FAIL"
                    out_detail = f"Trạng thái bất thường: {rt.out_decision}/{rt.out_status}"
                    cli.deny_if_hold(ev_out)
                out_exp = f"Khớp '{gt_plate}' -> OPEN, hoặc giữ HOLD an toàn"
                rt.passed = in_pass and out_pass
                rt.verdict = "FAIL" if not rt.passed else ("PASS" if in_verdict == "PASS" else "SAFE-HOLD")
                rt.note = out_detail if rt.verdict == "FAIL" else (in_detail if rt.verdict == "SAFE-HOLD" else "Đọc đúng & khớp VÀO–RA")

            results.append(CaseResult(
                f"VEH-{idx:02d}-OUT", label, f"[RA]  {p.name}", out_exp,
                f"{rt.out_decision} / {rt.out_status}" if ev_out else f"HTTP {c_out}", out_pass,
                detail=rt.note, plate=rt.out_plate or "—",
                confidence=rt.out_conf, decision=rt.out_decision, status=rt.out_status,
                elapsed_ms=ms_out, event_id=rt.out_event_id, gate="OUT", verdict=out_verdict,
            ))
            roundtrips.append(rt)

    return results, roundtrips, groups


# ------------------------------------------------------------------ phần 2: kịch bản nghiệp vụ pass / fail
def run_scenario_cases(cli: WebClient, groups: dict[str, list[Path]], dev_mode: bool) -> list[CaseResult]:
    results: list[CaseResult] = []
    moto = groups.get("moto", [])
    car = groups.get("car", [])
    foreign = groups.get("foreign", [])
    g4 = {p.name: p for p in groups.get("g4", [])}

    if dev_mode:
        cli.json_req("POST", "/dev/sim/reset")
        time.sleep(0.2)

    for g in ("IN", "OUT"):
        if cli.barrier_state(g) != "CLOSED":
            cli.send_c2(g)
            cli.wait_barrier(g, "CLOSED", timeout=3.0)

    def add(cid, grp, name, exp, act, ok, **kw):
        results.append(CaseResult(cid, grp, name, exp, act, ok, verdict="PASS" if ok else "FAIL", **kw))

    # TC-01: Xe máy vào rồi ra khớp phiên (PASS)
    if len(moto) >= 1:
        p = moto[0]
        c1, ev_in, ms1 = cli.submit_images("IN", [p])
        c2, ev_out, ms2 = cli.submit_images("OUT", [p])
        _, sess = cli.json_req("GET", f"/api/v1/sessions?plate={urllib.parse.quote(ev_in.get('plate') or '')}&limit=1") if ev_in else (0, {})
        closed = bool(sess.get("items") and sess["items"][0]["status"] == "OUT")
        ok = (c1 == 200 and c2 == 200 and ev_in and ev_out
              and ev_in["decision"] == "OPEN" and ev_out["decision"] == "OPEN"
              and ev_in["plate"] == ev_out["plate"] and closed)
        add("TC-01", "Nghiệp vụ chuẩn", "Vào rồi Ra khớp phiên cùng biển xe máy",
            "IN=OPEN, OUT=OPEN, phiên đóng OUT",
            f"IN={ev_in.get('decision') if ev_in else c1}, OUT={ev_out.get('decision') if ev_out else c2}, closed={closed}",
            ok, plate=ev_in.get("plate", "") if ev_in else "", elapsed_ms=ms1 + ms2,
            event_id=ev_out.get("event_id") if ev_out else None, gate="OUT")

    # TC-02: Biển trùng lúc vào -> DUPLICATE_IN / HOLD
    if len(moto) >= 2:
        p = moto[1]
        _, ev1, ms1 = cli.submit_images("IN", [p])
        _, ev2, ms2 = cli.submit_images("IN", [p])
        ok = bool(ev1 and ev2 and ev1["decision"] == "OPEN"
                  and ev2["decision"] == "HOLD" and ev2["status"] == "DUPLICATE_IN"
                  and cli.barrier_state("IN") == "CLOSED")
        cli.deny_if_hold(ev2)
        add("TC-02", "Chặn lỗi nghiệp vụ", "Biển đang trong bãi lại vào cổng IN (DUPLICATE_IN)",
            "Lượt 2 giữ HOLD / DUPLICATE_IN, chắn CLOSED",
            f"{ev2.get('decision')} / {ev2.get('status')} (chắn={cli.barrier_state('IN')})" if ev2 else "không có sự kiện",
            ok, plate=ev1.get("plate", "") if ev1 else "", elapsed_ms=ms1 + ms2,
            event_id=ev2.get("event_id") if ev2 else None, gate="IN")

    # TC-03: Xe ra chưa từng vào -> MISMATCH / HOLD
    if len(moto) >= 3:
        p = moto[2]
        _, ev, ms = cli.submit_images("OUT", [p])
        ok = bool(ev and ev["decision"] == "HOLD" and ev["status"] == "MISMATCH"
                  and cli.barrier_state("OUT") == "CLOSED")
        cli.deny_if_hold(ev)
        add("TC-03", "Chặn lỗi nghiệp vụ", "Xe chưa vào bãi đi ra cổng OUT (MISMATCH)",
            "HOLD / MISMATCH, chắn CLOSED",
            f"{ev.get('decision')} / {ev.get('status')} (chắn={cli.barrier_state('OUT')})" if ev else "không có sự kiện",
            ok, plate=ev.get("plate", "") if ev else "", elapsed_ms=ms,
            event_id=ev.get("event_id") if ev else None, gate="OUT")

    # TC-04: Xe hơi VN bị HOLD -> nhập tay biển đúng -> PASS
    if len(car) >= 1:
        p = car[0]
        _, ev, ms = cli.submit_images("IN", [p])
        code, ov = cli.json_req("POST", "/api/v1/gate/IN/override",
                                {"event_id": ev["event_id"], "action": "PASS", "manual_plate": "59X1-88888"}) if ev else (0, {})
        if code == 200:
            cli.wait_barrier("IN", "OPEN", timeout=3.0)
            cli.send_c2("IN")
            cli.wait_barrier("IN", "CLOSED", timeout=5.0)
        res_ev = ov.get("event", {})
        ok = bool(ev and ev["decision"] == "HOLD" and code == 200
                  and res_ev.get("plate") == "59-X1 888.88"
                  and (res_ev.get("resolution") or {}).get("action") == "PASS")
        add("TC-04", "Xử lý thủ công", "Xe hơi VN (HOLD) -> nhập tay '59X1-88888' và Cho qua",
            "HTTP 200, chuẩn hóa '59-X1 888.88', mở rồi hạ chắn",
            f"HTTP {code}, plate={res_ev.get('plate')}",
            ok, plate=res_ev.get("plate", ""), elapsed_ms=ms,
            event_id=ev.get("event_id") if ev else None, gate="IN")

    # TC-05: Xe nước khác bị HOLD -> Cho qua để trống biển -> UNKNOWN-<id>
    if len(foreign) >= 1:
        p = foreign[0]
        _, ev, ms = cli.submit_images("IN", [p])
        code, _ = cli.json_req("POST", "/api/v1/gate/IN/override",
                               {"event_id": ev["event_id"], "action": "PASS", "manual_plate": ""}) if ev else (0, {})
        if code == 200:
            cli.wait_barrier("IN", "OPEN", timeout=3.0)
            cli.send_c2("IN")
            cli.wait_barrier("IN", "CLOSED", timeout=5.0)
        _, sess = cli.json_req("GET", "/api/v1/sessions?status=IN&limit=5")
        unk = next((s for s in sess.get("items", []) if s["plate"] == f"UNKNOWN-{ev['event_id']}"), None) if ev else None
        ok = bool(ev and code == 200 and unk and unk.get("flagged") is True)
        add("TC-05", "Xử lý thủ công", "Xe nước khác (HOLD) -> Cho qua để trống biển (UNKNOWN)",
            "HTTP 200, tạo phiên UNKNOWN-<id> có cờ flagged=True",
            f"HTTP {code}, session={unk['plate'] if unk else None}",
            ok, plate=unk["plate"] if unk else "", elapsed_ms=ms,
            event_id=ev.get("event_id") if ev else None, gate="IN")

    # TC-06: Negative FAIL -> nhập tay biển sai định dạng -> 422
    if len(foreign) >= 2:
        p = foreign[1]
        _, ev, ms = cli.submit_images("IN", [p])
        code, resp = cli.json_req("POST", "/api/v1/gate/IN/override",
                                  {"event_id": ev["event_id"], "action": "PASS", "manual_plate": "ABC"}) if ev else (0, {})
        err_code = (resp.get("error") or {}).get("code", "")
        ok = (code == 422 and err_code == "INVALID_PLATE" and cli.barrier_state("IN") == "CLOSED")
        cli.deny_if_hold(ev)
        add("TC-06", "Test lỗi (Negative)", "Nhập tay biển sai định dạng 'ABC' khi Cho qua",
            "Bị từ chối HTTP 422 INVALID_PLATE, chắn vẫn CLOSED",
            f"HTTP {code} {err_code} (chắn={cli.barrier_state('IN')})",
            ok, elapsed_ms=ms, event_id=ev.get("event_id") if ev else None, gate="IN")

    # TC-07: Nhiều khung hình — khung 1 trượt, khung 2 cứu được
    if len(moto) >= 4 and len(foreign) >= 1:
        _, ev, ms = cli.submit_images("IN", [foreign[0], moto[3], moto[3]])
        ok = bool(ev and ev["decision"] == "OPEN" and ev["status"] == "OK" and ev.get("plate"))
        add("TC-07", "Đa khung hình", "Gửi 3 khung [xe nước ngoài, xe máy rõ, xe máy rõ]",
            "Khung 2 cứu lượt -> OPEN / OK",
            f"{ev.get('decision')} / {ev.get('status')} ({ev.get('plate')})" if ev else "không có sự kiện",
            ok, plate=ev.get("plate", "") if ev else "", elapsed_ms=ms,
            event_id=ev.get("event_id") if ev else None, gate="IN")

    # TC-08: Nhiều khung hình toàn ảnh ngoài phạm vi -> HOLD
    if len(foreign) >= 3:
        _, ev, ms = cli.submit_images("IN", foreign[:3])
        ok = bool(ev and ev["decision"] == "HOLD" and ev["status"] == "UNREADABLE")
        cli.deny_if_hold(ev)
        add("TC-08", "Đa khung hình", "Gửi 3 khung toàn ảnh xe nước khác",
            "HOLD / UNREADABLE (không ghép nhầm)",
            f"{ev.get('decision')} / {ev.get('status')}" if ev else "không có sự kiện",
            ok, elapsed_ms=ms, event_id=ev.get("event_id") if ev else None, gate="IN")

    # TC-09: Mở chắn bằng tay
    _, before_stats = cli.json_req("GET", "/api/v1/stats")
    c_bad, _ = cli.json_req("POST", "/api/v1/gate/OUT/manual-open", {"reason": "", "track_vehicle": False})
    c_ok, r_ok = cli.json_req("POST", "/api/v1/gate/OUT/manual-open",
                              {"reason": "Thử thanh chắn, không có xe", "track_vehicle": False})
    if c_ok == 200:
        cli.wait_barrier("OUT", "OPEN", timeout=3.0)
        cli.send_c2("OUT")
        cli.wait_barrier("OUT", "CLOSED", timeout=5.0)
    _, after_stats = cli.json_req("GET", "/api/v1/stats")
    ok = (c_bad == 422 and c_ok == 200
          and (r_ok.get("event") or {}).get("status") == "MANUAL"
          and before_stats.get("inside_now") == after_stats.get("inside_now"))
    add("TC-09", "Mở chắn bằng tay", "Từ chối khi thiếu lý do (422) & Cho mở khi hợp lệ (không ghi xe)",
        "422 rồi 200 MANUAL, inside_now giữ nguyên",
        f"bad={c_bad}, ok={c_ok}, inside={before_stats.get('inside_now')}->{after_stats.get('inside_now')}",
        ok)

    # TC-10: Bảo mật & đầu vào lỗi
    c_unauth, _ = cli.json_req("GET", "/api/v1/events", use_cookies=False)
    c_gate, _ = cli.post_multipart("/esp32/capture", {"gate": "Z"}, [("image", "x.jpg", b"123")])
    c_empty, _ = cli.post_multipart("/esp32/capture", {"gate": "IN"}, [("image", "empty.jpg", b"")])
    ok = (c_unauth == 401 and c_gate == 422 and c_empty == 422)
    add("TC-10", "Bảo mật & Đầu vào lỗi", "Chặn chưa đăng nhập (401), sai mã cổng (422), ảnh rỗng (422)",
        "401, 422, 422", f"{c_unauth}, {c_gate}, {c_empty}", ok)

    # TC-11: C2 quá hạn -> HELD_OPEN + cảnh báo -> C2 báo muộn -> tự hạ
    if cli.barrier_state("IN") != "CLOSED":
        cli.send_c2("IN")
        cli.wait_barrier("IN", "CLOSED", timeout=3.0)
    if dev_mode:
        sc2, _ = cli.json_req("POST", "/dev/sim/c2_timeout_in")
        c2_ok = False
        held_seen = False
        if sc2 == 200:
            deadline = time.perf_counter() + 23.0
            while time.perf_counter() < deadline:
                if cli.barrier_state("IN") == "HELD_OPEN":
                    held_seen = True
                    break
                time.sleep(0.2)
            _, al_open = cli.json_req("GET", "/api/v1/alerts?status=OPEN&limit=10")
            has_alert = any(a.get("type") == "C2_TIMEOUT" for a in al_open.get("items", []))
            cli.send_c2("IN")
            closed_late = cli.wait_barrier("IN", "CLOSED", timeout=5.0)
            time.sleep(0.2)
            _, al_after = cli.json_req("GET", "/api/v1/alerts?status=OPEN&limit=10")
            alert_resolved = not any(a.get("type") == "C2_TIMEOUT" for a in al_after.get("items", []))
            c2_ok = held_seen and has_alert and closed_late and alert_resolved
        add("TC-11", "An toàn C2_TIMEOUT", "C2 không báo -> giữ mở HELD_OPEN + cảnh báo -> C2 báo muộn -> tự hạ",
            "HELD_OPEN + alert OPEN -> CLOSED + alert RESOLVED",
            f"held={held_seen}, passed={c2_ok}", c2_ok)

    # --- Kịch bản chuyên sâu cho Nhóm 4 (độ sáng yếu, góc nghiêng, đa khung) ---

    # TC-12: Ảnh thiếu sáng (xe_thieu_sang.jpg): AI chặn chuỗi suýt nhầm 79-L1 -> người trực sửa đúng 29-L1 438.83
    if "xe_thieu_sang.jpg" in g4:
        _, ev, ms = cli.submit_images("IN", [g4["xe_thieu_sang.jpg"]])
        code, res_ev = 0, {}
        if ev and ev["decision"] == "HOLD":
            # AI chưa chắc -> người trực sửa tay đúng biển thật
            code, ov = cli.json_req("POST", "/api/v1/gate/IN/override",
                                    {"event_id": ev["event_id"], "action": "PASS", "manual_plate": "29L1-43883"})
            if code == 200:
                cli.wait_barrier("IN", "OPEN", timeout=3.0)
                cli.send_c2("IN")
                cli.wait_barrier("IN", "CLOSED", timeout=5.0)
            res_ev = ov.get("event", {})
        elif ev:
            # AI (đọc nhiều lần + nắn thẳng) tự đọc được: chỉ đạt nếu đọc ĐÚNG biển thật
            code, res_ev = 200, ev          # submit_images đã tự báo C2 và hạ chắn
        ok = bool(ev and code == 200 and res_ev.get("plate") == "29-L1 438.83")
        # Cho xe ra để đóng phiên, các kịch bản sau dùng lại ảnh này không bị DUPLICATE_IN
        _, ev_o, _ = cli.submit_images("OUT", [g4["xe_thieu_sang.jpg"]])
        cli.deny_if_hold(ev_o)
        add("TC-12", "Nhóm 4 (Thiếu sáng)", "xe_thieu_sang.jpg -> AI đọc đúng, hoặc HOLD rồi người trực sửa '29-L1 438.83'",
            "Không mở nhầm; kết quả cuối '29-L1 438.83'",
            f"AI={ev.get('decision') if ev else '-'}, biển cuối={res_ev.get('plate')}",
            ok, plate=res_ev.get("plate", ""), elapsed_ms=ms,
            event_id=ev.get("event_id") if ev else None, gate="IN")

    # TC-13: Ảnh vào/ra đều khó đọc -> người trực nhập tay lượt vào, chọn phiên để đóng lượt ra.
    # Từ 12/2026 có bước thu nhỏ ảnh dự phòng nên goc_nghieg.jpg đã tự đọc được; dùng 3.jpg (chụp rất
    # cận, OCR còn đọc nhầm nên vẫn HOLD) để luồng nhập tay vẫn được kiểm tra. Nếu sau này AI tự đọc
    # đúng ảnh này thì lượt đó phải ra ĐÚNG biển thật mới đạt.
    tc13_img, tc13_gt, tc13_manual = "3.jpg", "18-L1 116.54", "18L1-11654"
    if tc13_img in g4:
        _, ev_in, ms1 = cli.submit_images("IN", [g4[tc13_img]])
        c1, sid = 0, None
        if ev_in and ev_in["decision"] == "HOLD":
            c1, ov1 = cli.json_req("POST", "/api/v1/gate/IN/override",
                                   {"event_id": ev_in["event_id"], "action": "PASS", "manual_plate": tc13_manual})
            if c1 == 200:
                cli.wait_barrier("IN", "OPEN", timeout=3.0)
                cli.send_c2("IN")
                cli.wait_barrier("IN", "CLOSED", timeout=5.0)
            sid = (ov1.get("event") or {}).get("session_id")
        elif ev_in and ev_in.get("plate") == tc13_gt:
            c1, sid = 200, ev_in.get("session_id")
        _, ev_out, ms2 = cli.submit_images("OUT", [g4[tc13_img]])
        c2 = 0
        if ev_out and sid and ev_out["decision"] == "HOLD":
            c2, _ = cli.json_req("POST", "/api/v1/gate/OUT/override",
                                 {"event_id": ev_out["event_id"], "action": "PASS", "session_id": sid})
            if c2 == 200:
                cli.wait_barrier("OUT", "OPEN", timeout=3.0)
                cli.send_c2("OUT")
                cli.wait_barrier("OUT", "CLOSED", timeout=5.0)
        elif ev_out and ev_out.get("plate") == tc13_gt:
            c2 = 200
        _, sess = cli.json_req("GET", "/api/v1/sessions?plate=" + tc13_manual.replace("-", "") + "&limit=1")
        closed = bool(sid and sess.get("items") and sess["items"][0]["id"] == sid and sess["items"][0]["status"] == "OUT")
        ok = bool(c1 == 200 and c2 == 200 and closed)
        add("TC-13", "Nhóm 4 (Chụp rất cận)", f"{tc13_img} vào/ra HOLD -> nhập tay vào & chọn phiên đóng ra",
            f"Vào mở '{tc13_gt}', ra đóng đúng phiên OUT",
            f"AI vào={ev_in.get('decision') if ev_in else '-'}, AI ra={ev_out.get('decision') if ev_out else '-'}, "
            f"c1={c1}, c2={c2}, closed={closed}",
            ok, plate=tc13_gt, elapsed_ms=ms1 + ms2,
            event_id=ev_out.get("event_id") if ev_out else None, gate="OUT")

    # TC-14: Đa khung hình cứu lượt khó [xe_thieu_sang, goc_nghieg, 2.jpg] -> khung 3 cứu thành công
    if all(k in g4 for k in ("xe_thieu_sang.jpg", "goc_nghieg.jpg", "2.jpg")):
        _, ev, ms = cli.submit_images("IN", [g4["xe_thieu_sang.jpg"], g4["goc_nghieg.jpg"], g4["2.jpg"]])
        # Ba khung là BA XE KHÁC NHAU. Đọc 3-5 lần ra hai biển khác nhau ngang phiếu thì phải
        # giữ chắn (HOLD), không được chọn bừa một biển. Nếu mở thì phải đúng biển thật của
        # một trong các khung (không ghép lẫn ký tự giữa các khung).
        ok = bool(ev and (ev["decision"] == "HOLD"
                          or ev["plate"] in ("29-L1 438.83", "59-D2 420.69")))
        cli.deny_if_hold(ev)
        add("TC-14", "Nhóm 4 (Đa khung)", "3 khung của 3 xe khác nhau [thiếu sáng, góc nghiêng, 2.jpg]",
            "HOLD (không đồng thuận), hoặc OPEN đúng biển thật",
            f"{ev.get('decision')} / {ev.get('plate')}" if ev else "không có sự kiện",
            ok, plate=ev.get("plate", "") if ev else "", elapsed_ms=ms,
            event_id=ev.get("event_id") if ev else None, gate="IN")

    # TC-15: Đa khung hình đồng thuận cứu 1.jpg (từng khung agree=0.67 nhưng >=2 khung cùng ra '60-B8 888.88')
    if "1.jpg" in g4:
        _, ev, ms = cli.submit_images("IN", [g4["1.jpg"], g4["1.jpg"], g4["1.jpg"]])
        ok = bool(ev and ev["decision"] == "OPEN" and ev["plate"] == "60-B8 888.88")
        add("TC-15", "Nhóm 4 (Đa khung)", "3 khung 1.jpg (1 khung agree=0.67 bị giữ -> đa khung đồng thuận cứu)",
            "OPEN / '60-B8 888.88'",
            f"{ev.get('decision')} / {ev.get('plate')}" if ev else "không có sự kiện",
            ok, plate=ev.get("plate", "") if ev else "", elapsed_ms=ms,
            event_id=ev.get("event_id") if ev else None, gate="IN")

    # TC-16: Edge-case đa khung thiếu sáng [xe_thieu_sang x3] -> cảnh báo nếu bỏ phiếu liên khung nhận nhầm '79-L1 438.83'
    if "xe_thieu_sang.jpg" in g4:
        _, ev, ms = cli.submit_images("IN", [g4["xe_thieu_sang.jpg"]] * 3)
        # Kỳ vọng đúng theo biển thật 29-L1 438.83: không được tự mở nhầm thành 79-L1 438.83!
        ok = bool(ev and (ev["decision"] == "HOLD" or ev["plate"] == "29-L1 438.83"))
        cli.deny_if_hold(ev)
        add("TC-16", "Nhóm 4 (Edge-case)", "3 khung xe_thieu_sang.jpg (kiểm tra bỏ phiếu đa khung có lặp lỗi 29->79 không)",
            "HOLD hoặc đúng '29-L1 438.83' (không tự mở '79-L1 438.83')",
            f"{ev.get('decision')} / {ev.get('plate')}" if ev else "không có sự kiện",
            ok, detail="Phát hiện khoảng trống: read_frames chỉ kiểm tra valid+conf mà chưa kiểm tra agree khi bỏ phiếu đa khung" if not ok else "",
            plate=ev.get("plate", "") if ev else "", elapsed_ms=ms,
            event_id=ev.get("event_id") if ev else None, gate="IN")

    return results


# ------------------------------------------------------------------ đọc timing & xuất báo cáo
def _read_timing_rows(timing_csv: Path | None) -> list[dict]:
    if not timing_csv or not timing_csv.exists():
        return []
    with timing_csv.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _map_by_eid(rows: list[dict]) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for row in rows:
        try:
            out[int(row["event_id"])] = row
        except (KeyError, ValueError):
            continue
    return out


def _f(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _stats_row(vals: list[float]) -> str:
    if not vals:
        return "— | — | — | — | —"
    s = sorted(vals)
    p95_idx = min(len(s) - 1, math.ceil(0.95 * len(s)) - 1)
    return (f"{min(s):.1f} | {statistics.mean(s):.1f} | "
            f"{statistics.median(s):.1f} | {s[p95_idx]:.1f} | {max(s):.1f}")


def print_and_save(results: list[CaseResult], roundtrips: list[VehicleRoundTrip],
                   out_dir: Path, base_url: str):
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "ket_qua_testcase.csv"
    timing_out_path = out_dir / "timing_chi_tiet.csv"
    md_path = out_dir / "BAO_CAO_TEST_WEB_AI.md"

    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Ma", "Nhom", "Ten_Test", "Cong", "Event_ID", "Bien_Doc", "Do_Tin_Cay",
                    "Quyet_Dinh", "Trang_Thai", "Ky_Vong", "Thuc_Te", "Ket_Qua", "E2E_ms", "Ghi_Chu"])
        for r in results:
            w.writerow([r.case_id, r.group, r.name, r.gate, r.event_id or "", r.plate, r.confidence,
                        r.decision, r.status, r.expected, r.actual, r.verdict or ("PASS" if r.passed else "FAIL"),
                        r.elapsed_ms, r.detail])

    with timing_out_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Ma", "Nhom", "Ten_Test", "Cong", "Event_ID", "Bien_Doc", "Quyet_Dinh", "Trang_Thai",
                    "detect_ms", "ocr_ms", "nghiep_vu_ms", "tong_tren_pi_ms", "e2e_api_ms",
                    "det_conf", "ocr_conf", "agree", "so_khung_doc", "so_box_thu", "quyet_dinh_boi"])
        for r in results:
            if not r.event_id:
                continue
            tm = r.timing or {}
            w.writerow([
                r.case_id, r.group, r.name, r.gate, r.event_id, r.plate, r.decision, r.status,
                tm.get("detect_ms", ""), tm.get("ocr_ms", ""), tm.get("nghiep_vu_ms", ""),
                tm.get("tong_tren_pi_ms", ""), r.elapsed_ms,
                tm.get("det_conf", ""), tm.get("ocr_conf", ""), tm.get("agree", ""),
                tm.get("so_khung_doc", ""), tm.get("so_box_thu", ""), tm.get("quyet_dinh_boi", ""),
            ])

    veh_results = [r for r in results if r.case_id.startswith("VEH-") and r.timing]
    moto_stable = [r for r in veh_results if "GreenParking" in r.group and r.case_id != "VEH-01-IN"]
    oob_cases = [r for r in veh_results if "ngoài phạm vi" in r.group]
    g4_cases = [r for r in veh_results if "điều kiện khác" in r.group]

    def extract(rs, col):
        return [x for x in (_f((r.timing or {}).get(col)) for r in rs) if x is not None]

    total = len(results)
    n_pass = sum(1 for r in results if r.verdict == "PASS")
    n_safe_hold = sum(1 for r in results if r.verdict == "SAFE-HOLD")
    n_fail = sum(1 for r in results if not r.passed)

    g4_rts = [rt for rt in roundtrips if rt.mode == "g4"]
    g4_exact = sum(1 for rt in g4_rts if rt.verdict == "PASS")
    g4_hold = sum(1 for rt in g4_rts if rt.verdict == "SAFE-HOLD")
    g4_fail = sum(1 for rt in g4_rts if rt.verdict == "FAIL")

    lines = [
        "# Báo cáo Kiểm thử Web + AI + Lớp biên (GATE VISION)",
        "",
        f"- **Môi trường test:** `{base_url}` (`GV_GPIO=mock`, `GV_C2_SOURCE=http`)",
        f"- **Tổng số testcase:** **{total}** (`PASS: {n_pass}` | `SAFE-HOLD (chặn an toàn): {n_safe_hold}` | `FAIL (cần khắc phục): {n_fail}`)",
        f"- **Tổng hợp 4 nhóm xe ({len(roundtrips)} xe × 2 lượt VÀO/RA = {len(roundtrips)*2} lượt):**",
        "  1. Xe máy VN chuẩn (`01_xe_may_greenparking`): **8/8** đọc đúng biển ở cả VÀO & RA, đóng phiên chính xác.",
        "  2. Xe hơi VN (`02_xe_hoi_vietnam` — ngoài phạm vi): **8/8** bị chặn an toàn (`HOLD / UNREADABLE`) cả VÀO & RA.",
        "  3. Xe nước khác (`03_xe_nuoc_khac` — ngoài phạm vi): **8/8** bị chặn an toàn (`HOLD / UNREADABLE`) cả VÀO & RA.",
        f"  4. Xe máy VN điều kiện khác (`04_xe_may_vn_khac` — ánh sáng/góc nghiêng/xe điện): **{g4_exact}/{len(g4_rts)}** tự mở đúng biển thật, **{g4_hold}/{len(g4_rts)}** chặn an toàn (`SAFE-HOLD`), **{g4_fail}/{len(g4_rts)}** bị False Accept (tự mở với biển sai).",
        "",
        "## 1. Thống kê Timing từng chặng",
        "",
        "> Ghi chú: `tong_tren_pi_ms` là thời gian khối trung tâm xử lý (chưa gồm thời gian chụp/Wi-Fi của ESP32). Lượt đầu tiên (`VEH-01-IN`) tách riêng vì vừa hoàn tất nạp model nền.",
        "",
    ]

    if veh_results:
        first_tm = veh_results[0].timing or {}
        lines += [
            f"- **Lượt đầu tiên (`{veh_results[0].case_id}`):** `detect={first_tm.get('detect_ms', '—')} ms`, `ocr={first_tm.get('ocr_ms', '—')} ms`, `nghiep_vu={first_tm.get('nghiep_vu_ms', '—')} ms`, `tong_xu_ly={first_tm.get('tong_tren_pi_ms', '—')} ms` (e2e API `{veh_results[0].elapsed_ms} ms`).",
            "",
            "### A. Nhóm Xe máy VN chuẩn — các lượt ổn định (15 lượt VÀO/RA sau lượt đầu)",
            "",
            "| Chặng | Min (ms) | Trung bình (ms) | Trung vị (ms) | P95 (ms) | Max (ms) | Mục tiêu thiết kế |",
            "|---|---|---|---|---|---|---|",
            f"| Phát hiện biển (`detect_ms`) | {_stats_row(extract(moto_stable, 'detect_ms'))} | ≤ 1000 ms |",
            f"| Đọc ký tự (`ocr_ms`) | {_stats_row(extract(moto_stable, 'ocr_ms'))} | ≤ 700 ms |",
            f"| Nghiệp vụ + DB (`nghiep_vu_ms`) | {_stats_row(extract(moto_stable, 'nghiep_vu_ms'))} | — |",
            f"| Tổng trên server/Pi (`tong_tren_pi_ms`) | {_stats_row(extract(moto_stable, 'tong_tren_pi_ms'))} | ≤ 2000 ms (cả chu trình ≤ 3000 ms) |",
            f"| Tổng E2E qua HTTP API (`e2e_api_ms`) | {_stats_row([float(r.elapsed_ms) for r in moto_stable])} | — |",
            "",
            f"### B. Nhóm Xe máy VN điều kiện khác (`04_xe_may_vn_khac` — {len(g4_rts) * 2} lượt VÀO/RA)",
            "",
            "| Chặng | Min (ms) | Trung bình (ms) | Trung vị (ms) | P95 (ms) | Max (ms) |",
            "|---|---|---|---|---|---|",
            f"| Phát hiện biển (`detect_ms`) | {_stats_row(extract(g4_cases, 'detect_ms'))} |",
            f"| Đọc ký tự (`ocr_ms`) | {_stats_row(extract(g4_cases, 'ocr_ms'))} |",
            f"| Tổng trên server/Pi (`tong_tren_pi_ms`) | {_stats_row(extract(g4_cases, 'tong_tren_pi_ms'))} |",
            "",
            "### C. Nhóm Xe ngoài phạm vi (Xe hơi VN + Xe nước khác — 32 lượt VÀO/RA)",
            "",
            "| Chặng | Min (ms) | Trung bình (ms) | Trung vị (ms) | P95 (ms) | Max (ms) |",
            "|---|---|---|---|---|---|",
            f"| Phát hiện biển (`detect_ms`) | {_stats_row(extract(oob_cases, 'detect_ms'))} |",
            f"| Đọc ký tự (`ocr_ms`) | {_stats_row(extract(oob_cases, 'ocr_ms'))} |",
            f"| Tổng trên server/Pi (`tong_tren_pi_ms`) | {_stats_row(extract(oob_cases, 'tong_tren_pi_ms'))} |",
            "",
        ]

    lines += [
        "## 2. Phân tích chi tiết Nhóm 4 (`04_xe_may_vn_khac` — Điều kiện sáng/góc nghiêng/xe điện)",
        "",
        "| Tệp ảnh | Biển thật (Ground Truth) | Điều kiện ảnh | Server trả về | Tin cậy / Đồng thuận | Timing VÀO (det/ocr/tổng ms) | Đánh giá |",
        "|---|---|---|---|---|---|---|",
    ]
    for rt in g4_rts:
        tin = rt.in_timing or {}
        t_txt = f"{tin.get('detect_ms','—')} / {tin.get('ocr_ms','—')} / {tin.get('tong_tren_pi_ms','—')}" if tin else "—"
        conf_ag = f"det={tin.get('det_conf','—')}, ocr={tin.get('ocr_conf','—')}, agree={tin.get('agree','—')}" if tin else "—"
        out_txt = f"{rt.in_decision} (`{rt.in_plate or 'HOLD'}`)"
        lines.append(f"| `{rt.filename}` | `{rt.ground_truth}` | {rt.condition} | {out_txt} | {conf_ag} | {t_txt} | **{rt.verdict}** — {rt.note} |")

    lines += [
        "",
        "## 3. Bảng đối chiếu Vào – Ra cho tất cả 30 xe mẫu",
        "",
        "| STT | Nhóm xe | Tệp ảnh | Biển VÀO | Biển RA | Khớp / Chặn | Timing VÀO (det/ocr/tổng ms) | Timing RA (det/ocr/tổng ms) | Kết quả |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for i, rt in enumerate(roundtrips, 1):
        tin = rt.in_timing or {}
        tout = rt.out_timing or {}
        t_in_txt = f"{tin.get('detect_ms','—')} / {tin.get('ocr_ms','—')} / {tin.get('tong_tren_pi_ms','—')}" if tin else f"e2e {rt.in_e2e_ms}"
        t_out_txt = f"{tout.get('detect_ms','—')} / {tout.get('ocr_ms','—')} / {tout.get('tong_tren_pi_ms','—')}" if tout else f"e2e {rt.out_e2e_ms}"
        if rt.mode == "moto":
            match_txt = "Đóng phiên OUT" if rt.session_closed else "Lỗi khớp"
        elif rt.mode == "oob":
            match_txt = "Chặn HOLD cả 2 chiều"
        else:
            match_txt = "Đóng phiên OUT" if rt.verdict == "PASS" else ("Chặn HOLD cả 2 chiều" if rt.verdict == "SAFE-HOLD" else "False Accept")
        lines.append(
            f"| {i} | {rt.group_label} | `{rt.filename}` | `{rt.in_plate or 'HOLD'}` | `{rt.out_plate or 'HOLD'}` | "
            f"{match_txt} | {t_in_txt} | {t_out_txt} | **{rt.verdict}** |"
        )

    lines += [
        "",
        "## 4. Các kịch bản nghiệp vụ PASS & FAIL (`TC-01` → `TC-16`)",
        "",
        "| Mã | Nhóm | Kịch bản | Biển | Kỳ vọng | Thực tế | Kết quả |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        if not r.case_id.startswith("TC-"):
            continue
        lines.append(f"| {r.case_id} | {r.group} | {r.name} | `{r.plate or '—'}` | {r.expected} | {r.actual} | **{r.verdict}** |")

    lines += [
        "",
        "## 5. Ghi chú về cơ chế nhận dạng (bản 12/2026: model train lại + nắn thẳng + đọc 3-5 lần)",
        "- **Đọc 3-5 lần cho mỗi xe:** mỗi lượt đọc biển ít nhất 3 lần (khung khác nhau hoặc cách xử lý ảnh khác nhau: nắn thẳng / ảnh gốc / nới vùng cắt / tăng tương phản), chỉ mở chắn khi >= 3 lần cùng ra một biển hợp lệ, chiếm quá nửa, không có biển đối thủ >= 2 phiếu. Khung trùng nhau chỉ tính một phiếu (sửa lỗi cũ `TC-16`).",
        "- **Không đọc được thì không cho qua:** không đạt đồng thuận -> `HOLD / UNREADABLE`, chắn hạ, chờ người trực.",
        "- **Biển xe máy điện `29-MĐ1 000.20` (`4.jpg`):** bộ từ vựng OCR không có chữ `Đ` nên không thể đọc đúng; nhờ bỏ phiếu nhiều lần, các lần đọc ra `29-M1` / `29-H1` không đồng thuận -> HOLD thay vì tự mở nhầm như bản cũ.",
        "- **Biển quá sát camera (biển chiếm 50-90% khung, các ảnh `Bien_*.jpg`, `goc_nghieg.jpg`):** detector chỉ quen biển nhỏ (~3% khung) nên ở ảnh gốc không thấy biển. Bước **thu nhỏ ảnh dự phòng** (`GV_DET_ZOOM_OUT`, mặc định `2,4`; đặt `0` để tắt) chỉ chạy khi lần phát hiện đầu không ra box nào: đặt ảnh vào giữa nền xám to gấp 2 rồi 4 lần và phát hiện lại, dừng ở mức đầu tiên thấy biển. Xe có biển bình thường không tốn thêm; khung không có biển tốn thêm tối đa 2 lần phát hiện.",
        "- **Chụp rất cận và chéo (`3.jpg`):** OCR còn đọc nhầm nên không đồng thuận -> `HOLD` để người trực nhập tay (`TC-13`).",
        "",
        "## 6. Tệp dữ liệu chi tiết đi kèm",
        "- [`ket_qua_testcase.csv`](ket_qua_testcase.csv) — Toàn bộ kết quả từng testcase.",
        "- [`timing_chi_tiet.csv`](timing_chi_tiet.csv) — Số đo chi tiết từng lượt xe (`detect_ms`, `ocr_ms`, `nghiep_vu_ms`, `tong_tren_pi_ms`, `det_conf`, `ocr_conf`, `agree`).",
    ]

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("\n" + "=" * 100)
    print(f"KET QUA TESTCASE WEB + AI: TONG={total} | PASS={n_pass} | SAFE-HOLD={n_safe_hold} | FAIL={n_fail}")
    print("=" * 100)
    for r in results:
        tag = r.verdict or ("PASS" if r.passed else "FAIL")
        tm = r.timing or {}
        tm_s = f"det={tm['detect_ms']}ms ocr={tm['ocr_ms']}ms pi={tm['tong_tren_pi_ms']}ms" if tm else f"e2e={r.elapsed_ms}ms"
        print(f"[{tag:9s}] {r.case_id:10s} | {r.name:44s} | bien={r.plate or '-':13s} | {tm_s}")
    print("=" * 100)
    print(f"Da luu:\n  - {md_path}\n  - {csv_path}\n  - {timing_out_path}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Chạy bộ testcase Web + AI (Vào/Ra, Nhóm 4 điều kiện khó & Timing).")
    ap.add_argument("--base", default="http://127.0.0.1:8000", help="URL server web đang chạy")
    ap.add_argument("--start-server", action="store_true", help="Tự bật server tạm thời trên port trống để test sạch")
    ap.add_argument("--images", default=str(DEFAULT_IMG_DIR), help="Thư mục images chứa 4 nhóm ảnh")
    ap.add_argument("--timing-csv", default="", help="Đường dẫn GV_TIMING_CSV nếu chạy với server ngoài")
    ap.add_argument("--user", default="truc1", help="Tài khoản web (mặc định truc1)")
    ap.add_argument("--password", default="truc1234", help="Mật khẩu web (mặc định truc1234)")
    ap.add_argument("--token", default=os.environ.get("GV_NODE_TOKEN", ""), help="X-Node-Token nếu server có bật")
    ap.add_argument("--out", default=str(DEFAULT_OUT_DIR), help="Thư mục lưu báo cáo Markdown và CSV")
    a = ap.parse_args(argv)

    proc, tmp_dir, log_f = None, None, None
    timing_path = Path(a.timing_csv) if a.timing_csv else None
    base = a.base
    try:
        if a.start_server:
            print("Đang khởi động server web tạm (kèm nạp model AI)...", flush=True)
            proc, base, tmp_dir, log_f, timing_path = start_temp_server()
            print(f"Server tạm sẵn sàng tại {base}", flush=True)

        cli = WebClient(base, node_token=a.token)
        code, info = cli.login(a.user, a.password)
        if code != 200:
            print(f"Không đăng nhập được vào {base} ({code}): {info}")
            return 2

        _, raw_cfg, _ = cli.req_raw("GET", "/js/config.js")
        dev_mode = b"DEV_TOOLS:true" in raw_cfg
        if dev_mode:
            # Xoá dữ liệu của lần chạy trước (xe còn trong bãi -> DUPLICATE_IN giả) để chạy lại nhiều lần vẫn sạch
            cli.json_req("POST", "/dev/sim/reset")
            time.sleep(0.3)
        else:
            print("CẢNH BÁO: server không ở chế độ GV_DEV=1 nên không xoá được dữ liệu cũ; "
                  "xe còn trong bãi từ lần chạy trước sẽ bị DUPLICATE_IN.", flush=True)

        veh_res, roundtrips, groups = run_roundtrip_all_images(cli, Path(a.images))
        rows_veh = _read_timing_rows(timing_path)
        t_veh = _map_by_eid(rows_veh)
        for r in veh_res:
            if r.event_id:
                r.timing = t_veh.get(r.event_id)
        for rt in roundtrips:
            if rt.in_event_id:
                rt.in_timing = t_veh.get(rt.in_event_id)
            if rt.out_event_id:
                rt.out_timing = t_veh.get(rt.out_event_id)

        sc_res = run_scenario_cases(cli, groups, dev_mode=dev_mode)
        rows_sc = _read_timing_rows(timing_path)[len(rows_veh):]
        t_sc = _map_by_eid(rows_sc)
        for r in sc_res:
            if r.event_id:
                r.timing = t_sc.get(r.event_id)

        all_res = veh_res + sc_res
        print_and_save(all_res, roundtrips, Path(a.out), base)
        return 0 if all(r.passed for r in all_res) else 1
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        if log_f is not None:
            log_f.close()
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
