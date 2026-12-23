# Phase 8.4 · Kết quả kiểm tra sau tách LIVE

**Đạt kiểm tra vận hành 3/3 phiên thật.** Cập nhật 15:06 ngày 16/12/2026 (UTC+7). Theo [kế hoạch 8.4](phase84.md). Không phát hiện P0/P1 trong phạm vi kiểm tra. Có thể chuyển sang Phase 9 với tồn đọng P2 và giới hạn kiểm thử UI bên dưới. Chưa commit mốc nghiệm thu.

| Phiên | Kết quả | Bằng chứng |
|---|---|---|
| New York 15/12 | Đạt | Giờ phiên 19:30, bắt đầu 19:33:01, công bố 19:33:17, 1 lần thử, 1 báo cáo, độ trễ 197,63 giây. ID 58643aef8de4473a880fade2ae8295ad. |
| Asia 16/12 | Đạt | Giờ phiên 07:00, công bố 07:03:18, 1 lần thử, 1 báo cáo, độ trễ 198,60 giây. ID c3c8ef8fcac64d5e943dfb31ef99acc0. |
| London 16/12 | Đạt | Giờ phiên 14:30, công bố 14:33:23, 1 lần thử, 1 báo cáo, độ trễ 203,12 giây. ID 8aa5b6da66754d96b9921533310f9f3c. |

## Đối chiếu cuối ngày 16/12 lúc 15:06

- Bằng chứng tại LIVE trong `var/phase84/20261216-080621`. Ba khóa phiên LIVE có đúng một bản ghi thử mỗi phiên, cả ba công bố dưới 10 phút. Nguồn mt5:XAUUSDm, môi trường LIVE, hash snapshot dựng lại và nội dung báo cáo khớp.
- LIVE có 14 báo cáo gồm 11 bản cũ và 3 bản mới. 36 tệp lịch sử khớp. DEV vẫn có 11 báo cáo. Từ 18:40 ngày 15/12, DEV không phát sinh run hoặc lượt thử nghiệm mới. Task AI DEV Disabled, lần chạy cuối lúc 18:33 ngày 15/12. Lịch và Multi-agent đều tắt.
- Khớp 600/600 nến MT5 trên 6 khung. Xuất 64 vùng, đối chiếu 93 bằng chứng kỹ thuật không thấy sai lệch ngoài làm tròn. Dựng lại tracker trên bản sao không có chênh lệch trạng thái, sự kiện hay MFE/MAE tại thời điểm kiểm tra.
- Đợt kiểm tra này không gọi thêm Analyst, không ghi journal vận hành và không thay đổi worker. Các số liệu và giới hạn kiểm thử dưới đây ghi nhận lần kiểm tra đầu ngày 15/12.

## Kiểm tra đã thực hiện

