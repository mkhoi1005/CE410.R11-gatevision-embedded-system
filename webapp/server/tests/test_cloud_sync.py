"""Web public: chạy HAI server thật (cổng + public) nối với nhau qua HTTP và kiểm tra từ đầu tới cuối.

Chạy: cd webapp && python -m pytest server/tests/test_cloud_sync.py -q
"""
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

WEBAPP = Path(__file__).resolve().parents[2]
TOKEN = "t" * 40


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, data, port, **env):
        self.data, self.port, self.env = data, port, env
        self.base = f"http://127.0.0.1:{port}"
        self.log = Path(str(data) + ".log")
        self.start()

    def start(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GV_")}
        env.update(GV_DATA_DIR=str(self.data), GV_EDGE_AUTOSTART="0", GV_SYNC_TOKEN=TOKEN, PYTHONUTF8="1", **self.env)
        self.p = subprocess.Popen([sys.executable, "-u", "-m", "uvicorn", "server.main:app", "--port", str(self.port), "--log-level", "warning", "--timeout-graceful-shutdown", "3"],
                                  cwd=WEBAPP, env=env, stdout=self.log.open("a"), stderr=subprocess.STDOUT)
        until(lambda: self.up(), 20, lambda: self.log.read_text(encoding="utf-8"))

    def up(self):
        try:
            return httpx.get(self.base + "/api/v1/healthz", trust_env=False).status_code == 200
        except httpx.HTTPError:
            return False

    def stop(self):
        self.p.terminate()
        self.p.wait(15)

    def client(self):
        return httpx.Client(base_url=self.base, trust_env=False, timeout=20)


def until(fn, timeout=10, why=lambda: ""):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.1)
    raise AssertionError("quá giờ chờ: " + str(why()))


def items(cl, path):
    r = cl.get("/api/v1" + path)
    assert r.status_code == 200, r.text
    return r.json()["items"]


def same(pi, web):
    """Hai bên giống hệt nhau (trừ trạng thái nhất thời của thiết bị)."""
    return all(items(pi, p) == items(web, p) for p in ("/events?limit=200", "/sessions", "/alerts"))


@pytest.fixture()
def pair(tmp_path):
    web = Server(tmp_path / "web", free_port(), GV_ROLE="cloud", GV_COOKIE_SECURE="0")
    pi = Server(tmp_path / "pi", free_port(), GV_DEV="1", GV_CLOUD_URL=web.base)
    p, w = pi.client(), web.client()
    assert p.post("/api/v1/auth/login", json={"username": "truc1", "password": "truc1234"}).status_code == 200
    pw = re.search(r"admin / (\S+)", web.log.read_text(encoding="utf-8")).group(1)
    assert w.post("/api/v1/auth/login", json={"username": "admin", "password": pw}).status_code == 200
    r = w.post("/api/v1/users/me/password", json={"old_password": pw, "new_password": "mat-khau-moi-1"})
    assert r.status_code == 200
    yield pi, web, p, w
    p.close(); w.close()
    for s in (pi, web):
        if s.p.poll() is None:
            s.stop()


def sim(p, kind):
    assert p.post(f"/dev/sim/{kind}").status_code == 200


def test_mirror_images_and_remote_approve(pair):
    pi, web, p, w = pair
    until(lambda: w.get("/api/v1/link").json()["online"] and same(p, w), 15, lambda: pi.log.read_text(encoding="utf-8"))
    assert len(items(w, "/events")) == 8 and len(items(w, "/devices")) == 2
    # ảnh lên đủ và giống hệt
    for e in items(p, "/events"):
        for url in filter(None, (e["image_url"], e["plate_image_url"])):
            assert w.get(url).content == p.get(url).content
    # lượt giữ mới hiện ngay; duyệt từ web public thì cổng mới là nơi ghi
    sim(p, "unreadable_in")
    ev = until(lambda: next((e for e in items(w, "/events") if e["decision"] == "HOLD" and not e["resolution"]), None))
    r = w.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "PASS", "manual_plate": "59P1 66480"})
    assert r.status_code == 200, r.text
    assert r.json()["event"]["resolution"]["operator_name"] == "Quản trị (từ xa)"
    at_pi = p.get(f"/api/v1/events/{ev['event_id']}").json()
    assert at_pi["resolution"]["action"] == "PASS" and at_pi["plate"] == "59-P1 664.80"
    until(lambda: same(p, w))
    # lỗi nghiệp vụ của cổng về nguyên vẹn
    r = w.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "DENY"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_RESOLVED"
    # việc chỉ làm được tại cổng
    assert w.post("/api/v1/gate/IN/manual-open", json={"reason": "thử thử"}).json()["error"]["code"] == "GATE_ONLY"
    assert w.post("/api/v1/events/delete", json={"all": True}).json()["error"]["code"] == "GATE_ONLY"
    # xóa ở cổng thì web public tự xóa theo, kể cả ảnh
    assert p.post("/api/v1/events/delete", json={"all": True}).status_code == 200
    until(lambda: not items(w, "/events") and not items(w, "/sessions"))
    until(lambda: not list((web.data / "media" / "events").glob("*/*")))


