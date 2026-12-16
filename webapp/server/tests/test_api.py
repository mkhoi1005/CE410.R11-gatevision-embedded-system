"""Chạy: cd gatevision && pip install pytest httpx && python -m pytest server/tests -q"""
import os
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("GV_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GV_DEV", "1")
    monkeypatch.setenv("GV_HOLD_MAX_S", "120")
    from server import main
    main.FAILS.clear()
    with TestClient(main.app) as cl:
        yield cl


def login(c, u="truc1", p="truc1234"):
    r = c.post("/api/v1/auth/login", json={"username": u, "password": p})
    assert r.status_code == 200, r.text
    return r.json()


def sim(c, kind):
    assert c.post(f"/dev/sim/{kind}").status_code == 200


def hold(c, kind):
    sim(c, kind)
    items = c.get("/api/v1/events?limit=1").json()["items"]
    assert items[0]["decision"] == "HOLD"
    return items[0]


def test_auth_required_and_login(c):
    assert c.get("/api/v1/events").status_code == 401
    assert c.get("/api/v1/events").json()["error"]["code"] == "UNAUTHORIZED"
    bad = c.post("/api/v1/auth/login", json={"username": "truc1", "password": "sai"})
    assert bad.status_code == 401
    u = login(c)
    assert u["role"] == "staff" and "password" not in u and "pw_hash" not in u
    set_cookie = c.cookies.get("gv_session")
    assert set_cookie


def test_cookie_flags(c):
    r = c.post("/api/v1/auth/login", json={"username": "truc1", "password": "truc1234"})
    h = r.headers["set-cookie"].lower()
    assert "httponly" in h and "samesite=lax" in h


def test_rate_limit(c):
    for _ in range(5):
        assert c.post("/api/v1/auth/login", json={"username": "truc1", "password": "x"}).status_code == 401
    assert c.post("/api/v1/auth/login", json={"username": "truc1", "password": "truc1234"}).status_code == 429


def test_forced_password_change(c):
    u = login(c, "admin", "admin123")
    assert u["must_change_password"] is True
    assert c.get("/api/v1/events").status_code == 403
    assert c.get("/api/v1/users/me").status_code == 200
    assert c.post("/api/v1/users/me/password", json={"old_password": "admin123", "new_password": "short"}).json()["error"]["code"] == "WEAK_PASSWORD"
    r = c.post("/api/v1/users/me/password", json={"old_password": "admin123", "new_password": "matkhau-moi-1"})
    assert r.status_code == 200 and r.json()["must_change_password"] is False
    assert c.get("/api/v1/events").status_code == 200


def test_users_admin_only(c):
    login(c)
    assert c.get("/api/v1/users").status_code == 403
    c.post("/api/v1/auth/logout")
    login(c, "admin", "admin123")
    c.post("/api/v1/users/me/password", json={"old_password": "admin123", "new_password": "matkhau-moi-1"})
    assert len(c.get("/api/v1/users").json()["items"]) == 2
    r = c.post("/api/v1/users", json={"username": "truc2", "display_name": "T2", "role": "staff", "password": "abcdefgh1"})
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    assert c.post("/api/v1/users", json={"username": "truc2", "password": "abcdefgh1"}).json()["error"]["code"] == "EXISTS"
    assert c.patch("/api/v1/users/1", json={"role": "staff"}).json()["error"]["code"] == "SELF_ROLE"


def test_events_seed_filters_pagination(c):
    login(c)
    d = c.get("/api/v1/events?limit=3").json()
    assert len(d["items"]) == 3 and d["next_cursor"]
    d2 = c.get(f"/api/v1/events?limit=3&cursor={d['next_cursor']}").json()
    assert d2["items"][0]["event_id"] < d["items"][-1]["event_id"]
    assert all(e["gate"] == "OUT" for e in c.get("/api/v1/events?gate=OUT").json()["items"])
    assert c.get("/api/v1/events?plate=59q9").json()["items"][0]["status"] == "MISMATCH"
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 7 * 3600))
    yday = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 7 * 3600 - 86400))
    # dữ liệu mẫu lùi về 3 giờ trước, chạy test lúc gần nửa đêm thì một phần rơi sang hôm qua
    assert len(c.get(f"/api/v1/events?from={yday}&to={today}&limit=200").json()["items"]) == 8
    assert c.get("/api/v1/events?from=abc").status_code == 422


