# Module Logic Xử Lý Tín Hiệu C1/C2 (`c1_c2_module`)

Module C++ độc lập dùng để lọc tín hiệu cảm biến, quản lý máy trạng thái theo mốc thời gian (`uint32_t`, tương thích `millis()`) và hạn chế các trường hợp gây nhân đôi hoặc thiếu phiên khi kiểm thử/đối chiếu luồng xe qua cổng.

## 1. Cấu trúc file

- `c1_c2_logic.h`: Khai báo trạng thái (`C1ZoneState`, `PassageState`), cấu hình `LaneConfig`, cấu trúc sự kiện/kết quả (`C1TriggerEvent`, `C2Result`) và lớp `LaneTracker`.
- `c1_c2_logic.cpp`: Triển khai máy trạng thái C1/C2, cơ chế vùng trễ (`enter_cm` / `exit_cm`), chống dội (`detect_stable_ms`), thời gian xác nhận rời vùng (`clear_hold_ms`) và chống trùng lặp `request_id`.
- `test_c1_c2.cpp`: Chương trình kiểm thử cục bộ minh họa các ca: xe dừng trước C1, xe đi lùi/nhấp nháy quanh vùng trễ và hai xe nối đuôi sát nhau.

## 2. Cơ chế xử lý chính

- **Không chặn luồng (`non-blocking`):** Nhận trực tiếp mốc thời gian `now_ms` (`uint32_t`) thay vì dùng `delay()`, giúp dễ chạy cả trên môi trường mô phỏng lẫn mã nguồn C/C++ của nút thiết bị.
- **Chống nhân đôi khi xe đi lùi hoặc dừng:** Sau khi phát 1 sự kiện C1 hợp lệ (`TRIGGERED`), tín hiệu nhấp nháy trong vùng trễ hoặc trạng thái dừng yên sẽ không sinh thêm `request_id` mới; chỉ mở khóa đón lượt kế tiếp sau khi rời vùng và giữ trạng thái trống đủ `clear_hold_ms`.
- **Tách biệt C1 và C2:** `stepC1Distance()` / `stepC1Digital()` quản lý kích hoạt lượt; `onC2Passed()` xác nhận lượt đang chờ (`AWAITING_C2`) mà không tạo phiên mới.
- **Khớp phiên & chống lặp:** Module sinh `request_id` theo từng lượt C1 hợp lệ và hỗ trợ `registerExternalRequest()` để đối chiếu trùng lặp. Việc tạo/khớp phiên thực tế trên hệ thống vẫn do tầng server/xử lý phiên đảm nhiệm khi đồng bộ `request_id` và trạng thái.

## 3. Lưu ý tham số và phạm vi

- Các giá trị trong `LaneConfig` (`enter_cm = 40.0f`, `exit_cm = 50.0f`, `detect_stable_ms = 250`, `clear_hold_ms = 350`, `dedup_window_ms = 5000`) hiện là **giá trị mặc định giả lập** để kiểm thử độc lập, cần đối chiếu và cập nhật theo thông số phần cứng/cấu hình thực tế của từng làn trước khi ghép nối.
- Module không chỉnh sửa trực tiếp các file lõi hiện có của hệ thống.

## 4. Cách biên dịch và chạy thử cục bộ

Chạy trên terminal tại thư mục chứa các file (yêu cầu trình biên dịch hỗ trợ C++17 như `g++`):

```bash
g++ -std=c++17 -Wall -Wextra c1_c2_logic.cpp test_c1_c2.cpp -o test_c1_c2
./test_c1_c2
```

Trên Windows (MinGW / PowerShell):

```powershell
g++ -std=c++17 -Wall -Wextra c1_c2_logic.cpp test_c1_c2.cpp -o test_c1_c2.exe
.\test_c1_c2.exe
```

Kết quả mong đợi khi chạy thành công: chương trình vượt qua các `assert` trong `test_c1_c2.cpp` và in ra dòng trạng thái `OK - emitted=2, ...`.