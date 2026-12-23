# Web GATE VISION: chức năng hiện có và cách kiểm chứng

Cập nhật: 15/12/2026 (bản 5: chạy với AI thật trên nhánh `dev` của Khôi, nhập tay được biển xe máy điện có chữ Đ, ô camera hiện ảnh thật của lượt gần nhất; bản 4: ghép lớp biên `server/edge`, thanh chắn trên web, mở chắn bằng tay, cảnh báo C2). Phạm vi: phần web (giao diện người trực) và server FastAPI phục vụ web. Lớp biên trên Pi (nhận ảnh ESP32, AI, servo) có tài liệu riêng `server/edge/README_EDGE.md`; kết quả kiểm thử AI ở `tests_web_ai/results/BAO_CAO_TEST_WEB_AI.md`.

## 1. Đã làm được

**Giao diện (thư mục `web/`)**
- Đăng nhập, đăng xuất, đổi mật khẩu bắt buộc ở lần đầu (tài khoản `must_change_password`).
- Giám sát: hai màn hình camera (A = VÀO, B = RA), bàn xử lý lượt đang giữ (HOLD), hàng chờ khi có nhiều lượt giữ, nhật ký lượt gần nhất. Cập nhật tức thời qua WebSocket.
- Xử lý lượt giữ: Cho qua / Từ chối, có hộp xác nhận. Cổng VÀO không đọc được biển: nhập tay biển (có thể để trống thì tạo phiên `UNKNOWN-<id>`). Cổng RA biển gần giống hoặc không khớp: chọn xe trong bãi để đóng phiên.
- Lượt giữ có hạn (mặc định 120 giây). Hết hạn thì chuyển `EXPIRED`, cổng không tự mở.
- Chính sách lỗi (nhóm chốt 01/12/2026): lỗi **nhận dạng** thì chắn giữ hạ, người trực kiểm tra rồi "Cho qua" hoặc "Mở chắn bằng tay"; lỗi **hạ tầng** (mất điện, mất mạng, chương trình dừng) thì chắn mở để xe không kẹt (lớp biên lo).
- Thanh chắn: mỗi ô camera và trang Thiết bị hiện trạng thái thanh chắn (Đã hạ / Đang mở, chờ xe qua / Giữ mở / Không rõ), cập nhật tức thời qua WebSocket `gate_status`.
- Mở chắn bằng tay: nút ở mỗi ô camera (chỉ bấm được khi chắn đã hạ và đang kết nối trực tiếp). Bắt buộc chọn hoặc ghi lý do; cổng VÀO nhập biển (để trống thì ghi `UNKNOWN`), cổng RA chọn xe đang ra; lý do "Thử thanh chắn" hoặc "Xe ưu tiên" không ghi xe vào/ra bãi. Lượt ghi lại thành vé có con dấu MỞ TAY, lọc được trong Lịch sử ("Mở chắn bằng tay").
- Cảnh báo kẹt chắn: cảm biến C2 không báo xe qua sau 20 giây thì chắn giữ mở và trang Giám sát hiện khung "Kẹt chắn!" đỏ trên cùng (kèm âm báo nếu bật). Khung tự tắt khi chắn hạ.
- Biển số hiển thị đúng định dạng module AI trả (`59-P1 664.80`, hai dòng trên biển lớn); biển nhập tay được chuẩn hóa về cùng dạng. Nhập tay được cả biển xe máy điện `29-MĐ1 000.20` (dòng trên 3 ký tự, chữ Đ); AI chưa đọc được chữ Đ nên các xe này luôn bị giữ lại chờ người trực nhập. Gõ có dấu cách giữa hai dòng thì giữ đúng chỗ tách; gõ liền (`29md100020`) thì tự tách.
- Ô camera: có luồng trực tiếp (`stream_url`) thì hiện nhãn "Trực tiếp"; firmware hiện chưa phát luồng nên ô hiện **ảnh thật của lượt gần nhất** kèm giờ chụp ("Ảnh lượt gần nhất · hh:mm:ss"); ảnh giả của chế độ thử ghi "Hình mẫu (giả lập)". Camera mất heartbeat thì báo "Mất kết nối camera"; còn kết nối mà chưa có lượt nào thì báo "Camera đang chờ xe, chưa có ảnh".
- Lịch sử: lọc theo biển, cổng, trạng thái, khoảng thời gian; phân trang "Tải thêm"; bấm dòng (hoặc Enter) xem chi tiết kèm ảnh. Nút "Tải CSV (theo bộ lọc)" xuất bảng ra file mở được bằng Excel (UTF-8 có BOM, tối đa 5000 dòng mỗi lần).
- Xóa lịch sử (admin và nhân viên trực đều dùng được, kiểu "Xóa dữ liệu duyệt web" của Chrome/Cốc Cốc/Edge): nút "Xóa lịch sử…" chọn khoảng thời gian (1 giờ qua, 24 giờ qua, 7 ngày qua, 4 tuần qua, Từ trước đến nay); hoặc tích chọn từng dòng rồi bấm "Xóa"; hoặc "Xóa lượt này" trong chi tiết. Trước khi xóa hộp thoại báo trước số lượt, phiên, cảnh báo và dung lượng ảnh sẽ xóa. Xóa cả lượt xe vào lẫn xe đã ra; xe còn trong bãi bị xóa lượt vào thì cũng bị gỡ khỏi "Xe trong bãi" (hộp thoại báo đỏ trước), khi ra cổng RA giữ chắn hạ để người trực mở tay. Chỉ **giữ lại** lượt đang chờ duyệt (HOLD) ở bàn xử lý; không xóa cảnh báo thiết bị đang mở. Ảnh không còn dùng bị xóa khỏi ổ. Màn hình của người trực khác cập nhật ngay (WebSocket `events_deleted`). Không khôi phục được, nên tải CSV trước nếu cần.
- Xe trong bãi, Thiết bị (trạng thái, IP, RSSI, uptime), Thống kê trong ngày, Hồ sơ cá nhân, Quản lý người dùng (chỉ admin).
- Mất kết nối trực tiếp: hiện biểu ngữ, khóa nút "Cho qua", tự kết nối lại rồi tải lại dữ liệu để không sót.
- Dùng được trên điện thoại và máy tính bảng (đã kiểm tra ở 390 px và 768 px, không tràn ngang). Từ 760 px trở xuống, Lịch sử hiện dạng danh sách vé (bấm vé để xem chi tiết); bảng Xe trong bãi dưới 560 px chỉ hiện 4 cột chính.
- Phím Esc đóng hộp thoại, focus chuyển vào hộp thoại khi mở và trả về nút cũ khi đóng.
- Giao diện v3 "vé gửi xe" (23/11/2026): nền kem, viền mực, bóng đổ cứng; mỗi lượt xe là một tấm vé có cuống A/B, số vé, thẻ biển số và con dấu (ĐÃ VÀO, ĐÃ RA, CHỜ DUYỆT, TỪ CHỐI, HẾT HẠN); lượt cần duyệt hiện khung hồng "Ê khoan!"; Lịch sử chuyển sang danh sách vé khi màn hình dưới 760 px. Font duy nhất: Mali (OFL, chép sẵn). Chi tiết trong `DESIGN.md`.

