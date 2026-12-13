# Phase 5 — Nhật ký và vòng đời kịch bản trên DEV

## Nghiệm thu không tốn lượt Codex

Chạy từ thư mục gốc của checkout DEV bằng PowerShell.

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_market_analyst_journal
.\.venv\Scripts\python.exe -m scripts.replay_market_analyst_dev
$r = Get-Content var/market-analyst-phase5.json -Raw | ConvertFrom-Json
$r.cases | Format-Table case, status, choices, chart_match, tracker_match
$r.cases.events | Group-Object kind | Format-Table Name,Count
```

Ngày 13/12/2026, cả 16 mốc X01–X16 khớp 48 nến H1 và 48 nến M15 mỗi mốc. Tracker phát cùng chuỗi sự kiện khi xử lý cả chuỗi và khi thêm từng nến. Trên 54 lựa chọn mô phỏng có 7 completed, 32 invalidated và 15 expired. Bao gồm cả giả thuyết đối lập, với 16 bộ dữ liệu đều degraded. Các con số này không đo hiệu suất giao dịch hoặc khả năng chọn kịch bản của AI. Không dùng 8 mốc holdout.

## Dữ liệu và tiến trình

- SQLite DEV tại `var/market-analyst-dev.sqlite3`. Worker đọc `var/trading.sqlite3` qua mode=ro. API chỉ gắn route trong checkout có hậu tố -dev và đúng đường dẫn database DEV. Không kết nối tài khoản hay ghi Line.
- API DEV khi khởi động sẽ kiểm tra hàng đợi và kịch bản đang mở mỗi 15 giây khi worker rảnh. Worker chạy trong tiến trình riêng. Khởi động lại API để nạp code mới. Khi tắt API có thể chạy bù bằng `.\.venv\Scripts\python.exe -m semi_bot_trading.market_analyst.worker --track-only`.
- Chỉ phân tích theo yêu cầu. Cùng nguồn, chế độ và mốc M15 dùng lại cùng ID nếu đã xếp hàng, đang chạy hoặc đã công bố. Lượt bị gián đoạn quá 10 phút được ghi lỗi để tránh tự tiêu thêm lượt. Có thể gửi lại yêu cầu lỗi. Hạn mức 6 lượt/ngày giờ Việt Nam dùng chung với CLI.
- Nhật ký giữ báo cáo, liên kết bản trước, thay đổi về vùng và điều kiện dưới dạng before/after, bằng chứng, phản hồi và sự kiện. Đổi câu chữ không tăng phiên bản. Mỗi lần quan sát có ID riêng, root dùng để nối các phiên bản cùng vùng và hướng còn hạn trong báo cáo trước. Báo cáo mới không ghi đè báo cáo cũ.
- Với lượt mới, lưu snapshot, hash cấu hình, hash skill và đầu vào, schema, model và usage nếu có. Khi CLI không trả tên model cụ thể thì ghi codex-cli/default. Năm báo cáo cũ đã nhập bằng `--import-history` chỉ lưu packet và hash gốc, thời điểm lập thay cho thời điểm công bố. Không dựng lại snapshot cũ từ dữ liệu mới.

## API có Bearer token

Dùng tiền tố `/api/market-analyst`. Mỗi tài khoản mỗi tiến trình được 120 lượt đọc và 10 lượt ghi/phút. Tối đa 3 yêu cầu chờ. Không nhận prompt, đường dẫn hay lệnh.

| Phương thức | Đường dẫn | Cách dùng |
|---|---|---|
| GET | /latest?mode=replay&source=mt5%3AXAUUSDm | Xem báo cáo lịch sử, lượt mới nhất và lỗi gần nhất. Mặc định current có thể chưa có báo cáo |
| GET | /briefings?mode=replay | Danh sách theo nguồn, limit 1–100 và offset |
| GET | /briefings/{id} | Báo cáo, thời điểm công bố, thay đổi và trạng thái theo dõi |
| GET | /scenarios/{id}/events | Chuỗi sự kiện cùng checkpoint, cờ gap và phiên bản |
| POST | /runs | Trả 202. Gửi {} lấy mốc M15 vừa đóng trên mt5:XAUUSDm. Thêm as_of ISO có múi giờ để replay. Có thể chọn source mt5:XAUUSDc |
| GET | /runs/{id} | Kiểm tra queued, running, published hoặc failed |
| POST | /feedback | Gửi briefing_id, rating thuộc useful, unclear, incorrect và note tùy chọn tối đa 1000 ký tự |

## Quy ước tracker

- Replay tính từ mốc dữ liệu. Current chỉ dùng các nến mở từ khi công bố, bỏ qua nến M15 và H1 đã mở trước đó. Báo cáo current chờ quá 20 phút từ mốc nến sẽ bị từ chối trước khi gọi AI.
- Waiting chuyển sang approaching nếu khoảng cách tới vùng không quá một lần độ rộng vùng, hoặc đến testing ngay khi chạm. Xác nhận theo giá đóng M15 hoặc H1 trong hợp đồng. Chỉ tính chạm mục tiêu sau nến xác nhận. Giá đóng H1 có thể vô hiệu trước khi xác nhận. Nếu cùng nến có cả mục tiêu và điều kiện vô hiệu thì ghi ambiguous.
- Từ [Phase 7.1](phase71.md), khi thiếu nến, tracker chờ dữ liệu, đánh dấu phần chưa đủ và tính lại khi nến về. Hết hạn theo lịch New York của Phase 4.1, chưa có lịch ngày lễ riêng của broker.
