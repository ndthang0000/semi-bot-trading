# Phase 8 · Nghiệm thu AI Analyst trên DEV

## Đang thu thập dữ liệu

Ngày 13/12/2026 đã khóa phương pháp 814334240a03 và nạp X17–X24. Lần chuẩn bị đầu với nguồn XAUUSDc bị chặn vì lịch sử DEV đổi từ c sang m tại các mốc khác nhau trên H1 và M15. Bản khóa ban đầu 53a8d7097aca được lưu trữ khi chưa có mẫu, cuộc gọi hay phiếu. Chỉ thay bộ nạp, không thay thuật toán chọn vùng hay tiêu chí chấm.

Mỗi mẫu dùng đúng cửa sổ CSV độc lập 48 nến H1 và 48 nến M15 đã đóng. Chỉ dùng OHLC từ chart gốc, không nối các tuần rời nhau, không gắn nhãn một broker duy nhất. Thiếu H4, D1, EMA200 đủ lịch sử, tick volume, macro và tick size xác thực. Không suy rộng kết quả này cho phân tích đa khung đầy đủ. Báo cáo quan sát theo phiên dùng nguồn XAUUSDm riêng. Không trộn kết quả thử với lịch sử công bố.

## Cách chấm

1. Mở AI Analyst → Nghiệm thu DEV. Đợi đủ cả ba bản cho một mốc. Mở từng bản, tìm vùng, phản biện và điều kiện vô hiệu rồi bấm **Đã tìm xong**. Chấm năm mục từ 1 đến 5. Với bản không có kịch bản, chấm lý do chờ. Điểm được khóa sau khi lưu. Thứ tự ngẫu nhiên, tên phương án ẩn, nội dung vẫn có thể gợi ý phương án.
2. Trong **Báo cáo theo phiên cần chấm**, mở từng bản, tự đo thời gian đọc và nhập số giây. Chỉ bản có kịch bản tham gia thống kê thời gian. Phiếu nghiệm thu độc lập với phản hồi thông thường.
3. Đánh dấu lỗi nghiêm trọng và mô tả khi thấy giá sai nguồn, dùng nến tương lai hoặc tác động giao dịch. Hệ thống dừng phát hành để điều tra. Không xóa phiếu để tiếp tục.

A dùng bản đồ Python. B dùng một lượt Codex với chín góc nhìn. C dùng ba nhận định độc lập rồi Chief tổng hợp. 8 × 5 lượt cộng 10 lượt chạy lại B ở năm mốc đầu. Đối chiếu hash đầu vào, vùng ưu tiên, văn bản lý do và hướng. Khác câu chữ chưa chứng minh khác lập luận. Kiểm tra thủ công khi đổi hướng.

Chỉ hiện điểm phương án sau đủ 8 bộ cho cùng người chấm. Nếu B không hơn A, giữ A và xem lại phương pháp. C phải hơn B ít nhất 0,5 điểm, đủ ngân sách và thời gian. Hiện C cần 12 lượt mỗi ngày cho ba phiên, vượt trần 6. Điều kiện quan sát gồm 10 ngày có báo cáo, 20 bản hợp lệ được chấm, điểm trung bình ít nhất 4, trung vị đọc tối đa 120 giây và ít nhất 90% phiên mở đúng hạn 10 phút. Tính cả phiên thiếu báo cáo. Không tự bật LIVE khi đạt.

## Vận hành

Task SemiBotTrading-Analyst-DEV kiểm tra mỗi 5 phút. Giờ Việt Nam từ 20h30 đến trước 23h30 kể cả cuối tuần cho phép tối đa hai lượt thử mỗi ngày trong trần chung sáu lượt. Ưu tiên tác vụ báo cáo. Tối thiểu 25 ngày nếu đủ hạn mức. Lỗi tạm thời được thử lại có giới hạn. Nếu hết lượt thử thì xem lỗi trong metrics.json và xử lý trước khi kết luận. Cần máy chạy và Codex CLI đã đăng nhập.

Tệp cục bộ var/market-analyst-features.json có bốn cờ boolean module, schedule, multi_agent, overlay. Thiếu tệp thì mặc định tắt. Đặt multi_agent thành false để tạm dừng thử nghiệm, schedule thành false để dừng lịch, module thành false để dừng tạo báo cáo và minh họa. Giữ lịch sử để đối chiếu. Nếu đổi phiên bản đã khóa, không gộp kết quả. Không tự xóa hoặc thay phiên bản.

Các lệnh PowerShell từ thư mục DEV sau khi kích hoạt .venv

```powershell
python -m scripts.analyst_backup
python -m semi_bot_trading.market_analyst.evaluation freeze
python -m semi_bot_trading.market_analyst.evaluation prepare
python -m semi_bot_trading.market_analyst.evaluation report
```

Hai lệnh freeze và prepare chỉ cần cho lần khởi tạo. Báo cáo tự cập nhật theo lịch vào var/market-analyst-phase8/acceptance.md và metrics.json. CLI không cung cấp giá tiền. Dùng số lượt, token khi có và thời gian từng cuộc gọi để đối chiếu. Thời gian C là tổng xử lý, chưa chứng minh độ trễ thực tế ngoài DEV. Không dùng tỷ lệ chạm vùng như tỷ lệ thắng.

## Triển khai chỉ đọc trên LIVE

API của checkout semi-bot-trading dùng quyền đăng nhập hiện có để đọc các báo cáo đã công bố trong journal của checkout semi-bot-trading-dev cùng thư mục cha. SQLite mở với mode=ro và query_only. Không đăng ký API tạo báo cáo, phản hồi, chấm điểm hoặc worker Codex ở LIVE. API trả 503 nếu không đọc được journal. Kiểm tra nguồn và thời điểm báo cáo trước khi dùng minh họa. Lịch và dữ liệu đánh giá tiếp tục thuộc DEV.
