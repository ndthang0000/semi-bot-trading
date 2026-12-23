# Phase 8.2 · Ghi nhận sau công bố

Áp dụng ngày 14/12/2026 trên DEV và LIVE. Phiên bản nghiệm thu 6862a3804b1e. Chỉ DEV tạo báo cáo và gọi Codex. LIVE lấy báo cáo đã phát hành từ journal DEV, cập nhật giá từ nến đóng của LIVE.

## Đọc báo cáo

Tên ở tiêu đề lấy từ phiên đặt lịch. Dòng bên dưới là các thị trường đang mở lúc lập. M1 dùng giá đóng gần nhất sau công bố trong vòng 24 giờ, tự tải lại mỗi phút khi mở bảng. Nếu tuổi nến vượt 7 phút, kiểm tra cảnh báo cũ. Cập nhật không dùng Codex. Khi replay chart, không chèn giá hiện tại vào báo cáo.

Danh sách vùng mặc định ưu tiên khoảng cách, giữ hai phía giá nếu có. Có thể chọn thứ tự ưu tiên khi lập hoặc cao xuống thấp. Nhóm trong ngày bổ sung tối đa hai vị trí trong tám vùng từ Swing M15, mốc phiên và profile tick volume đã sẵn sàng. Vùng trong ngày chỉ tạo thêm lựa chọn. AI vẫn có thể bỏ qua. Báo cáo cũ giữ nguyên các vùng đã công bố.

Đỉnh đáy phiên Chủ Nhật lưu riêng với ngày thứ Sáu. Phân biệt cuối tuần, giờ rollover, khoảng nghỉ broker được xác minh và khoảng trống chưa rõ nguyên nhân. Chỉ thêm vào verified_breaks_utc trong config/market-analyst.toml khi có khoảng nghỉ đã xác minh, dạng cặp ISO UTC bắt đầu và kết thúc. Cấu hình tham gia hash phiên bản. Danh sách hiện để trống. Không lấp nến hoặc tự suy đoán lịch nghỉ.

## Nhật ký kịch bản

Chỉ xét xác nhận và vô hiệu từ lúc có chạm vùng. Nến M15 đầu tiên dùng M1 trọn phút sau công bố, loại phần trước công bố. Mốc chạm theo giờ đóng của M1. Thiếu chuỗi M1 cần thiết thì chờ bổ sung. Các lần đóng H1 và M15 sau công bố hợp lệ dù mở trước công bố. Tracker làm việc theo lần đóng M15, không phát tín hiệu thời gian thực.

MFE và MAE là độ dịch chuyển thuận và nghịch tối đa so với giá đóng xác nhận trên các nến M15 tiếp theo đến lúc kết thúc theo dõi. Không quy đổi thành lợi nhuận. Giữ mốc từng xác nhận khi trạng thái cuối đã hết hạn. Nút Xem lại cho phép kiểm tra kịch bản đã kết thúc, không tạo Line.

## Quyền và vận hành

API LIVE chỉ bổ sung POST đã xác thực dưới /api/market-analyst/reader cho feedback, score và {rid}/views. Mỗi giao dịch chỉ có quyền INSERT vào đúng một bảng nhật ký AI. LIVE không được tạo báo cáo, chấm mù hoặc dừng lịch. Phiếu thường của phiên bản cũ được lưu và đếm riêng. Không tự thêm phiếu.

Hai task SemiBotTrading-Analyst-DEV-API và SemiBotTrading-Analyst-DEV-UI chạy khi đăng nhập Windows, thử lại mỗi hai phút khi tác vụ đã dừng, chỉ dùng loopback 8001 và 5174. Không bật worker giao dịch. Xem log tại var/analyst-dashboard-API.log và var/analyst-dashboard-UI.log. Khi cần bảo trì, tạm vô hiệu hóa hai task trước khi dừng. Không chạy thêm start-dev.ps1 trên cùng cổng.

## Đối chiếu

scripts/analyst_phase82.py đã nâng cấp một lần sau khi thử trên bản sao. Bản lưu trước chuyển đổi nằm tại var/phase82/before-20261214164351.sqlite3 trên DEV. Các bảng analyst_phase81_manifest, analyst_phase81_events và analyst_phase81_states giữ lịch sử cũ.

Ba báo cáo thứ Hai giữ nguyên dữ liệu và nội dung. Tính lại bốn kịch bản, hai từng xác nhận rồi hết hạn và hai vô hiệu. Tám gói mù giữ nguyên hash và nội dung. Hai lượt đã chạy khớp cả prompt và thẻ hiển thị. Ba báo cáo cũ không cộng vào ngưỡng 20 bản mới.

Kết quả chi tiết tại var/phase82/applied.json và var/phase82/acceptance.json trên DEV. 120 kịch bản mô phỏng ở 16 mốc DEV dùng bản đồ mới. Ba mốc trong ngày có 13, 6 và 4 lựa chọn Python khi dựng thử, không thay thế các nhận định AI gốc.