**Server (thư mục `server/`)**
- Đăng nhập cookie `gv_session` (HttpOnly, SameSite=Lax), băm mật khẩu scrypt, chặn thử mật khẩu (5 lần sai trong 5 phút thì 429).
- Đủ endpoint theo `web/API_CONTRACT_WEB.md`, WebSocket `/ws/events` có kiểm tra Origin, `/media` cần đăng nhập và chặn path traversal.
- Vòng kiểm tra hết hạn HOLD, giám sát thiết bị (30 giây không heartbeat thì báo `DEVICE_OFFLINE`).
- Công cụ thử `POST /dev/sim/{kind}` chỉ tồn tại khi `GV_DEV=1`. Ở chế độ này mỗi lần khởi động server coi hai camera giả lập là đang hoạt động (không có ESP32 thật). Chạy thật thì camera chỉ "online" khi có heartbeat, đúng yêu cầu.
- Lớp biên `server/edge` (Khoa) đã ghép vào nhánh `web-interface` và bật cùng server (`GV_EDGE_AUTOSTART=1` mặc định): thanh chắn về vị trí hạ lúc khởi động, nút "Cho qua" và "Mở chắn bằng tay" mở chắn thật. Ở chế độ thử dùng servo giả lập (in ra cửa sổ lệnh) và giả lập cảm biến C2 báo xe qua sau 3 giây (`GV_DEV_C2_DELAY_S`). Máy không có model AI thì chỉ ghi "LỖI nạp model" ở cửa sổ lệnh, web vẫn chạy.
- 51 bài kiểm thử tự động: 31 bài web/server (`server/tests/test_api.py`) + 14 bài thanh chắn theo làn của Đức (`server/tests/test_barrier_lane.py`) + 6 bài thu nhỏ khung dò biển của Khôi (`server/tests/test_zoom_out.py`); bộ tự kiểm tra lớp biên `server/edge/tools/smoke_edge.py` (18 nhóm); bộ 76 kịch bản Web + AI thật của Khôi (`python -u -m server.edge.tools.test_web_cases --start-server`, kết quả 15/12/2026: 70 đạt, 6 giữ an toàn, 0 lỗi).