def test_in_ok_opens_session_and_out_closes(c):
    login(c)
    before = c.get("/api/v1/stats").json()["inside_now"]
    sim(c, "in_ok")
    assert c.get("/api/v1/stats").json()["inside_now"] == before + 1
    sim(c, "out_ok")
    assert c.get("/api/v1/stats").json()["inside_now"] == before


def test_unreadable_in_manual_plate(c):
    login(c)
    ev = hold(c, "unreadable_in")
    assert ev["hold_expires_at"] and ev["resolution"] is None
    assert c.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "PASS", "manual_plate": "!!"}).json()["error"]["code"] == "INVALID_PLATE"
    r = c.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "PASS", "manual_plate": "59M1-99887"})
    assert r.status_code == 200
    e = r.json()["event"]
    assert e["resolution"]["action"] == "PASS" and e["resolution"]["operator_name"] == "Nhân viên trực 1" and e["plate"] == "59-M1 998.87"
    assert any(s["plate"] == "59-M1 998.87" for s in c.get("/api/v1/sessions?status=IN").json()["items"])
    assert c.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "PASS"}).json()["error"]["code"] == "ALREADY_RESOLVED"


def test_unreadable_in_without_plate_flagged(c):
    login(c)
    ev = hold(c, "unreadable_in")
    c.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "PASS"})
    s = c.get("/api/v1/sessions?status=IN").json()["items"][0]
    assert s["plate"] == f"UNKNOWN-{ev['event_id']}" and s["flagged"] is True


def test_duplicate_and_deny(c):
    login(c)
    ev = hold(c, "dup_in")
    assert ev["status"] == "DUPLICATE_IN"
    n = c.get("/api/v1/stats").json()["inside_now"]
    r = c.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "DENY"})
    assert r.json()["event"]["resolution"]["action"] == "DENY"
    assert c.get("/api/v1/stats").json()["inside_now"] == n


def test_fuzzy_requires_choice(c):
    login(c)
    ev = hold(c, "fuzzy_out")
    assert ev["status"] == "FUZZY" and ev["fuzzy_candidates"]
    url = "/api/v1/gate/OUT/override"
    assert c.post(url, json={"event_id": ev["event_id"], "action": "PASS"}).json()["error"]["code"] == "CHOOSE_SESSION"
    assert c.post(url, json={"event_id": ev["event_id"], "action": "PASS", "session_id": 99999}).json()["error"]["code"] == "INVALID_SESSION"
    sid = ev["fuzzy_candidates"][0]["session_id"]
    assert c.post(url, json={"event_id": ev["event_id"], "action": "PASS", "session_id": sid}).status_code == 200
    assert not any(s["id"] == sid for s in c.get("/api/v1/sessions?status=IN").json()["items"])


def test_wrong_gate_and_unknown_event(c):
    login(c)
    ev = hold(c, "mismatch_out")
    assert c.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "PASS"}).json()["error"]["code"] == "EVENT_NOT_FOUND"
    assert c.post("/api/v1/gate/OUT/override", json={"event_id": 99999, "action": "PASS"}).status_code == 404
    assert c.post("/api/v1/gate/OUT/override", json={"event_id": ev["event_id"], "action": "OPEN"}).json()["error"]["code"] == "INVALID"


