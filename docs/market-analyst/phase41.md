# Phase 4.1 — Nghiệm thu trên DEV

1. Kiểm tra khoảng trống trong toàn cửa sổ H1 và M15. Chặn khi thiếu nến trong đoạn tính ATR gần nhất, cảnh báo khi thiếu ở xa hơn.
2. Kiểm tra diễn giải về khung thời gian, volume, macro, hướng kịch bản và ngôn ngữ ra lệnh. Phản hồi bị từ chối được lưu riêng để kiểm tra. Bộ lọc văn bản có thể nhận sai.
3. Tính hạn dự kiến theo 16 nến M15, bỏ giờ nghỉ và cuối tuần theo New York, có DST. Chưa có lịch nghỉ lễ riêng của broker.
4. Khi OHLC xung đột, sync đối chiếu lại mẫu và giữ dữ liệu cũ. Mã thoát 0 thành công, 1 lỗi, 2 cảnh báo. Xem `var/candle-sync-status.json` và `var/candle-sync-last-issue.json` nếu có sự cố.
5. Dùng đúng nến D1 trước theo ngày UTC của nguồn, bỏ thứ Bảy và giữ phiên ngắn Chủ nhật. Không lùi sang ngày cũ hơn để lấp chỗ trống.
6. Kiểm tra biên phiên và tính liên tục của M1 trước khi dùng volume profile.
7. Schema v2 tách ID vùng khỏi thứ tự hiển thị và ghi quan hệ phiên bản kịch bản. Vẫn đọc được v1.
8. Bỏ qua và ghi log báo cáo cũ hỏng, chỉ dùng ngữ cảnh hợp lệ cùng nguồn trước mốc phân tích.

## Chạy từ thư mục gốc bằng PowerShell

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m scripts.replay_market_analyst_dev
$r = Get-Content var/market-analyst-phase5.json -Raw | ConvertFrom-Json
$r.cases | Format-Table case, chart_match, status, zones, choices, missing
$r.cached_responses | Format-Table
```

Replay đọc SQLite DEV, đối chiếu 48 nến cuối mỗi khung H1 và M15 tại X01–X16, chạy validator và render bằng văn bản mô phỏng. Không gọi Codex hay dùng holdout. Kiểm tra đủ 16 dòng chart_match đúng và xem riêng các dòng accepted của phản hồi đã lưu. Số lựa chọn bằng 0 được phép. Trạng thái degraded cho biết còn thiếu dữ liệu dù giá khớp.

Lần chạy 13/12/2026 có 54 lựa chọn, X03, X07 và X11 không có lựa chọn. Cả 16 mốc đều degraded. Năm phản hồi cũ được chấp nhận. Codex thật ở X16 bị chặn do nhắc khung thiếu dữ liệu. Cần chạy lại X16 khi còn hạn mức để kiểm tra điều chỉnh cuối của bộ lọc.
