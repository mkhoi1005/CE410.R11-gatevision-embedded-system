# Hợp đồng API cho web: bản nháp v0.2 (01/12/2026: thêm thanh chắn, mở tay, định dạng biển)

Phạm vi: các endpoint mà trình duyệt gọi (v2 mục 6.3). Phần ESP32 ↔ Server (v2 mục 6.1) giữ nguyên, không nằm ở đây.
Nhãn: **[v2]** = có trong prompt v2. **[ĐỀ XUẤT]** = mình thêm, CẦN XÁC NHẬN. **[Q3/Q4/Q8/Q9]** = phụ thuộc quyết định chưa chốt.
Chỉ thêm trường, không đổi trường cũ. Tiền tố `/api/v1`.

## Quy ước chung

- Thời gian: chuỗi ISO 8601 UTC, ví dụ `"2026-11-17T04:12:09Z"`. Web hiển thị theo Asia/Ho_Chi_Minh. [v2 mục 3]
- Xác thực: cookie phiên `HttpOnly` sau `POST /auth/login`. WebSocket dùng cùng cookie. [v2 mục 11; JWT hay cookie vẫn để ngỏ ở mục 6.3, đề xuất cookie]
- Lỗi: HTTP 4xx/5xx kèm `{"error": {"code": "STRING", "message": "tiếng Việt"}}`. [ĐỀ XUẤT]
- Ảnh: đường dẫn tương đối dưới `/media/...`, cần đăng nhập, server chặn path traversal. Đuôi file tùy nguồn (ảnh thật `.jpg`, ảnh giả của chế độ thử `.svg`). [v2 mục 8]
- Tài khoản có `must_change_password = true`: mọi endpoint trừ `/auth/*`, `GET /users/me`, `POST /users/me/password` trả 403 `PASSWORD_CHANGE_REQUIRED` cho đến khi đổi mật khẩu. [ĐỀ XUẤT]
- Biển số: server trả theo đúng định dạng của module AI (`plate_ocr.format_plate`): dòng trên và dòng dưới cách nhau **một dấu cách**, ví dụ `"59-P1 664.80"` (xe máy, dòng dưới 5 số), `"51-AB 1234"` (dòng dưới 4 số), `"29-MĐ1 000.20"` (xe máy điện, dòng trên 3 ký tự, chữ Đ hợp lệ khi nhập tay; 15/12/2026). Biển người trực nhập tay được server chuẩn hóa về cùng dạng. So khớp luôn dùng dạng rút gọn (bỏ dấu cách, `-`, `.`), nên dữ liệu cũ dạng `59X1-12345` vẫn dùng được. Biển không xác định: `UNKNOWN-<event_id>`. [ĐỀ XUẤT, theo nhánh AI]
- Phân trang danh sách: `?limit=50&cursor=<id>`, trả `{"items": [...], "next_cursor": "..."|null}`. [ĐỀ XUẤT]

## Kiểu dữ liệu

**Event** (một lần camera gửi ảnh)
```json
{
  "event_id": 1021,
  "time": "2026-11-17T04:12:09Z",
  "gate": "IN",
  "device_id": "cam-a",
  "plate": "59-X1 123.45",
  "confidence": 0.87,
  "decision": "OPEN",
  "status": "OK",
  "image_url": "/media/events/1021/full.jpg",
  "plate_image_url": "/media/events/1021/plate.jpg",
  "session_id": 311,
  "fuzzy_candidates": [],
  "resolution": null
}
```
- `gate`: `IN` | `OUT`. `decision`: `OPEN` | `HOLD`. `status`: `OK` | `DUPLICATE_IN` | `MISMATCH` | `UNREADABLE` | `FUZZY` | `MANUAL`. [v2 mục 6.1; `MANUAL` ĐỀ XUẤT]
- `MANUAL`: lượt do người trực mở chắn bằng tay (`POST /gate/{gate}/manual-open`), `decision = OPEN`, không có ảnh (`image_url = null`), `resolution.action = "MANUAL_OPEN"` kèm `reason`. [ĐỀ XUẤT]
- `plate`, `plate_image_url`, `confidence` có thể `null` khi `UNREADABLE`. [v2]
- `fuzzy_candidates`: danh sách `{"session_id": 12, "plate": "59-X1 123.46"}`, có khi `status = FUZZY`. [v2 mục 4]
- `resolution`: `null` khi chưa xử lý; sau khi xử lý: `{"action": "PASS"|"DENY"|"EXPIRED"|"MANUAL_OPEN", "operator_id": 3, "operator_name": "...", "time": "...", "manual_plate": "..."|null, "reason": "..."}` (`reason` chỉ có ở `MANUAL_OPEN`). `EXPIRED` khi hết `HOLD_MAX_S` (không có `operator_id`). `operator_name` để web hiển thị tên người xử lý. [Q3, Q4, ĐỀ XUẤT]
- `hold_expires_at`: thời điểm `HOLD` hết hạn (từ `HOLD_MAX_S`), chỉ có khi đang `HOLD`. [ĐỀ XUẤT, Q10]

