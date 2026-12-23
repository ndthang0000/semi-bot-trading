# Phase 9.5 · Market Analyst Skill 2.0 cho XAUUSD

**Kế hoạch đề xuất** · Phụ thuộc [Phase 9](phase9.md) cho quản lý phiên bản và triển khai. Mục tiêu là giúp người đọc quyết định vùng nào nên mở trên chart, vì sao đáng xem, điều gì đang chống lại nhận định và cần chờ nến nào. Người đọc tiếp tục tự vẽ Line.

## 1. Học gì từ TradingAgents

Mốc tham chiếu [TradingAgents 1441337](https://github.com/TauricResearch/TradingAgents/tree/1441337941cfca71085719daa1997cb3a4335694/specs/skills) trên bản clone. Viết hướng dẫn riêng bằng ngữ cảnh XAUUSD. Không cài runtime TradingAgents hoặc sao chép bộ prompt. Tên skill dưới đây chỉ nguồn phương pháp.

| Tham chiếu | Cách áp dụng | Cách kiểm chứng |
|---|---|---|
| technical-analysis | Tách cấu trúc, động lượng, biến động và thanh khoản. So giá phản ứng ở đâu, khi nào, mạnh bao nhiêu theo ATR | Mỗi nhận định có nến, khung và mốc đối chiếu. Không coi nhiều biến đổi của cùng nhịp giá là nhiều xác nhận độc lập |
| market-brief | Dẫn đầu bằng thay đổi quan trọng nhất từ báo cáo trước và ảnh hưởng tới vùng đang quan sát | Đối chiếu diễn biến với nến đóng. Không quy nguyên nhân cho tin tức khi thiếu nguồn |
| scenario-analysis | Nêu giả thuyết chính nếu đủ chứng cứ, phương án đối lập và dấu hiệu phân biệt | Hai kịch bản khác điều kiện hoặc cơ chế. Không ép đủ ba hướng, không gán xác suất |
| thesis-review | Tìm phản biện mạnh nhất, giả định nhận định sai rồi truy nguyên, nêu tín hiệu cảnh báo sớm | Phản biện trỏ tới bằng chứng khác luận điểm, chỉ ra điều còn chưa biết và mốc khiến phải đánh giá lại |
| full-analysis | Phân vai theo câu hỏi, tổng hợp bất đồng, bỏ phần thiếu dữ liệu. Dùng báo cáo trước để đặt câu hỏi | Một lần gọi Codex bình thường, không gọi con. Bản cũ không tự trở thành chứng cứ cho hiện tại |
| risk-assessment | Mô tả khoảng trống dữ liệu, biến động bất thường, khoảng cách tới vùng và rủi ro diễn giải | Tách giới hạn dữ liệu khỏi luận điểm kỹ thuật. Không đề xuất khối lượng hay quản lý lệnh |
| macro-outlook | Học cách nêu giới hạn phạm vi | Chưa có nguồn vĩ mô đã xác minh. Không bịa sự kiện, DXY, Fed, lãi suất hay nguyên nhân thị trường |

**Phạm vi bộ nhớ** · Chỉ dùng một báo cáo cùng nguồn, cùng chế độ đã có trước cutoff và diễn biến có thể biết đến cutoff. Truy vấn nhiều ngày, vòng đời Zone, học từ Line và sở thích cá nhân dành cho Phase 10–12.

## 2. Hình dung đầu ra trước khi viết code

Ví dụ minh họa dùng số giả định, không phải báo cáo hiện tại. Khi nhấn tên vùng, chart vẫn bật/tắt vùng như Phase 8.4.

> **Điều đã thay đổi** · Từ phiên Á, giá đã vượt đỉnh phiên rồi đóng M15 trở lại dưới đỉnh. H1 vẫn giữ đáy gần nhất.
>
> **Vùng ưu tiên 3.675–3.682** · Nhịp H1 từ 3.652,460 lên 3.711,762 có mốc hồi 0,5 tại 3.682,111 và 0,618 tại 3.675,113. Cả hai cùng một nhịp nên chỉ tính là một nhóm bằng chứng.
>
> **Điểm bất lợi** · Hai nến M15 vừa đóng gần đáy với thân mở rộng. Chưa có bằng chứng lực giảm suy yếu.
>
> **Cần phân biệt** · Quan sát phản ứng tại vùng. Nến đóng lấy lại biên trên và nến đóng xuyên biên dưới dẫn tới hai cách đọc khác nhau. Các điều kiện chính xác và hạn theo dõi xuất hiện ở thẻ kịch bản.

Ví dụ dùng khoảng giữa hai mốc để minh họa cách diễn giải. Báo cáo thật chỉ dùng biên Zone do engine cấp. Nếu hai mốc thuộc hai Zone riêng, giữ hai thẻ riêng.

Phần đầu trang gói trong 3–5 dòng. Tiếp theo là tối đa ba vùng ưu tiên, danh sách đầy đủ vẫn mở được, sau đó 0–3 kịch bản và bằng chứng mở rộng. Giữ màu, switch, chọn nhiều vùng, thời gian nến, trạng thái tracker, replay và cảnh báo lỗi. Không dùng nhãn BUY/SELL làm chỉ dẫn vào lệnh.

## 3. Thiết kế luồng phân tích

~~~mermaid
flowchart TD
    A[Nến đóng đúng cutoff] --> B[Snapshot và Zone Engine]
    B --> C[Danh mục bằng chứng có ID]
    P[Báo cáo trước và sự kiện đã biết] --> D[So sánh theo thời gian]
    D --> C
    C --> E[Chọn hướng dẫn phù hợp và kiểm tra kích thước]
    E --> F[Một lần gọi Codex]
    F --> G[Kiểm tra schema, ID, thời gian, logic]
    G -->|Đạt| H[Python gắn số, mức giá và điều kiện]
    G -->|Lỗi| I[Cách ly, cảnh báo và giữ bản đã duyệt]
    H --> J[Journal, API, dashboard và tracker]
~~~

Python sở hữu giá, hướng vùng, thời gian, phép tính, quy tắc chạm, xác nhận, vô hiệu, hết hạn và mốc quan sát. AI giải thích, ưu tiên và phản biện trong phạm vi lựa chọn hợp lệ. Python giữ lựa chọn cuối cùng về tính hợp lệ. Không có quyền gọi web, đọc file, dùng shell hoặc gửi lệnh từ chế độ packet.

## 4. Các đợt triển khai

### 9.5.1 · Baseline và hợp đồng bằng chứng

**File chính** · `snapshot.py`, `zones.py`, `evidence.py`, `validation.py`, `runner.py` trong `semi_bot_trading/market_analyst/`.

1. Chốt bản v1 và bộ mẫu trước khi chỉnh skill. Ghi trường nào packet hiện cung cấp, trường nào phải tính thêm, trường nào không thể suy ra. Giữ nguyên hình học Zone và detector để đo riêng tác động của cách giải thích.
2. Tạo danh mục quan sát gồm ID cục bộ, loại, nguồn, timeframe, thời điểm xảy ra, thời điểm được xác nhận, giá trị, đơn vị, ID nến hoặc neo, nhóm nguồn gốc, vùng liên quan, trạng thái thiếu dữ liệu. Dùng giá trị sẵn có trước khi bổ sung detector.
3. Kiểm tra cutoff ở thời điểm biết thông tin. Ví dụ Swing xảy ra lúc 09:00 nhưng được xác nhận lúc 11:00 không được xuất hiện trong replay 10:00. Không lấy trạng thái hiện tại của scenario cũ để suy ngược quá khứ.
4. Đưa vào packet danh sách luận cứ được phép theo từng Zone, ứng viên phản biện, điều kiện theo dõi và trạng thái thiếu thông tin. ID có hiệu lực trong một packet. So sánh xuyên phiên theo neo, nguồn, khung và hình học đã kiểm tra, không so Z1 với Z1.
5. Các mốc 0,5 và 0,618 cùng nhịp chia sẻ nhóm bằng chứng. Swing và khoảng lệch ATR từ chính Swing đó phải nêu quan hệ. Với impulse cùng nến neo, không cộng trùng độ mạnh. Tách S/R gốc khỏi các lý do bổ trợ.

**Đạt khi** mọi quan sát truy lại được dữ liệu đầu vào, không có giá trị sau cutoff. Chạy v1 và v2 trên cùng dữ liệu cho cùng danh sách Zone khi chưa đổi engine.

### 9.5.2 · Biên soạn skill theo nhiệm vụ

Giữ một `.agents/skills/market-analyst/SKILL.md` làm hướng dẫn chung. Sửa mô tả DEV/Phase 3 lỗi thời, tách hướng dẫn thủ công khỏi hướng dẫn packet. Giữ `references/method.md` cho đường chạy v1 trong thời gian so sánh. Thêm `references/v2/` và manifest có thứ tự cố định. Số file không tương ứng số lần gọi AI.

| Tài liệu đề xuất | Câu hỏi phải trả lời | Điều kiện nạp |
|---|---|---|
| 01-market-structure | Khung lớn và nhỏ đồng thuận hay xung đột, đâu là nhịp và đâu là xu hướng đã có chứng cứ? | Luôn nạp, bỏ khung thiếu |
| 02-swing-analysis | Neo nào đã xác nhận, mốc ngoài B/E cách 1–2 ATR có gần giá hiện tại không? | Có pivot hợp lệ |
| 03-fibonacci-analysis | Hướng đo, cặp neo, hồi hay mở rộng, trùng nguồn nào? | Có leg hợp lệ |
| 04-impulse-analysis | Thân nến so với trung vị 20 nến trước, vùng xuất phát còn được giá tôn trọng không? | Có impulse, chỉ nói về lần kiểm tra lại nếu có dữ liệu |
| 05-liquidity-analysis | Giá chỉ vượt mốc trong nến hay đã đóng qua mốc? | Có mốc và nến so sánh. Sweep chỉ là giả thuyết |
| 06-volume-profile | POC, VAH, VAL nằm ở đâu so với giá, profile thuộc phiên nào? | Có profile đủ dữ liệu, ghi rõ tick volume Exness |
| 07-zone-analysis | Vì sao chọn vùng này, vì sao ưu tiên hơn vùng gần nhất khác? | Có Zone |
| 08-scenario-analysis | Dấu hiệu nào phân biệt phản ứng, phá vỡ hoặc tiếp tục chờ? | Có choices, nếu rỗng dùng hướng dẫn từ chối kết luận |
| 09-thesis-review | Nếu sai thì có thể sai ở đâu, bằng chứng chống lại mạnh nhất là gì? | Luôn nạp |
| 10-market-memory | Nhận định trước có còn áp dụng với dữ kiện hiện tại không? | Có báo cáo trước hợp lệ |
| 11-market-recap | Từ lần trước điều gì thực sự thay đổi và tác động đến vùng nào? | Có chuỗi nến và mốc so sánh |
| 12-report-guidelines | Phân biệt quan sát, suy luận, điểm chưa biết và điều cần chờ | Luôn nạp |

Quy tắc Zone phải khớp Phase 8.2. Nhóm cấu trúc gồm Swing, hồi Fibonacci, lệch ATR và extension. Báo cáo current có thể bổ sung tối đa hai Zone trong ngày từ Swing M15, mốc phiên hoặc profile hợp lệ trong tổng giới hạn hiện hành. Impulse là bằng chứng bổ trợ theo engine hiện tại. Không tự tạo vùng chỉ từ một câu mô tả.

**Ngân sách** · Đo UTF-8 sau khi ghép đúng payload sẽ gửi, cảnh báo ở 48.000 byte, chặn trên 56.000 byte. Loại văn bản trùng và module không áp dụng trước. Nếu vẫn vượt, giảm bối cảnh phụ theo thứ tự cố định, dựng lại tập ID và kiểm tra đầy đủ tham chiếu. Không cắt giữa chuỗi, không bỏ phản biện, điều kiện hoặc cảnh báo. Nếu không đủ chỗ, dừng trước khi đặt lượt. Ghi module đã nạp và lý do loại.

### 9.5.3 · Phân tích, phản biện và so sánh phiên

Trong một lần gọi, yêu cầu kết quả có cấu trúc theo trình tự dưới đây. Chỉ lưu kết luận ngắn cùng chứng cứ cần thiết cho người dùng.

1. **Market recap** · Python tính thay đổi kể từ báo cáo trước và gắn nhãn sự kiện theo thứ tự. AI chọn tối đa ba thay đổi đáng chú ý. Thiếu báo cáo trước thì ghi chưa đủ cơ sở so sánh. Nếu có gap, không kết luận vùng chưa từng bị chạm.
2. **Cấu trúc** · Mô tả H1, H4/D1 nếu đủ dữ liệu, đối chiếu nến M15. Diễn giải xung đột thay vì mặc định khung lớn luôn thắng. Không suy ra đảo chiều chỉ từ một lần chạm.
3. **Zone** · Mỗi vùng ưu tiên có lý do, nguồn gốc, điểm yếu và điều cần quan sát. Nêu rõ vai trò của Swing, mốc ngoài Swing và Fibo nếu có. Phân biệt vùng gần nhưng ít chứng cứ với vùng xa có nhiều lý do độc lập.
4. **Kịch bản** · Chọn 0–3 choice khác nhau. Chỉ gắn nhãn chính khi có cơ sở phân biệt. Được phép trả về không có kịch bản. Nếu hai hướng cùng một vùng, phải dẫn được điều kiện tách hai hướng. Trạng thái chờ không được tự biến thành kịch bản giao dịch.
5. **Phản biện** · Với từng kịch bản, chọn một support và một counter khác nhau đúng danh sách. Chỉ ra bằng chứng nào có thể làm giả thuyết thất bại, dấu hiệu quan sát sớm và điểm chưa thể kết luận. Phản biện phải cụ thể, tránh câu chung như “thị trường có thể đảo chiều”.
6. **Tổng hợp** · Cho biết ưu tiên theo dõi gì trước và điều gì khiến cần đọc lại nhận định. Quy tắc tracker được Python nối vào sau. Không dự đoán chắc chắn, không đưa phần trăm hoặc tự nêu nguyên nhân tin tức.

### 9.5.4 · Schema, kiểm duyệt và giao diện

Đề xuất `AnalysisV2` riêng trong `validation.py` và adapter trong `schemas.py`, `render.py`, `dashboard.py`, API Reader và frontend. Không sửa JSON đã công bố. Phân biệt phiên bản hợp đồng phản hồi AI với phiên bản lưu báo cáo hiện hữu.

| Trường | Ràng buộc |
|---|---|
| summary, context | Đoạn ngắn, phân loại observation hoặc inference, có ID cho mệnh đề thực tế |
| recap | 0–3 event ID do Python tạo, đúng khoảng thời gian |
| zone_notes | Tối đa ba Zone ưu tiên, ID hợp lệ, lý do, bằng chứng và hạn chế |
| scenarios | 0–3 lựa chọn, support, counter, luận điểm, nguy cơ, dấu hiệu phân biệt |
| uncertainty, wait_for | Nêu thiếu thông tin hoặc dấu hiệu cần chờ từ danh mục. Không ghi đè quy tắc chính thức |

Ví dụ một đoạn có tham chiếu trong JSON thử nghiệm. Python cấp danh mục ID tương ứng và kiểm tra trước khi hiển thị.

~~~json
{
  "kind": "inference",
  "parts": [
    {"text": "Vùng "},
    {"zone_ref": "Z3"},
    {"text": " đáng theo dõi vì trùng "},
    {"evidence_ref": "E12"}
  ]
}
~~~

Không dùng tìm-thay thế tự do. Mỗi phần chỉ có một loại hợp lệ. Giá, tỷ lệ, thời gian và nhãn do Python kết xuất. Giữ kiểm tra số tự sinh, Unicode, HTML/Markdown, ID lạ, tham chiếu chéo vùng, khung thiếu và lời khuyên giao dịch. Dùng mẫu cố định cho mệnh đề định lượng. ID có thật chưa chứng minh lời giải thích đúng, cần kiểm tra tương thích hướng và đánh giá ngữ nghĩa riêng.

**Khi lỗi** · Lưu bản từ chối riêng, báo lý do an toàn, giữ báo cáo đã duyệt có nhãn thời gian. Hiển thị bản đồ Python nếu có và đánh dấu rõ nguồn. Không gọi mô hình lần hai để sửa JSON. Không gửi bản bị từ chối vào bộ nhớ.

### 9.5.5 · Đo chất lượng trên DEV

**Ba lớp kiểm chứng** được thực hiện tuần tự.

1. **Hồi quy không gọi AI** · Chạy bộ X16 hiện có và thêm fixture cho thiếu H4/D1, thiếu profile, mốc phiên, gap M1, nến chưa đóng, neo xác nhận muộn, hai Fibo cùng nhịp, B/E ±1–2 ATR, impulse, xung đột H1/H4, hai hướng một vùng, không đủ setup, prompt injection từ báo cáo cũ, ID sai và vượt ngân sách. Dữ liệu giả định XAUUSD ưu tiên trên 3.000. Không yêu cầu người dùng chấm 16 ca.
2. **So sánh bản đã lưu** · Chọn trước 8 báo cáo current khác nhau có snapshot, dữ liệu gốc và đầu ra v1 đầy đủ. Dùng bản sao offline đã loại thông tin tài khoản. Cố định cutoff, giá, engine, phạm vi prior và tiêu chí chọn trước khi xem v2. Nếu thiếu mẫu tiếp tục thu theo lịch LIVE bình thường. Không dùng replay Cent trộn vào nhóm này.
3. **Thử v2 thủ công trên DEV** · Dự kiến 8 lượt cho 8 mẫu, tối đa 1–2 lượt/ngày khi còn ngân sách và không trùng phiên LIVE. Không tự lập lịch DEV. Thử hai mẫu trước, dừng khi phát hiện lỗi nghiêm trọng. Nếu model hoặc dữ liệu đầu vào v1 và v2 khác nhau, báo rõ đây là so sánh hai phiên bản sản phẩm. Muốn quy nguyên nhân riêng cho prompt cần chạy cặp cùng model, cùng packet và tính ngân sách riêng.

Trộn thứ tự A/B theo từng mẫu, ẩn tên phiên bản, giữ nguyên mốc giá và giờ cần đọc. Chấm trước khi xem kết quả giá tương lai. Codex có thể rà soát theo rubric và ghi bằng chứng cho từng nhận xét. Tách điểm do AI đánh giá khỏi điểm người dùng và không ghi vào phiếu Phase 8. Chỉ cần đưa người dùng xem vài cặp tiêu biểu nếu muốn kiểm chứng sở thích.

| Tiêu chí | Trọng số | Mức 5/5 cần có |
|---|---:|---|
| Đúng và truy được bằng chứng | 30% | Mọi kết luận chính nối được đến đúng nến, khung hoặc phép tính |
| Lý do chọn Zone | 25% | So được với vùng thay thế và nhận ra bằng chứng cùng nguồn |
| Phản biện | 20% | Đưa ra lý do cụ thể có thể làm nhận định sai và dấu hiệu phát hiện |
| Phân biệt kịch bản | 15% | Điều kiện tách hướng rõ hoặc giải thích thuyết phục vì sao nên chờ |
| Dễ đọc và thay đổi giữa phiên | 10% | Đọc nhanh biết điểm mới, mốc ưu tiên và điều còn chưa rõ |

Chấm mỗi tiêu chí 1–5. Mức 1 là sai, thiếu hoặc mâu thuẫn. Mức 3 là đúng nhưng chung chung. Mức 5 theo bảng. Điểm mỗi báo cáo là tổng điểm nhân trọng số. Ghi điểm từng cặp và mọi mẫu bị loại. Ca không sinh được v2 phải ghi lỗi và tính vào tỷ lệ thất bại.

**Ngưỡng đề xuất để thử LIVE**

- [ ] X16 và ca bổ sung đạt. Không có sai giá, sai nguồn, dữ liệu tương lai, hướng dẫn đặt lệnh, ID giả hoặc lỗi nghiêm trọng. Tất cả bản lưu cũ vẫn đọc được.
- [ ] Đủ 8 cặp hợp lệ. V2 trung bình ít nhất 4/5, hơn v1 ít nhất 0,3/5 và tốt hơn ở tối thiểu 6/8 cặp. Điểm trung bình độ chính xác không giảm. Nếu v1 sát trần, báo kết quả thực và xem xét riêng, không sửa ngưỡng sau khi chấm.
- [ ] Mỗi mẫu đúng một lần gọi bình thường, không vượt giới hạn, lưu kích thước, thời gian và usage nếu có. Ghi lỗi ngay cả khi thử lại thành công. Trình bày rõ giới hạn mẫu nhỏ và đánh giá bằng AI.
- [ ] Chạy frontend test/build, backend suite và kiểm tra desktop/mobile trên hai phiên bản. Không rò dữ liệu khi replay, không làm mất switch hoặc trạng thái tracker.

### 9.5.6 · Phát hành có kiểm soát và quay lại v1

1. Thêm cờ chọn phiên bản cho lần chạy kế tiếp, mặc định v1. Ghi phiên bản cùng lúc claim, giữ nguyên cho retry. Không tự kích hoạt từ kết quả đánh giá.
2. Sau quyết định phát hành, thử v2 cho đúng một phiên LIVE thay cho v1, dùng cùng snapshot và giới hạn quota. Giữ một báo cáo chính thức mỗi phiên. Kiểm tra bản JSON, Markdown, API, Zone và tracker trước khi mở rộng.
3. Nếu có vi phạm dữ liệu, cách ly bản lỗi ngay. Nếu validation thất bại hoặc báo cáo khó đọc nghiêm trọng, quay cờ về v1 cho phiên kế tiếp, giữ dữ liệu cũ và thu bằng chứng. Không gọi lại tự động ngoài quy tắc lịch.
4. Sau đủ ba loại phiên, theo dõi 10 ngày giao dịch, ghi cả phiên bị bỏ lỡ, mục tiêu ít nhất 90% phiên đủ điều kiện phát hành trong 10 phút. Theo dõi tỷ lệ từ chối, số kịch bản rỗng có lý do và phản hồi. Chuẩn 20 phiếu thực, 4/5 và thời gian đọc trung vị tối đa 120 giây của Phase 8 vẫn là một kết quả riêng. Thiếu phiếu thì ghi chưa đủ dữ liệu.

## 5. Lịch đề xuất và sản phẩm bàn giao

| Đợt | Công triển khai ước lượng | Sản phẩm |
|---|---|---|
| 9.5.1 | 1–2 ngày | Baseline, từ điển dữ liệu và bộ fixture |
| 9.5.2–3 | 2–3 ngày | Skill v2, manifest và bộ ghép prompt có kiểm soát |
| 9.5.4 | 2–3 ngày | Schema, validation, adapter, báo cáo và UI |
| 9.5.5 | 1–2 ngày xây công cụ | Test, bảng điểm A/B, báo cáo mẫu tốt và mẫu thất bại |
| 9.5.6 | 0,5–1 ngày chuẩn bị | Cờ phát hành, rollback và dashboard kiểm tra |

Tách thời gian viết code khỏi 4–8 ngày thu mẫu v2 theo ngân sách dự kiến và 10 ngày quan sát sau phát hành. Bằng chứng cục bộ ở `var/phase95/<version>/`, báo cáo tổng kết tại `docs/market-analyst/phase95-evaluation.md`. Phải ghi rõ phương pháp được chọn, ca thất bại, giới hạn và quyết định giữ v1 hay chuyển v2. Không dùng số lần giá chạm Zone để suy ra lợi nhuận.
