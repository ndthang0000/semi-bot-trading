# Phase 9 · Vận hành và quản lý phiên bản AI Analyst

**Kế hoạch đề xuất** · Tiếp nối [audit 8.4](phase84-audit.md), chuẩn bị cho [Skill 2.0](phase95.md). Chưa áp dụng thay đổi vận hành. Các ngưỡng mới dưới đây là tiêu chí đề xuất cho đợt triển khai.

## Kết quả mong đợi

Khi mở chart, người đọc biết báo cáo thuộc phiên nào, dữ liệu cập nhật đến đâu, có sự cố gì và liệu có thể tin vào trạng thái kịch bản đang hiển thị. Người vận hành có thể thử một phương pháp khác trên DEV, phục hồi LIVE và so sánh đúng các phiên bản.

Mốc 8.4 gồm ba phiên LIVE phát hành sau 198–203 giây, 600 nến khớp MT5 và 93 bằng chứng kỹ thuật khớp phép tính. Các phép thử này xác nhận luồng dữ liệu. Chất lượng lập luận sẽ được đo riêng trong Phase 9.5.

### Các điều kiện giữ nguyên

- LIVE chạy lịch Asia, London và New York. DEV chỉ chạy theo yêu cầu thủ công. Không bật lại tác vụ AI DEV, Multi-agent, Telegram hoặc tự tạo Line, lệnh, thay đổi tài khoản.
- Mỗi môi trường dùng journal, DB nến, thư mục báo cáo, cờ tính năng và Python của chính nó. Nến chỉ đọc trong Analyst. XAUUSDm cho current, XAUUSDc chỉ dùng xem lại lịch sử tương thích.
- Một lần gọi Codex cho lần thử bình thường. Giữ giới hạn hiện hành 56.000 byte đầu vào, 180 giây mỗi lần gọi, 6 lượt cục bộ/ngày theo giờ Việt Nam, tối đa hai lần thử mỗi phiên trong 30 phút với lỗi tạm thời đủ điều kiện. Hai môi trường dùng chung tài khoản, bộ đếm cục bộ không đo được quota còn lại của nhà cung cấp.
- Tách kết quả nghiệm thu vận hành khỏi kết quả nghiên cứu Phase 8. Giữ dữ liệu cũ, không tự chấm thay người đọc hoặc tự đổi phương pháp đang phát hành.

## 9.0 · Khóa mốc so sánh và hoàn tất kiểm thử còn thiếu

1. Kiểm kê riêng hai checkout, Git HEAD, thay đổi chưa commit, bản build, cấu hình, task Windows và phiên bản Python. Lưu danh sách file cùng hash, loại bí mật. Không chép nguyên checkout giữa hai môi trường.
2. Tạo backup online journal từng bên và kiểm tra phục hồi vào thư mục tạm. Lưu manifest phương pháp cũ trước khi sửa file Python đầu tiên. Lưu riêng baseline 8.4 gồm báo cáo đã duyệt, snapshot, packet đầu vào, phiên bản, sự kiện và các mốc thời gian.
3. Dùng trình duyệt với API giả lập để kiểm tra replay trước giờ công bố, báo cáo quá 24 giờ, mất heartbeat, chuyển nguồn, chuyển phiên và switch ẩn/hiện nhiều Zone. Kiểm tra cả màn hình 390 và 1380 px. Xác nhận không còn giá, mốc xác nhận hoặc kết quả tương lai trên chart replay.

**Đạt khi** có thể dựng lại baseline và phục hồi bản sao, không lộ dữ liệu tương lai, có test tái hiện mọi lỗi tìm thấy. Chặn đưa schema mới sang LIVE nếu thiếu bản phục hồi hợp lệ.

## 9.1 · Phiên bản và lỗi metadata B05/A09

Điểm sửa chính gồm `journal.save_snapshot`, `worker.run_claimed`, `evaluation.fingerprint`, `assessment.observe`, `runner.prepare` và `render`.

| Trường | Nội dung được ghi | Khi nào tách nhóm so sánh |
|---|---|---|
| data_version | Quy tắc đóng nến, lịch, detector, ZigZag, ATR, profile, chuẩn hóa feed | Khi thay đổi đầu vào phân tích |
| method_version | Công thức Zone, lựa chọn kịch bản, xếp hạng và kiểm duyệt nội dung | Khi thay đổi quyết định phân tích |
| prompt_version | Danh sách module, nội dung, quy tắc nạp và thứ tự biên soạn | Khi thay đổi hướng dẫn AI |
| schema_version | Hợp đồng packet, phản hồi AI và báo cáo theo từng loại | Khi ngữ nghĩa hoặc cách chấm thay đổi |
| app_version | Build API, giao diện, logging, vận hành | Theo dõi deploy, giữ nhóm nếu không ảnh hưởng kết quả |