**Session** (một lượt xe trong bãi)
```json
{
  "id": 311, "plate": "59-X1 123.45",
  "time_in": "2026-11-17T04:12:09Z", "image_in_url": "/media/...", "confidence_in": 0.87,
  "time_out": null, "image_out_url": null, "confidence_out": null,
  "status": "IN", "flagged": false
}
```
- `status`: `IN` | `OUT`. [v2 mục 8: có `IN`; giá trị đóng phiên mình gọi `OUT`, ĐỀ XUẤT]
- `flagged`: true khi biển là `UNKNOWN-<event_id>` cần xử lý khi xe ra. [Q4]

**Alert**
```json
{"id": 77, "type": "MISMATCH", "event_id": 1025, "time": "...", "status": "OPEN", "message": "Biển ra không khớp phiên nào đang mở"}
```
- `type`: `DUPLICATE_IN` | `MISMATCH` | `UNREADABLE` | `FUZZY` | `DEVICE_OFFLINE` | `C2_TIMEOUT`. [v2 mục 8; `C2_TIMEOUT` từ lớp biên `server/edge`]
- `C2_TIMEOUT`: thanh chắn đã mở nhưng cảm biến C2 không báo xe qua sau `GV_C2_TIMEOUT_S` (mặc định 20 s), nên chắn **giữ mở** chờ người trực ra kiểm tra. Có `event_id` của lượt đã mở chắn. Server tự chuyển `RESOLVED` khi thanh chắn cổng đó hạ (C2 báo muộn). [ĐỀ XUẤT]
- `status`: `OPEN` | `RESOLVED`. [ĐỀ XUẤT]
- `DEVICE_OFFLINE` không có `event_id`, có `device_id`. [ĐỀ XUẤT]

**Device**
```json
{"device_id": "cam-a", "gate": "IN", "ip": "192.168.4.11", "rssi": -61, "uptime": 86400,
 "state": "IDLE", "last_seen": "...", "online": true, "stream_url": "http://192.168.4.11:81/stream"}
```
- Các trường `device_id, ip, rssi, uptime, state` lấy từ heartbeat. [v2 mục 6.1]
- `stream_url`: địa chỉ ESP32 (mặc định) hoặc đường dẫn proxy trên Pi. [Q8] `null` khi thiết bị không phát luồng (firmware hiện tại); web khi đó hiện `image_url` của lượt gần nhất.
- `state`: một trong các trạng thái máy trạng thái ESP32 (`IDLE`, `DETECTED`, `CAPTURING`, `WAITING_SERVER`, `GATE_OPENING`, `GATE_OPEN`, `GATE_CLOSING`, `COOLDOWN`, `HOLD`, `ERROR_RETRY`, `OFFLINE`). [v2 mục 4]

**Gate** (thanh chắn của một cổng) [ĐỀ XUẤT]
```json
{"gate": "IN", "barrier": "CLOSED", "mode": "two_way", "since": "2026-12-01T16:40:17Z"}
```
- `barrier`: `CLOSED` (hạ) | `OPEN` (đang mở, chờ cảm biến C2 báo xe qua rồi tự hạ) | `HELD_OPEN` (giữ mở vì C2 quá hạn, có cảnh báo `C2_TIMEOUT`) | `UNKNOWN` (lớp biên chưa chạy, web không biết thanh chắn ở đâu).
- `mode`: `two_way` | `fail_open` (biến `GV_BARRIER_MODE` của lớp biên); `null` khi `UNKNOWN`.
- Chính sách đã chốt (nhóm, 01/12/2026): lỗi **nhận dạng** thì chắn giữ hạ (`HOLD`), người trực kiểm tra rồi mở; lỗi **hạ tầng** (mất điện, mất mạng, chương trình dừng) thì chắn mở để xe không bị kẹt.