## 2. Cách chạy

Windows (PowerShell, dùng `py`):
```powershell
py -m pip install -r server\requirements.txt
$env:GV_DEV="1"
py -m uvicorn server.main:app --port 8000
```
Hoặc bấm đúp `chay_web.bat`. Linux/Mac: `chay_web.sh`. Mở http://localhost:8000.

Cho máy khác trong mạng LAN (điện thoại, máy khác): bấm đúp `chay_web_LAN.bat` (hiện địa chỉ IPv4), hoặc `HOST=0.0.0.0 bash chay_web.sh`; trên máy kia mở `http://<IPv4>:8000`. Windows có thể hỏi Firewall: cho phép mạng riêng. Chỉ dùng trong mạng riêng (HTTP không mã hóa).

Tài khoản chế độ thử: người trực `truc1` / `truc1234`; quản trị `admin` / `admin123` (bị buộc đổi mật khẩu ngay lần đầu).

Chạy không cần server (dữ liệu giả trong trình duyệt): `cd web` rồi `py -m http.server 8080`, mở http://localhost:8080. Hai chế độ cho cùng kết quả ở mọi kịch bản dưới đây.

Chạy tự động: `py -m pytest server/tests -q` (cần `pip install pytest httpx`).

## 3. Kiểm chứng bằng tay (dùng mục "Công cụ thử" ở trang Giám sát)

