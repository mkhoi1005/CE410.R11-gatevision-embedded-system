"""Kiểm tra "làn nào mở đúng làn đó" cho cơ cấu chắn (servo).

Ghi lại mọi xung mà lớp biên gửi tới từng chân GPIO rồi khẳng định:
khi mở cổng X thì CHỈ chân của cổng X nhận xung mở, chân của cổng còn lại không nhúc nhích.

Ba đường lệnh OPEN đều được kiểm tra, cho cả hai cổng:
  1. tự mở khi biển số khớp (mô phỏng lượt nút làn: /dev/sim/in_ok, out_ok)
  2. người trực bấm "Cho qua" một lượt đang giữ (/gate/{g}/override, action=PASS)
  3. người trực mở tay (/gate/{g}/manual-open)

Chạy: cd webapp && python -m pytest server/tests/test_barrier_lane.py -q
"""
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("GV_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GV_DEV", "1")
    monkeypatch.setenv("GV_HOLD_MAX_S", "120")
    monkeypatch.setenv("GV_DEV_C2_DELAY_S", "0.3")
    from server import main
    from server.edge import config as ec
    monkeypatch.setattr(ec, "SERVO_TRAVEL_S", 0.05)
    monkeypatch.setattr(ec, "C2_TIMEOUT_S", 2.0)
    main.FAILS.clear()
    with TestClient(main.app) as cl:
        r = cl.post("/api/v1/auth/login", json={"username": "truc1", "password": "truc1234"})
        assert r.status_code == 200, r.text
        yield cl


@pytest.fixture()
def pulses(c, monkeypatch):
    """Danh sách (chân, độ rộng xung) mà lớp biên đã gửi kể từ lúc gọi fixture."""
    from server.edge import gpio
    be = gpio.backend()
    time.sleep(0.3)          # chờ lệnh nhả servo còn treo sau lúc khởi động chạy xong, khỏi lẫn vào số liệu
    log = []
    real = be.servo

    def spy(pin, pulse_us):
        log.append((pin, pulse_us))
        return real(pin, pulse_us)

    monkeypatch.setattr(be, "servo", spy)
    return log


def _pins():
    from server.edge import config as ec
    return ec.PIN


def _state(c, gate):
    return next(g for g in c.get("/api/v1/gates").json()["items"] if g["gate"] == gate)["barrier"]


def _wait(c, gate, want, t=6.0):
    end = time.time() + t
    while time.time() < end:
        if _state(c, gate) == want:
            return True
        time.sleep(0.05)
    return False


def _assert_only_lane(c, pulses, gate):
    """Cổng `gate` đã mở rồi hạ; cổng kia không nhận bất kỳ xung nào."""
    other = "OUT" if gate == "IN" else "IN"
    assert _wait(c, gate, "OPEN"), f"cổng {gate} không mở"
    assert _wait(c, gate, "CLOSED"), f"cổng {gate} không hạ lại sau khi C2 báo"
    own, foreign = _pins()[gate], _pins()[other]
    assert any(p == own and us == 1900 for p, us in pulses), f"chân {own} không nhận xung mở: {pulses}"
    assert not [x for x in pulses if x[0] == foreign], f"chân {foreign} của cổng {other} bị động: {pulses}"
    assert _state(c, other) == "CLOSED"


def test_pins_are_distinct():
    pins = _pins()
    assert pins["IN"] != pins["OUT"]


@pytest.mark.parametrize("gate,kind", [("IN", "in_ok"), ("OUT", "out_ok")])
def test_auto_open_only_own_lane(c, pulses, gate, kind):
    assert c.post(f"/dev/sim/{kind}").status_code == 200
    _assert_only_lane(c, pulses, gate)


@pytest.mark.parametrize("gate,kind", [("IN", "unreadable_in"), ("OUT", "unreadable_out")])
def test_operator_pass_only_own_lane(c, pulses, gate, kind):
    assert c.post(f"/dev/sim/{kind}").status_code == 200
    ev = c.get("/api/v1/events?limit=1").json()["items"][0]
    assert ev["decision"] == "HOLD" and ev["gate"] == gate
    pulses.clear()          # chỉ xét xung phát sinh từ lúc người trực bấm
    r = c.post(f"/api/v1/gate/{gate}/override", json={"event_id": ev["event_id"], "action": "PASS"})
    assert r.status_code == 200, r.text
    _assert_only_lane(c, pulses, gate)


@pytest.mark.parametrize("gate", ["IN", "OUT"])
def test_manual_open_only_own_lane(c, pulses, gate):
    r = c.post(f"/api/v1/gate/{gate}/manual-open", json={"reason": "Kiểm tra làn", "track_vehicle": False})
    assert r.status_code == 200, r.text
    _assert_only_lane(c, pulses, gate)


def test_deny_moves_nothing(c, pulses):
    assert c.post("/dev/sim/unreadable_in").status_code == 200
    ev = c.get("/api/v1/events?limit=1").json()["items"][0]
    pulses.clear()
    assert c.post("/api/v1/gate/IN/override", json={"event_id": ev["event_id"], "action": "DENY"}).status_code == 200
    time.sleep(0.5)
    assert not [x for x in pulses if x[1] != 0], pulses
    assert _state(c, "IN") == "CLOSED" and _state(c, "OUT") == "CLOSED"


def test_override_on_wrong_gate_does_not_open_either_lane(c, pulses):
    """Lượt HOLD của cổng IN mà bấm "Cho qua" qua đường dẫn cổng OUT: không được mở chắn nào."""
    assert c.post("/dev/sim/unreadable_in").status_code == 200
    ev = c.get("/api/v1/events?limit=1").json()["items"][0]
    pulses.clear()
    r = c.post("/api/v1/gate/OUT/override", json={"event_id": ev["event_id"], "action": "PASS"})
    assert r.status_code >= 400
    time.sleep(0.5)
    assert not [x for x in pulses if x[1] != 0], pulses


@pytest.mark.parametrize("bad", ["IN2", "A", "in", "", "OUT/x"])
def test_manual_open_unknown_gate_rejected(c, pulses, bad):
    r = c.post(f"/api/v1/gate/{bad}/manual-open", json={"reason": "Kiểm tra"})
    assert r.status_code in (404, 405, 422)
    assert not [x for x in pulses if x[1] != 0], pulses
