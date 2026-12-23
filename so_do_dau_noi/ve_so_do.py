"""Vẽ sơ đồ đấu nối GATE VISION (không servo) ra SVG. Chạy: python ve_so_do.py"""
from pathlib import Path

W, H = 1600, 1010
RED, BLK, YEL, BLU, GRN, GRY = "#d62828", "#222222", "#e0a800", "#1d6fd1", "#2a9d3c", "#6b7280"
out = []
a = out.append


def text(x, y, s, size=15, weight=400, anchor="start", fill="#111", italic=False):
    st = ' font-style="italic"' if italic else ""
    a(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" fill="{fill}"{st}>{s}</text>')


def box(x, y, w, h, fill="#fff", stroke="#333", rx=8, sw=1.6, dash=None):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    a(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')


def line(pts, color, w=3, dash=None):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    p = " ".join(f"{x},{y}" for x, y in pts)
    a(f'<polyline points="{p}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linejoin="round" stroke-linecap="round"{d}/>')


def dot(x, y, color):
    a(f'<circle cx="{x}" cy="{y}" r="5" fill="{color}"/>')


def pin(x, y, label, side="right"):
    a(f'<circle cx="{x}" cy="{y}" r="4" fill="#fff" stroke="#333" stroke-width="1.5"/>')
    if side == "right":
        text(x - 10, y + 5, label, 13, 600, "end")
    else:
        text(x + 10, y + 5, label, 13, 600, "start")


def resistor(x1, y1, x2, y2, label, lx, ly):
    if y1 == y2:   # ngang
        box(min(x1, x2), y1 - 8, abs(x2 - x1), 16, "#f5e6c8", "#7a5c1e", 3, 1.4)
    else:
        box(x1 - 8, min(y1, y2), 16, abs(y2 - y1), "#f5e6c8", "#7a5c1e", 3, 1.4)
    text(lx, ly, label, 13, 700, "middle", "#7a5c1e")


def node(x0, title, dev, gate, kind, cname="C1", huong="vào"):
    # khung nhóm
    box(x0, 330, 720, 470, "#f8fafc", "#94a3b8", 14, 1.5, "8 6")
    text(x0 + 18, 356, title, 18, 700)
    text(x0 + 18, 378, f"device_id = {dev}, gate = {gate}", 13, 400, fill=GRY)

    sx, sy = x0 + 340, 400
    r5, rg = x0 + 200, x0 + 222
    if kind == "hcsr04":
        hx, hy = x0 + 20, 450
        box(hx, hy, 150, 140, "#e8f1fb", "#1d6fd1")
        text(hx, hy - 30, f"{cname} · HC-SR04", 15, 700)
        text(hx, hy - 12, f"(siêu âm, phát hiện xe {huong})", 12, 400, fill=GRY)
        for yy, lb in ((470, "VCC"), (505, "TRIG"), (540, "ECHO"), (575, "GND")):
            pin(hx + 150, yy, lb, "right")
        gp = ((420, "5V"), (445, "GND"), (505, "GPIO 14"), (540, "GPIO 47"))
        line([(r5, 420), (r5, 470)], RED)
        line([(rg, 445), (rg, 625)], BLK)
        line([(hx + 150, 470), (r5, 470)], RED); dot(r5, 470, RED)
        line([(hx + 150, 575), (rg, 575)], BLK); dot(rg, 575, BLK)
        line([(hx + 150, 505), (sx, 505)], YEL)
        nx = x0 + 300
        line([(hx + 150, 540), (x0 + 240, 540)], BLU)
        resistor(x0 + 240, 540, x0 + 280, 540, "1kΩ", x0 + 260, 526)
        line([(x0 + 280, 540), (sx, 540)], BLU); dot(nx, 540, BLU)
        line([(nx, 540), (nx, 565)], BLU)
        resistor(nx, 565, nx, 605, "2kΩ", nx + 26, 590)
        line([(nx, 605), (nx, 625), (rg, 625)], BLK); dot(rg, 625, BLK)
    else:
        ex, ey = x0 + 20, 470
        box(ex, ey, 150, 120, "#eaf7ec", "#2a9d3c")
        text(ex, ey - 30, "C2 · E18-D80NK", 15, 700)
        text(ex, ey - 12, "(hồng ngoại, phát hiện xe ra)", 12, 400, fill=GRY)
        for yy, lb in ((495, "Nâu +5V"), (530, "Đen OUT"), (565, "Xanh GND")):
            pin(ex + 150, yy, lb, "right")
        gp = ((420, "5V"), (445, "GND"), (530, "GPIO 47"))
        line([(r5, 420), (r5, 495)], RED)
        line([(rg, 445), (rg, 565)], BLK)
        line([(ex + 150, 495), (r5, 495)], RED); dot(r5, 495, RED)
        line([(ex + 150, 565), (rg, 565)], BLK); dot(rg, 565, BLK)
        line([(ex + 150, 530), (sx, 530)], GRN)
        text(x0 + 280, 522, "pull-up trong", 11, 400, "middle", GRY, True)

    # ESP32
    box(sx, sy, 190, 380, "#fff7e6", "#c2410c", 10, 2)
    text(sx + 120, sy + 260, "ESP32-S3", 18, 700, "middle")
    text(sx + 120, sy + 281, "N16R8 CAM", 16, 700, "middle")
    box(sx + 80, sy + 290, 80, 60, "#1f2937", "#111", 6)
    a(f'<circle cx="{sx + 120}" cy="{sy + 320}" r="18" fill="#374151" stroke="#9ca3af" stroke-width="2"/>')
    a(f'<circle cx="{sx + 120}" cy="{sy + 320}" r="8" fill="#60a5fa"/>')
    text(sx + 120, sy + 362, "OV2640 → biển số", 11, 400, "middle", GRY)
    text(sx + 120, sy + 375, "cách 0,4–1 m", 11, 400, "middle", GRY)
    for yy, lb in gp:
        pin(sx, yy, lb, "left")
    line([(r5, 420), (sx, 420)], RED)
    line([(rg, 445), (sx, 445)], BLK)

    # nguồn ESP32
    px = sx + 250
    box(px, 410, 118, 70, "#fff", "#333")
    text(px + 59, 438, "Adapter 5 V", 14, 700, "middle")
    text(px + 59, 458, "≥ 2 A", 13, 400, "middle", GRY)
    line([(px, 445), (sx + 190, 445)], RED, 4)
    text(px - 30, 434, "USB-C", 12, 600, "middle", GRY)

    # luồng làm việc
    flow = {"hcsr04": [f"Luồng làn {huong}:", f"1. {cname} thấy xe (&lt; 40 cm)", "2. ESP32 chụp biển số",
                       "3. Gửi ảnh lên Pi", f"4. Pi đọc biển, ghi xe {huong.upper()}"],
            "e18": ["Luồng làn ra:", "1. C2 thấy xe", "2. ESP32 chụp biển số",
                    "3. Gửi ảnh lên Pi", "4. Pi đọc biển, ghi xe RA"]}[kind]
    box(x0 + 20, 655, 290, 125, "#fff", "#cbd5e1", 8, 1.2)
    for i, s in enumerate(flow):
        text(x0 + 34, 680 + i * 22, s, 13, 700 if i == 0 else 400)
    return sx + 95, sy   # điểm nối Wi-Fi


a(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
  f'font-family="Segoe UI, Arial, sans-serif">')
a(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')
text(W / 2, 42, "GATE VISION — Sơ đồ đấu nối phần cứng (không dùng servo / thanh chắn)", 24, 700, "middle")
text(W / 2, 68, "2 làn, mỗi làn 1 ESP32-S3 CAM. Làn VÀO: C1 HC-SR04. Làn RA: C2 HC-SR04. Chân GPIO theo pins.h.", 14, 400, "middle", GRY)

# Pi
box(610, 95, 380, 160, "#eef2ff", "#4338ca", 12, 2)
text(800, 128, "Raspberry Pi 4 Model B", 19, 700, "middle")
text(800, 152, "Khối trung tâm: web + AI đọc biển", 14, 400, "middle")
text(800, 176, "Phát Wi-Fi GateVision_AP · 192.168.50.1", 14, 600, "middle", "#4338ca")
text(800, 200, "Web: http://192.168.50.1:8000", 14, 400, "middle")
text(800, 224, "ESP32 nhận IP 192.168.50.10 – 50", 13, 400, "middle", GRY)
box(1060, 140, 150, 70, "#fff", "#333")
text(1135, 168, "Adapter 5 V", 14, 700, "middle")
text(1135, 188, "3 A, USB-C", 13, 400, "middle", GRY)
line([(1060, 175), (990, 175)], RED, 4)

ax, ay = node(40, "LÀN VÀO", "cam-a", "IN", "hcsr04")
bx, by = node(840, "LÀN RA", "cam-b", "OUT", "hcsr04", "C2", "ra")

# Wi-Fi
for (x, y), side in (((ax, ay), "left"), ((bx, by), "right")):
    px = 700 if side == "left" else 900
    line([(x, y), (x, 290), (px, 290), (px, 255)], GRY, 2.5, "8 6")
text(470, 282, "Wi-Fi · HTTP /esp32/capture, /event, /heartbeat, /command", 13, 600, "middle", GRY)
text(1130, 282, "Wi-Fi · HTTP /esp32/*", 13, 600, "middle", GRY)

# người trực
box(640, 855, 320, 70, "#fff", "#333", 10, 1.6)
text(800, 885, "Điện thoại / laptop người trực", 15, 700, "middle")
text(800, 907, "nối GateVision_AP, mở web", 13, 400, "middle", GRY)
line([(800, 855), (800, 830), (785, 830), (785, 270), (800, 255)], GRY, 2.5, "8 6")

# chú thích dây
lx, ly = 40, 835
box(lx, ly, 560, 160, "#fff", "#cbd5e1", 10, 1.2)
text(lx + 16, ly + 26, "Màu dây", 15, 700)
items = [(RED, "+5 V"), (BLK, "GND (nối chung)"), (YEL, "TRIG (3,3 V ra)"), (BLU, "ECHO 5 V → chia áp → 3,3 V"),
         (GRY, "Wi-Fi (không dây)")]
for i, (c, s) in enumerate(items):
    cx, cy = lx + 20 + (i % 2) * 270, ly + 55 + (i // 2) * 34
    line([(cx, cy), (cx + 40, cy)], c, 4, "8 6" if c == GRY else None)
    text(cx + 52, cy + 5, s, 13)

# ghi chú
nx0, ny0 = 1000, 835
box(nx0, ny0, 560, 160, "#fff", "#cbd5e1", 10, 1.2)
text(nx0 + 16, ny0 + 26, "Lưu ý", 15, 700)
notes = ["• Mỗi làn: GND của ESP32 và cảm biến nối chung.",
         "• ECHO ra 5 V: bắt buộc chia áp 1 kΩ / 2 kΩ trước GPIO 47.",
         "• Hai làn nối giống hệt nhau (TRIG 14, ECHO 47).",
         "• Bo trên đế domino chỉ có IO41/40/39/38/47/14 + GND/5V, KHÔNG có IO21.",
         "• AI-Thinker: TRIG→GPIO12, ECHO→GPIO13.",
         "• Không servo: chạy Pi với GV_GPIO=mock (chắn chỉ còn trên web)."]
for i, s in enumerate(notes):
    text(nx0 + 16, ny0 + 52 + i * 19, s, 13)

a("</svg>")
Path(__file__).with_name("so_do_dau_noi.svg").write_text("\n".join(out), encoding="utf-8")
print("đã ghi so_do_dau_noi.svg")
