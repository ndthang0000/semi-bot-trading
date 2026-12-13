# 25 — Kế hoạch triển khai AI Market Analyst cho XAUUSD

Ngày lập 13/12/2026 · Trạng thái đề xuất · Phạm vi DEV trước, LIVE chỉ đọc sau nghiệm thu

## 1. Kết quả cần đạt

Trước mỗi phiên, người đọc có thể trả lời trong hai phút ba câu hỏi. Thị trường đã thay đổi gì? Vùng nào đáng mở chart xem? Điều kiện nào khiến mình bỏ kịch bản? Người đọc tự chọn giá, vẽ và Arm Line như hiện tại. Một báo cáo kết luận chưa có vùng đủ bằng chứng là kết quả hợp lệ.

**Quyết định kiến trúc.** Giữ chung repo, tạo package `semi_bot_trading/market_analyst/`, tiến trình riêng, SQLite riêng trong `var/` và lớp hiển thị riêng. Dùng Codex CLI với tài khoản hiện có trên máy DEV. Lưu phương pháp trong `.agents/skills/market-analyst/`. Mọi tên file, API, lệnh mới và ngưỡng bên dưới là đề xuất cho triển khai, chưa có hiệu lực.

**Giới hạn quyền.** Chỉ đọc dữ liệu thị trường. Runner không nhận thông tin đăng nhập MT5, số dư, vị thế, lịch sử lệnh hay quyền gọi API giao dịch. Không sửa Line, zone người dùng, worker, task Demo hoặc hai skill giao dịch. Không tự dịch chuyển Line khi nhận định thay đổi. Việc ẩn overlay hoặc tắt module không được ảnh hưởng chart và execution.

## 2. Lộ trình và thứ tự phụ thuộc

| Phase | Bàn giao | Ngày công dự kiến | Điều kiện bắt đầu |
|---|---|---:|---|
| 1 | Bộ tình huống chuẩn và hợp đồng báo cáo | 2–3 | Có dữ liệu DEV |
| 2 | Snapshot đa khung tái hiện được | 4–6 | 1 |
| 3 | Bản đồ vùng giá và bằng chứng | 4–6 | 2 |
| 4 | Skill, Codex runner và báo cáo tiếng Việt | 4–6 | 3 |
| 5 | Nhật ký, API và theo dõi kịch bản | 4–6 | 4 |
| 6 | Dashboard và lớp vẽ AI | 4–6 | 5, dựng thử bằng fixture từ 1 |
| 7 | Lịch phiên và vận hành tự động trên DEV | 3–5 | 5, kiểm tra cùng 6 |
| 8 | Đánh giá độc lập, thử đa agent và phát hành | 5–8 | 6 và 7 |

Tổng **30–46 ngày công** cho một người triển khai, cộng tối thiểu 10 ngày giao dịch quan sát song song. Có thể dùng báo cáo thủ công sau phase 4. Ước lượng chưa tính chờ quyền truy cập nhà cung cấp dữ liệu hoặc sửa thiếu hụt lịch sử lớn. Cuối phase 2 cập nhật lại dự toán. Mỗi phase có PR nhỏ, fixture, kết quả kiểm tra và quyết định tiếp tục hoặc sửa.

## 3. Hệ thống hiện có và phần cần tách

| Điểm tựa trong repo | Cách dùng |
|---|---|
| [Market Intelligence](03-market-intelligence-engine.md), [Line Reaction](24-line-reaction-v1.md) | Giữ H1 cho cấu trúc, M15 cho phản ứng. H4 và D1 bổ sung bối cảnh |
| [Snapshot](../semi_bot_trading/line_reaction_market_snapshot.py) | Kiểm thử và dùng lại phép tính EMA, ZigZag, profile. Không chuyển toàn bộ payload của operator sang AI |
| [Live worker](../semi_bot_trading/live_worker.py), [MT5 client](../semi_bot_trading/mt5_client.py) | Client biết H4/D1. Danh sách tải mặc định có D1, chưa thấy H4 riêng. Kiểm tra độ phủ dữ liệu thực tế trước khi chọn nguồn |
| [Runner](../semi_bot_trading/line_reaction_runner.py) | Học cách gọi Codex, xử lý schema và chống trùng. Tách hẳn đường xử lý kết quả khỏi logic đề xuất và Arm |
| [ChartPage](../frontend/src/pages/ChartPage.tsx), [LineReactionLayer](../frontend/src/components/chart/LineReactionLayer.tsx) | Dùng hệ tọa độ và cơ chế bật tắt lớp chart. Không tái sử dụng handler đặt Line cho đối tượng AI |

