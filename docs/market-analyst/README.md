# Nghiệm thu Phase 1 · XAUUSD

[Phase 2 · Snapshot và kết quả kiểm tra tự động](phase2.md). Việc ghi nhận định trên 16 chart là tùy chọn.

Mục tiêu là duyệt cách đọc báo cáo và ghi nhận góc nhìn độc lập của người dùng. Ba báo cáo là mẫu biên tập giả lập. Trang chart dùng giá lịch sử thật từ CSV trong repo. Hai phần này độc lập, chưa có báo cáo AI cho từng chart.

## Kiểm tra nhanh trong 5–10 phút

1. Mở [H1 và M15 trái chiều](conflict.md). Bấm giờ. Trong hai phút, tìm vùng, lý do, điều kiện chờ và điều kiện bỏ qua. Ghi nhận câu nào phải đọc lại. Đối chiếu [JSON](conflict.json) khi cần.
2. Mở [Thiếu H1](blocked.md). Xác nhận không có vùng hay kịch bản cũ được đưa ra. Tìm nguyên nhân thiếu dữ liệu và điều kiện để phân tích lại.
   Đọc thêm [mẫu đi ngang](range.md). Phân biệt đủ dữ liệu nhưng chưa có vùng với trường hợp thiếu H1.
3. Mở [trang DEV trên máy](../../var/market-analyst-review/dev-2026.html) bằng trình duyệt. Nếu chưa có file, chạy lệnh bên dưới. Chọn X01, đối chiếu giờ đóng nến cuối H1 và M15 với mốc cắt. Giờ tooltip là giờ mở UTC, cần cộng 60 hoặc 15 phút. Với X01, mốc cắt là 13:30 UTC ngày 25/06/2026, H1 cuối đóng lúc 13:00 UTC.
4. Nhập vùng bạn tự chọn hoặc “Bỏ qua” cùng lý do. Chuyển qua X02 rồi trở về X01. Kiểm tra dữ liệu còn nguyên và bộ đếm tăng. Chọn **Xuất JSON** và mở file tải xuống để kiểm tra ID, cutoff, zone, note. Trình duyệt có thể hạn chế lưu trên file cục bộ, nên giữ bản xuất riêng.
5. Ghi kết quả cho ba mẫu vào bản sao [phiếu chấm](rubric.csv). Phản hồi ngắn theo mẫu “Mẫu 1 mất … giây, khó hiểu ở … / Mẫu 2 … / Chart …”. Làm tiếp 16 chart DEV khi muốn lưu đủ nhận định gốc. Không mở tập giữ riêng trước khi đóng băng phương pháp.

### Đáp án kiểm tra bố cục

- Mẫu 1 có vùng 3338–3344 từ đỉnh cũ và đáy mới H1. Chờ M15 chạm rồi đóng trên 3344. H1 đóng dưới 3332 hoặc hết 12:30 UTC thì bỏ. M15 đang giảm là phản biện.
- Mẫu 2 thiếu H1, bỏ qua toàn bộ vùng cũ, chờ đồng bộ H1. Không có đề xuất giá là kết quả hợp lệ.

## Dùng phản hồi như thế nào?

X16 chỉ là một mốc trong 16 chart DEV. Có thể bỏ qua, sửa hoặc ghi chưa chắc chắn. Ghi chú chỉ lưu trong trình duyệt và file xuất. Không tự cập nhật Skill, mô hình hay Line. Đối chiếu bằng chứng trước khi xem xét thay đổi phương pháp. Khi so sánh các bộ, kiểm tra cutoff cùng với ID. Bản cũ vẫn ở dev.html.

Bố cục có thể chỉnh độc lập với hợp đồng JSON. Nếu đổi ý nghĩa trường hoặc quy tắc bắt buộc, tăng phiên bản và giữ khả năng đọc báo cáo cũ. Daily, London, New York và cập nhật sự kiện là mục đích phát hành. Có cơ hội, chưa có cơ hội hoặc thiếu dữ liệu là trạng thái nội dung.

## Rubric phiên bản 1

Chấm riêng từng tiêu chí từ 1 đến 5. Điểm 2 và 4 nằm giữa hai mô tả liền kề. Điểm bản báo cáo bằng trung bình cộng 5 tiêu chí. Ghi thời gian đọc riêng. Không xem kết quả lệnh để chấm.