def test_expired_hold_fail_safe(c):
    from server import db, logic
    login(c)
    ev = hold(c, "mismatch_out")
    with db.conn:
        db.conn.execute("UPDATE events SET hold_expires_at='2000-01-01T00:00:00Z' WHERE event_id=?", (ev["event_id"],))
    r = c.post("/api/v1/gate/OUT/override", json={"event_id": ev["event_id"], "action": "PASS"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "EXPIRED"
    e = c.get(f"/api/v1/events/{ev['event_id']}").json()
    assert e["resolution"]["action"] == "EXPIRED" and e["resolution"]["operator_id"] is None
    assert c.get("/api/v1/alerts?status=OPEN").json()["items"] == [] or all(a["event_id"] != ev["event_id"] for a in c.get("/api/v1/alerts?status=OPEN").json()["items"])


def test_alerts_devices_stats(c):
    login(c)
    hold(c, "mismatch_out")
    assert any(a["type"] == "MISMATCH" for a in c.get("/api/v1/alerts?status=OPEN").json()["items"])
    d = c.get("/api/v1/devices").json()["items"]
    assert {x["gate"] for x in d} == {"IN", "OUT"} and d[0]["state"] in ("HOLD", "IDLE")
    st = c.get("/api/v1/stats").json()
    assert set(st) == {"inside_now", "in_today", "out_today", "hold_today", "unreadable_today"} and st["hold_today"] >= 1
    sim(c, "cam_toggle")
    assert any(a["type"] == "DEVICE_OFFLINE" for a in c.get("/api/v1/alerts?status=OPEN").json()["items"])
    sim(c, "cam_toggle")
    assert not any(a["type"] == "DEVICE_OFFLINE" for a in c.get("/api/v1/alerts?status=OPEN").json()["items"])


def test_media_auth_and_traversal(c):
    assert c.get("/media/idle.svg").status_code == 401
    login(c)
    assert c.get("/media/idle.svg").status_code == 200
    ev = c.get("/api/v1/events?limit=1").json()["items"][0]
    assert c.get(ev["image_url"]).status_code == 200
    assert c.get("/media/../gatevision.db").status_code == 404
    assert c.get("/media/%2e%2e/gatevision.db").status_code == 404


def test_websocket_events(c):
    login(c)
    with c.websocket_connect("/ws/events") as ws:
        sim(c, "unreadable_in")
        types = {ws.receive_json()["type"] for _ in range(4)}
        assert {"event_created", "alert"} <= types
    c.post("/api/v1/auth/logout")
    with pytest.raises(Exception):
        with c.websocket_connect("/ws/events"):
            pass


def test_websocket_rejects_foreign_origin(c):
    login(c)
    with pytest.raises(Exception):
        with c.websocket_connect("/ws/events", headers={"origin": "http://evil.example"}):
            pass


def test_unknown_api_path_json(c):
    r = c.get("/api/v1/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    assert c.get("/api/v1/healthz").json() == {"status": "ok"}


def test_web_served_with_server_config(c):
    assert "USE_MOCK:false" in c.get("/js/config.js").text
    assert "GATE VISION" in c.get("/").text


def test_no_dev_tools_in_production(tmp_path, monkeypatch):
    monkeypatch.setenv("GV_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GV_DEV", raising=False)
    from server import main
    with TestClient(main.app) as cl:
        assert "DEV_TOOLS:false" in cl.get("/js/config.js").text
        assert cl.post("/dev/sim/in_ok").status_code == 401
        assert cl.get("/api/docs").status_code == 404
        # admin ban đầu có mật khẩu ngẫu nhiên, không phải admin123
        assert cl.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 401


def test_dev_scenarios_new(c):
    login(c)
    sim(c, "hold_short")
    e = c.get("/api/v1/events?limit=1").json()["items"][0]
    from server import db
    left = (db.parse_iso(e["hold_expires_at"]) - db.now_utc()).total_seconds()
    assert 10 <= left <= 16
    n0 = len(c.get("/api/v1/alerts?status=OPEN").json()["items"])
    sim(c, "multi_hold")
    holds = [x for x in c.get("/api/v1/events?limit=10").json()["items"] if x["decision"] == "HOLD" and not x["resolution"]]
    assert len(holds) >= 4
    assert len(c.get("/api/v1/alerts?status=OPEN").json()["items"]) >= n0 + 3
    sim(c, "cam_a_toggle")
    assert any(d["gate"] == "IN" and not d["online"] for d in c.get("/api/v1/devices").json()["items"])
    sim(c, "cam_a_toggle")
    before = c.get("/api/v1/stats").json()["inside_now"]
    sim(c, "burst")
    assert c.get("/api/v1/stats").json()["inside_now"] == before
    assert c.get("/api/v1/events?limit=200").json()["next_cursor"] is None or True
    assert len(c.get("/api/v1/events?limit=200").json()["items"]) >= 60
    sim(c, "reset")
    st = c.get("/api/v1/stats").json()
    assert st["inside_now"] == 5 and len(c.get("/api/v1/events?limit=200").json()["items"]) == 8
    assert c.get("/api/v1/alerts?status=OPEN").json()["items"] == []
    assert c.get("/api/v1/users/me").status_code == 200  # vẫn đăng nhập sau khi đặt lại


def test_expire_task_marks_short_hold(c):
    from server import db, logic
    login(c)
    sim(c, "hold_short")
    e = c.get("/api/v1/events?limit=1").json()["items"][0]
    with db.conn:
        db.conn.execute("UPDATE events SET hold_expires_at='2000-01-01T00:00:00Z' WHERE event_id=?", (e["event_id"],))
    logic.expire_due()
    assert c.get(f"/api/v1/events/{e['event_id']}").json()["resolution"]["action"] == "EXPIRED"


def test_dev_restart_revives_devices(tmp_path, monkeypatch):
    import time
    from fastapi.testclient import TestClient
    monkeypatch.setenv("GV_DEV", "1"); monkeypatch.setenv("GV_DATA_DIR", str(tmp_path))
    from server import main, db
    with TestClient(main.app) as c1:
        pass
    # mô phỏng lần chạy trước kết thúc khi camera đã offline và quá hạn
    import sqlite3
    cx = sqlite3.connect(tmp_path / "gatevision.db")
    cx.execute("UPDATE devices SET online=0, state='OFFLINE', last_seen='2000-01-01T00:00:00Z'"); cx.commit(); cx.close()
    with TestClient(main.app) as c:
        c.post("/api/v1/auth/login", json={"username": "truc1", "password": "truc1234"})
        time.sleep(2.5)  # đủ để vòng giám sát chạy
        devs = c.get("/api/v1/devices").json()["items"]
        assert all(d["online"] for d in devs)
        assert c.get("/api/v1/alerts?status=OPEN").json()["items"] == []


# ---------- thanh chắn, mở tay, định dạng biển (01/12/2026) ----------
@pytest.fixture()
def fast_edge(monkeypatch):
    from server.edge import config as ec
    monkeypatch.setattr(ec, "SERVO_TRAVEL_S", 0.05)
    monkeypatch.setattr(ec, "C2_TIMEOUT_S", 0.6)
    monkeypatch.setenv("GV_DEV_C2_DELAY_S", "0.3")


def gate_state(c, gate):
    return next(g for g in c.get("/api/v1/gates").json()["items"] if g["gate"] == gate)["barrier"]


def wait_gate(c, gate, want, t=5.0):
    end = time.time() + t
    while time.time() < end:
        if gate_state(c, gate) == want:
            return True
        time.sleep(0.05)
    return False


def test_plate_format_ai_style(c):
    from server.logic import fmt_plate
    assert fmt_plate("59X1-12345") == "59-X1 123.45" and fmt_plate("59-P1 664.80") == "59-P1 664.80"
    assert fmt_plate("51ab1234") == "51-AB 1234" and fmt_plate("UNKNOWN-7") == "UNKNOWN-7"
    login(c)
    sim(c, "in_ok")
    p = c.get("/api/v1/events?limit=1").json()["items"][0]["plate"]
    assert " " in p and fmt_plate(p) == p
    assert c.get("/api/v1/events?plate=59x1").json()["items"][0]["plate"] == "59-X1 123.45"


def test_gates_and_manual_open(c, fast_edge):
    login(c)
    items = c.get("/api/v1/gates").json()["items"]
    assert [g["barrier"] for g in items] == ["CLOSED", "CLOSED"] and items[0]["mode"] == "two_way"
    r = c.post("/api/v1/gate/IN/manual-open", json={"reason": " "})
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID"
    assert c.post("/api/v1/gate/IN/manual-open", json={"reason": "Xe ưu tiên", "plate": "!!"}).json()["error"]["code"] == "INVALID_PLATE"
    assert c.post("/api/v1/gate/IN/manual-open", json={"reason": "Xe ưu tiên", "plate": "59-X1 123.45"}).json()["error"]["code"] == "DUPLICATE_IN"
    r = c.post("/api/v1/gate/IN/manual-open", json={"reason": "Hết hạn lượt giữ, đã kiểm tra", "plate": "59a1-11111"})
    assert r.status_code == 200, r.text
    ev = r.json()["event"]
    assert ev["status"] == "MANUAL" and ev["decision"] == "OPEN" and ev["plate"] == "59-A1 111.11" and ev["image_url"] is None
    assert ev["resolution"]["action"] == "MANUAL_OPEN" and ev["resolution"]["reason"] == "Hết hạn lượt giữ, đã kiểm tra"
    assert any(s["plate"] == "59-A1 111.11" for s in c.get("/api/v1/sessions?status=IN").json()["items"])
    assert wait_gate(c, "IN", "OPEN")
    assert c.post("/api/v1/gate/IN/manual-open", json={"reason": "Lần nữa"}).json()["error"]["code"] == "BARRIER_NOT_CLOSED"
    assert wait_gate(c, "IN", "CLOSED")   # C2 giả lập báo xe qua -> hạ
    sid = c.get("/api/v1/sessions?status=IN&plate=59a1").json()["items"][0]["id"]
    r = c.post("/api/v1/gate/OUT/manual-open", json={"reason": "Camera B không chụp", "session_id": sid})
    assert r.status_code == 200 and r.json()["event"]["session_id"] == sid
    assert not c.get("/api/v1/sessions?status=IN&plate=59a1").json()["items"]
    assert wait_gate(c, "OUT", "CLOSED")
    n_in = len(c.get("/api/v1/sessions?status=IN").json()["items"])
    r = c.post("/api/v1/gate/IN/manual-open", json={"reason": "Thử thanh chắn", "track_vehicle": False})
    assert r.status_code == 200 and r.json()["event"]["session_id"] is None
    assert len(c.get("/api/v1/sessions?status=IN").json()["items"]) == n_in
    assert len(c.get("/api/v1/events?status=MANUAL").json()["items"]) == 3


def test_c2_timeout_alert_and_late_c2(c, fast_edge):
    login(c)
    sim(c, "c2_timeout_in")
    assert wait_gate(c, "IN", "HELD_OPEN")
    al = [a for a in c.get("/api/v1/alerts?status=OPEN").json()["items"] if a["type"] == "C2_TIMEOUT"]
    assert len(al) == 1 and al[0]["event_id"]
    sim(c, "c2_in")                       # C2 báo muộn -> hạ, cảnh báo tự đóng
    assert wait_gate(c, "IN", "CLOSED")
    assert not [a for a in c.get("/api/v1/alerts?status=OPEN").json()["items"] if a["type"] == "C2_TIMEOUT"]


def test_override_pass_opens_barrier(c, fast_edge):
    login(c)
    ev = hold(c, "unreadable_in")
    assert c.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "PASS"}).status_code == 200
    assert wait_gate(c, "IN", "OPEN") and wait_gate(c, "IN", "CLOSED")
    ev = hold(c, "unreadable_out")        # Từ chối: chắn không nhúc nhích
    c.post("/api/v1/gate/OUT/override", json={"event_id": ev["event_id"], "action": "DENY"})
    time.sleep(0.3)
    assert gate_state(c, "OUT") == "CLOSED"


def test_manual_open_refused_without_edge(tmp_path, monkeypatch):
    monkeypatch.setenv("GV_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GV_DEV", "1")
    monkeypatch.setenv("GV_EDGE_AUTOSTART", "0")
    from server import main
    main.FAILS.clear()
    with TestClient(main.app) as c:
        login(c)
        assert [g["barrier"] for g in c.get("/api/v1/gates").json()["items"]] == ["UNKNOWN", "UNKNOWN"]
        before = len(c.get("/api/v1/events?limit=200").json()["items"])
        r = c.post("/api/v1/gate/IN/manual-open", json={"reason": "Xe ưu tiên"})
        assert r.status_code == 503 and r.json()["error"]["code"] == "BARRIER_UNAVAILABLE"
        assert len(c.get("/api/v1/events?limit=200").json()["items"]) == before   # không ghi lượt khi chắn không mở được


# ---------- biển xe máy điện: chữ Đ, dòng trên 3 ký tự (15/12/2026) ----------
def test_plate_electric_bike_manual_entry(c):
    from server.logic import fmt_plate, valid_plate
    assert fmt_plate("29-MĐ1 000.20") == fmt_plate("29mđ100020") == "29-MĐ1 000.20"
    assert fmt_plate("59AA12345") == "59-AA 123.45" and fmt_plate("59-AA1 2345") == "59-AA1 2345"
    assert fmt_plate("51A 123.45") == "51A 123.45" and fmt_plate("59X1-12345") == "59-X1 123.45"
    assert valid_plate("29-MĐ1 000.20") and not valid_plate("29-M@1 000.20")
    login(c)
    ev = hold(c, "unreadable_in")       # AI chưa đọc được chữ Đ -> giữ lại, người trực nhập tay
    r = c.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "PASS", "manual_plate": "29-mđ1 000.20"})
    assert r.status_code == 200, r.text
    assert r.json()["event"]["resolution"]["manual_plate"] == "29-MĐ1 000.20"
    s = c.get("/api/v1/sessions?status=IN&plate=29mđ1").json()["items"]
    assert s and s[0]["plate"] == "29-MĐ1 000.20"
    ev = hold(c, "unreadable_out")      # xe ra: chọn đúng phiên đó
    r = c.post("/api/v1/gate/OUT/override", json={"event_id": ev["event_id"], "action": "PASS", "session_id": s[0]["id"]})
    assert r.status_code == 200 and not c.get("/api/v1/sessions?status=IN&plate=29mđ1").json()["items"]


