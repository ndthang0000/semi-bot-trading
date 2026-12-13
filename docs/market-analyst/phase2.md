# Phase 2 · Snapshot thị trường trên DEV

Không cần chấm 16 chart. Kiểm tra tự động chỉ đánh giá khả năng dựng dữ liệu đến mốc cắt. Chất lượng nhận định của AI chưa được đánh giá.

## Xem kết quả

Trong PowerShell tại root DEV, chạy lại đúng mốc lịch sử đã kiểm tra.

```powershell
.\.venv\Scripts\python.exe -m semi_bot_trading.market_analyst.snapshot --source mt5:XAUUSDm --as-of 2026-12-10T03:30:00Z
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_market_analyst*.py"
```

CLI in đường dẫn JSON trong `var/market-analyst-snapshots/`. Tên file là SHA-256 của nội dung, bỏ qua thời điểm tạo. Cùng mốc, cùng nguồn, cùng dữ liệu và cấu hình phải cho cùng hash. Thời gian trong file là UTC. Mốc trên là 10:30 Việt Nam, ngày 10/12/2026. Đây là replay, không đánh giá độ mới so với giờ máy.

| Kiểm tra | Kết quả trên bản DEV khi triển khai |
|---|---|
| frames.M15 / frames.H1 | 600 / 300 nến, cuối cùng đóng 03:30 / 03:00 UTC |
| frames.D1 | 60 nến hiển thị, 1.000 nến warm-up |
| frames.H4 | 120 nến gốc hiển thị, 1.000 nến warm-up. Khớp 206/206 nhóm đủ bốn H1 |
| frames.H1.atr14 | 34,840643 theo trung bình 14 true range của project |
| levels.previous_day | Cao 3854,346 · thấp 3717,630 |
| tick_volume_profiles | M1 tick volume của hai phiên, phiên hiện tại đến 03:30 UTC |
| data_status | degraded, không có blockers. Thiếu macro và có hai khoảng nghỉ H1 dài bất thường ngày 26–27/11 |
| X01–X16 | Kiểm tra với mt5:XAUUSDc. Cả 16 mốc có 300 H1, 600 M15. Không đọc 8 chart giữ riêng để phân tích |

## Quy tắc và giới hạn

- CLI mở SQLite ở chế độ chỉ đọc. Chọn đúng source, không nối dữ liệu c/m. Chỉ lấy OHLCV có thời điểm đóng đến mốc cắt. Tính swing lại bằng detector dự án, thời điểm xác nhận là giờ đóng nến xác nhận. Không lấy tài khoản, quote, zone hiện tại hoặc kết quả lệnh. Tick size là metadata cấu hình hiện có, không có lịch sử thay đổi tick.
- EMA 34/200 dùng thêm nến warm-up, trả null khi chưa đủ số nến. H4/D1 mặc định dùng cửa sổ swing H1 khi chưa có cấu hình riêng. Biên ngày dựa trên D1 gốc, tuần theo thứ Hai UTC. Giờ tham chiếu phiên là 09:00 Tokyo, 08:00 London và 08:00 New York, mỗi phiên 8 giờ. Chỉ tính đến cutoff. Null khi chưa bắt đầu hoặc thiếu nến.
- Giờ giao dịch xấp xỉ theo cuối tuần và khoảng nghỉ 17–18 giờ New York, có xử lý DST. Chưa có lịch nghỉ lễ riêng của broker. Các khoảng trống được lưu trong gaps để đối chiếu. Dữ liệu còn thiếu được liệt kê trong missing. Thiếu macro luôn khiến snapshot kỹ thuật hiện tại tối đa đạt degraded. Thiếu nến chính, quá hạn hoặc đóng cửa thì blocked. Không dùng snapshot blocked để lập báo cáo mới.
- Chỉ tổng hợp thử H4 khi D1 có giờ mở UTC nhất quán. Bỏ nhóm thiếu H1. Đã có H4 gốc XAUUSDm. Ưu tiên dữ liệu gốc kể cả khi phiên ngắn. Không đưa preview_only vào bằng chứng. Khi có dữ liệu gốc, xem h4_audit.compared và mismatches trước khi quyết định dùng nguồn tổng hợp.
- Phase 3 sẽ chọn B và E từ swing xác nhận, xét các mốc cộng/trừ 1 hoặc 2 ATR và Fibonacci Extension. Impulse chỉ bổ sung lý do. Không suy diễn mốc ngoài Swing từ vùng tích lũy hoặc phản ứng cũ. Các tỷ lệ và chu kỳ hiện là thông số đề xuất, chưa phải quy tắc execution.


## Bổ sung dữ liệu ngày 13/12/2026

Đã đối chiếu với MT5 XAUUSDm 6.000 nến H4 và 1.200 nến D1 đã đóng. Bảng candles giữ nguyên 49 D1 của XAUUSDc. Do khóa duy nhất không gồm source, 49 nến D1 XAUUSDm cùng thời điểm được lưu trong analyst_candle_overlaps ở DEV. Reader snapshot hợp nhất theo nguồn, ưu tiên candles. Các truy vấn chỉ dùng candles không bao gồm phần bổ sung này. Lần nhập đầu thủ công, sau đó bật tác vụ ở mục dưới. Kết quả X01–X16 ở trên dùng feed c, không ghép thêm feed m.


## Phase 2.1 · Đồng bộ nến đã đóng

Tác vụ Windows SemiBotTrading-CandleSync chạy mỗi 5 phút khi người dùng đăng nhập. Tác vụ chạy từ checkout DEV bằng pythonw, cần giữ nguyên thư mục, môi trường Python và kết nối terminal Exness XAUUSDm (UTC). DEV cập nhật M1, M5, M15, H1, H4, D1. LIVE chỉ bổ sung H4 và D1. Worker giao dịch vẫn chạy riêng. Không ghi live_candles, không gọi hàm giao dịch.

Xem var/candle-sync-status.json để kiểm tra ok, at (UTC), last_audit, last_open, added và differences. Đối chiếu toàn cửa sổ mỗi ngày UTC và sau đó chỉ lấy phần mới cùng ít nhất 12 nến gần nhất. Cửa sổ M1/M5/M15/H1/H4/D1 lần lượt là 43200/4032/1800/1300/6000/1200 nến. Không ghi đè nến cũ nếu có sai khác. Lỗi kết nối sẽ thử lại vào chu kỳ kế tiếp. Kiểm tra lịch bằng Get-ScheduledTaskInfo -TaskName SemiBotTrading-CandleSync. Tạm dừng bằng Disable-ScheduledTask -TaskName SemiBotTrading-CandleSync và bật lại bằng Enable-ScheduledTask với cùng tên.