Mở "Công cụ thử" rồi làm lần lượt. Mỗi dòng: thao tác, kết quả mong đợi.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 1 | Đăng nhập sai mật khẩu | Báo lỗi tiếng Việt, không vào được. Sai 5 lần liên tiếp thì báo thử lại sau |
| 2 | Đăng nhập `admin` / `admin123` | Bị chuyển sang trang đổi mật khẩu, chưa vào được trang khác cho đến khi đổi |
| 3 | "Xe vào hợp lệ" | Lượt mới ở nhật ký, trạng thái "Hợp lệ, đã mở cổng"; trang "Xe trong bãi" thêm 1 xe |
| 4 | "Xe ra khớp" | Lượt RA hợp lệ; xe đó rời trang "Xe trong bãi" |
| 5 | "Biển trùng lúc vào" | Cổng giữ, có cảnh báo; bấm Từ chối: lượt ghi "Từ chối bởi <tên bạn>", không thêm xe vào bãi |
| 6 | "Vào, không đọc được" rồi Cho qua, để trống biển | Mở cổng, bãi có phiên biển `UNKNOWN-<số>` được đánh dấu cần xử lý |
| 7 | Như 6 nhưng nhập `59x1 12345` | Phiên mang biển `59-X1 123.45` (đã chuẩn hóa). Nhập biển sai định dạng thì báo lỗi, không mở. Nhập biển đang có trong bãi thì báo trùng |
| 8 | "Ra, biển gần giống" | Bắt buộc chọn xe trong danh sách mới được Cho qua; chọn xong thì phiên đó đóng |
| 9 | "Ra, không khớp" | Cổng giữ; Cho qua mà không chọn phiên thì mở cổng nhưng không đóng phiên nào; Từ chối thì giữ nguyên |
| 10 | "Ra, không đọc được" | Giữ cổng, chọn phiên tùy chọn |
| 11 | "3 lượt giữ cùng lúc" | Có hàng chờ, số lượt đang giữ hiện cạnh mục Giám sát; xử lý từng lượt, lượt tiếp theo lên bàn xử lý |
| 12 | "Lượt giữ chỉ 15 giây", đợi hơn 15 giây | Lượt chuyển "Hết hạn", nút bị khóa, cổng không mở; lịch sử ghi hết hạn |
| 13 | "Camera A ngắt/nối" | Màn hình A hiện "Mất kết nối", có cảnh báo thiết bị; nối lại thì cảnh báo tự đóng |
| 14 | "Camera B ngắt/nối" | Tương tự cho B |
| 15 | "Ngắt/nối kết nối trực tiếp" | Hiện biểu ngữ mất kết nối, nút "Cho qua" bị khóa; nối lại thì tự mở khóa |
| 16 | "Thêm 30 xe vào + ra", sang Lịch sử | 20 dòng đầu, có nút "Tải thêm"; bấm thì thêm dòng. Số xe trong bãi không đổi |
| 17 | Lịch sử: lọc theo biển, cổng, trạng thái | Danh sách lọc đúng; "Xóa lọc" trả lại đầy đủ |
| 18 | Bấm một dòng (hoặc Tab tới dòng rồi Enter) | Hộp chi tiết có ảnh; Esc đóng, focus về dòng cũ |
| 19 | Mở hộp Cho qua rồi Esc | Hộp đóng, không mở cổng |
| 20 | Đăng nhập `truc1`, vào "Người dùng" bằng địa chỉ `#users` | Bị đưa về trang Giám sát; mục "Người dùng" không hiện với người trực (server cũng trả 403 nếu gọi API trực tiếp) |
| 21 | "Xóa lượt xe, nạp lại dữ liệu mẫu" | Trở về dữ liệu ban đầu, vẫn đăng nhập |
| 22 | Lịch sử: bấm "Tải CSV (theo bộ lọc)" (sau "Thêm 30 xe vào + ra") | Tải file `.csv`; mở bằng Excel thấy đủ dòng, tiếng Việt đúng. Lọc cổng A rồi tải lại thì file chỉ có các dòng "A vào" |
| 23 | Mở web bằng điện thoại cùng Wi-Fi qua `chay_web_LAN.bat` | Đăng nhập được; bấm "Xe vào hợp lệ" trên máy tính thì điện thoại thấy lượt mới ngay (WebSocket qua IP) |
| 24 | Thu hẹp cửa sổ trình duyệt xuống khoảng 390 px (hoặc dùng điện thoại) | Không có thanh cuộn ngang; bảng Lịch sử còn cột Thời gian, Cổng, Biển số, Trạng thái; bộ lọc xếp 2 cột; hộp thoại xử lý vẫn đủ nút |
| 25 | Trang Giám sát khi có lượt giữ ("Ra, biển gần giống") | Bàn xử lý khung hồng "Ê khoan!"; biển lớn hai dòng dạng `59-PI` / `664.80` (sai ở ký tự thứ 4, đúng kiểu nhầm của AI); gợi ý biển giống trong bong bóng thoại |
| 26 | "Xe vào hợp lệ", nhìn ô Cổng A | Thanh chắn: "Đang mở, chờ xe qua" (vàng), khoảng 3 giây sau về "Đã hạ" (xanh) |
| 27 | Ô Cổng A > "Mở chắn bằng tay": bấm "Mở chắn" mà chọn "Lý do khác" và để trống | Báo "Hãy ghi lý do", chắn không mở |
| 28 | Như 27 nhưng chọn "Lượt giữ đã hết hạn…", nhập biển `59a1 22222` | Chắn mở rồi tự hạ; sổ trực thêm vé con dấu MỞ TAY; Xe trong bãi có `59-A1 222.22` (vé "Mở tay", không ảnh); Lịch sử lọc "Mở chắn bằng tay" thấy lượt này, chi tiết ghi người mở và lý do |
| 29 | Trong lúc chắn đang mở, bấm lại "Mở chắn bằng tay" | Nút bị khóa (server cũng trả 409 `BARRIER_NOT_CLOSED`) |
| 30 | Cổng B > "Mở chắn bằng tay", lý do "Thử thanh chắn, không có xe" | Không có ô biển/xe; mở xong số xe trong bãi không đổi |
| 31 | "Xe vào nhưng C2 không báo", đợi hơn 20 giây | Thanh chắn A: "Giữ mở" (đỏ); khung "Kẹt chắn!" đỏ trên cùng trang; nút mở tay cổng A bị khóa |
| 32 | Sau 31, bấm "C2 cổng A báo xe đã qua" | Chắn A về "Đã hạ", khung "Kẹt chắn!" tự tắt |
| 33 | Vào Thiết bị | Mỗi thẻ camera có dòng "Thanh chắn: … · kiểu servo hai chiều" |
| 34 | "Vào, không đọc được" > Cho qua, nhập `29-mđ1 000.20` | Cho qua được; vé và Xe trong bãi hiện `29-MĐ1 000.20` (hai dòng `29-MĐ1` / `000.20` trên biển lớn). Nhập `29md100020` cũng ra cùng kết quả |
| 35 | Chạy thật với AI (cần thư viện ở `requirements-pi.txt`/`requirements-dev.txt`), cho camera gửi một ảnh xe | Ô camera hiện ảnh thật, nhãn "Ảnh lượt gần nhất · <giờ>", ô biển có khung xanh quanh biển |
| 36 | Rút điện ESP32 (hoặc chờ hơn 30 giây không heartbeat) | Ô camera: "Mất kết nối camera"; cắm lại: hết báo |
| 37 | Đăng nhập tài khoản nhân viên (staff), vào Lịch sử | Có nút "Xóa lịch sử…" và ô tích như admin; xóa được |
| 38 | Lịch sử > tích 2 dòng đã xong | Thanh vàng "Đã chọn 2 lượt"; bấm "Xóa" thì hộp thoại báo trước "Sẽ xóa 2 lượt xe…"; bấm "Xóa dữ liệu": hai dòng biến mất, có thông báo số lượt đã xóa |
| 39 | "Công cụ thử" > "Vào, không đọc được" (để lượt đang chờ), rồi Lịch sử > "Xóa lịch sử…" > "Từ trước đến nay" | Hộp thoại báo đỏ "N xe đang trong bãi sẽ bị gỡ…" và "Giữ lại 1 lượt đang chờ duyệt"; sau khi xóa, Lịch sử chỉ còn lượt chờ, bàn xử lý vẫn còn lượt đó, Xe trong bãi trống |
| 42 | Sau bước 39, cho một xe đã gửi trước khi xóa đi ra (chạy thật, hoặc gửi ảnh xe đó bằng `sim_node`) | Cổng RA không tìm thấy phiên: lượt bị giữ chờ duyệt, chắn không tự mở |
| 40 | Mở hai cửa sổ (admin và staff), một bên xóa vài lượt | Cửa sổ kia tự bỏ các lượt đó khỏi sổ trực/Lịch sử, không cần tải lại |
| 41 | Mở chi tiết một lượt > "Xóa lượt này" | Hộp thoại xác nhận; xóa xong chi tiết đóng lại |

