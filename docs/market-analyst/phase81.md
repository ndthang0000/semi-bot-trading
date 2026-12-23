# Phase 8.1 · Lịch sử vàng Standard

Ngày 14/12/2026, cả DEV và LIVE dùng mt5:XAUUSDm cho nến XAUUSD. Trước khi ghi, đã dùng SQLite online backup cho hai trading.sqlite3 và nhật ký DEV. Bản sao, SHA-256, dữ liệu MT5 và kết quả đối chiếu nằm trong var/phase81-20261214 của DEV. Giữ thư mục này riêng tư vì chứa cả dữ liệu tài khoản.

## Phạm vi

Mỗi database có 236.668 nến đóng sau chuyển đổi. Dữ liệu MT5 bắt đầu từ mốc lịch sử cũ của từng khung. Bảng xau_legacy_archive giữ nguyên 166.170 bản ghi cũ gồm 93.147 nến Cent và 73.023 nến CSV. Bảng candles giữ ID theo symbol, timeframe và open_time. Các trigger trên candles, live_candles và analyst_candle_overlaps từ chối nguồn khác cho XAUUSD. Nếu cần thử CSV, dùng database thử nghiệm riêng. Không đổi tên nguồn để bỏ qua kiểm tra.

Các báo cáo, kết quả backtest, vùng đã lưu, Line và lệnh cũ giữ nguyên. Khi chạy lại backtest, giá Standard có thể làm thay đổi kết quả. Giao diện hiện tại chỉ chọn Standard. Replay cho xem báo cáo Cent lưu trữ. Nến dẫn chứng của báo cáo cũ đọc từ snapshot hoặc kho cùng nguồn. Đồ thị chính dùng Standard.

## Kiểm chứng

Chạy từ DEV sau khi kích hoạt .venv

~~~powershell
python -m scripts.replay_market_analyst_dev
python -m scripts.replay_market_analyst_dev --legacy-archive var/phase81-20261214/dev.sqlite3
python -m scripts.audit_market_analyst_phase71 --legacy-archive var/phase81-20261214/dev.sqlite3
~~~

Cùng 16 mốc thời gian cho 80 kịch bản kiểm thử Standard và 54 kịch bản Cent. chart_match so với OHLC gốc của bộ Cent nên giá Standard có thể khác. Không coi đây là số giao dịch hay bằng chứng về lợi nhuận. Khoảng trống theo lịch thị trường gần đúng và thiếu macro vẫn được báo, không tự điền giá.

Phiên bản Phase 8 d5733ed58006 chỉ đổi routes.py so với bản 814334240a03. Đã lưu manifest cũ, tái tạo và so khớp hash cùng gói đầu vào của cả tám mẫu trước khi khóa lại. Chưa có cuộc gọi thử, phiếu chấm hay báo cáo theo lịch được gộp. Mẫu đánh giá mù vẫn là CSV gốc.

## Khôi phục

Nếu cần khôi phục, giữ nguyên các bản sao gốc. Sao lưu trạng thái mới và kiểm tra SHA-256 trước. Thử khôi phục vào đường dẫn riêng. Đối với LIVE, đối chiếu giao dịch, Line và dữ liệu phát sinh sau mốc sao lưu trước khi chuyển đổi. Tránh ghi đè toàn bộ database đang chạy. Không dùng scripts/standardize_xau.py để đồng bộ định kỳ. Bản MT5 cố định chỉ phù hợp với lần di chuyển này.