- Ghi môi trường từ snapshot đã kiểm tra khớp checkout ngay lúc lưu. Từ chối current sai môi trường hoặc nguồn. Test lỗi hết quota, login, timeout và lỗi trước callback started. Giữ nhãn DEV đúng lịch sử đối với báo cáo đã migrate. Không sửa bản gốc.
- Dùng manifest thành phần có danh sách phụ thuộc rõ ràng, bao gồm code dùng chung bên ngoài market_analyst. Thêm kiểm tra CI phát hiện file ảnh hưởng phân tích chưa được phân loại. Khi chưa rõ tác động, đánh dấu cần rà soát trước khi gộp điểm.
- Ghi riêng snapshot_hash, packet_hash, input_hash, module thực nạp, model nếu CLI trả về, phiên bản CLI và loại lần chạy. Giữ giá trị chưa biết nếu không có model. Tách thay đổi theo từng mẫu khỏi thay đổi phương pháp toàn cục.
- Schema journal nâng cấp theo hướng bổ sung. Lệnh kiểm tra trước migration, chạy transaction, có bản ghi migration và chạy lại an toàn. Đọc được bản thiếu trường mới bằng bộ đọc legacy. Giữ fingerprint cũ cho thí nghiệm mù và kết quả trước chuyển đổi.

**Đạt khi** đổi CSS/API trình bày không dừng nghiên cứu, sửa công thức ATR hoặc prompt tạo phiên bản tương ứng, lỗi sớm luôn ghi đúng môi trường và chạy migration hai lần không nhân bản dữ liệu.

## 9.2 · Trạng thái báo cáo, dữ liệu và ngân sách A02/A03

Mở rộng API health đã có trong `schedule.py`, `analyst_reader.py`, `routes.py`. Dùng cùng quy tắc hiển thị trong `AnalystPanel.tsx`. Giữ hiển thị checkpoint và cảnh báo phiên chờ đã có từ 8.4.

| Tình huống | Hành vi người đọc cần thấy |
|---|---|
| Máy đang hoạt động bình thường | Phiên, thời điểm M15 dùng để phân tích, giờ công bố, tuổi báo cáo, phiên kế tiếp |
| M1 chạm vùng nhưng M15 chưa đóng | Giá đang trong vùng, kịch bản chờ xác nhận, mốc tracker đã kiểm tra |
| M1 cũ hơn 7 phút khi thị trường mở | Cảnh báo thời điểm nến cuối, bỏ cách diễn đạt giá hiện tại |
| Heartbeat quá 11 phút, thiếu hoặc cờ lịch tắt | Phân biệt mất tín hiệu, lịch tắt chủ động và thị trường nghỉ |
| Quá 10 phút chưa có báo cáo phiên đủ điều kiện | Ghi trễ, cho biết đang chờ nến, worker, retry hay đã lỗi. Giữ nhãn phiên cũ rõ ràng |
| Quá cửa sổ 30 phút hoặc mất hẳn slot | Đánh dấu bỏ lỡ theo lịch kỳ vọng, kể cả khi task không tạo hàng trong journal |
| Báo cáo quá 4 giờ hoặc 24 giờ | Giữ nhãn lịch sử sau 4 giờ, ngừng ghép M1 vào báo cáo sau 24 giờ |
| Lỗi quota, đăng nhập, mạng hoặc validation | Lý do ngắn đã lọc dữ liệu nhạy cảm, thời điểm thử gần nhất và khả năng thử lại |

Ghi nhận lượt đã đặt chỗ, đã gọi, kết quả chưa xác định sau crash và retry theo ngày Việt Nam. Đối chiếu với thư mục lượt gọi cũ để không cấp lại ngân sách khi nâng cấp. Không tự retry lỗi quota, auth, schema, lỗi sau khi đã công bố. DEV hiển thị cảnh báo dùng chung tài khoản. Không đọc journal LIVE từ DEV để tính quota.

**Đạt khi** kiểm thử đồng hồ giả bao phủ đổi ngày, DST, cuối tuần, nến thiếu, task ngừng và báo cáo cũ kèm giá mới. Không tăng số lượt gọi để lấy trạng thái.

## 9.3 · Sự cố và phục hồi A04

Hiện `controls.halted` kiểm tra mọi điểm critical trong lịch sử. Thay bằng bảng sự cố và nhật ký thao tác chỉ thêm. Mỗi sự cố ghi ID, phạm vi, loại, bằng chứng, người hoặc tiến trình phát hiện, thời gian và lý do xử lý.

| Mức | Ví dụ | Phạm vi |
|---|---|---|
| P0 | Sai nguồn, dùng nến tương lai, lẫn dữ liệu giữa môi trường | Cách ly đầu ra liên quan, khóa phát hành và overlay bị ảnh hưởng. Dừng tracker nếu dữ liệu tracker không đáng tin |
| P1 | Một phiên lỗi, thiếu nến hoặc Codex mất kết nối | Cảnh báo, chờ hoặc retry theo chính sách. Giữ bản công bố gần nhất có nhãn thời gian |
| P2 | Nhận xét chất lượng, lỗi nhãn phụ | Ghi nhận và đưa vào danh sách sửa |

