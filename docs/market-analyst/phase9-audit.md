# Phase 9 · Tình trạng triển khai 21/12/2026

Đã triển khai hạ tầng và giao diện DEV/LIVE. Cần quan sát đủ ba phiên sau triển khai. [Kế hoạch](phase9.md) · [Kết quả Skill 2.0](phase95-evaluation.md).

## Vận hành

- DEV tắt lịch và Multi-agent. Chỉ yêu cầu phân tích thủ công mới dùng v2. LIVE giữ v1. Mỗi môi trường đọc var/market-analyst-features.json của chính nó. Tác vụ nến và worker giao dịch độc lập với việc nâng cấp.
- Phiên Á 21/12 đã bị đánh dấu missed/outside_window trước triển khai. Lần khởi động Windows ghi nhận lúc 09:38, sau cửa sổ 07:00–07:30. Chưa xác nhận toàn bộ lịch máy hoạt động trước thời điểm đó. London cùng ngày đã xuất bản. Không chạy bù.
- Task Analyst LIVE đã kiểm tra lịch thành công lúc 15:38. Hai API health trả 200. Reader yêu cầu xác thực. Bản test API cục bộ lấy được evaluation, health và latest. Cả ba phiên mới cần đối chiếu slot, attempt, snapshot và báo cáo, không chỉ dựa vào heartbeat.
- Manifest trong analyst_run_versions tách data, method, prompt, schema và app. So sánh theo bốn phần đầu. Ghim phiên bản từ lúc claim, dùng lại cho retry, từ chối nếu phương pháp thay đổi giữa chừng. Sửa nhãn môi trường lúc lưu snapshot trước login. Giữ nguyên báo cáo cũ và manifest cũ trong analyst_study_history. Giữ nguyên bộ nghiên cứu mù DEV cũ, không trộn điểm v2.
- Health phân biệt trễ 10 phút, lịch bị thiếu và stale heartbeat. Bộ đếm còn lại dùng thư mục cục bộ. Codex có thể giới hạn tài khoản độc lập. Giữ cảnh báo M1 và checkpoint cũ. Đánh giá nhanh và chi tiết nằm cùng một mục thu gọn.

## Backup và sự cố

Chạy bằng Python đúng môi trường ở thư mục gốc. DEV dùng .venv, LIVE dùng Python 3.14 của tài khoản chạy task. Không chạy lệnh install khi đang phát hành.

~~~powershell
python -m scripts.analyst_ops backup
python -m scripts.analyst_ops list
python -m scripts.analyst_ops open --scope publication --reason "Lý do và bằng chứng"
python -m scripts.analyst_ops resolve --id ID_SU_CO --reason "Kết quả xác minh có dẫn chứng"
~~~

Scope publication khóa phát hành và minh họa, giữ theo dõi khi dữ liệu đáng tin. Scope data dừng thêm tracker trong luồng chạy lịch. Chỉ dùng resolve sau khi xác minh thủ công nguyên nhân và dữ liệu. CLI kiểm tra toàn vẹn, khóa ngoại và độ mới nến LIVE. Không xóa phiếu cũ để mở khóa. CLI quản trị cục bộ dùng quyền Windows, chưa tách tài khoản quản trị riêng.

- var/phase9/baseline chứa backup ban đầu và manifest. Các task SemiBotTrading-Analyst-Backup-DEV và SemiBotTrading-Analyst-Backup-LIVE chạy 05:30 hàng ngày, đã chạy thử sau triển khai với mã thoát 0. Kiểm tra var/analyst-backups/health.json. Mỗi lần có journal, báo cáo, checksum và phục hồi thử vào thư mục tạm. Giữ toàn bộ backup cục bộ, chưa xoay vòng tự động hoặc sao chép ra ngoài ổ máy. Cần theo dõi dung lượng.
- Trước khi rollback, tắt lịch Analyst, giữ bản sao hiện trạng, kiểm tra phiên bản reader tương thích và dữ liệu mới. Cờ analyst_version đặt v1 cho lần chạy tiếp. Không sửa DB trading. Index trước deploy lưu ở var/phase9/baseline/index.html bên LIVE. Không sao chép nguyên thư mục giữa hai checkout.

## Xác minh