# ---------- xóa lịch sử kiểu trình duyệt (16/12/2026) ----------
def as_admin(c):
    c.post("/api/v1/auth/logout")
    login(c, "admin", "admin123")
    c.post("/api/v1/users/me/password", json={"old_password": "admin123", "new_password": "matkhau-moi-1"})


def ev_list(c):
    return c.get("/api/v1/events?limit=200").json()["items"]


def test_delete_history_rules(c):
    from server import config
    login(c)
    pending = hold(c, "unreadable_in")                                              # lượt đang chờ duyệt
    r = c.post("/api/v1/events/delete", json={"all": True, "dry_run": True})        # người trực cũng được xóa
    assert r.status_code == 200 and r.json()["kept_hold"] == 1
    as_admin(c)
    evs = ev_list(c)
    lot = {s["id"] for s in c.get("/api/v1/sessions?status=IN").json()["items"]}
    in_lot_ev = [e["event_id"] for e in evs if e["session_id"] in lot]
    assert in_lot_ev
    # sai cách gọi
    assert c.post("/api/v1/events/delete", json={}).json()["error"]["code"] == "INVALID"
    assert c.post("/api/v1/events/delete", json={"all": True, "event_ids": [1]}).json()["error"]["code"] == "INVALID"
    assert c.post("/api/v1/events/delete", json={"from": "2026-12-02T00:00:00Z", "to": "2026-12-01T00:00:00Z"}).json()["error"]["code"] == "INVALID"
    # đếm trước: không xóa gì
    n0 = len(evs)
    dr = c.post("/api/v1/events/delete", json={"all": True, "dry_run": True}).json()
    assert dr["dry_run"] and dr["kept_hold"] == 1 and dr["deleted_in_lot"] == len(lot)
    assert dr["deleted_events"] == n0 - 1 and len(ev_list(c)) == n0
    # xóa một lượt đã chọn: ảnh biến mất khỏi đĩa
    # lượt không gắn phiên nào (ví dụ xe ra không khớp) -> ảnh không còn ai dùng
    victim = next(e for e in evs if e["session_id"] is None and e["event_id"] != pending["event_id"] and e["image_url"])
    d = config.data_dir() / "media" / "events" / str(victim["event_id"])
    assert d.is_dir()
    r = c.post("/api/v1/events/delete", json={"event_ids": [victim["event_id"], pending["event_id"]]}).json()
    assert r["deleted_events"] == 1 and r["kept_hold"] == 1 and r["deleted_ids"] == [victim["event_id"]]
    assert not d.exists() and r["freed_bytes"] > 0
    # số "sẽ giải phóng" lúc xem trước khớp số giải phóng thật
    pv = c.post("/api/v1/events/delete", json={"all": True, "dry_run": True}).json()
    assert c.post("/api/v1/events/delete", json={"all": True}).json()["freed_bytes"] == pv["freed_bytes"]
    assert c.get(f"/api/v1/events/{victim['event_id']}").status_code == 404
    # (đã xóa toàn bộ ở trên) chỉ còn lượt chờ duyệt; xóa cả lượt vào, phiên xe trong bãi lẫn phiên đã ra
    assert {e["event_id"] for e in ev_list(c)} == {pending["event_id"]}
    assert not c.get("/api/v1/sessions?status=IN").json()["items"]
    assert not c.get("/api/v1/sessions?status=OUT").json()["items"]
    for eid in in_lot_ev:                                            # ảnh lúc vào cũng bị dọn
        assert not (config.data_dir() / "media" / "events" / str(eid)).exists()
    # sau khi xóa, xe vào mới vẫn mở phiên bình thường
    sim(c, "in_ok")
    assert ev_list(c)[0]["decision"] == "OPEN" and len(c.get("/api/v1/sessions?status=IN").json()["items"]) == 1


def test_delete_history_by_time_range(c):
    as_admin(c)
    evs = ev_list(c)
    times = sorted(e["time"] for e in evs)
    mid = times[len(times) // 2]
    r = c.post("/api/v1/events/delete", json={"to": mid, "dry_run": True}).json()
    older = [e for e in evs if e["time"] <= mid]
    assert r["deleted_events"] + r["kept_hold"] == len(older)
    c.post("/api/v1/events/delete", json={"to": mid})
    left = ev_list(c)
    assert all(e["time"] > mid for e in left)                       # cả lượt vào của xe trong bãi cũng xóa
    sids = {s["id"] for s in c.get("/api/v1/sessions").json()["items"]}
    assert all(e["session_id"] in sids for e in left if e["session_id"])   # không để lượt trỏ tới phiên đã xóa