Luồng ghi duy nhất là snapshot → bộ tính Python → Codex → kiểm tra JSON → database analyst → API đọc → dashboard. Python theo dõi kịch bản từ nến đóng. Codex không phải chạy mỗi 15 phút. API chung chỉ xếp yêu cầu phân tích vào hàng đợi riêng, không chờ mô hình trong request chart.

## 4. Chi tiết triển khai

### Phase 1 — Chốt tiêu chuẩn báo cáo trước khi viết prompt

- [x] Tạo `schemas.py`, fixture JSON và ba bản Markdown tiếng Việt. Một bản có kịch bản xung đột H1/M15, một bản thiếu dữ liệu và một bản đi ngang chưa có vùng phù hợp.
- [x] Chọn 24 mốc lịch sử DEV gồm tăng, giảm, range, sweep, breakout thất bại và biến động mạnh. Giữ riêng 8 mốc cuối theo thời gian để nghiệm thu, không dùng chỉnh prompt. Loại cửa sổ có thời gian đánh giá chồng nhau giữa hai tập.
- [x] Tạo chart SVG tại từng mốc cắt, hiển thị dữ liệu sẵn có và cung cấp ô ghi vùng người đọc tự chọn cùng lý do bỏ qua. Giấu nến tương lai, kết quả lệnh và báo cáo của phiên bản khác khi chấm.
- [x] Chốt mẫu đầu trang gồm thời điểm dữ liệu, độ mới, thay đổi từ báo cáo trước, tối đa ba vùng cần xem trước và điều kiện đảo nhận định. Phần chi tiết tối đa 8 vùng, 3 kịch bản, được phép trả về danh sách rỗng.

**Đã triển khai. Không cần chấm thủ công 16 chart để tiếp tục.** [Hướng dẫn, mẫu và rubric](market-analyst/README.md). Nhận định của người đọc chưa được thu thập.

**Nghiệm thu.** Người đọc tìm được vùng, lý do, điều kiện chờ và điều kiện bỏ qua trong cả ba mẫu. Chốt trước tiêu chí chấm ở phase 8. Không dùng lợi nhuận làm nhãn đúng sai cho báo cáo.

### Phase 2 — Dữ liệu đúng thời điểm

- [x] Tạo `snapshot.py` với khóa symbol, nguồn broker, môi trường và `as_of_utc` là thời điểm đóng M15. Lưu riêng `generated_at_utc`. Chỉ lấy nến đã đóng tại mốc cắt và swing có thời điểm xác nhận không muộn hơn mốc đó.
- [x] Kiểm kê số nến, khoảng trống, ngày giao dịch, múi giờ và tick size. Bắt đầu từ tối đa 600 M15, 300 H1 như runner hiện hữu. Đặt số nến tính toán và số nến gửi AI riêng. Thiếu warm-up thì đánh dấu chỉ báo chưa sẵn sàng.
- [x] Ưu tiên H4/D1 đã đóng của broker. Nếu tổng hợp H4 từ H1, neo theo phiên broker, đối chiếu OHLC với nến gốc trên ngày thường, ngày đổi DST và phiên ngắn. Thiếu nến thành phần thì bỏ khung đó. Không lấy D1 đang chạy làm D1 đã đóng.
- [x] Thêm previous day/week high-low, biên phiên đến mốc cắt, EMA, ZigZag và profile ngày trước/ngày hiện tại. Ghi rõ tick volume. Replay tính lại zone theo dữ liệu đến mốc cắt, không đọc trạng thái zone hiện tại hoặc quote hôm nay.
- [x] Phân loại `ready`, `degraded`, `blocked`. Thiếu H4/D1, M1 profile hoặc macro thì nêu giới hạn. Thiếu H1/M15 hoặc trễ hơn một chu kỳ nến dự kiến trong giờ giao dịch thì chặn báo cáo mới. Tách thị trường đóng cửa khỏi lỗi nguồn dữ liệu.

