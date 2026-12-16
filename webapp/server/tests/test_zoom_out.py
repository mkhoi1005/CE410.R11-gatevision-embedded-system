"""Kiểm tra bước thu nhỏ ảnh dự phòng của bộ phát hiện biển (config.DET_ZOOM_OUT).

Dùng detector giả, không cần model thật:
  - thấy biển ngay ở ảnh gốc thì KHÔNG thu nhỏ (chỉ một lần phát hiện),
  - không thấy thì thử lần lượt các mức, box được quy về đúng toạ độ ảnh gốc,
  - không có biển ở mức nào thì tốn đúng 1 + số mức lần phát hiện rồi trả rỗng,
  - GV_DET_ZOOM_OUT=0 tắt hẳn bước này.

Chạy: cd webapp && python -m pytest server/tests/test_zoom_out.py -q
"""
import numpy as np

from server.edge import config
from server.edge import recognizer as R


class FakeDet:
    """Trả box cố định khi ảnh đưa vào đủ to (tức là đã được thu nhỏ ít nhất `need` lần)."""

    def __init__(self, img_w, need, box_in_orig):
        self.img_w, self.need, self.box = img_w, need, box_in_orig
        self.calls = []

    def __call__(self, img):
        h, w = img.shape[:2]
        self.calls.append(w)
        k = w / self.img_w
        if k + 1e-6 < self.need:
            return np.zeros((0, 4), np.float32), np.zeros((0,), np.float32)
        ox, oy = (w - self.img_w) // 2, (h - int(round(self.img_w * 0.75))) // 2
        x1, y1, x2, y2 = self.box
        return np.array([[x1 + ox, y1 + oy, x2 + ox, y2 + oy]], np.float32), np.array([0.9], np.float32)


def _rec(monkeypatch, need, levels=(2.0, 4.0)):
    monkeypatch.setattr(config, "DET_ZOOM_OUT", list(levels))
    monkeypatch.setattr(R, "_log", lambda *a, **k: None)
    rec = R.Recognizer()
    det = FakeDet(400, need, (10, 20, 390, 290))
    rec._predict = det
    return rec, det, np.zeros((300, 400, 3), np.uint8)


def test_pad_canvas_centers_image():
    img = np.full((30, 40, 3), 7, np.uint8)
    can, (ox, oy) = R.pad_canvas(img, 3)
    assert can.shape == (90, 120, 3)
    assert (ox, oy) == (40, 30)
    assert (can[oy:oy + 30, ox:ox + 40] == 7).all()
    assert can[0, 0, 0] == 110


def test_no_zoom_when_plate_found(monkeypatch):
    rec, det, img = _rec(monkeypatch, need=1)
    cands = rec._detect(img)
    assert len(det.calls) == 1 and rec.last_zoom == 1.0
    assert cands[0][0] == (10.0, 20.0, 390.0, 290.0)


def test_zoom_maps_box_back(monkeypatch):
    rec, det, img = _rec(monkeypatch, need=4)
    cands = rec._detect(img)
    assert det.calls == [400, 800, 1600]          # gốc, x2, x4
    assert rec.last_zoom == 4.0
    assert cands[0][0] == (10.0, 20.0, 390.0, 290.0)


def test_no_plate_costs_bounded_calls(monkeypatch):
    rec, det, img = _rec(monkeypatch, need=99)
    assert rec._detect(img) == []
    assert len(det.calls) == 3


def test_disabled(monkeypatch):
    rec, det, img = _rec(monkeypatch, need=2, levels=())
    assert rec._detect(img) == []
    assert len(det.calls) == 1


def test_zoom_levels_parsing():
    assert config._zoom_levels("2,4") == [2.0, 4.0]
    assert config._zoom_levels("0") == []
    assert config._zoom_levels("") == []
    assert config._zoom_levels("1.5;3;6") == [1.5, 3.0]   # tối đa 2 mức
