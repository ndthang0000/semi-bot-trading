# Phase 4 · Đọc báo cáo Codex trên DEV

## Nghiệm thu nhanh

Mở hai bản cùng nguồn XAUUSDm ngày 10/12/2026 theo giờ Việt Nam.

1. [10:30](../../var/market-analyst-briefings/2026-12-13-01/briefing.md). Đối chiếu Z2 với Fibo hồi 0,5 tại 3785,988 trong [bản đồ Python](phase3.md). Đọc hai hướng phản ứng và phá vùng, xem điều kiện vô hiệu từng hướng.
2. [14:30](../../var/market-analyst-briefings/2026-12-13-02/briefing.md). Kiểm tra phần thay đổi và vùng ưu tiên mới quanh Fibo 0,618. So bằng giá và điểm neo vì Z1, Z2 chỉ có nghĩa trong một bản.
3. [X03 · Không có vùng gần](../../var/market-analyst-briefings/2026-12-13-05/briefing.md). Có vùng tham khảo nhưng không có kịch bản. Hai bản cùng nguồn XAUUSDc trước đó là [X01](../../var/market-analyst-briefings/2026-12-13-03/briefing.md) và [X02](../../var/market-analyst-briefings/2026-12-13-04/briefing.md).

Các file trong var nằm trên máy DEV. Đây là replay lịch sử. Từ [Phase 4.1](phase41.md), hạn theo dõi dự kiến là 16 nến M15 theo lịch giao dịch kể từ mốc dữ liệu. Thời hạn đã qua không được hiểu như tín hiệu mới. Mọi bản đều thiếu dữ liệu macro.

## Chạy lại

Từ thư mục gốc DEV, dùng giờ UTC của nến M15 đã đóng. Lệnh đầu chỉ kiểm tra dữ liệu. Lệnh sau tính một lượt Codex, kể cả nếu mô hình trả kết quả lỗi.

```powershell
.\.venv\Scripts\python.exe -m semi_bot_trading.market_analyst.runner --source mt5:XAUUSDm --as-of 2026-12-10T03:30:00Z --preview
.\.venv\Scripts\python.exe -m semi_bot_trading.market_analyst.runner --source mt5:XAUUSDm --as-of 2026-12-10T03:30:00Z --run
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_market_analyst*.py"
```

Mỗi lần chạy thật tạo một thư mục ngày và số lượt tại var/market-analyst-briefings. Không xóa thư mục lượt trong ngày vì chúng cũng đánh dấu ngân sách. Giới hạn 6 lượt mỗi ngày giờ Việt Nam, không retry tự động. Không phải hạn mức token của ChatGPT. Dùng codex login status để kiểm tra ChatGPT. Môi trường chạy loại trừ API key, giới hạn 56.000 byte đầu vào, timeout 180 giây. Không mở worker, không dùng LIVE và không chạy định kỳ.

## Kiểm tra nguồn

- [Skill](../../.agents/skills/market-analyst/SKILL.md) và [phương pháp](../../.agents/skills/market-analyst/references/method.md) được ghép với dữ liệu rút gọn, lưu trong prompt.txt. Khi dùng --run, nội dung này được gửi tới Codex bằng tài khoản ChatGPT. Không gửi tài khoản MT5, Line hoặc lệnh.
- [Runner](../../semi_bot_trading/market_analyst/runner.py) dựng lại snapshot và bản đồ từ DEV chỉ đọc, lấy bản đã duyệt gần nhất có cùng nguồn, symbol và mốc sớm hơn. Các mốc có thể cách nhau nhiều ngày. Không tải ngữ cảnh phiên Codex trước. Một lần gọi cho chín góc nhìn.
- [Validation](../../semi_bot_trading/market_analyst/validation.py) giới hạn lựa chọn ở vùng gần. Sau khi M15 chạm, phản ứng cần M15 đóng ra ngoài biên theo hướng hồi, phá vùng cần H1 đóng qua biên. H1 đóng qua biên đối diện vô hiệu kịch bản. Mốc đối chiếu là biên gần nhất của vùng tiếp theo vượt qua cả giá và biên xác nhận theo hướng đó. Cần bằng chứng hai chiều. Đây là quy ước ban đầu, chưa backtest.
- [Render](../../semi_bot_trading/market_analyst/render.py) dựng briefing.md từ cùng dữ liệu với approved.json. Tra briefing.scenarios, briefing.levels, packet.choices, packet.evidence và packet.candles để kiểm tra. Các giá được in từ Python. Kiểm tra ID, hình học, cấu trúc và bộ lọc văn bản không chứng minh mọi suy luận bằng ngôn ngữ tự nhiên là đúng.
- Nếu có failed.json, lần chạy đó không được chọn làm báo cáo trước. Khi hết lượt, chờ ngày tiếp theo. Không có tự chuyển sang API tính phí.

## Kết quả kiểm tra DEV ngày 13/12/2026

Đã đối chiếu 48 nến H1 và 48 nến M15 với chart gốc cho từng mốc X01–X16. [Kết quả preview](../../var/market-analyst-briefings/dev-preview.json). Kiểm tra validate/render với đầu ra mô phỏng cho từng lựa chọn hợp lệ và các mốc không có lựa chọn. X01–X03 đã chạy Codex thật. X04–X16 chưa được đánh giá nội dung AI, không tính preview vào mẫu chấm chất lượng. Không dùng 8 mốc kiểm định. Năm báo cáo thật dùng 5/6 lượt trong ngày, gồm cả hai mốc tháng 12.