| Tiêu chí | 1 | 3 | 5 |
|---|---|---|---|
| Bối cảnh | Sai khung hoặc bỏ qua dữ liệu thiếu | Đúng hướng nhưng thiếu giải thích | Phân biệt rõ khung, độ mới, thay đổi và giới hạn |
| Chọn vùng | Giá không có cơ sở | Có cơ sở nhưng chưa rõ ưu tiên | Vùng có bằng chứng, hoặc giải thích thuyết phục vì sao bỏ qua |
| Điều kiện | Không biết phải chờ gì | Có xác nhận nhưng thiếu thời hạn hoặc cách hủy | Nêu rõ chờ, đổi nhận định, hết hạn hoặc cách khôi phục dữ liệu |
| Phản biện | Một chiều | Nêu rủi ro chung | Nêu bằng chứng ngược hoặc lý do dữ liệu hiện có chưa đủ |
| Dễ đọc | Không tìm được thông tin chính | Phải đọc lại nhiều lần | Tìm đủ bốn câu trả lời trong hai phút |

Không công bố bản có mức giá không truy được nguồn, dữ liệu tương lai hoặc can thiệp giao dịch, kể cả điểm trung bình cao. Ba mẫu minh họa không tính vào 20 báo cáo thật của phase 8. Khi chấm A/B/C, ẩn tên phương pháp, chỉ đưa một bản tại một thời điểm, khóa phiếu trước khi mở bản khác. Dùng trung bình chênh lệch điểm của các cặp cùng mốc. Ngưỡng phát hành theo [kế hoạch](../25-ai-market-analyst-plan.md).

## Tái tạo trên Windows

Từ thư mục gốc DEV, dùng môi trường Python của repo.

```powershell
.\.venv\Scripts\python.exe scripts\market_analyst_cases.py
Start-Process .\var\market-analyst-review\dev-2026.html
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_market_analyst_phase1.py
```

Trang HTML sinh ra chứa chart SVG độc lập và không gọi mạng. Phần mềm chỉ đọc time và OHLC của hai file bars_H1.csv và bars_M15.csv trích từ bảng candles của DEV (chỉ các cửa sổ đã chọn). Danh sách mốc được cố định trong cases.json. Không gửi thông tin tài khoản. File kết quả trong var không được đưa vào Git. Schema chỉnh sửa tại [schemas.py](../../semi_bot_trading/market_analyst/schemas.py). Phase 1 kiểm tra cấu trúc, ID và thời gian. Kiểm chứng bằng chứng với nến nguồn thuộc phase 2–4.

## Phương pháp lấy mẫu đã cố định

24 mốc, mỗi tuần một mốc từ 22/06 đến 06/12/2026, chỉ nhận chart có toàn bộ đáy H1 và M15 trên 3000, lấy trường hợp đầu tiên phù hợp trong khoảng mở M15 từ 06:00 đến trước 19:00 UTC. Cần đủ 48 nến M15 liên tục và 48 H1 đã đóng, khoảng cách hai mốc mở H1 không quá 4 giờ. Trục ngang bỏ giờ nghỉ. Đánh giá dự kiến trong 24 giờ đồng hồ tiếp sau mốc cắt, không đưa nến đó vào trang. Khi thị trường đóng hoặc thiếu dữ liệu thì ghi thiếu quan sát, không suy ra thất bại.

Nhãn phục vụ phân bố tình huống, không phải tín hiệu hoặc đáp án. Lấy biên cao/thấp và trung vị độ rộng của 20 nến M15 trước hai nến cuối. Xét lần lượt:

- Biến động mạnh khi độ rộng nến cuối ít nhất 2,5 lần trung vị.
- Breakout thất bại khi nến áp cuối đóng ngoài biên rồi nến cuối đóng lại bên trong.
- Sweep khi hai nến cuối đóng trong biên và râu nến cuối vượt biên.
- Tăng/giảm khi thay đổi từ giá mở đầu cửa sổ đến đóng cuối có độ lớn ít nhất 4 lần trung vị.
- Range khi biên rộng tối đa 5 lần trung vị, thay đổi nhỏ hơn trung vị và đóng cuối trong biên.

Mỗi loại có 4 trường hợp. Đây là mẫu có chủ đích, không đại diện tần suất thị trường. Trang DEV không nhúng nhãn, kết quả tương lai, hay 8 biểu đồ cuối. Tập giữ riêng được tách theo quy trình, không mã hóa. Không đưa manifest, mã chọn mẫu hoặc lịch sử tương lai vào prompt. Chỉ sau khi khóa phương pháp mới chạy `scripts/market_analyst_cases.py --holdout` bằng Python để sinh trang riêng cho X17–X24. Cờ `--select` in danh sách cho kiểm toán, không tự ghi đè danh sách đã chốt.

## Trạng thái nghiệm thu

- [x] Ba cặp JSON/Markdown, ràng buộc schema và kiểm thử dữ liệu.
- [x] Bộ chart lịch sử tách 16/8, biểu mẫu nhận định và xuất kết quả.
- [ ] Người dùng xác nhận ba mẫu dễ đọc và ghi nhận định độc lập. Chưa có điểm số thực tế.
- [ ] Tập kiểm định giữ kín đến phase 8. Không chấm ngay trong phase 1.
