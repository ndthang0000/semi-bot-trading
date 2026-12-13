# Phase 7 — Vận hành báo cáo theo phiên trên DEV

## Lịch đang cài

Task Windows **SemiBotTrading-Analyst-DEV** chạy bằng tài khoản Windows đang đăng nhập, quyền Limited. Không cần Dashboard mở để kiểm tra lịch. Máy cần thức, Windows còn đăng nhập, dữ liệu nến và phiên đăng nhập Codex CLI còn hiệu lực. Không dùng API key, Telegram, MT5 execution hoặc tài khoản giao dịch. Không sửa task sync, Demo hay LIVE.

Mỗi 5 phút, task chạy từ thư mục checkout có hậu tố -dev bằng pythonw của .venv. Lịch bắt đầu vào phút 03, 08, 13… để chờ nến đồng bộ. Mốc dưới đây là thời điểm đến hạn. Báo cáo có thêm độ trễ của kiểm tra, dữ liệu và Codex.

| Phiên | Múi giờ và mốc | Giờ Việt Nam ngày 14/12/2026 |
|---|---|---|
| Á | Asia/Ho_Chi_Minh 07:00 | 07:00 |
| London | Europe/London 07:30 | 14:30 |
| New York | America/New_York 07:30 | 19:30 |

Mốc London và New York tự thay đổi theo DST của từng nước. Chỉnh giờ, ngày nghỉ và các phiên đóng riêng trong [config](../../config/market-analyst.toml). Ngày tính theo địa phương của phiên. Hai ngày nghỉ mặc định 01/01 và 25/12 là quy ước bảo thủ, không phải lịch nghỉ chính thức đầy đủ của broker. Bổ sung thông báo nghỉ của broker vào closed_dates hoặc closed_slots. Ngoài các mốc khai báo, hệ thống kiểm tra giờ vàng theo New York và nến thực có trên mt5:XAUUSDm. XAUUSDc chỉ dùng thủ công.

## Xem trạng thái

