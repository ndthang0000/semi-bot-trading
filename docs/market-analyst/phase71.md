# Phase 7.1 — Độ tin cậy và tính toàn vẹn dữ liệu

## Các thay đổi trên DEV

1. Swing sử dụng đúng pivot_time và lưu riêng confirmed_at cùng biên high/low. Kiểm tra OHLC của neo trước khi gửi packet. API đối chiếu neo trong packet cũ và sửa cách hiển thị, ẩn nến không chứng minh được. Bản gốc giữ nguyên.
2. Tracker dừng ngay trước nến M15 hoặc H1 còn thiếu, kể cả nến cuối. Trong 30 phút đầu ghi pending_data, sau đó ghi incomplete. Hai trạng thái này không được tính là kết quả cuối cùng. Khi nến về, tracker tính lại phần chưa xác minh, kể cả các bản cũ còn cờ gap. Chỉ chấm điểm bản đã đủ dữ liệu và đạt trạng thái kết thúc.
3. Phát hiện gián đoạn H4/D1 theo giờ giao dịch ước tính New York. Chỉ tính chỉ báo và Swing từ chuỗi liên tục sau khoảng trống cuối. Khi còn dưới 15 nến không dùng nhịp đó để xếp vùng. Nếu H4 gốc khác nhóm bốn H1 đủ dữ liệu thì đánh dấu H4.mismatch và bỏ H4 khỏi xếp vùng. Lịch nghỉ bất thường có thể tạo cảnh báo bảo thủ.
4. Mở rộng kiểm tra diễn giải về tin vĩ mô, xác suất thắng và yêu cầu thao tác vị thế, gồm cả tiếng Việt không dấu. Đây vẫn là bộ lọc theo quy tắc, không bảo đảm hiểu mọi biến thể ngôn ngữ.
5. Chỉ nối phiên bản nếu chưa có sự kiện kết thúc hoặc khoảng trống chưa được xử lý tại mốc báo cáo mới. Sự kiện tương lai của replay không ảnh hưởng quyết định đó.
6. SQLite là nguồn ngữ cảnh chính. Lưu dữ liệu để xuất tệp trong cùng giao dịch với bản công bố mới. Lỗi xuất không đổi trạng thái published thành failed. Xem export_error trong GET /runs/{id}. Worker kiểm tra lại khi chạy bù, không gọi model. Bản có trước Phase 7.1 vẫn cần giữ tệp gốc để lưu trữ.
7. Lịch nghỉ và thời gian phiên được kiểm tra lại ngay trước khi nhận lượt đang đợi hoặc retry.
8. Khi phát replay, báo cáo current dùng thời điểm published để xác định quyền xem. Bản mô phỏng replay dùng as_of. Áp dụng cho lịch sử, nội dung, so sánh và minh họa trên chart.

## Tái nghiệm thu

Chạy trong checkout DEV. Lệnh audit cần 5 bản gốc, nhật ký đã nhập và dữ liệu nến DEV. Các lệnh dưới đây không gọi Codex thật.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m scripts.replay_market_analyst_dev
.\.venv\Scripts\python.exe -m scripts.audit_market_analyst_phase71
Set-Location frontend
npm test
npm run build
```

Kết quả ngày 13/12/2026 gồm 697 test backend, 185 test frontend, build thành công. Cả 16 mốc DEV ở trạng thái degraded, đều khớp chart và chuỗi sự kiện. 54 lựa chọn mô phỏng có 7 completed, 32 invalidated và 15 expired. Các lựa chọn có thể đối lập nên không tính tỷ lệ thắng từ tập này.

Đối chiếu 5 phản hồi Codex gốc ở cả packet cũ và packet dựng lại từ nến. Khớp 37 vùng và 8 kịch bản về điều kiện giá, khung xác nhận, vô hiệu, mục tiêu và hạn. Trong 12 tham chiếu Swing, 6 mốc nến nguồn đã được sửa. Xem var/market-analyst-phase71/audit.json và 5 tệp Markdown được tạo riêng. Không sử dụng holdout.

| Báo cáo | Vùng | Swing | Nến đúng theo UTC |
|---|---|---|---|
| 01 | Z3 | H4 E 3747.266 | 07/12/2026 16:00 |
| 01 | Z4 | H1 E 3717.630 | 09/12/2026 19:00 |
| 02 | Z2 | H4 E 3747.266 | 07/12/2026 16:00 |
| 02 | Z3 | H1 E 3717.630 | 09/12/2026 19:00 |
| 02 | Z8 | D1 B 4148.654 | 09/11/2026 00:00 |
| 04 | Z3 | H1 B 4115.736 | 01/07/2026 14:00 |
