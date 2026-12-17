# GATE VISION — Hệ thống nhận diện biển số xe máy tại cổng bãi xe bằng AI

Đồ án môn **CE410.R11 — Kỹ thuật hệ thống máy tính**.

GATE VISION tự động ghi nhận xe máy **vào / ra** bãi giữ xe bằng cách chụp và đọc biển số. Mỗi làn có một nút ESP32-S3 CAM gắn cảm biến siêu âm. Khi có xe dừng ở vạch, nút làn chụp ảnh biển số và gửi qua Wi-Fi về Raspberry Pi 4. Pi chạy AI tìm và đọc biển số, ghi lượt xe, đối chiếu lượt ra với lượt vào, và hiển thị mọi thứ trên giao diện web cho người trực.

> Hướng dẫn kỹ thuật chi tiết (chạy trên Pi, kiểm thử, xoá dữ liệu, Wi-Fi): [`README_DEV.md`](README_DEV.md).

## 1. Mục tiêu

- Đọc biển số xe máy Việt Nam (biển 2 dòng) từ ảnh chụp tại cổng, tự động ghi nhận lượt **VÀO** và **RA**.
- Khớp lượt RA với phiên gửi xe đã VÀO, phát hiện bất thường (xe chưa vào mà ra, biển đã ở trong bãi lại vào).
- **An toàn trước, tự động sau:** AI không chắc chắn thì không tự cho qua, mà chuyển cho người trực xem ảnh và quyết định.
- Chạy hoàn toàn trên phần cứng nhúng tại chỗ, không cần Internet.

## 2. Kiến trúc hệ thống

```
   LÀN VÀO                                             LÀN RA
┌──────────────────────┐                        ┌──────────────────────┐
│ ESP32-S3-N16R8 CAM   │                        │ ESP32-S3-N16R8 CAM   │
│  + OV2640 (chụp biển)│                        │  + OV2640 (chụp biển)│
│  + HC-SR04 (có xe?)  │                        │  + HC-SR04 (có xe?)  │
│  cam-a · gate IN     │                        │  cam-b · gate OUT    │
└─────────┬────────────┘                        └────────────┬─────────┘
          │      Wi-Fi "GateVision_AP" · HTTP /esp32/*       │
          └──────────────────────┬───────────────────────────┘
                                 ▼
                ┌──────────────────────────────────┐
                │ Raspberry Pi 4 Model B           │
                │  • phát Wi-Fi, IP 192.168.50.1   │
                │  • FastAPI + SQLite (lượt xe)    │
                │  • AI: YOLO26n NCNN tìm biển     │
                │        CRNN ONNX đọc ký tự       │
                │  • web người trực :8000          │
                └────────────────┬─────────────────┘
                                 ▼
                    Điện thoại / laptop người trực
```

| Khối | Phần cứng / phần mềm | Vai trò |
|---|---|---|
| Nút làn (×2) | ESP32-S3-N16R8 CAM, camera OV2640, cảm biến siêu âm HC-SR04 | Phát hiện xe ở vạch dừng, chụp 3 khung ảnh, gửi lên Pi, báo "xe đã qua" |
| Khối trung tâm | Raspberry Pi 4 Model B | Phát Wi-Fi, nhận ảnh, chạy AI, lưu dữ liệu, phục vụ web |
| AI | YOLO26n (NCNN) tìm vùng biển · CRNN (ONNX) đọc ký tự | Đọc biển số trên CPU của Pi |
| Giao diện | Web (HTML/JS) + API FastAPI | Người trực theo dõi lượt xe, duyệt các lượt AI chưa chắc, tra cứu lịch sử |

**Không dùng thanh chắn / servo** (nhóm chốt ngày 16/12/2026). Quyết định "cho qua" hay "giữ lại" hiển thị trên web; Pi chạy với `GV_GPIO=mock`.

## 3. Luồng xử lý một lượt xe

1. Xe dừng ở vạch, HC-SR04 đo khoảng cách < 40 cm liên tục 250 ms → nút làn báo `C1_TRIGGER`.
2. ESP32 chụp 3 khung ảnh và gửi `POST /esp32/capture` lên Pi.
3. Pi tìm biển số (YOLO), nắn thẳng ảnh biển, đọc ký tự (CRNN) **3–5 lần**, chỉ nhận khi ≥ 3 lần cùng ra một biển hợp lệ.
   Biển quá sát camera mà không tìm thấy thì Pi thu nhỏ ảnh ×2, ×4 rồi tìm lại.
4. Đọc chắc chắn → ghi lượt VÀO (hoặc khớp phiên với lượt RA), cho qua. Không chắc chắn → `HOLD`, người trực xem ảnh trên web, nhập tay biển rồi bấm "Cho qua" hoặc "Từ chối".
5. Xe rời vạch dừng (khoảng cách > 50 cm) → nút làn báo `C2_PASSED`, kết thúc lượt.