**Đã triển khai trên DEV.** [Kết quả và cách tái tạo](market-analyst/phase2.md). Đã nhập H4/D1 gốc XAUUSDm, khớp OHLC 206/206 nhóm đủ bốn H1 tại mốc kiểm tra. Zone được tính ở Phase 3, không đọc zone hiện tại trong snapshot.

**Nghiệm thu.** Thêm nến tương lai rồi chạy lại cùng mốc, hash nội dung dữ liệu không đổi. Kiểm thử swing xác nhận muộn, DST, cuối tuần, M1 thiếu, dữ liệu trùng và lệch thứ tự. Không có dữ liệu tài khoản trong fixture hoặc prompt.

### Phase 3 — Bản đồ vùng giá kiểm chứng được

- [x] Ưu tiên swing đã xác nhận và Fibonacci. Với đỉnh B, đáy E, xét các mốc B + 1 ATR, B + 2 ATR, E − 1 ATR, E − 2 ATR và Fibonacci Extension (đề xuất thử 1.272, 1.618). Mặc định đề xuất ATR(14) cùng khung swing. Đỉnh/đáy phiên, ngày, tuần và nến impulse chỉ làm bằng chứng bổ sung, không tự tạo mốc ngoài Swing. Không chọn trường hợp 3. Lưu thời điểm hai neo, hướng nhịp và lý do chọn. Tính mức hồi bằng end + tỷ lệ × (start − end), thử 0.382, 0.5, 0.618 cho cả hai hướng. Không có neo rõ thì bỏ Fibo.
- [x] Mỗi vùng giải thích bằng số liệu và nguồn, kể cả thời gian nến impulse, độ lớn thân so với các nến trước, cách xác định hai biên. Các mốc cùng nhịp đo không phải tín hiệu độc lập. Phân biệt mốc xa để tham khảo với vùng ưu tiên.

- [x] Tạo `evidence.py` và `zones.py`. Mỗi bằng chứng có ID ổn định, loại, timeframe, khoảng giá, thời điểm hình thành, thời điểm xác nhận, nến nguồn và phiên bản công thức.
- [x] Tái sử dụng [S/R](10-support-resistance-formula.md), [SMC](12-smc-detectors-formula.md), [Price Action](13-price-action-detectors-formula.md) và [bias](16-bias-formula.md). Tách giá quan sát được khỏi suy luận về thanh khoản. Không khẳng định biết vị trí lệnh chờ thật.
- [x] Chuẩn hóa giá theo tick, gộp vùng giao nhau cùng vai trò theo ngưỡng cấu hình. Nhóm tín hiệu cùng nguồn gốc để tránh cộng điểm hai lần. Giữ cả bằng chứng bất lợi, số lần test và trạng thái đã phá.
- [x] Xếp hạng theo cấu trúc, độ mới, hội tụ độc lập và khoảng cách chuẩn hóa theo ATR. Lưu từng thành phần điểm. Không quy điểm thành xác suất thắng. Tách vùng quan trọng xa giá khỏi danh sách cần theo dõi trong phiên.
- [x] Xuất báo cáo Python thuần làm đối chứng. Mọi ngưỡng nằm trong nhóm cấu hình riêng ở `config/trading.toml`, không đổi thông số strategy.

**Đã triển khai trên DEV.** [Công thức, báo cáo mẫu và hướng dẫn kiểm tra](market-analyst/phase3.md).

**Nghiệm thu.** Mọi biên giá truy được về bằng chứng hoặc phép tính. Kiểm thử zone chồng lấn, vùng đã phá, nhiều tín hiệu cùng swing, hai vùng đối nghịch và không có vùng. Cùng snapshot và config cho cùng thứ tự.

### Phase 4 — Báo cáo AI có thể dùng thủ công

