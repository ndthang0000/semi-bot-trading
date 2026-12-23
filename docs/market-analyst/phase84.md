# Phase 8.4 — Kiểm chứng AI Analyst sau khi tách LIVE

**Trạng thái** · Kế hoạch ngày 15/12/2026, chưa nghiệm thu. Mọi giờ bên dưới theo Việt Nam (UTC+7). Tham chiếu [Phase 8.3](phase83.md) và [quy tắc tracker](phase82.md).

## Mục tiêu và phạm vi

Chứng minh LIVE có thể tự tạo đúng một báo cáo cho mỗi phiên đủ điều kiện, dùng đúng nến đóng XAUUSDm, theo dõi được kịch bản và hiển thị rõ khi dữ liệu hoặc phân tích đã cũ. DEV chỉ gọi AI khi có yêu cầu thủ công. Người dùng không cần chấm X16.

Mốc kiểm tra lúc 19:25 ngày 15/12 cho thấy task AI DEV đã tắt, LIVE ở trạng thái Ready, lần kiểm tra lịch gần nhất lúc 19:23. Phiên mới nhất trong journal là London mang khóa DEV từ trước migration. Đây là lịch sử hợp lệ. Chưa có bằng chứng phát hành tự động đầu tiên của LIVE tại mốc này.

### Nguyên tắc thực hiện

- Đọc SQLite vận hành bằng mode=ro hoặc bản sao online nhất quán. Lưu bằng chứng tại var/phase84/<ngày-giờ>/ theo môi trường, loại thông tin đăng nhập và dữ liệu tài khoản.
- Dùng thư mục tạm, database sao chép, đồng hồ giả và phản hồi Codex lưu sẵn cho thử nghiệm lỗi, chạy lặp, ghi feedback và khởi động lại. Không đổi giờ Windows, tắt MT5, sửa journal thật, tạo lệnh hay dừng worker giao dịch.
- Dùng các lần gọi AI tự nhiên theo lịch. Không tiêu thêm lượt Codex chỉ để kiểm thử. Hai môi trường vẫn dùng chung tài khoản Codex và terminal Exness. Đánh giá rủi ro hết hạn mức riêng với kiểm tra độc lập dữ liệu.
- Không thay đổi phương pháp phân tích, tự động vẽ Line, bật lại Multi-agent hoặc triển khai Market Memory trong đợt này.

## 1. Thu bằng chứng vận hành thật

| Phiên dự kiến | Mốc chạy | Kiểm tra lần đầu | Mốc chốt cửa sổ 30 phút |
|---|---|---|---|
| New York 15/12 | 19:30 | 19:33–19:40 | 20:03 |
| Asia 16/12 | 07:00 | 07:03–07:10 | 07:33 |
| London 16/12 | 14:30 | 14:33–14:40 | 15:03 |

Các mốc chốt là lượt kiểm tra kế tiếp sau khi hết cửa sổ. Nếu thực hiện muộn, truy lại lịch sử từ journal và log. Dùng lịch trong config/market-analyst.toml với múi giờ từng phiên cho những ngày khác. Ghi riêng phiên nghỉ hợp lệ. Nếu thiếu bằng chứng thì quan sát phiên cùng loại tiếp theo.

- [ ] Chụp cấu hình task, đường dẫn Python, thư mục chạy, trigger, lần chạy cuối, mã thoát và thời điểm kiểm tra lịch. Kiểm tra cả hai task nến và hai task AI.
- [ ] Nối analyst_slots → analyst_attempts → runs → snapshots → briefings → scenarios theo ID. Đối chiếu metadata, tệp đã duyệt và nội dung API trả về. Ghi giờ dự kiến, giờ đóng M15, giờ bắt đầu, giờ công bố, số lần gọi, phiên bản và nguồn.
- [ ] Mỗi phiên mới có khóa LIVE, snapshot LIVE, đúng nguồn mt5:XAUUSDm và đúng một bản published. Mục tiêu công bố trong 10 phút từ giờ phiên. Phân biệt trễ, retry hợp lệ, bỏ lỡ và công bố trùng. Mã thoát task bằng 0 chưa đủ chứng minh đã phát hành.
- [ ] DEV không có lượt gọi tự động mới trong cùng thời gian. Không tính hoạt động đọc báo cáo, đồng bộ nến hay cập nhật tracker là gọi Codex.

**Đầu ra** · sessions.csv và bảng đối chiếu ba phiên. Nếu một phiên lỗi, giữ bằng chứng trước khi thử lại. Tiếp tục các kiểm tra độc lập trong lúc chờ.