## 4. Cấu trúc thư mục

```
README.md            giới thiệu đề tài (file này)
README_DEV.md        hướng dẫn kỹ thuật: chạy trên Pi, kiểm thử, xoá dữ liệu, Wi-Fi
firmware/            firmware Arduino cho nút làn ESP32-S3 CAM
  README.md            cách nạp, chọn board, khác nhau giữa 2 làn
  gatevision_node_in/  làn VÀO (cam-a)
  gatevision_node_out/ làn RA  (cam-b)
  gatevision_test_camera/  sketch thử camera
  tham_khao/           bản cũ / ví dụ, không dùng khi chạy thật
so_do_dau_noi/       sơ đồ và bảng đấu dây ESP32-S3 CAM + HC-SR04
webapp/              phần mềm chạy trên Raspberry Pi 4
  server/              API FastAPI, nghiệp vụ, CSDL SQLite
  server/edge/         lớp biên: nhận ảnh từ ESP32, pipeline AI
  server/models/       model AI đã huấn luyện (YOLO26n NCNN, CRNN ONNX)
  web/                 giao diện người trực
  chay_web.sh          chạy web + AI trên Pi (tự cài thư viện lần đầu)
  xoa_du_lieu.py       xoá bớt lượt xe / ảnh cũ
tests_web_ai/        bộ ảnh kiểm thử, script testcase và báo cáo kết quả
```

## 5. Cách chạy nhanh

**Nạp firmware** (Arduino IDE 2, board *ESP32S3 Dev Module*, OPI PSRAM, Flash 16 MB, partition 3 MB APP): mở `firmware/gatevision_node_in/gatevision_node_in.ino` cho làn VÀO, `firmware/gatevision_node_out/gatevision_node_out.ino` cho làn RA. Chi tiết: [`firmware/README.md`](firmware/README.md). Đấu dây: [`so_do_dau_noi/BANG_DAU_NOI.md`](so_do_dau_noi/BANG_DAU_NOI.md).

**Chạy web + AI trên Raspberry Pi 4:**
```bash
git clone -b dev https://github.com/mkhoi1005/CE410.R11-gatevision-embedded-system.git
cd CE410.R11-gatevision-embedded-system
GV_DEV=1 GV_GPIO=mock bash webapp/chay_web.sh
```
Mở `http://192.168.50.1:8000` (hoặc `http://<IP_CUA_PI>:8000`) trên điện thoại / laptop đã nối Wi-Fi `GateVision_AP`.

## 6. Kết quả kiểm thử

Bộ test tự động [`tests_web_ai/`](tests_web_ai/) cho 38 xe đi qua cả hai làn VÀO và RA, cộng 16 kịch bản nghiệp vụ: **92 testcase — 86 PASS, 6 SAFE-HOLD (chặn an toàn), 0 FAIL**. Báo cáo đầy đủ: [`tests_web_ai/results/BAO_CAO_TEST_WEB_AI.md`](tests_web_ai/results/BAO_CAO_TEST_WEB_AI.md).

| Nhóm ảnh | Kết quả |
|---|---|
| Xe máy VN chuẩn (8 xe) | 8/8 đọc đúng biển ở cả VÀO và RA, đóng phiên chính xác |
| Xe hơi VN — ngoài phạm vi (8 xe) | 8/8 bị chặn an toàn, không tự cho qua |
| Xe nước ngoài — ngoài phạm vi (8 xe) | 8/8 bị chặn an toàn |
| Xe máy VN điều kiện khó: thiếu sáng, nghiêng, quá sát, chói (14 xe) | 11/14 tự cho qua đúng biển, 3/14 chuyển người trực, **0 lần cho qua sai biển** |

Thời gian xử lý trên khối trung tâm cho một lượt xe máy chuẩn (đo trên PC): trung bình khoảng 107 ms (tìm biển ~30 ms, đọc ký tự ~58 ms), so với mục tiêu thiết kế ≤ 2000 ms.

## 7. Giới hạn đã biết

- OCR chưa có chữ `Đ` nên biển xe máy điện `MĐ` luôn chuyển người trực.
- Ảnh rất mờ hoặc chụp chéo mạnh có thể bị đọc sai ký tự (nhầm mã tỉnh, thiếu một chữ số). Hệ thống đọc nhiều lần để giảm rủi ro nhưng không loại bỏ hoàn toàn; người trực vẫn là chốt cuối.
- Khoảng cách phát hiện xe (`C1_ENTER_CM`, `C1_EXIT_CM`) cần đo lại theo bề ngang làn thật khi lắp đặt.