Mở [DEV](http://127.0.0.1:5174/) → AI Analyst → XAUUSDm → Hiện tại. Mở dòng số lượt để xem lần kiểm tra, phiên gần nhất, lý do, lần thành công và độ trễ từ nến đến công bố. Nếu quá 11 phút không thấy kiểm tra, kiểm tra Windows Task Scheduler. API GET /api/market-analyst/health dùng Bearer token như các API khác. Khi chưa có AI mới, bản đồ **Chỉ Python** chứa các mức và lý do do Python tính từ snapshot hợp lệ. Bản đồ không tạo kịch bản AI hoặc ghi Line. Báo cáo AI cũ giữ giờ gốc. Nếu dữ liệu đầu vào bị chặn, không tạo bản đồ.

Các lệnh PowerShell sau chạy tại thư mục gốc DEV.

```powershell
$name = "SemiBotTrading-Analyst-DEV"
whoami
(Get-ScheduledTask -TaskName $name).Principal
Get-ScheduledTaskInfo -TaskName $name
Get-Content var/market-analyst-scheduler.json
Get-Content var/candle-sync-status.json -First 12
.\.venv\Scripts\python.exe -m semi_bot_trading.market_analyst.schedule --dry-run
```

Dry-run đọc nến, kiểm tra codex login status và lịch, không gọi model hoặc ghi lượt. fresh_close có thể null vào cuối tuần. Thử chính xác môi trường nền bằng lệnh dưới. Lệnh tạo task Probe riêng, kiểm tra đăng nhập rồi gỡ Probe. Có thể chạy từ PowerShell sau khi đóng Codex Desktop.

```powershell
.\scripts\install-analyst-dev.ps1 -ProbeOnly
Get-Content var/market-analyst-probe.json
```

## Cài, tạm dừng, tiếp tục, gỡ

Task chính đã cài. Chỉ cài lại khi không còn task cùng tên. Cài sẽ kiểm tra lịch ngay và có thể gọi Codex trong cửa sổ phiên. Các lệnh quản trị sau là những thao tác độc lập.

```powershell
.\scripts\install-analyst-dev.ps1
```

```powershell
Disable-ScheduledTask -TaskName "SemiBotTrading-Analyst-DEV"
```

Chờ lượt đang chạy kết thúc. Nếu cần dừng khẩn cấp, dùng Stop-ScheduledTask với đúng TaskName trên. Chỉ dừng task mà không Disable thì trigger sau vẫn hoạt động.

```powershell
Enable-ScheduledTask -TaskName "SemiBotTrading-Analyst-DEV"
```

```powershell
Unregister-ScheduledTask -TaskName "SemiBotTrading-Analyst-DEV" -Confirm
```

## Xử lý lỗi và hạn mức

- Tối đa 6 lượt Codex/ngày theo giờ Việt Nam trên DEV, trong đó thủ công và replay cộng lại tối đa 3 lượt. Retry cũng dùng ngân sách chung. Đây là hạn mức runner, không đo được quota còn lại của nhà cung cấp. Không xóa thư mục các lượt để đặt lại đếm.
- Hết quota hoặc chưa đăng nhập thì dừng phiên đó. Đăng nhập lại Codex bằng chính tài khoản Windows chạy task. Không tự chuyển sang dịch vụ trả phí. Lỗi mạng và timeout được thử lại tối đa một lần trong cửa sổ 30 phút.
- Cần nến M1 cách hiện tại tối đa 7 phút, M15 tối đa 20 phút, có nến H1 đã đóng tương ứng và snapshot qua kiểm tra. Chờ đồng bộ nếu chưa đủ. Khi máy ngủ quá cửa sổ, ghi missed. Thời gian mất dữ liệu không được tính như thị trường có giao dịch.
- Khóa phiên nằm trong analyst_slots của SQLite DEV, lượt cụ thể ở analyst_attempts. Cùng mốc và nguồn có thể tái dùng báo cáo thủ công đã duyệt. Nếu task chết khi đang chạy, sau 10 phút ghi interrupted và không tự gọi lại để tránh tiêu hai lượt. Nếu SQLite bị khóa, kiểm tra quyền ghi, phần mềm mở DB, log scheduler và lần kiểm tra tiếp theo. Không xóa file khóa hoặc WAL.
- Dashboard DEV có thể chạy bằng lệnh trong [Phase 6](phase6.md). Tắt Dashboard không tắt lịch.

## Sao lưu và khôi phục

Lệnh tạo bản sao nhất quán bằng SQLite backup API, kiểm tra integrity và khóa ngoại. Chỉ sao lưu nhật ký, không bao gồm nến, lịch Windows, cấu hình hay thư mục kết quả Codex. Sao lưu riêng var/market-analyst-briefings và config/market-analyst.toml nếu di chuyển máy.

```powershell
.\.venv\Scripts\python.exe -m scripts.analyst_backup
$backup = Get-ChildItem var/analyst-backups/journal-*.sqlite3 | Sort-Object Name -Descending | Select-Object -First 1
.\.venv\Scripts\python.exe -m scripts.analyst_backup --restore-copy $backup.FullName
```

Lệnh thứ hai tạo file recovered riêng, chưa thay DB. Để phục hồi thật, tạm dừng task, dừng API DEV và đợi mọi worker thoát. Sao lưu DB hiện tại trước khi đổi. Khi đã xác nhận không còn kết nối và đã checkpoint SQLite, di chuyển bộ file journal cũ cùng WAL/SHM nếu có vào thư mục dự phòng riêng. Sao chép file recovered đã kiểm tra tới var/market-analyst-dev.sqlite3. Mở lại API DEV, kiểm tra lịch sử và bật task. Nếu bản sao cũ thiếu các lượt vừa công bố, đối chiếu thư mục kết quả và phiên trước khi bật lại để tránh gọi trùng. Không thay var/trading.sqlite3 hoặc DB LIVE.

## Nghiệm thu

- Probe nền và lần kiểm tra thật đầu tiên thành công ngày 13/12/2026. Thử backup và tạo bản phục hồi riêng thành công.
- Đã thử DST lệch tuần, nghỉ lễ, chờ nến, ngủ quá giờ, khóa SQLite, tranh chấp hai task, quota, lỗi mạng, mất đăng nhập và gián đoạn sau khi lấy khóa bằng test.
- Cần quan sát phiên thực tiếp theo để xác nhận Codex trả báo cáo được duyệt. Probe trong phiên phát triển chưa xác nhận điều kiện Desktop đã đóng hoàn toàn. Không có lịch LIVE.