def test_id_reuse_replaces_images(pair):
    """Nạp lại dữ liệu mẫu dùng lại số lượt cũ: ảnh cũ trên web public phải được thay."""
    pi, web, p, w = pair
    until(lambda: w.get("/api/v1/link").json()["online"] and same(p, w), 15)
    for _ in range(3):
        sim(p, "in_ok")
    until(lambda: same(p, w))
    sim(p, "reset")
    for _ in range(3):
        sim(p, "in_ok")
    until(lambda: same(p, w))
    for e in items(p, "/events"):
        assert w.get(e["image_url"]).content == p.get(e["image_url"]).content


def test_offline_catch_up_and_gate_keeps_working(pair):
    pi, web, p, w = pair
    until(lambda: w.get("/api/v1/link").json()["online"] and same(p, w), 15)
    web.stop()
    sim(p, "in_ok"); sim(p, "burst")                      # mất web public: cổng vẫn chạy
    n = len(items(p, "/events?limit=200"))
    assert until(lambda: p.get("/api/v1/link").json()["pending"] > 60)
    web.start()
    until(lambda: same(p, w), 30, lambda: p.get("/api/v1/link").json())     # cookie cũ vẫn dùng được
    assert len(items(w, "/events?limit=200")) == n
    # xóa bằng công cụ dòng lệnh khi server tại cổng đang TẮT vẫn được đồng bộ
    pi.stop()
    con = sqlite3.connect(pi.data / "gatevision.db")
    con.execute("DELETE FROM events WHERE event_id <= 5"); con.commit(); con.close()
    pi.start()
    until(lambda: len(items(w, "/events?limit=200")) == n - 5, 20)


def test_gate_down_blocks_remote_approve(pair):
    pi, web, p, w = pair
    until(lambda: w.get("/api/v1/link").json()["online"] and same(p, w), 15)
    sim(p, "unreadable_in")
    ev = until(lambda: next((e for e in items(w, "/events") if e["decision"] == "HOLD" and not e["resolution"]), None))
    pi.stop()
    t = time.time()
    r = w.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "PASS"})
    assert r.status_code in (503, 504) and time.time() - t < 15
    until(lambda: not w.get("/api/v1/link").json()["online"], 45)
    assert w.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "PASS"}).json()["error"]["code"] == "GATE_OFFLINE"
    assert not any(d["online"] for d in items(w, "/devices")) and items(w, "/gates")[0]["barrier"] == "UNKNOWN"
    assert len(items(w, "/events")) > 5                    # vẫn xem được dữ liệu cũ
    pi.start()                                             # lệnh cũ không được chạy muộn khi cổng nối lại
    until(lambda: w.get("/api/v1/link").json()["online"], 15)
    time.sleep(1)
    res = p.get(f"/api/v1/events/{ev['event_id']}").json()["resolution"]
    assert res is None or res["action"] == "EXPIRED"


def test_other_machine_cannot_overwrite(pair, tmp_path):
    """Máy khác cầm cùng mã (ví dụ máy tính chạy thử) không ghi đè được dữ liệu của cổng, trừ khi cố ý thay máy."""
    pi, web, p, w = pair
    until(lambda: w.get("/api/v1/link").json()["online"] and same(p, w), 15)
    before = items(w, "/events")
    pc = Server(tmp_path / "pc", free_port(), GV_CLOUD_URL=web.base)
    until(lambda: "máy cổng khác" in pc.log.read_text(encoding="utf-8"))
    assert items(w, "/events") == before
    pc.stop(); pi.stop()
    pc.env["GV_SYNC_TAKEOVER"] = "1"
    pc.start()
    until(lambda: items(w, "/events") == [], 15)
    pc.stop()
    # bản sao của máy cũ được cất lại, không mất; không kèm tài khoản
    old = next((web.data / "luu_tru").iterdir())
    con = sqlite3.connect(old / "gatevision.db")
    assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == len(before)
    assert con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    con.close()
    assert list((old / "events").glob("*/full.svg"))