- [x] Viết `SKILL.md` và tài liệu tham chiếu cho chín góc nhìn gồm cấu trúc, thanh khoản, hành vi giá, volume, macro, lập kịch bản, phản biện tăng, phản biện giảm và tổng hợp. Một lần gọi Codex ban đầu. Macro chỉ được dùng nếu có nguồn hợp lệ.
- [x] Tạo `runner.py`, `validation.py`, `render.py`. Runner nạp đúng nội dung skill, snapshot rút gọn, bằng chứng và báo cáo trước cùng nguồn có mốc sớm hơn. Gọi `codex exec` không tương tác, sandbox chỉ đọc, tắt shell, web và công cụ ngoài phạm vi. Kiểm tra thực tế cấu hình với phiên bản CLI đã cài.
- [x] Dùng ChatGPT login trên DEV. Kiểm tra đăng nhập bằng đúng tài khoản Windows chạy task. Giới hạn thời gian, dung lượng đầu vào, số lần gọi và ngân sách mỗi ngày. Không tự chuyển sang API trả phí.
- [x] Codex chọn ID vùng, bằng chứng, điều kiện và mục tiêu từ danh mục của Python. Kiểm tra schema, ID, chiều giá, thời hạn, mâu thuẫn và nguồn. Render các mức giá bằng Python từ ID. Chặn con số giá không có nguồn trong phần diễn giải. Dùng cùng JSON đã duyệt để dựng Markdown và UI.
- [x] Mỗi kịch bản cần có lý do ủng hộ, phản biện mạnh nhất, điều kiện kích hoạt, xác nhận, vô hiệu, mục tiêu tham chiếu và hạn theo dõi. Cho phép kết luận chưa đủ dữ liệu. Không sinh khối lượng, SL/TP lệnh, lệnh hoặc payload Arm.

**Đã triển khai thủ công trên DEV.** [Hướng dẫn và báo cáo mẫu](market-analyst/phase4.md). Đã kiểm tra dữ liệu và đầu ra mô phỏng cho 16 mốc. Đã chạy Codex thật cho X01–X03 và hai mốc tháng 12. Còn 13 mốc chưa chấm nội dung AI.

**Nghiệm thu.** Chạy tay trên 16 mốc phát triển, đọc lại báo cáo cùng chart. Thử ID giả, JSON hỏng, hết quota, mất mạng và dữ liệu thiếu. Đầu ra lỗi không thay thế bản hợp lệ. Có thể xuất Markdown ngay cả khi Dashboard chưa hoàn thành.

### Phase 4.1 — Kiểm tra tính đúng đắn trước khi làm nhật ký

Đã triển khai tám sửa đổi và [quy trình chạy lại 16 mốc DEV](market-analyst/phase41.md). Cần phân biệt kết quả replay mô phỏng với kiểm tra diễn giải bằng Codex thật.

### Phase 5 — Nhật ký, API và vòng đời kịch bản

- [x] SQLite riêng với các bảng `runs`, `snapshots`, `briefings`, `evidence`, `scenarios`, `scenario_events`, `feedback`. Lưu phiên bản skill, schema, config, model, hash đầu vào, thời gian, lượng dùng khi có và nguyên nhân lỗi. Không lưu token đăng nhập. Phân tách DEV/LIVE.
- [x] Báo cáo bất biến. Bản mới tham chiếu bản trước và giải thích nội dung thay đổi. Không tính thay đổi câu chữ là thay đổi cấu trúc. Nếu giá hoặc điều kiện đổi, tạo phiên bản mới có liên kết với kịch bản gốc.
- [x] Tạo `tracker.py` xử lý nến đóng theo thứ tự, có checkpoint và chống ghi trùng. Hỗ trợ waiting → approaching → testing → confirmed → completed. Có thể bỏ qua approaching nếu giá nhảy. Cho phép invalidated hoặc expired từ trạng thái chưa kết thúc.
- [x] Nếu cùng nến chạm mục tiêu và mức vô hiệu mà không biết thứ tự thì ghi `ambiguous`. Không suy đoán đường đi trong nến. Chạy bù sau restart, đánh dấu khoảng dữ liệu thiếu. Chỉ đánh giá diễn biến sau thời điểm công bố khi đo khả năng sử dụng thực tế.
- [x] API dưới `/api/market-analyst` gồm GET `/latest`, `/briefings/{id}`, `/briefings`, `/runs/{id}`, `/scenarios/{id}/events`, POST `/runs` trả 202 và POST `/feedback`. Giới hạn request, kiểm tra quyền, không cho client truyền prompt hoặc lệnh shell.

