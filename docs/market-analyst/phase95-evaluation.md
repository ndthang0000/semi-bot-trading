# Skill 2.0 · Đánh giá ban đầu

Ngày 21/12/2026, giờ Việt Nam. [Kế hoạch và tiêu chí](phase95.md). Đang thử trên DEV, LIVE vẫn chạy v1.

## Thực hiện

- Một lần gọi với chỉ dẫn v2 và module được chọn từ 12 tài liệu. Áp dụng phản biện, kịch bản đối lập, diễn biến phiên, so sánh với báo cáo trước và nhóm bằng chứng chung nguồn. Không bật Multi-agent hoặc truy xuất tin tức. SKILL.md hướng dẫn chế độ, trình biên soạn v2 dùng manifest riêng. Prompt gốc v1 được bảo tồn trong references/v1.md.
- Cố định 8 mẫu current XAUUSDm đã duyệt từ bản sao Phase 9. Kiểm tra packet v1 dựng lại khớp trước khi bổ sung v2. Kích thước 17.496–21.249 byte. Ưu tiên giữ phương pháp tính giá và lựa chọn kịch bản nguyên bản. Giá và nhãn do Python kết xuất từ tham chiếu kiểu hóa. Duy trì Briefing v2 hiện hữu của hệ thống, lưu dữ liệu mở rộng trong analyst_exports với packet.contract v2. Reader chỉ bổ sung review khi có phiên bản tương ứng.
- Bộ kiểm tra X01–X16 chạy offline cho 80 lựa chọn, không đổi ID Zone hay lựa chọn giữa hai phiên bản. Kết quả tracker theo từng bước và toàn khoảng giống nhau. Không tính đây là 16 bài đánh giá chất lượng AI.

| Mẫu | Giờ dữ liệu | Lượt thật | Thời gian | Byte | Kết quả |
|---|---|---:|---:|---:|---|
| 1 | London 21/12 14:30 | 1 | 35,56 giây | 20.989 | 3 lý do vùng, 2 kịch bản, chuỗi so sánh bị gián đoạn |
| 2 | New York 18/12 19:30 | 1 | 31,74 giây | 19.349 | 3 lý do vùng, 2 kịch bản, dữ liệu liên tục |
| 3–8 | Mẫu cố định trong cases.json | 0 | — | — | Chưa chạy mô hình |

Cả hai kết quả qua schema và kiểm tra tham chiếu. Mẫu 1 liên hệ Fibonacci H1 với điểm xuất phát impulse và nêu điểm yếu khi M15 chưa lấy lại mốc. Mẫu 2 so sánh phản ứng tại vùng hồi H4 với khả năng giá tiếp tục đi xuống. Hai hướng tại cùng một vùng có dấu hiệu phân biệt riêng.

**Giới hạn** · Không thể dùng ID hợp lệ để suy ra luận điểm đúng. Ví dụ mẫu 1 nêu M15 nhưng chọn phản chứng tổng hợp H1 cho Z1. Cần đối chiếu cả chuỗi M15 gốc khi chấm. Bộ kiểm tra tự động chỉ loại tham chiếu sai phạm vi, sai thời gian, mốc tự tạo và một số nội dung cấm. Chưa chứng minh v2 tốt hơn. CLI không trả tên model ở hai lượt thử. So sánh này đo hai phiên bản sản phẩm, không tách riêng tác động prompt. Thẻ A/B bỏ nhãn môi trường và giờ sinh, nhưng bố cục vẫn có thể gợi ý phương pháp.

## Tái lập và nghiệm thu

Chạy tại DEV, dùng Python trong .venv. Toàn bộ thư mục var/phase95 chỉ dùng ngoại tuyến. Các mẫu mới được gọi thủ công từng lượt, không chạy theo lịch. Không gọi lại mẫu cũ.

~~~powershell
python -m scripts.analyst_v2_replay
python -m scripts.analyst_compare --case 3
python -m scripts.analyst_review_cards
python -m scripts.analyst_score --reviewer ai
~~~

Lệnh case dùng một lượt thật. Tối đa hai thử nghiệm mỗi ngày theo giờ Việt Nam, cùng bộ đếm cục bộ DEV. Kiểm tra quota tài khoản trước khi chạy vì LIVE dùng chung đăng nhập. Cần tối thiểu ba ngày bổ sung nếu mỗi ngày chạy hai mẫu thành công. Không tự lập lịch gọi AI.

Xem var/phase95/comparison.html để đọc bản đối chiếu có nhãn, hoặc case-N/A.md và B.md cho đánh giá ẩn nhãn. Điểm chấm độc lập lưu ở ai-ratings.json hoặc human-ratings.json trong var/phase95. Định dạng mỗi phần tử gồm khóa số mẫu dưới dạng chuỗi, trường A và B là hai mảng năm số nguyên 1–5 theo thứ tự trong kế hoạch, reason là nhận xét, critical là boolean. Không gửi vào bảng điểm Phase 8. Khi chưa đủ tám cặp, quality_gate luôn false. Không tự tạo điểm.

Điều kiện thử LIVE gồm đủ 8 cặp, điểm v2 từ 4/5, tăng ít nhất 0,3, thắng tối thiểu 6 cặp, chính xác không giảm, không lỗi nghiêm trọng và đạt nghiệm thu vận hành. Sau quyết định chuyển, cấu hình analyst_version v2 cùng v2_slot trùng khóa phiên LIVE cụ thể. Các phiên khác tiếp tục v1. Quay lại v1 bằng cờ cấu hình trước lúc claim. Không tự bật v2 từ kết quả chấm.

### Cập nhật LIVE ngày 21/12/2026

Theo yêu cầu triển khai, LIVE dùng `analyst_version: v2` và `v2_slot: "*"` cho mọi phiên mới từ New York 21/12. Chỉ có 2/8 cặp thật, chưa chấm điểm, quality_gate vẫn false. Đối chiếu ba phiên tiếp theo theo v2. Hai lần kiểm tra cùng phiên trên journal tạm với phản hồi lưu sẵn cho một báo cáo v2. Chưa xác nhận phiên thật sau chuyển đổi.

Để giới hạn một phiên, thay dấu sao bằng khóa phiên đầy đủ. Để quay lại v1, đặt analyst_version thành v1 và bỏ v2_slot trước khi nhận phiên mới. Phiên đã nhận giữ phiên bản đã lưu. Cấu hình trước chuyển đổi nằm trong var/phase95-before-live trên LIVE.