- Luồng xử lý gồm phát hiện → cách ly → xác minh trên bản sao → đóng có lý do. Chỉ cho phép CLI quản trị cục bộ đóng sự cố sau khi kiểm tra nguồn, schema và lịch sử. Không thêm quyền quản trị vào API Reader.
- Critical cũ chưa xử lý phải chuyển thành sự cố mở có liên kết tới phiếu gốc. Ghi nhận một lần. Không mở khóa bằng cách xóa phiếu. Vẫn có thể xem sức khỏe hệ thống và lịch sử an toàn.
- Kiểm tra trạng thái ngay trước khi claim và ngay trong transaction publish để xử lý trường hợp sự cố phát sinh khi Codex đang chạy.

**Đạt khi** feedback thông thường không chặn lịch, sự cố thật không bị bỏ qua, đóng sự cố có dấu vết và không tác động tới worker trading.

## 9.4 · Một khu vực đánh giá báo cáo

- Một mục thu gọn “Đánh giá báo cáo”. Phần nhanh dùng nhãn hiện có như hữu ích, thiếu vùng, sai bối cảnh và ghi chú tùy chọn. Ghi rõ đã lưu, lỗi và khả năng thử lại.
- Phần chi tiết mở theo yêu cầu, giữ nguyên 5 tiêu chí, thời gian đọc, chống gửi trùng và phân biệt phiên bản cũ. Giữ luồng đánh giá mù ở DEV riêng. Không suy ra 5 điểm từ nhãn nhanh.
- Không tự dùng lượt bật Zone, switch bật tất cả hay việc vẽ Line làm bằng chứng đúng/sai. Chưa cá nhân hóa trong Phase 9.

**Đạt khi** hai cách đánh giá lưu đúng loại, không tạo điểm giả hoặc sự cố tự động. Thử desktop/mobile, gửi hai lần, mất mạng, lịch sử và replay.

## OPS-09 · Backup và triển khai

1. Mở rộng `scripts/analyst_backup.py` thành backup tự động hằng ngày theo từng môi trường và trước migration. Tác vụ backup chạy riêng, không khởi động AI DEV. Đề xuất 05:30 giờ Việt Nam, bù khi máy thức. Sao lưu journal online, manifest, tệp báo cáo liên quan và cấu hình đã loại bí mật.
2. Kiểm tra integrity, khóa ngoại, bản ghi published và hash tệp, thử phục hồi ngoài thư mục hoạt động. Giữ tối thiểu 14 bản ngày và 4 bản tuần nếu dung lượng cho phép. Khi thiếu dung lượng, cảnh báo và bảo toàn bản tốt gần nhất. Chưa tự xóa backup cũ ngoài phạm vi tác vụ.
3. Kiểm tra khôi phục trên máy hiện tại mỗi tuần bằng bản sao, báo tuổi backup và lần phục hồi thử gần nhất. Backup cùng ổ đĩa còn rủi ro mất ổ. Lưu ngoài máy cần quyết định riêng về nơi lưu và quyền truy cập.
4. Deploy DEV trước, test trên bản sao giống LIVE. Khi chuyển LIVE, tránh cửa sổ phiên, tạm dừng riêng thành phần Analyst cần migration, sao lưu lần cuối, kiểm tra bản đọc cũ và mới, bật lại task và xác nhận heartbeat. Không dùng script deploy có tác dụng phụ với worker giao dịch.
5. Nếu lỗi, tắt cờ tính năng mới, quay về build tương thích, giữ dữ liệu phát sinh. Chỉ phục hồi journal khi cần sau khi đối chiếu chênh lệch. Không phục hồi trading DB để xử lý lỗi Analyst.

## Thứ tự bàn giao và quyết định chuyển phase

| Đợt | Phạm vi | Ước lượng công triển khai |
|---|---|---|
| PR 1 | 9.0, phần backup trước thay đổi và baseline | 0,5–1 ngày |
| PR 2 | 9.1, migration và adapter legacy | 1–2 ngày |
| PR 3 | 9.2, health và ngân sách | 1–2 ngày |
| PR 4 | 9.3 và kiểm thử khóa phát hành | 1–2 ngày |
| PR 5 | 9.4, OPS-09, kiểm thử phục hồi và phát hành | 1–2 ngày |

Ước lượng chưa gồm thời gian chờ ba phiên thật. Mỗi đợt có test hồi quy, diff riêng và hướng rollback. Lưu kết quả trong `var/phase9/<UTC>/`, tổng kết tại `docs/market-analyst/phase9-audit.md`.

- [ ] Backend unittest, frontend test/build và diff check đạt ở hai checkout. Không còn lỗi P0/P1. Test dữ liệu hiện có vẫn đọc được sau migration.
- [ ] Phục hồi thử thành công, truy vết sự cố qua đủ vòng đời, không cấp lại quota hoặc gọi AI khi DEV ở chế độ tự động.
- [ ] Sau deploy, mỗi loại phiên Asia/London/New York có một lần phát hành hợp lệ trong 10 phút, mỗi phiên đúng một báo cáo, không phát sinh ghi chéo. Ghi cả phiên thiếu vào kết quả.
- [ ] Baseline v1 có thể chạy lại trên DEV, phiên bản mới không làm thay đổi báo cáo đang xem. Cho phép viết tài liệu và fixture Phase 9.5 song song. Chỉ thử chuyển phương pháp LIVE sau khi qua cả hai bộ tiêu chí.