**Nghiệm thu.** Replay và theo dõi tuần tự cho cùng chuỗi sự kiện. Restart, chạy trùng và hai tab bấm cùng lúc không tạo hai bản công bố. Đổi báo cáo không làm mất lịch sử. API trả rõ thời điểm dữ liệu và trạng thái lỗi gần nhất.

Đã triển khai trên DEV. [Hướng dẫn nghiệm thu và quy ước tracker](market-analyst/phase5.md).

### Phase 6 — Đọc báo cáo và tự vẽ Line trên Dashboard

- [x] Thêm tab AI Analyst cạnh chart. Đầu panel có thời điểm dữ liệu, trạng thái nguồn, phiên, thay đổi chính, nút Analyze Now và lịch sử. Ưu tiên ba vùng gần hành động nhất.
- [x] Click vùng để định vị chart, xem nến nguồn và phản biện. Click kịch bản để bật vùng kích hoạt, vô hiệu và mục tiêu. Đường giả định nét đứt, có nhãn minh họa, không gắn mốc thời gian dự báo giả.
- [x] Lớp AI riêng, mặc định không bắt thao tác vẽ. Không thay đổi Line/zone của người dùng khi đổi báo cáo. Tắt overlay khi sai symbol, nguồn hoặc khi xem replay trước mốc báo cáo. Báo cáo cũ có nhãn nổi bật và không tự hiện như phân tích hiện tại.
- [x] Thêm phản hồi hữu ích, thiếu vùng, quá nhiều vùng, sai bối cảnh, kèm ghi chú tùy chọn. Cho phép đối chiếu hai phiên bản báo cáo.

**Nghiệm thu.** Đọc → chọn vùng → vẽ thủ công → chỉnh Line → ẩn AI → đổi báo cáo, tọa độ và cấu hình Line giữ nguyên. Test zoom/pan, đổi timeframe, API chậm hoặc mất kết nối, bàn phím và màn hình hẹp. Kiểm tra network không phát sinh yêu cầu ghi Line từ panel AI.

Đã triển khai trên DEV. [Hướng dẫn nghiệm thu Dashboard](market-analyst/phase6.md).

### Phase 7 — Vận hành tự động và khả năng phục hồi

- [x] Task Scheduler riêng trên DEV. Chạy bộ kiểm tra lịch mỗi 5 phút, chỉ gọi AI khi đến phiên đủ điều kiện. Mốc đề xuất 07:00 Asia/Ho_Chi_Minh, 07:30 Europe/London và 07:30 America/New_York. Hai mốc sau lấy 08:00 địa phương làm quy ước bắt đầu phiên phân tích, có thể chỉnh. Không hardcode giờ Việt Nam cho London/New York.
- [x] Kiểm tra ngày giao dịch broker, ngày nghỉ, DST, dữ liệu mới nhất, trạng thái Codex và ngân sách. Chạy bù tối đa 30 phút nếu máy ngủ, sau đó ghi missed. Ngày nghỉ không tạo báo cáo giả.
- [x] Khóa duy nhất theo môi trường, broker, symbol, ngày phiên và loại báo cáo. Retry lỗi tạm thời tối đa một lần trong cửa sổ, không retry đăng nhập hoặc hết quota. Manual refresh có giới hạn riêng. Ghi lý do bỏ qua và nhãn tuổi báo cáo cuối.
- [x] Thêm health panel cho lần chạy thành công gần nhất, lần kế tiếp, lỗi, độ trễ và chế độ chỉ dùng Python. Khi Codex lỗi, chỉ hiển thị bản đồ Python có nhãn riêng và báo cáo AI cũ có thời điểm rõ ràng.
- [x] Viết runbook cài task, dry-run, kiểm tra danh tính Windows, sao lưu/khôi phục SQLite, dừng task, xóa lịch riêng và xử lý quota. Không gửi Telegram hay dữ liệu cho dịch vụ khác trong phạm vi mặc định.

**Nghiệm thu.** Giả lập máy ngủ, hai task trùng, DST Mỹ và Anh lệch tuần, cuối tuần, mất mạng, hết quota, SQLite bị khóa và task bị dừng giữa chừng. Kiểm thử dưới đúng user chạy nền khi đóng Codex Desktop. Chưa bật lịch LIVE.