**User**: `{"id": 3, "username": "...", "display_name": "...", "role": "admin"|"staff", "must_change_password": false}`. [ĐỀ XUẤT trường]

## Endpoint

| Phương thức, đường dẫn | Vai trò | Mô tả |
|---|---|---|
| `POST /auth/login` | công khai | Body `{username, password}` → 200 trả thẳng đối tượng `User` + đặt cookie. Sai: 401. Quá nhiều lần thử: 429. [v2] |
| `POST /auth/logout` | đăng nhập | Xóa cookie. [v2] |
| `GET /users/me` | đăng nhập | Trả `User`. [v2] |
| `PATCH /users/me` | đăng nhập | Body `{display_name}`. [ĐỀ XUẤT] |
| `POST /users/me/password` | đăng nhập | Body `{old_password, new_password}`. [ĐỀ XUẤT] |
| `GET/POST /users`, `PATCH /users/{id}` | admin | Quản lý người dùng. [ĐỀ XUẤT; v2 chỉ nêu "admin quản lý người dùng"] |
| `GET /events` | đăng nhập | Lọc: `plate`, `gate`, `status`, `from`, `to`, phân trang. [v2] |
| `GET /events/{id}` | đăng nhập | Chi tiết một Event. [ĐỀ XUẤT] |
| `GET /sessions` | đăng nhập | Lọc: `status`, `plate`. "Xe đang trong bãi" = `status=IN`. [v2] |
| `GET /alerts` | đăng nhập | Lọc: `status=OPEN`. [v2] |
| `POST /gate/{gate}/override` | đăng nhập | Xử lý lượt `HOLD`, xem bên dưới. [v2, Q3, Q4] |
| `GET /devices` | đăng nhập | Danh sách `Device`. [v2] |
| `GET /gates` | đăng nhập | `{"items": [Gate, Gate]}` trạng thái hai thanh chắn. [ĐỀ XUẤT] |
| `POST /gate/{gate}/manual-open` | đăng nhập | Mở chắn bằng tay, xem bên dưới. [ĐỀ XUẤT] |
| `POST /events/delete` | đã đăng nhập (admin, staff) | Xóa lịch sử theo lựa chọn / khoảng thời gian, xem bên dưới. [ĐỀ XUẤT] |
| `GET /stats` | đăng nhập | Thống kê cơ bản, xem bên dưới. [v2] |
| `GET /healthz` | công khai | `{"status": "ok"}`, không lộ chi tiết. [v2] |
| `WS /ws/events` | đăng nhập | Đẩy thông điệp thời gian thực. [v2] |

### `POST /gate/{gate}/override`

Body:
```json
{"event_id": 1025, "action": "PASS", "manual_plate": null, "session_id": null}
```
- `action`: `PASS` (Cho qua, mở cổng) | `DENY` (Từ chối). `DENY` cần Q3. [Q3]
- `manual_plate`: chỉ dùng khi `PASS` ở cổng VÀO với `status = UNREADABLE`. Để trống thì server tạo phiên `UNKNOWN-<event_id>`. [Q4]
- `session_id`: phiên cần đóng khi `PASS` ở cổng RA. Bắt buộc khi `status = FUZZY` (phải thuộc `fuzzy_candidates`), tùy chọn khi `MISMATCH`/`UNREADABLE`. [ĐỀ XUẤT, v2 mục 4 nói người trực chọn trong danh sách nhưng chưa có trường]
- Chỉ có tác dụng với đúng `event_id` đang `HOLD` ở đúng `gate`. Lệnh dùng một lần.

Phản hồi: 200 `{"event": Event}` với `resolution` đã điền. Lỗi:
- 404 `EVENT_NOT_FOUND`; 409 `ALREADY_RESOLVED` hoặc `EXPIRED` (đã hết `HOLD_MAX_S`); 409 `GATE_BUSY` nếu bật khóa chéo (Q5); 409 `DUPLICATE_IN` nếu biển nhập tay đã có trong bãi; 422 `INVALID_PLATE` (biển nhập tay sai định dạng), `CHOOSE_SESSION` (thiếu `session_id` khi FUZZY), `INVALID_SESSION`.
- Web không tự thử lại lệnh này khi lỗi mạng: hiển thị lỗi và để người trực tự quyết, để tránh mở nhầm. [ĐỀ XUẤT]
- Server ghi `operator_id` và, nếu Q9 được duyệt, ghi `audit_log`.