## 2. Kiểm tra độc lập và phục hồi

| Mã | Phép thử | Điều kiện đạt |
|---|---|---|
| ISO-01 | Kiểm tra API, worker, scheduler, script cài đặt, đồng bộ nến và task Windows. Chạy bản sao LIVE ở thư mục không có checkout DEV bên cạnh, chặn truy cập đường dẫn DEV trong test. | Tạo, đọc, theo dõi và xuất báo cáo thành công. Chỉ script chuyển đổi một lần được phép tham chiếu journal DEV. |
| ISO-02 | Bật nhầm schedule và multi_agent trên bản sao DEV, gọi tick và kiểm tra đường dẫn CLI. | Không phát sinh gọi mô hình tự động, không ghi vào LIVE. Thao tác thủ công DEV vẫn dùng dữ liệu DEV. |
| ISO-03 | Đọc API khi chưa đăng nhập, thử gọi endpoint tạo báo cáo trên LIVE và ghi đánh giá hợp lệ trên bản sao. | API yêu cầu đăng nhập, LIVE chặn tạo báo cáo qua API, ghi đúng bảng phản hồi được phép. Không đổi trading DB hoặc journal bên kia. |
| SCH-01 | Mô phỏng hai tick đồng thời, tick lặp, bỏ lỡ lúc máy ngủ, tiến trình chết sau claim và sau publish. | Không công bố trùng, không kẹt running vô thời hạn. Retry có lý do, tối đa hai lần thử trong cửa sổ hiện hành. Ghi rõ nếu có khả năng tốn thêm lượt gọi sau crash. |
| SCH-02 | Giả lập mất đăng nhập, hết quota, mất mạng, thiếu nến, journal thiếu hoặc bị khóa, ghi Markdown thất bại. | Giữ bản đã duyệt, có dấu hiệu lỗi để truy vết, không tạo journal trắng thay thế, không gọi lại AI chỉ để xuất lại tệp. |
| SCH-03 | Kiểm thử đầu ngày Việt Nam, DST London/New York, cuối tuần, lịch nghỉ và sau đăng nhập lại Windows. | Đúng phiên, không gọi bù ngoài cửa sổ. Ghi rõ giới hạn khi máy ngủ hoặc người dùng chưa đăng nhập. |

## 3. Đối chiếu lịch sử, dữ liệu và phân tích

- [ ] **MIG-01** · So bản backup trước chuyển với journal LIVE theo ID và nội dung 11 báo cáo gốc, gồm 5 current, 2 replay XAUUSDm và 4 replay XAUUSDc. Kiểm tra 12 snapshot, 206 bằng chứng, 19 kịch bản và 36 tệp gốc. Đối chiếu hash tệp theo đường dẫn tương đối. Cho phép sự kiện tracker mới và bản ghi phiên bản mới. Không dùng tổng số hàng sau migration làm tiêu chí duy nhất.
- [ ] **MIG-02** · Chạy integrity_check và foreign_key_check trên bản sao. Thử phục hồi backup LIVE vào thư mục tạm, đọc đủ các báo cáo qua API và xác minh không ghi đè bản đang chạy.
- [ ] **DATA-01** · So 100 nến đóng gần nhất mỗi khung M1, M5, M15, H1, H4, D1 với dữ liệu terminal Exness XAUUSDm tại cùng cutoff. So UTC, OHLC theo độ chính xác symbol, tick volume khi có. Tách khoảng nghỉ hợp lệ khỏi gap chưa giải thích. Không dùng giá đang hình thành.
- [ ] **DATA-02** · Với mỗi phiên thật, dựng lại snapshot từ nến đóng tới as_of. Kiểm tra M1 không quá 7 phút, M15 không quá 20 phút lúc kiểm tra đầu vào, H1 đủ đến giờ tương ứng. Đối chiếu H4/D1 gần nhất theo lịch broker. Không có nến tương lai hoặc dữ liệu Cent trong phân tích current.
- [ ] **ZONE-01** · Kiểm tra mọi Zone ưu tiên của ba phiên. Đối chiếu giờ và giá Swing đã xác nhận, hướng và hai điểm neo Fibonacci, tỷ lệ, ATR, vị trí ngoài Swing, nến Impulse và lý do chọn vùng. Tính lại từ OHLC độc lập với kết quả engine. Nếu thiếu mẫu, dùng replay đã lưu để bao phủ Fibo 0.5, 0.618 và mốc ngoài Swing 1–2 ATR. Không ép AI chọn đủ mọi loại.
- [ ] **TRACK-01** · Dựng lại timeline sau công bố. Loại râu nến trước công bố, kiểm tra chạm, xác nhận theo nến đóng, vô hiệu, hết hạn, dữ liệu thiếu và backfill. So thời điểm, trạng thái, MFE/MAE và liên kết phiên trước. Chạy lại hai lần không sinh sự kiện trùng. Đánh dấu kịch bản còn mở để theo dõi, không tự kết luận kết quả.