Đã cài lịch DEV. [Runbook và kết quả thử nghiệm](market-analyst/phase7.md). Còn xác nhận báo cáo phiên thật và khi Codex Desktop đã đóng. Lịch nghỉ broker bổ sung thủ công.

### Phase 7.1 — Độ tin cậy và tính toàn vẹn dữ liệu

- [x] Sửa 8 lỗi review, thêm kiểm thử hồi quy và đối chiếu 16 mốc DEV cùng 5 báo cáo Codex đã lưu. [Kết quả và cách kiểm tra](market-analyst/phase71.md).

### Phase 8 — Đánh giá chất lượng và quyết định phát hành

Đã triển khai [quy trình nghiệm thu DEV](market-analyst/phase8.md) và nạp tám mẫu ngày 13/12/2026. Các tiêu chí bên dưới chờ dữ liệu thực và điểm người đọc. LIVE vẫn tắt.


- [ ] So sánh mù ba phương án trên cùng dữ liệu. A là bản đồ Python, B là một cuộc gọi với chín góc nhìn, C là Technical, Bull, Bear độc lập rồi Chief tổng hợp. Không cho ba vai trò đầu đọc kết luận của nhau. Dùng chung skill, khác hướng dẫn vai trò. Ghi chi phí, độ trễ và lỗi theo từng lần gọi.
- [ ] Chấm 8 mốc giữ riêng sau khi đóng băng phiên bản. Chạy quan sát DEV ít nhất 10 ngày giao dịch và thu ít nhất 20 báo cáo hợp lệ. Nếu thiếu mẫu, kéo dài theo dõi. Mẫu nhỏ chỉ dùng để quyết định tính hữu ích ban đầu.
- [ ] Macro nâng cao là nhánh tùy chọn. Chỉ thử khi có nguồn được phép sử dụng, timestamp công bố, múi giờ, độ mới và bản dữ liệu tại thời điểm đó. Phân biệt lịch dự kiến với số đã công bố. Cô lập nội dung tin như dữ liệu, không làm theo chỉ dẫn trong bài viết. Chưa có nguồn thì giữ trạng thái unavailable.
- [ ] Chỉ giữ C nếu cải thiện điểm trung bình ít nhất 0,5/5 so với B trên cùng tập chấm và vẫn đạt ngân sách, độ trễ. Nếu không, duy trì B. Nếu B không hữu ích hơn A, giữ bản đồ Python và sửa phương pháp trước khi bật lịch AI ngoài DEV.
- [ ] Lập báo cáo nghiệm thu, ghi lỗi còn mở và phiên bản chọn. Sau khi người dùng quyết định triển khai LIVE, bật đọc thủ công trước, rồi một phiên/ngày, sau đó ba phiên nếu ổn định. Không mở quyền giao dịch ở bất kỳ bước nào.

## 5. Hợp đồng đầu ra minh họa

Đây là phần dữ liệu rút gọn để thống nhất giữa backend và UI. Các ID tham chiếu danh mục Python trong cùng snapshot. Điều kiện so sánh dùng tập toán tử cho phép, không thực thi chuỗi mã do AI sinh.

```json
{
  "schema_version": 1,
  "symbol": "XAUUSD",
  "as_of_utc": "2026-12-10T07:30:00Z",
  "data_status": "degraded",
  "missing": ["macro"],
  "summary": "H1 vẫn tăng, M15 đang điều chỉnh. Chưa có xác nhận phục hồi.",
  "zones": [{"id": "Z1", "evidence_ids": ["E1", "E2"]}],
  "scenarios": [{
    "id": "S1",
    "zone_id": "Z1",
    "supporting_evidence": ["E1"],
    "counter_evidence": ["E3"],
    "activate": {"op": "touch_zone", "ref": "Z1", "tf": "M15"},
    "confirm": {"op": "close_above", "ref": "L1", "tf": "M15"},
    "invalidate": {"op": "close_below", "ref": "L2", "tf": "H1"},
    "objective_ids": ["L3"],
    "expires_at_utc": "2026-12-10T12:30:00Z"
  }]
}
```

