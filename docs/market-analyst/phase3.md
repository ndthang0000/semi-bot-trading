# Phase 3 · Bản đồ vùng giá XAUUSD

Đây là báo cáo đối chứng bằng Python trên snapshot DEV. Không gọi LLM, không tải dữ liệu bổ sung, không ghi zone, Line hay lệnh. Không dùng tỷ lệ thắng để gán điểm.

## Nghiệm thu nhanh

1. [Bản 10/12/2026 lúc 10:30 Việt Nam](../../var/market-analyst-zones/map-4a81ff4698ce578d.md). Mở vùng 3767.069–3772.643. Nhịp H1 từ 3717.630 tới 3854.346 cho mức hồi 0,618 bằng 3769.856. Giá mở nến impulse 3768.195 nằm trong vùng. Bỏ bằng chứng impulse chỉ ảnh hưởng điểm, không tạo hoặc di chuyển mốc.
2. [Bản cuối phiên 11/12/2026 lúc 22:00 UTC](../../var/market-analyst-zones/map-450105749074ae53.md). Kiểm tra đỉnh B 3740.146, đáy E 3683.321, Extension trên B 3755.602 và mức B + 1 ATR 3759.542. Bảng hồi chỉ ra vì sao ba mốc H1 đã bị loại. Báo cáo là lịch sử, không phải tín hiệu trực tiếp.
3. Mở file JSON cùng tên. Với mỗi vùng tra seed_ids, supporting_ids và opposing_ids trong evidence. Xem times qua candle_times, confirmed_at và details.anchors. audit giữ cả mốc bị loại. Chỉ priority_ids được đánh dấu sao.
4. File trong var sinh trên máy DEV. Để tái tạo từ root, chạy hai lệnh dưới đây và thay đường dẫn snapshot bằng tên mà lệnh đầu in ra nếu hash thay đổi.

```powershell
.\.venv\Scripts\python.exe -m semi_bot_trading.market_analyst.snapshot --source mt5:XAUUSDm --as-of 2026-12-11T22:00:00Z
.\.venv\Scripts\python.exe -m semi_bot_trading.market_analyst.zones .\var\market-analyst-snapshots\3d0f3a3b0d6446bb10fdf85d9ddc95be4784429066c38bbc1058589894e8395a.json
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_market_analyst*.py"
```

## Công thức phiên bản 1

Cấu hình nghiên cứu ở [market_analyst.zones](../../config/trading.toml). Các detector dùng tham số của project và chạy lại trên nến đóng trong snapshot. Không lấy bảng price_zones hiện thời. H1 xác định bias từ swing và BOS/CHOCH, M15 cung cấp giá đóng tham chiếu. Snapshot blocked dừng phân tích.

- Mỗi khung H1/H4/D1 dùng hai điểm ZigZag xác nhận cuối, khác loại, khác thời gian, đúng chiều giá và biên độ ít nhất 1 ATR(14) của khung đó. Bỏ khung thiếu hoặc nhịp không rõ, không tìm ngược một nhịp thuận ý.
- B là đỉnh, E là đáy. Hồi tại end + r × (start − end) cho r bằng 0,382 / 0,5 / 0,618. Nhịp tăng cho hỗ trợ và nhịp giảm cho kháng cự. Chiếu hai phía B + k × ATR và E − k × ATR với k bằng 1 hoặc 2. Extension bằng B + (r − 1) × (B − E) hoặc E − (r − 1) × (B − E), r bằng 1,272 hoặc 1,618.
- Mỗi mốc được làm tròn theo tick, mở rộng mỗi bên 0,08 ATR H1, tối thiểu một tick. Chỉ gộp vùng giao nhau cùng vai trò, tổng độ rộng tối đa 0,36 ATR H1. Khoảng cách đến biên gần nhất tính theo ATR H1.
- Từng mốc phải vượt kiểm tra trước khi gộp. Sau khi hai neo xác nhận, chỉ đếm một lần cho chuỗi H1 chạm liên tục. Đóng H1 dưới hỗ trợ hoặc trên kháng cự loại mốc. Loại cả vùng sai phía giá M15 hay thiếu lịch sử H1 để xác minh. Vùng gộp tính từ xác nhận muộn nhất. Đây là kiểm tra hồi cứu bằng biên tại cutoff, không phải nhật ký biến động ATR từng nến.
- Bằng chứng phụ gồm S/R, FVG còn hiệu lực, biên phiên/ngày/tuần và nến displacement có thân ít nhất 1,8 lần trung vị 20 nến trước. Không tạo mốc từ các nguồn phụ. Nhóm trùng nhịp hoặc chung nến nguồn không cộng lặp. Các biên phiên/ngày/tuần chỉ giải thích. Đây là quy tắc khử trùng theo nguồn, không chứng minh độc lập thống kê.
- Điểm cấu trúc lấy mức cao nhất trong nhóm, Swing 35, hồi 29, offset/extension 20. Độ mới tối đa 20, trừ 5 mỗi lần test đến 0. Hội tụ cộng 8 mỗi nhóm thêm, tối đa 3 nhóm. Khoảng cách tối đa 20, giảm tuyến tính về 0 ở 2 ATR. Mỗi ý phản biện trừ 6. Ưu tiên vùng trong 2 ATR trước, sau đó điểm giảm dần, khoảng cách tăng dần, ID. Tối đa 8 vùng và 3 sao, chấp nhận không có sao.

Các ngưỡng là mặc định nghiên cứu, chưa được kiểm định lợi nhuận. Cả hai báo cáo mẫu đều thiếu macro và có khoảng nghỉ H1. Bản cuối tuần còn thiếu profile hiện tại. Các phần này không được suy diễn thành bằng chứng.
