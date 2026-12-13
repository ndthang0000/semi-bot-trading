# Phase 6 — Đọc báo cáo trên Dashboard DEV

## Xem thử với báo cáo có sẵn

1. Mở [Dashboard DEV](http://127.0.0.1:5174/), đăng nhập DEV. Chọn AI Analyst ở cạnh Trades. Trên điện thoại chọn Inspect rồi AI Analyst.
2. Chọn XAUUSDm và Replay trong panel. Hai báo cáo ngày 10/12/2026 có mốc 10:30 và 14:30 giờ Việt Nam. XAUUSDc có ba mốc lịch sử khác. Không cần gọi Codex để đọc lại.
3. Chọn **Mở chart M15 tại báo cáo** để đưa cửa sổ nến về mốc lịch sử. Chọn một vùng để xem dải tím, bằng chứng, OHLC khi có và phản biện. Thời gian gốc có hậu tố +00:00 là UTC. Dòng có VN dùng giờ Việt Nam.
4. Chọn kịch bản để xem các mức xác nhận, vô hiệu và mục tiêu nét đứt. Mở Nhật ký để xem diễn biến đã ghi nhận. Khi đang phát replay trên chart, không hiển thị kết quả tương lai.
5. Chọn **Ẩn minh họa** hoặc chuyển tab. So sánh hai báo cáo cùng nguồn và chế độ ở mục Đối chiếu báo cáo. Chọn một trong bốn đánh giá rồi gửi nếu muốn lưu phản hồi vào DEV.

## Khi sử dụng báo cáo mới

- Trở lại Realtime → Latest. Chọn đúng nguồn nến và Hiện tại. **Analyze Now** yêu cầu phân tích mốc M15 mới nhất và dùng chung hạn mức với CLI. Không yêu cầu nếu chỉ cần đọc lịch sử. Khi thị trường nghỉ hoặc thiếu dữ liệu, lượt chạy có thể bị chặn. Nếu thất bại, xem thông báo lỗi, mốc dữ liệu và báo cáo gần nhất.
- Việc tạo Line Buy/Sell chỉ áp dụng trên chart Realtime Latest theo quy tắc hiện có. Dùng Add entity, chọn loại Line rồi click hai điểm. Chart chuyển về Zones để bạn kiểm tra và sửa giá. Việc đọc báo cáo không tạo, chỉnh, Arm hoặc hủy Line.
- Chỉ hiển thị minh họa khi chọn thủ công, đúng mã, nguồn và mốc dữ liệu phù hợp. Nhãn phiên tính theo giờ địa phương của Tokyo, London và New York, chưa điều chỉnh lịch nghỉ lễ. Các báo cáo replay và mốc cũ được đánh dấu. Nến nguồn của báo cáo cũ được đối chiếu từ kho DEV khi có đúng thời gian và khung.
- Nếu cần mở lại máy chủ, chạy trong thư mục DEV bằng PowerShell.

```powershell
.\.venv\Scripts\Activate.ps1
.\scripts\start-dev.ps1 -BackendPort 8001 -FrontendPort 5174 -ApiEnv .env.api
```

## Kiểm thử ngày 13/12/2026

678 test Python và 181 test frontend qua, npm run build thành công. Kiểm tra Chrome trên ChartPage với dữ liệu chart và báo cáo DEV đã lưu, API được mô phỏng. Tạo và chỉnh giá Line Buy thành 3770.5 tạo đúng hai yêu cầu ghi. Chuyển báo cáo, ẩn lớp AI và so sánh không làm đổi Line. Đã thử pan, zoom, M15/H1, phím, màn hình 390 px, tải chậm và mất mạng. Không gọi Codex thật qua nút mới, không gửi thao tác Line tới máy chủ thật.