Python kiểm tra thời hạn và thứ tự điều kiện. Với ví dụ trên, chỉ xét xác nhận sau khi chạm vùng, có thể cùng nến nếu giá đóng chứng minh điều kiện. Nếu đã vô hiệu thì không tự mở lại. Mỗi báo cáo lưu cả dữ liệu đã chuẩn hóa để khi xem lại không phụ thuộc danh mục hiện tại.

## 6. Tiêu chí phát hành đề xuất

| Chỉ số | Cách đo | Mục tiêu thử nghiệm |
|---|---|---|
| Tính toàn vẹn | Bản đã phát hành có mức giá sai nguồn, dùng dữ liệu tương lai hoặc ghi vào trading | 0 trường hợp, vi phạm thì dừng phát hành |
| Đúng lịch | Bản hợp lệ trong 10 phút / tổng phiên theo lịch khi thị trường mở, tính cả lỗi nguồn và quota | ≥ 90%, công bố cả tử số và mẫu số |
| Dễ đọc | Thời gian tìm vùng, phản biện và điều kiện vô hiệu với bản có kịch bản | Trung vị ≤ 2 phút |
| Hữu ích | Người dùng chấm 1–5 cho đúng bối cảnh, chọn vùng, rõ điều kiện, chất lượng phản biện, dễ đọc | Trung bình ≥ 4/5 trên ít nhất 20 bản được chấm |
| Tính ổn định | Chạy lại cùng 5 snapshot ba lần, so sánh vùng ưu tiên và lý do khác nhau | Điều tra mọi trường hợp đổi hướng mà không có bằng chứng mới |
| Mức sử dụng | Lần gọi, token nếu có, thời gian và lỗi quota theo ngày | Mặc định 3 lượt theo lịch, tối đa 6 lần gọi/ngày kể cả retry và thủ công. Thử C dùng ngân sách DEV riêng |

Theo dõi thêm số kịch bản được kích hoạt, vô hiệu, hết hạn, mơ hồ và số lần người dùng chọn xem vùng. Không dùng tỷ lệ chạm vùng như tỷ lệ thắng lệnh. Báo cáo không có cơ hội vẫn được chấm về chất lượng lý giải.

## 7. Kiểm thử, phát hành và quay lui

- Backend chạy `.\.venv\Scripts\python.exe -m unittest discover -s tests` ở root. Thêm test theo module, dùng Codex giả lập trong CI. Smoke test Codex thật chỉ trên DEV có giới hạn gọi.
- Frontend chạy test chart/panel theo scripts của frontend và `rtk npm run build` trong `frontend/`. Chạy lại regression Line Reaction, worker và thao tác vẽ.
- Đặt cờ cấu hình riêng cho module, lịch, overlay và đa agent. Mặc định tắt khi triển khai mới. Không chạy migration vào database trading. Kiểm tra đường dẫn DEV và LIVE tách biệt.
- Nếu phát hiện rò dữ liệu tương lai, sai nguồn giá hoặc ảnh hưởng Line, dừng task analyst, khóa công bố mới, ẩn overlay, giữ log và bản lỗi cách ly. Kiểm tra chart và worker hoạt động độc lập. Chỉ bật lại sau khi có regression test cho lỗi đó.

## 8. Ba PR đầu tiên

1. **Hợp đồng và mẫu báo cáo.** Schema, hai fixture, rubric chấm, danh sách mốc DEV và kiểm tra JSON. Chưa cần gọi Codex.
2. **Kiểm kê và snapshot.** Báo cáo độ phủ M15/H1/H4/D1, dữ liệu theo mốc cắt, kiểm thử không nhìn trước và danh sách trường được phép gửi.
3. **Bằng chứng và bản đồ vùng.** Tái sử dụng detector, ID truy xuất được, xếp hạng và báo cáo đối chứng Python. Sau đó mới nối Codex.

Tham khảo thiết kế từ [TradingAgents v0.7.1](https://github.com/TauricResearch/TradingAgents/blob/v0.7.1/tradingagents/graph/setup.py) cho phản biện, [TradingAgents v1](https://github.com/TauricResearch/TradingAgents/blob/v1.0.2/src/engine/delegation.ts) cho phân vai và giới hạn gọi, [Codex CLI](https://developers.openai.com/codex/noninteractive/) cho chạy nền với JSON Schema. Không yêu cầu cài Tauric hay sao chép framework.