Lưu ý: trong trang xem trước (artifact) nút "Tải CSV" không tải được vì khung xem trước chặn tải xuống; hãy thử CSV khi chạy server trên máy bạn.

Kiểm chứng riêng cho chế độ server thật:
- Mở http://localhost:8000/media/idle.svg khi chưa đăng nhập: bị từ chối. Đăng nhập rồi mở: thấy ảnh.
- Dừng server khi đang mở web: biểu ngữ mất kết nối hiện ra; chạy lại server: web tự nối lại.
- Chạy không đặt `GV_DEV`: không có "Công cụ thử", mật khẩu admin ngẫu nhiên in ra một lần ở cửa sổ lệnh.

### Kiểm tra nhanh giao diện v3 (bằng mắt)
1. Mở trang Giám sát, bấm "Công cụ thử" > "Vào, không đọc được": khung hồng có băng keo, bong bóng "Ê khoan!", biển nghiêng, đồng hồ đỏ, hai nút lớn. Bấm "Từ chối" rồi xác nhận: sổ trực thêm một vé có con dấu TỪ CHỐI.
2. Bấm "Xe vào hợp lệ" / "Xe ra khớp": vé mới có cuống xanh A "Vào" hoặc cuống vàng B "Ra", con dấu ĐÃ VÀO / ĐÃ RA.
3. Vào Lịch sử rồi thu hẹp cửa sổ dưới 760 px: bảng biến thành danh sách vé; bấm một vé mở chi tiết có số vé và con dấu.
4. Vào Xe trong bãi: mỗi xe là một vé "Phiên #000x" có con dấu ĐANG GỬI; xe nhập tay không biển (biển chưa xác nhận) có dấu đỏ CHƯA XÁC NHẬN. Gõ biển vào ô tìm thì chỉ còn vé khớp.
5. Vào Thiết bị và Thống kê: thẻ camera A xanh nhạt / B vàng; ô "Trong bãi lúc này" số to màu đỏ.