| Mã | Kết quả và giới hạn |
|---|---|
| ISO-01 | Sao chép tối thiểu LIVE vào thư mục tạm không có checkout DEV, chặn mở đường dẫn DEV. Dùng backup nến và phản hồi London đã lưu, hai tick tạo một bản published kèm Markdown. H4/D1 có task LIVE riêng. |
| ISO-02 | Task AI DEV Disabled, cờ schedule và multi_agent đều tắt. Không có run hoặc analyst_call mới từ 18:40 đến lúc kiểm tra. Test bật nhầm cờ DEV không chạy lịch. |
| ISO-03 | Test Reader kiểm tra xác thực, ngăn endpoint tạo run và giới hạn quyền ghi trên DB tạm. API LIVE sau deploy trả health 200. |
| SCH-01/02/03 | Bộ test chạy lặp và đồng thời, retry, mất phiên, gián đoạn sau claim, SQLite bị khóa, thiếu nến, quota, đăng nhập, lỗi export, DST, lịch nghỉ và thiếu journal đều đạt. Chỉ mô phỏng gián đoạn, chưa kiểm tra restart Windows thật. Không bảo đảm nhà cung cấp chưa trừ lượt nếu tiến trình chết khi đang gọi. |
| MIG-01/02 | So backup trước migration với bản sao online LIVE. Đủ 11 báo cáo cũ, 12 snapshot, 206 bằng chứng, 19 định danh kịch bản, 66 sự kiện, 60 lượt xem và 2 lượt thử nghiệm. 36 tệp khớp SHA-256 với thư mục gốc DEV. Kiểm tra integrity, khóa ngoại và đọc chi tiết đủ 12 báo cáo gồm New York trên bản sao qua TestClient. |
| DATA-01/02 | 100 nến đóng mỗi khung M1/M5/M15/H1/H4/D1 khớp MT5 về thời gian, OHLC và tick volume. Đối chiếu nến snapshot các báo cáo current với kho LIVE. New York dùng XAUUSDm, cutoff M15 đúng 19:30, môi trường LIVE, hash dựng lại khớp và bản JSON công bố khớp journal. Kiểm tra freshness hồi cứu không chứng minh giờ nến tới máy. |
| ZONE-01 | Xuất 48 Zone của 6 báo cáo current. Tính lại 69 bằng chứng Swing, ATR, Fibo, Extension và Impulse từ nến và neo đã lưu, không thấy sai số ngoài làm tròn. Không kiểm chứng độc lập thuật toán chọn mọi điểm neo hoặc mọi nhãn Volume Profile. |
| TRACK-01 | Dựng lại các kịch bản current từ giờ phát hành trên DB tạm rồi chạy lần hai. Trạng thái, checkpoint, gap, sự kiện và MFE/MAE khớp. Hai kịch bản New York đang chờ vào thời điểm kiểm tra. |
| UI | Chrome với API mô phỏng, 1380×860 và 390×844. BUY xanh, SELL đỏ, bật đồng thời và gỡ độc lập. Chỉ ghi sự kiện xem vùng trên API giả. Unit test bổ sung cho trạng thái hết hạn, checkpoint và phiên chưa phát hành. Chưa chạy toàn bộ luồng replay và giả lập báo cáo quá 24 giờ trên trình duyệt. |

## Sửa lỗi và tồn đọng

- Đã deploy frontend LIVE. Hiện thời điểm xử lý kịch bản, phân biệt hết thời hạn nhưng chưa đối chiếu với kết quả cuối, cảnh báo phiên đang chờ, retry hoặc đang phân tích. Bỏ chữ DEV khỏi lỗi API 404 dùng chung. Bản index cũ ở var/phase84/before-ui.html trên LIVE.
- P2 · journal.save_snapshot khởi tạo metadata môi trường DEV trước khi worker.started cập nhật theo snapshot. Nếu lỗi trước bước này, log có thể ghi nhầm môi trường. Báo cáo New York đã xác minh metadata LIVE. Ưu tiên sửa cùng việc tách fingerprint trong Phase 9, thêm test lỗi đăng nhập trước khi tạo artifact. Không thay đổi fingerprint trong đợt quan sát.
- Backend DEV 716 và LIVE 717 test đạt. Frontend DEV 193 và LIVE 188 test đạt, cả hai build thành công. Có cảnh báo ResourceWarning về kết nối SQLite trong test, chưa quy kết cho production. Không thay đổi thuật toán phân tích. Không gọi thêm mô hình để kiểm thử.

## Kiểm tra lại ngày 16/12

Bằng chứng lúc 19:36 ở var/phase84/20261215-123630 trên LIVE. Các lần chạy mới tạo thư mục UTC riêng. Chạy từ thư mục gốc LIVE bằng PowerShell. Script audit nằm ở DEV và dùng backup gốc để đối chiếu ngoại tuyến. Scheduler LIVE không gọi script này.

```powershell
& "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\python.exe" -X utf8 -c "import runpy; runpy.run_path('../semi-bot-trading-dev/scripts/analyst_phase84.py',run_name='__main__')"
```

Sau 15:03 ngày 16/12 kiểm tra sessions.csv có đủ từng phiên, đối chiếu số lần thử, độ trễ, trạng thái job DEV và cả hai journal. Script chỉ kiểm tra phiên đã có, mã thoát 0 không chứng minh đủ cả ba. Nếu tracker đang đợi lượt đồng bộ, so checkpoint trước khi kết luận sai lệch. Chưa đạt nếu thiếu phiên thật hoặc còn lỗi P0/P1.