def restore(data, port, base, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GV_")}
    env.update(GV_DATA_DIR=str(data), GV_CLOUD_URL=base, GV_SYNC_TOKEN=TOKEN, PORT=str(port), PYTHONUTF8="1")
    return subprocess.run([sys.executable, "khoi_phuc_du_lieu.py", *args], cwd=WEBAPP, env=env, capture_output=True, text=True,
                          encoding="utf-8", input="khong\n", timeout=60)


@pytest.mark.parametrize("started_before", [False, True])
def test_new_pi_restores_everything(pair, tmp_path, started_before):
    """Pi cũ hỏng: Pi mới lấy lại đủ dữ liệu và ảnh, rồi đẩy tiếp như chưa có gì xảy ra."""
    pi, web, p, w = pair
    until(lambda: w.get("/api/v1/link").json()["online"] and same(p, w), 15)
    sim(p, "burst"); sim(p, "in_ok")
    until(lambda: same(p, w), 20)
    evs, lot = items(w, "/events?limit=200"), items(w, "/sessions?status=IN")
    imgs = {e["image_url"]: p.get(e["image_url"]).content for e in evs}
    new, port = tmp_path / "pi2", free_port()
    r = restore(new, port, web.base, "--dong-y")               # máy cũ còn đang nối: từ chối
    assert r.returncode == 1 and "Đang có một máy cổng" in r.stdout and not new.exists()
    pi.stop()
    until(lambda: not w.get("/api/v1/link").json()["online"], 45)
    if started_before:                                          # Pi mới lỡ chạy thử trước đó, có dữ liệu mẫu và tài khoản
        s = Server(new, port, GV_DEV="1"); s.stop()
    assert "Đã thôi" in restore(new, port, web.base).stdout     # không gõ "co" thì không làm gì
    r = restore(new, port, web.base, "--dong-y")
    assert r.returncode == 0, r.stdout + r.stderr
    s = Server(new, port, GV_DEV="1", GV_CLOUD_URL=web.base)    # KHÔNG cần GV_SYNC_TAKEOVER
    with s.client() as q:
        assert q.post("/api/v1/auth/login", json={"username": "truc1", "password": "truc1234"}).status_code == 200
        assert items(q, "/events?limit=200") == evs and items(q, "/sessions?status=IN") == lot
        assert all(q.get(u).content == b for u, b in imgs.items())
        until(lambda: w.get("/api/v1/link").json()["online"], 15, lambda: s.log.read_text(encoding="utf-8"))
        sim(q, "out_ok")                                        # xe gửi từ hồi Pi cũ vẫn ra được
        assert items(q, "/events")[0]["decision"] == "OPEN" and items(q, "/events")[0]["event_id"] > evs[0]["event_id"]
        until(lambda: same(q, w))
        assert len(items(w, "/events?limit=200")) == len(evs) + 1
    s.stop()


def test_export_needs_token(pair):
    pi, web, p, w = pair
    for path in ("/sync/info", "/sync/export/events", "/sync/media/1/full.svg"):
        assert w.get(path).status_code == 401                   # tài khoản web, kể cả admin, không dùng được đường này
    ok = {"Authorization": f"Bearer {TOKEN}"}
    assert w.get("/sync/export/users", headers=ok).status_code == 404


def test_public_side_is_closed_without_login_or_token(pair):
    pi, web, p, w = pair
    until(lambda: w.get("/api/v1/link").json()["online"] and same(p, w), 15)
    img = items(w, "/events")[0]["image_url"]
    with web.client() as x:
        assert x.get("/").status_code == 200               # trang đăng nhập thì ai cũng mở được
        for path in ("/api/v1/events", "/api/v1/sessions", "/api/v1/devices", "/api/v1/stats", "/api/v1/link", img):
            assert x.get(path).status_code == 401, path
        assert x.post("/api/v1/auth/login", json={"username": "truc1", "password": "truc1234"}).status_code == 401   # không có tài khoản mẫu
        for h in ({}, {"Authorization": "Bearer sai"}):
            assert x.post("/sync/push", json={"source_id": "x"}, headers=h).status_code == 401
            assert x.get("/sync/commands?source_id=x", headers=h).status_code == 401
            assert x.put("/sync/media/1/full.jpg", content=b"x", headers=h).status_code == 401
        assert x.post("/esp32/capture").status_code in (404, 405)
        ok = {"Authorization": f"Bearer {TOKEN}"}
        for bad in ("1/evil.html", "1/..%2f..%2fx.jpg", "a/full.jpg"):
            assert x.put(f"/sync/media/{bad}", content=b"x", headers=ok).status_code in (404, 405, 422), bad
        assert "noindex" in x.get("/").headers["x-robots-tag"]
    assert "sandbox" in w.get(img).headers["content-security-policy"]


def run_once(env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("GV_")}
    e.update(env, PYTHONUTF8="1")
    return subprocess.run([sys.executable, "-m", "uvicorn", "server.main:app", "--port", str(free_port())], cwd=WEBAPP, env=e,
                          capture_output=True, text=True, encoding="utf-8", timeout=30)


def test_cloud_refuses_to_start_without_token(tmp_path):
    r = run_once({"GV_ROLE": "cloud", "GV_DATA_DIR": str(tmp_path)})
    assert r.returncode != 0 and "GV_SYNC_TOKEN" in r.stderr


def test_cloud_does_not_load_ai_libs():
    code = "import sys; import server.main; print([m for m in ('cv2','numpy','onnxruntime') if m in sys.modules])"
    r = subprocess.run([sys.executable, "-c", code], cwd=WEBAPP, env={**os.environ, "GV_ROLE": "cloud"}, capture_output=True, text=True)
    assert r.stdout.strip() == "[]", r.stdout + r.stderr


def test_plain_http_url_is_refused():
    from server.sync_out import Http
    with pytest.raises(ValueError):
        Http("http://vi-du.duckdns.org", TOKEN)
    Http("https://vi-du.duckdns.org", TOKEN); Http("http://127.0.0.1:8000", TOKEN)
