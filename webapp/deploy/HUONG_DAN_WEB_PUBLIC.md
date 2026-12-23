# Web public: xem và duyệt từ Internet

Server tại cổng (Pi) vẫn chạy y như cũ và vẫn là nơi quyết định. Pi đẩy thêm một bản sao dữ liệu lên một web public
(cùng giao diện) đặt trên máy ảo Oracle Cloud. Ai có **địa chỉ + tài khoản** đều vào được từ bất cứ đâu.

```
ESP32 ──Wi-Fi──▶ Pi 4 (AI, dữ liệu gốc, web nội bộ) ──HTTPS, Pi chủ động gọi ra──▶ Oracle (bản sao, web public) ◀── điện thoại, laptop
                      ◀────────── lệnh "Cho qua" / "Từ chối" ──────────
```

| | Web tại cổng | Web public |
|---|---|---|
| Xem giám sát, lịch sử, ảnh, xe trong bãi, thống kê, tải CSV | Có | Có (phải đăng nhập) |
| Cho qua / Từ chối lượt đang giữ | Có | Có, gửi về Pi thực hiện, ghi tên kèm "(từ xa)" |
| Mở chắn bằng tay, xóa lịch sử, công cụ thử | Có | Không. Xóa ở cổng thì web public tự xóa theo |
| Tài khoản | Của Pi | **Riêng**, admin web public tự tạo cho từng người |
| Mất Internet | Vẫn chạy bình thường | Xem được dữ liệu cũ, không duyệt được; có mạng lại thì Pi tự gửi bù |

## 1. Chuẩn bị (một lần)

1. **Tên miền miễn phí:** vào https://www.duckdns.org, tạo một tên (ví dụ `gatevision-nhom`), điền IP public của máy ảo Oracle.
2. **Mở cổng trên trang Oracle:** Networking > Virtual Cloud Networks > (VCN của máy) > Security Lists > Add Ingress Rules:
   Source `0.0.0.0/0`, TCP, Destination port `80,443`. (iptables bên trong máy ảo thì script ở bước 2 tự mở.)

## 2. Cài trên máy ảo Oracle (Ubuntu)

```bash
git clone -b chot-du-an https://github.com/mkhoi1005/CE410.R11-gatevision-embedded-system.git
cd CE410.R11-gatevision-embedded-system
sudo bash webapp/deploy/cai_dat_oracle.sh TEN-CUA-BAN.duckdns.org
```
Script cài vào `/opt/gatevision`, dữ liệu ở `/var/lib/gatevision`, chạy bằng người dùng riêng, giới hạn 300 MB RAM, không đụng tới
chương trình khác trên máy. Nếu cổng 80/443 đang có chương trình khác dùng thì script dừng lại, không cài gì.

Cuối cùng script in ra **mật khẩu admin lần đầu** và **2 dòng cấu hình cho Pi**. Mở `https://TEN-CUA-BAN.duckdns.org`, đăng nhập,
đổi mật khẩu, rồi vào **Người dùng** tạo tài khoản cho từng người (đừng dùng chung một tài khoản).

Cập nhật bản mới: `git pull` rồi chạy lại đúng lệnh trên (giữ nguyên dữ liệu, tài khoản, mã đồng bộ).

## 3. Bật đẩy dữ liệu trên Pi

Pi đang phát Wi-Fi `GateVision_AP` nên Wi-Fi đó **không có Internet**. Cắm **dây mạng LAN** (hoặc USB Wi-Fi thứ hai) cho Pi,
kiểm tra bằng `ping -c 3 duckdns.org`. Sau đó:

```bash
cd ~/CE410.R11-gatevision-embedded-system/webapp
cp cloud.env.example cloud.env
nano cloud.env          # dán 2 dòng script Oracle đã in ra
bash chay_web.sh
```
Cửa sổ lệnh hiện `[sync] đã nối web public`. Trên web tại cổng, trang **Thiết bị** có thẻ "Web public: Đang đồng bộ".
Chạy thử trên Windows cũng vậy: đặt `cloud.env` cạnh `chay_web.bat`.

**Trước khi dùng thật:** chạy với `GV_DEV=0`, và xóa các lượt xe mẫu/ảnh test ở cổng, nếu không chúng cũng lên web public.

## 4. Pi hỏng: lấy dữ liệu từ web public về Pi mới

Web public luôn giữ một bản sao lượt xe, xe trong bãi, cảnh báo và ảnh. Pi mới (hoặc thẻ nhớ mới) đã cài code và có Internet thì:

```bash
cd ~/CE410.R11-gatevision-embedded-system/webapp
cp cloud.env.example cloud.env && nano cloud.env      # đúng 2 dòng như Pi cũ
python3 khoi_phuc_du_lieu.py --xem                    # xem web public đang có gì
python3 khoi_phuc_du_lieu.py                          # gõ co để lấy về
bash chay_web.sh
```
- Phải tắt server ở cả Pi cũ lẫn Pi mới trước khi chạy. Dữ liệu đang có trên máy được cất vào `server/data/sao_luu/`, không bị xóa.
- Chạy server lên là tiếp tục như cũ: xe gửi từ trước vẫn ra được. **Không dùng `GV_SYNC_TAKEOVER`** trong trường hợp này.
- Không lấy lại được: tài khoản đăng nhập trên Pi (tạo lại) và những lượt xảy ra lúc Pi mất mạng mà chưa kịp gửi.
- Xóa lịch sử ở cổng thì web public cũng xóa theo, nên bản sao này không cứu được dữ liệu bị xóa nhầm.

## 5. Biến cấu hình

| Biến | Ở đâu | Ý nghĩa |
|---|---|---|
| `GV_CLOUD_URL` | Pi (`cloud.env`) | Địa chỉ web public, bắt buộc `https://`. Bỏ trống = không đẩy |
| `GV_SYNC_TOKEN` | cả hai | Mã bí mật chung, ít nhất 32 ký tự |
| `GV_CLOUD_APPROVE` | Pi (`cloud.env`) | `0` = web public chỉ xem. Quyền này do cổng giữ, web public không tự bật lại được |
| `GV_SYNC_TAKEOVER=1` | Pi, đặt trước lệnh, **chạy một lần** | Bắt đầu lại từ dữ liệu của máy này (ví dụ chuyển từ laptop chạy thử sang Pi). Bản sao cũ được cất vào `/var/lib/gatevision/luu_tru/` trên Oracle |
| `GV_ROLE=cloud` | Oracle (script tự đặt) | Chạy như web public |

## 6. Khi có lỗi

| Hiện tượng | Cách xử lý |
|---|---|
| Không mở được `https://...` | Security List đã mở 80/443 chưa; tên miền đúng IP chưa; `journalctl -u caddy -n 50` |
| `Mã đồng bộ không đúng` | `GV_SYNC_TOKEN` hai bên khác nhau. Xem trên Oracle: `sudo cat /etc/gatevision/cloud.env` |
| `đang nhận dữ liệu từ một máy cổng khác` | Có máy khác (ví dụ laptop chạy thử) đã nối trước. Pi mới thay Pi hỏng: xem mục 4. Muốn bỏ dữ liệu cũ, bắt đầu lại: `GV_SYNC_TAKEOVER=1` một lần |
| Web public báo "Cổng đang mất kết nối" | Pi tắt hoặc mất Internet. Duyệt tại cổng; có mạng lại thì tự gửi bù |
| Lộ mã đồng bộ | Sửa mã mới trong `/etc/gatevision/cloud.env` và `cloud.env` trên Pi, rồi `sudo systemctl restart gatevision-web` và chạy lại Pi |
| Quên mật khẩu admin web public | `sudo systemctl stop gatevision-web`, chuyển `/var/lib/gatevision` đi chỗ khác, chạy lại script: tạo admin mới, Pi tự gửi lại toàn bộ dữ liệu (phải tạo lại các tài khoản) |

Gỡ bỏ: `sudo systemctl disable --now gatevision-web`, rồi xóa khối tên miền trong `/etc/caddy/Caddyfile`.

## 7. An toàn dữ liệu

- `GV_SYNC_TOKEN` đọc và ghi được toàn bộ dữ liệu xe trên web public. Chỉ đưa cho người giữ Pi.
- Biển số và ảnh xe là dữ liệu của người khác. Web public bắt buộc đăng nhập, chặn công cụ tìm kiếm, cookie chỉ gửi qua HTTPS,
  sai mật khẩu 5 lần thì khóa 5 phút theo IP. Hết đồ án thì gỡ web và xóa `/var/lib/gatevision`.
- Người duyệt từ xa chỉ thấy ảnh, không thấy xe thật. Pi luôn kiểm tra lại (còn hạn, chưa ai xử lý) trước khi thực hiện.
  Mất liên lạc giữa chừng thì lượt đó vẫn giữ, không tự cho qua.