## 4. Đối chiếu với kiểm thử tự động

| Nội dung | Hàm kiểm thử |
|---|---|
| Đăng nhập, cookie, chặn thử mật khẩu, đổi mật khẩu bắt buộc | `test_auth_required_and_login`, `test_cookie_flags`, `test_rate_limit`, `test_forced_password_change` |
| Phân quyền người dùng | `test_users_admin_only` |
| Lọc, phân trang lịch sử | `test_events_seed_filters_pagination` |
| Xe vào/ra, mở và đóng phiên | `test_in_ok_opens_session_and_out_closes` |
| Nhập tay biển, phiên `UNKNOWN` | `test_unreadable_in_manual_plate`, `test_unreadable_in_without_plate_flagged` |
| Biển trùng, Từ chối | `test_duplicate_and_deny` |
| Biển gần giống phải chọn phiên | `test_fuzzy_requires_choice` |
| Sai cổng, lượt không tồn tại | `test_wrong_gate_and_unknown_event` |
| Hết hạn HOLD, cổng không tự mở | `test_expired_hold_fail_safe`, `test_expire_task_marks_short_hold` |
| Cảnh báo, thiết bị, thống kê | `test_alerts_devices_stats` |
| Ảnh cần đăng nhập, path traversal | `test_media_auth_and_traversal` |
| WebSocket, Origin lạ | `test_websocket_events`, `test_websocket_rejects_foreign_origin` |
| Đường dẫn API lạ, web phục vụ cấu hình server, bản chạy thật không có công cụ thử | `test_unknown_api_path_json`, `test_web_served_with_server_config`, `test_no_dev_tools_in_production` |
| Các kịch bản mới (giữ ngắn, nhiều lượt, camera A, 30 xe, đặt lại) | `test_dev_scenarios_new` |
| Định dạng biển theo AI, lọc biển dạng cũ vẫn tìm được | `test_plate_format_ai_style` |
| Trạng thái thanh chắn, mở tay (lý do, biển, đóng phiên, không ghi xe, chắn đang mở) | `test_gates_and_manual_open` |
| C2 quá hạn: giữ mở, cảnh báo, C2 báo muộn thì hạ và đóng cảnh báo | `test_c2_timeout_alert_and_late_c2` |
| "Cho qua" mở chắn thật, "Từ chối" không đụng chắn | `test_override_pass_opens_barrier` |
| Lớp biên không chạy: từ chối mở tay, không ghi lượt | `test_manual_open_refused_without_edge` |
| Biển xe máy điện có chữ Đ: nhập tay vào, chọn phiên khi ra | `test_plate_electric_bike_manual_entry` |
| Xóa lịch sử: nhân viên trực cũng gọi được, kiểm tra tham số, xem trước khớp kết quả, giữ HOLD, xóa cả lượt vào và phiên xe trong bãi, xóa ảnh không còn dùng | `test_delete_history_rules` |
| Xóa lịch sử theo khoảng thời gian | `test_delete_history_by_time_range` |
| Thanh chắn theo làn (Đức) | `server/tests/test_barrier_lane.py` |
| 30 xe ảnh thật, 16 kịch bản nghiệp vụ với AI (Khôi) | `server/edge/tools/test_web_cases.py` |