**Đầu ra** · migration.json, candles.csv, zones.csv, scenarios.csv. Mỗi sai lệch kèm ID báo cáo, thời gian UTC, giá kỳ vọng, giá quan sát và cách tái hiện. Ba phiên đủ kiểm tra luồng vận hành, chưa đủ đánh giá lợi nhuận hay hiệu quả dự báo.

## 4. Kiểm tra giao diện

Chạy desktop và mobile trên dữ liệu thật ở chế độ đọc. Dùng API giả lập cho lỗi và các thao tác ghi.

- [ ] LIVE hiển thị đúng nguồn, phiên, thời gian lập, tuổi báo cáo và thời điểm M1. Khi phiên mới thất bại, báo cáo cũ vẫn đọc được và có cảnh báo rõ. Kiểm tra cả mất heartbeat trên 11 phút và báo cáo quá 24 giờ.
- [ ] Phân biệt giá đang trong vùng với kịch bản chờ nến đóng. Kiểm tra khi tracker chậm, thiếu nến hoặc kịch bản đã hết hạn.
- [ ] BUY xanh, SELL đỏ, vùng chưa rõ hướng có nhãn riêng. Bật nhiều vùng, bấm lần hai chỉ bỏ vùng đó. Đổi báo cáo, nguồn và replay không để sót minh họa sai hoặc lộ giá tương lai. Không tạo hay sửa Line thật.
- [ ] LIVE không hiển thị điều khiển DEV hoặc thông báo nhầm môi trường. Kiểm tra lịch sử Cent chỉ xuất hiện khi chọn đúng nguồn replay. Đánh giá cũ và mới được phân biệt.

## 5. Xử lý phát hiện và nghiệm thu

| Mức | Ví dụ | Quyết định |
|---|---|---|
| P0 | Ghi chéo dữ liệu, ảnh hưởng giao dịch, mất lịch sử, công bố sai nguồn hoặc dùng dữ liệu tương lai | Dừng phát hành AI bị ảnh hưởng, giữ bằng chứng, khoanh vùng và khôi phục thành phần lỗi. |
| P1 | Mất phiên không cảnh báo, công bố trùng, sai hướng Zone, tracker hoặc UI gây hiểu nhầm | Sửa và kiểm thử lại trước khi chốt Phase 8.4. |
| P2 | Lỗi trình bày, cải tiến thao tác hoặc cảnh báo phụ | Ghi backlog với bước tái hiện và tiêu chí sửa cho Phase 9. |

Mỗi lỗi cần có test tái hiện, bản sửa trên DEV và kết quả kiểm tra lại. Nếu sửa file tham gia fingerprint, ghi nhận phiên bản thay đổi trước khi triển khai. Backup thành phần liên quan, chỉ đưa bản sửa đã kiểm tra sang LIVE, giữ nguyên khác biệt giữa hai checkout. Khi rollback, ưu tiên khôi phục code và giao diện phù hợp schema. Không ghi đè journal có dữ liệu mới hoặc khôi phục trading DB để xử lý lỗi AI.

### Điều kiện chốt

- [ ] Có bằng chứng cả ba loại phiên thật hoạt động sau migration, không có lượt tự động trên DEV và không có báo cáo trùng. Nếu phải sửa luồng phát hành, kiểm tra lại phiên bị ảnh hưởng sau sửa.
- [ ] Lịch sử và tính toàn vẹn đạt, không còn sai lệch dữ liệu quan trọng chưa giải thích, không còn P0/P1 mở.
- [ ] Chạy toàn bộ unittest backend, npm test, npm run build và git diff --check ở cả hai checkout. Chạy hồi quy X16 tự động bằng dữ liệu sẵn có nếu sửa logic phân tích. Không yêu cầu người dùng chấm thủ công.
- [ ] Lập báo cáo phase84-audit.md gồm kết quả từng mã, bằng chứng, lỗi đã sửa, giới hạn và quyết định chuyển Phase 9. Nếu thiếu bằng chứng, ghi rõ mục đang chờ và thời điểm kiểm tra lại. Chỉ chốt commit các thay đổi thuộc phạm vi đã rà soát.