### `POST /gate/{gate}/manual-open` [ĐỀ XUẤT]

Dùng khi người trực đã kiểm tra bằng mắt và cần mở chắn mà **không có lượt `HOLD` nào để "Cho qua"** (lượt giữ đã hết hạn, camera không chụp được, xe ưu tiên, thử thanh chắn). Có lượt đang `HOLD` thì dùng `override`.

Body:
```json
{"reason": "Lượt giữ đã hết hạn, đã kiểm tra giấy tờ", "plate": null, "session_id": null, "track_vehicle": true}
```
- `reason`: bắt buộc, 3–200 ký tự.
- `track_vehicle` (mặc định `true`): có xe thật đi qua và cần ghi vào bãi. Cổng VÀO: mở phiên với `plate` (đã chuẩn hóa) hoặc `UNKNOWN-<event_id>` (`flagged`) nếu để trống. Cổng RA: đóng `session_id` nếu có. `false` (thử thanh chắn): chỉ ghi lượt, không đụng phiên.
- Server tạo một Event `status = MANUAL`, `decision = OPEN`, rồi mở chắn qua lớp biên; chắn tự hạ khi C2 báo xe qua (giống lượt `OPEN` thường).

Phản hồi: 200 `{"event": Event, "gate": Gate}`. Lỗi: 422 `INVALID` (thiếu lý do), `INVALID_PLATE`, `INVALID_SESSION`; 409 `DUPLICATE_IN`; 409 `BARRIER_NOT_CLOSED` (chắn đang mở/giữ mở); 503 `BARRIER_UNAVAILABLE` (lớp biên không chạy, server **không** ghi lượt để tránh báo mở mà chắn không mở). Web không tự thử lại.

### `POST /events/delete` [ĐỀ XUẤT, 16/12/2026] — xóa lịch sử (admin và staff, nhóm cho phép 16/12/2026)

Giống "xóa lịch sử duyệt web": xóa theo danh sách đã chọn hoặc theo khoảng thời gian. Body (chọn **đúng một** cách):
```json
{"event_ids": [12, 13]}
{"from": "2026-12-16T02:00:00Z", "to": "2026-12-16T03:00:00Z"}
{"all": true}
```
Thêm `"dry_run": true` để chỉ đếm, không xóa (web dùng để hiện "sẽ xóa bao nhiêu" trước khi người dùng bấm).

Luật (để không phá nghiệp vụ):
- **Giữ lại** lượt đang chờ duyệt (`decision = HOLD`, chưa có `resolution`): thanh chắn đang đợi người trực.
- Xóa **cả lượt VÀO lẫn lượt RA** (nhóm chốt 16/12/2026). Phiên không còn lượt nào trỏ tới bị xóa theo, **kể cả phiên của xe còn trong bãi** (`status = IN`): xe đó biến khỏi "Xe trong bãi"; khi ra, cổng RA báo `MISMATCH`, chắn giữ hạ, người trực mở tay. Với `{"all": true}` xóa mọi phiên trừ phiên mà lượt chờ duyệt còn trỏ tới.
- Xóa kèm: cảnh báo của các lượt bị xóa; ảnh `media/events/<id>/` không còn dòng nào dùng. Khi xóa theo khoảng thời gian / toàn bộ: xóa luôn cảnh báo đã đóng (`RESOLVED`) không gắn lượt nào trong khoảng đó. Cảnh báo đang mở không gắn lượt nào (ví dụ `DEVICE_OFFLINE`) không bị xóa.
- `event_ids` tối đa 1000 phần tử.

Phản hồi 200:
```json
{"dry_run": false, "deleted_events": 40, "deleted_sessions": 18, "deleted_alerts": 6,
 "deleted_in_lot": 3, "kept_hold": 1, "freed_bytes": 2048000, "deleted_ids": [12, 13]}
```
`deleted_sessions` đếm mọi phiên bị xóa, trong đó `deleted_in_lot` là số xe còn trong bãi bị gỡ.