- Migration thử hai lần trên bản sao LIVE. Một manifest cũ được lưu, 16 báo cáo current được giữ riêng để chấm. Đối chiếu hai chiều vận hành với mốc trước khi chuyển, không mất bản gốc trong 11 báo cáo DEV và 22 báo cáo LIVE. Integrity và khóa ngoại đạt.
- Backend 728 test DEV và 730 LIVE. Frontend 193 test DEV và 188 LIVE, hai build đạt. Có ResourceWarning từ test SQLite. Không kết luận đó là lỗi production.
- Chrome 1380 và 390 px dùng fixture từ mẫu thật đã kiểm duyệt với API mô phỏng. Thẻ v2, phản biện, dấu hiệu phân biệt, đánh giá và switch nhiều vùng đạt. Chart thử ban đầu cũ hơn báo cáo nên bị chặn đúng, sau khi dùng nến cùng giai đoạn thì thao tác được. Chưa thử đủ tổ hợp replay trước công bố, mất kết nối và báo cáo quá 24 giờ trên trình duyệt.
- Chưa chốt ba phiên thật sau Phase 9. Phải ghi nhận cả phiên trễ hoặc bỏ lỡ. Không dùng kết quả 8.4 để thay cho đợt mới.

### Cập nhật LIVE ngày 21/12/2026

Theo yêu cầu triển khai, LIVE dùng `analyst_version: v2` và `v2_slot: "*"` cho mọi phiên mới từ New York 21/12. Chỉ có 2/8 cặp thật, chưa chấm điểm, quality_gate vẫn false. Đối chiếu ba phiên tiếp theo theo v2. Hai lần kiểm tra cùng phiên trên journal tạm với phản hồi lưu sẵn cho một báo cáo v2. Chưa xác nhận phiên thật sau chuyển đổi.

Để giới hạn một phiên, thay dấu sao bằng khóa phiên đầy đủ. Để quay lại v1, đặt analyst_version thành v1 và bỏ v2_slot trước khi nhận phiên mới. Phiên đã nhận giữ phiên bản đã lưu. Cấu hình trước chuyển đổi nằm trong var/phase95-before-live trên LIVE.

### Đối chiếu thật ngày 22/12/2026 lúc 15:06 (giờ Việt Nam)

Đọc cả hai journal bằng mode=ro. Chưa đạt yêu cầu đủ ba phiên trong 10 phút.

| Phiên | Hẹn | Phát hành | Độ trễ | Lần thử / báo cáo | Run và thư mục lượt gọi |
|---|---|---|---|---|---|
| New York 21/12 | 19:30 | 19:33:33 | 213 giây | 1 / 1 | 593372172756497bbccc7ba663648a8a · 2026-12-21-02 |
| Asia 22/12 | 07:00 | missed, outside_window | — | 0 / 0 | Không có run |
| London 22/12 | 14:30 | 14:33:34 | 214 giây | 1 / 1 | ec5eefdbec4b498aadd31402ea31a91b · 2026-12-22-01 |

- Windows Kernel-General 13 lúc 23:58:53 ngày 21/12 và 12 lúc 12:38:45 ngày 22/12 xác nhận máy tắt qua cửa sổ 07:00–07:30. Scheduler ghi nhận bỏ lỡ lúc 12:42:29. Không gọi bù.
- Hai run published mỗi run có một lượt cục bộ, không retry. Không đối soát hóa đơn nhà cung cấp. Cả hai có analyst_run_versions.variant, metadata.variant và packet.contract cùng v2, 3 zone_notes và 2/2 scenarios có watch. Snapshot và run dùng mt5:XAUUSDm, môi trường snapshot và metadata là LIVE. Cả hai snapshot degraded với macro, H4.gaps, H4.ema200, D1.gaps trong missing, blockers rỗng.
- DEV Disabled, run cuối ngày 15/12. LIVE Ready, tick 15:03:01 mã 0. API 8000 và 8001 cùng HTTP 200.
- Hai task backup chạy muộn lúc 12:42:28, mã 0. health.json xác nhận DEV verified-20261222T054229553318Z (11 báo cáo) và LIVE verified-20261222T054229548999Z (23 báo cáo) lúc 12:42:30.
