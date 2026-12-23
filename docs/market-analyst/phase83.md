# Phase 8.3 · Tách vận hành AI Analyst

Áp dụng 15/12/2026. Tài liệu này thay thế hướng dẫn dùng chung journal DEV từ Phase 8 đến 8.2.

| Thành phần | DEV | LIVE |
|---|---|---|
| Journal trong var | market-analyst-dev.sqlite3 | market-analyst-live.sqlite3 |
| Nến | trading.sqlite3 tại DEV | trading.sqlite3 tại LIVE |
| AI | Thủ công và replay | Lịch Asia, London, New York |
| Task Analyst | SemiBotTrading-Analyst-DEV bị vô hiệu | SemiBotTrading-Analyst-LIVE |
| Task nến | SemiBotTrading-CandleSync | SemiBotTrading-CandleSync-LIVE cho H4 và D1 |

Windows chạy Analyst mỗi 5 phút tại phút 03, 08, … để xét phiên và cập nhật tracker. Chỉ gọi Codex khi có phiên đủ điều kiện. Lịch tính theo múi giờ từng phiên trong config/market-analyst.toml. H4 và D1 LIVE được đồng bộ trước lượt kiểm tra một phút. Các khung thấp hơn của LIVE vẫn do luồng dữ liệu LIVE ghi. Tác vụ cần người dùng Windows đăng nhập, máy thức, kết nối Exness và phiên Codex hợp lệ.

LIVE dùng Python riêng trong LocalAppData. Cấu hình var/market-analyst-features.json của LIVE bật module, schedule, overlay và tắt multi_agent. DEV bật module, overlay và tắt schedule, multi_agent. Thay đổi cờ schedule ở DEV không kích hoạt được lịch. API LIVE giữ quyền đọc và thêm phản hồi vào journal cục bộ. Người dùng không thể yêu cầu chạy AI qua API LIVE. Cả hai dùng chung tài khoản Codex trên máy. Bộ đếm lượt gọi cục bộ không bảo đảm hạn mức tài khoản. Thử nghiệm mù tự động đã dừng.

## Chuyển đổi một lần

Đã backup online bằng SQLite và kiểm tra integrity_check trong var/phase83-before ở từng môi trường. DEV lưu thêm XML của hai tác vụ cũ và cấu hình trước khi chuyển. LIVE lưu index.html trước deploy và migration.txt. Trong lúc hai API và lịch AI dừng, chạy python -m scripts.analyst_phase83 từ LIVE với Python LIVE. Lệnh chỉ dùng cho lần chuyển đầu, từ chối ghi đè. Bản sao được kiểm tra từng bảng và SHA-256 từng tệp, giữ nguyên nội dung báo cáo và khóa phiên DEV lịch sử. Manifest cũ lưu ở analyst_phase82_manifest. Các bản đánh giá cũ được tách khỏi phiên bản LIVE mới. Không tự ghép các kết quả thử nghiệm cũ với phương pháp mới.

## Kiểm tra và phục hồi

- Xem GET /api/market-analyst/health sau đăng nhập. Kiểm tra checked, slot, next, scheduler_error và thời gian báo cáo. Kiểm tra thêm var/candle-sync-status.json tại mỗi môi trường.
- Chạy python -m semi_bot_trading.market_analyst.schedule --dry-run từ LIVE để xem phiên kế tiếp, nến đóng và đăng nhập. Lệnh không gọi mô hình.
- Khi cài lại tác vụ bị mất trên LIVE, dùng scripts/install-analyst-live.ps1 và scripts/install-candle-sync.ps1 tại LIVE. Kiểm tra đúng thư mục làm việc và tài khoản Windows trước khi chạy.
- Sao lưu journal cục bộ bằng python -m scripts.analyst_backup. Nếu cần phục hồi, dừng lịch AI LIVE và API LIVE, giữ một bản sao hiện trạng, dùng --restore-copy với backup trong var/analyst-backups, kiểm tra dữ liệu rồi thay thế journal khi không còn kết nối. Khởi động lại API và lịch LIVE, đối chiếu báo cáo và lượt đánh giá. Không bật lại task AI DEV. Không khôi phục trading.sqlite3 để sửa journal AI.