Lỗi: 401 `UNAUTHORIZED` (chưa đăng nhập), 422 `INVALID` (không chọn cách xóa, chọn hai cách, khoảng thời gian sai, quá 1000 id). Sau khi xóa thật, server đẩy WS `events_deleted` `{"ids": [...]}`.

### `GET /stats` [ĐỀ XUẤT, v2 chưa định nghĩa]
```json
{"inside_now": 12, "in_today": 40, "out_today": 28, "hold_today": 3, "unreadable_today": 2}
```

## WebSocket `/ws/events`

Thông điệp dạng `{"type": "...", "data": {...}}`: [v2: ba loại đầu]

| `type` | `data` | Khi nào |
|---|---|---|
| `event_created` | Event | Có lượt chụp mới |
| `event_updated` | Event | Lượt `HOLD` được xử lý hoặc hết hạn [ĐỀ XUẤT] |
| `alert` | Alert | Cảnh báo mới hoặc đổi trạng thái |
| `device_status` | Device | Heartbeat đổi trạng thái hoặc mất/có lại kết nối |
| `gate_status` | Gate | Thanh chắn đổi trạng thái (mở, hạ, giữ mở) [ĐỀ XUẤT] |
| `events_deleted` | `{"ids": [int]}` | Admin xóa lịch sử; web bỏ các lượt đó khỏi danh sách và tải lại xe trong bãi, thống kê [ĐỀ XUẤT] |

Hành vi của web: tự kết nối lại (chờ tăng dần, tối đa vài giây). Khi kết nối lại, tải lại `GET /events`, `GET /alerts?status=OPEN` và `GET /gates` để không sót thông điệp trong lúc mất kết nối. Trong lúc mất kết nối, hiện biểu ngữ và khóa nút "Cho qua". [ĐỀ XUẤT]

## Việc cần nhóm xác nhận

1. Cookie phiên hay JWT (v2 để ngỏ).
2. Q3 (`DENY`, TTL), Q4 (nhập tay biển), Q8 (nguồn stream), Q9 (`audit_log`), Q10 (hết hạn `HOLD`).
3. Có thêm `event_updated`, `/users` đầy đủ, `/stats` như trên không.
4. Nếu giữ RFID (D3): thêm `uid` vào Event và Session.
5. Quyền hạn: `staff` có được "Cho qua" không, hay chỉ `admin`? v2 chưa nói, đề xuất cả hai.

## Web public (23/12/2026)

Web public chạy cùng code với `GV_ROLE=cloud`, cùng hợp đồng ở trên, chỉ khác các điểm sau. Cài đặt: `deploy/HUONG_DAN_WEB_PUBLIC.md`.

- `/js/config.js` có thêm `CLOUD: true|false`.
- `GET /link` (đã đăng nhập, có ở cả hai phía): `{"role":"cloud"|"gate","enabled":true,"online":true,"last_sync":"...","pending":0,"approve":true,"error":null,"url":null}`. `pending` = số mục Pi còn chờ gửi; `approve` = cổng cho duyệt từ xa.
- `POST /gate/{gate}/override` trên web public được chuyển về Pi thực hiện; `resolution.operator_id = null`, `operator_name` có đuôi `(từ xa)`. Lỗi nghiệp vụ của Pi trả nguyên vẹn, thêm: 503 `GATE_OFFLINE` (chưa gửi), 504 `GATE_TIMEOUT` (cổng không trả lời), 403 `REMOTE_DISABLED`.
- `manual-open` và `POST /events/delete` trên web public: 403 `GATE_ONLY`.
- WebSocket thêm: `link_status` (dữ liệu như `GET /link`), `resync` (`{}`: hãy tải lại mọi danh sách, dùng sau khi gửi bù).
- Khi cổng mất kết nối quá 40 giây: thiết bị `online=false`, thanh chắn `UNKNOWN`.

**Pi ↔ web public** (`Authorization: Bearer GV_SYNC_TOKEN`, Pi luôn là bên gọi): `POST /sync/media/need`, `PUT /sync/media/{event_id}/{full|plate}.{jpg|svg}` (kèm `X-SHA256`), `POST /sync/push`, `GET /sync/commands` (chờ tối đa 25 giây), `POST /sync/result`; lấy bản sao về: `GET /sync/info`, `GET /sync/export/{events|lot_sessions|alerts|devices}?offset=&limit=`, `GET /sync/media/{event_id}/{tên ảnh}`.