## 5. Giới hạn đã biết

- Kịch bản "Công cụ thử" dùng ảnh giả (SVG); ảnh gửi qua `/esp32/capture` (ESP32 thật hoặc `sim_node`) là ảnh thật. Lượt mở tay không có ảnh.
- Chưa có luồng video trực tiếp (Q8): ô camera chỉ hiện ảnh của lượt gần nhất.
- AI chưa đọc được chữ Đ (biển xe máy điện): luôn giữ lại chờ người trực, không mở nhầm.
- Chưa thử trên Raspberry Pi 4 (chỉ chạy trên máy dev). Đã thử truy cập qua IP LAN trên máy dev (đăng nhập, WebSocket, từ chối Origin lạ đều đúng), chưa thử trên điện thoại thật.
- Kiểm tra màn hình nhỏ chỉ bằng trình duyệt giả lập kích thước (390 px, 768 px), chưa thử trên thiết bị thật.
- Xóa lịch sử không khôi phục được và chưa có thùng rác. Cần sao lưu trước khi xóa thì dùng công cụ dòng lệnh `xoa_du_lieu.py` của Khôi (có sao lưu DB).
- Sao lưu: tắt server rồi chép thư mục `data/` (xem `server/README_SERVER.md`); chưa có nút sao lưu trong web.
- Lệnh Cho qua không tự thử lại khi mất mạng, cố ý để người trực quyết định.

## 6. Chưa làm (chờ nhóm quyết)

- Endpoint ESP32 → server đã có ở lớp biên (`/esp32/capture`, `/event`, `/heartbeat`, `/command`, `/status`) kèm giả lập `sim_node`. Firmware node_b hiện gửi khác đường dẫn và header (`/api/v1/capture`, `X-Device-Key`, `node_b_out`): Phúc đang hỏi nhóm bên nào sửa.
- Nguồn luồng video (Q8): ESP32 trực tiếp hay qua Pi. Web đã đọc `stream_url` từ API nên đổi nguồn không phải sửa web; hiện chưa thiết bị nào gửi `stream_url`.
- Firmware cổng ra: `firmware_node_b` (17/11) còn gửi theo giao thức cũ; firmware cổng vào (`firmware_node_a_in`) đã khớp lớp biên.
- Q3, Q4, Q5, Q9, Q10 trong `00_PROJECT_STATE.md`: web đang theo đề xuất trong hợp đồng, nếu nhóm đổi thì sửa hợp đồng trước.

## Web public (23/12/2026)

Cùng giao diện, đặt trên Internet, bắt buộc đăng nhập, duyệt được từ xa. Cài đặt: `deploy/HUONG_DAN_WEB_PUBLIC.md`. Kiểm thử tự động: `server/tests/test_cloud_sync.py` (12 bài, chạy hai server thật nối với nhau). Kiểm tra bằng tay sau khi cài:

| # | Làm | Kết quả mong đợi |
|---|---|---|
| P1 | Mở địa chỉ public bằng điện thoại dùng 4G, chưa đăng nhập | Chỉ thấy trang đăng nhập |
| P2 | Cho một xe vào ở cổng | Web public hiện lượt đó kèm ảnh sau vài giây |
| P3 | Tạo lượt không đọc được biển, bấm "Cho qua" trên web public | Cả hai web hiện "Cho qua bởi ... (từ xa)" |
| P4 | Rút dây Internet của Pi, chờ 1 phút | Web public báo "Cổng đang mất kết nối", nút duyệt khóa; web tại cổng vẫn chạy |
| P5 | Cho 2 xe vào lúc đang mất mạng, rồi cắm lại | Web public tự có thêm 2 lượt đó |
| P6 | Xóa một lượt ở web tại cổng | Web public mất lượt đó |
| P7 | Tắt server ở cổng, đợi 1 phút, chạy `python3 khoi_phuc_du_lieu.py` trên máy khác có cùng `cloud.env`, rồi bật server | Máy đó có đủ lượt xe, xe trong bãi và ảnh; web public nối lại được |
