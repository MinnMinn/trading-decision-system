# PLAN: prop-method-search

## Approach
Một gói Python mới, `propfinder/`, không gọi code cũ. Dữ liệu đi theo một đường duy nhất:

1. **Kho dữ liệu.** Mỗi nguồn có một bộ nạp, tất cả đổ về nến/tick UTC dạng Parquet trong `data/market/` (không đưa vào git). `data/history` chỉ được đọc.
2. **Phương pháp là dữ liệu, không phải code.** Mỗi phương pháp là một bản mô tả ghép từ các khối có kiểm thử: bối cảnh, tín hiệu, bộ lọc, stop, target, phiên, khung thời gian, mã. Thư viện có sẵn và ý tưởng của Claude dùng chung một mẫu và một bộ kiểm tra.
3. **Bộ máy backtest** biên dịch bằng numba, trả về từng lệnh theo R sau phí. Backtest, lệnh giấy và demo gọi cùng một hàm tín hiệu.
4. **Ba cửa.** Khám phá loại nhanh phương pháp yếu. Xác nhận dùng ngưỡng siết dần theo số lần thử (alpha-spending). Niêm phong mở một lần, với tổng ngân sách sai lầm 5% cho toàn bộ các lần mở.
5. **Ghép bộ.** Các phương pháp qua cửa xác nhận và ít tương quan được ghép thành một bộ. Bộ được chọn chỉ bằng dữ liệu khám phá và xác nhận, rồi được tính là một lần mở niêm phong.
6. **Mô phỏng quỹ.** Lấy mẫu lại theo khối ngày, chạy qua luật của từng chương trình ở rủi ro 0,25% đến 1%, với lợi thế đầy đủ và lợi thế cắt một nửa.
7. **Theo dõi tiến.** Phương pháp qua cửa xác nhận chạy lệnh giấy. Phương pháp hoặc bộ ĐẠT chạy thêm demo qua MT5, sau lớp chặn và phanh.
8. **Hiển thị.** Vòng lặp ghi một ảnh chụp trạng thái; máy chủ web nhỏ chỉ nghe ở 127.0.0.1 phục vụ trang. Phiên Claude đang mở chép đúng ảnh chụp đó (đã lọc thông tin riêng) lên trang Claude mỗi giờ.

**Chia dữ liệu**

| Nhóm | Khám phá | Xác nhận | Niêm phong |
|---|---|---|---|
| Forex (chưa từng xem) | tới hết 2021 | 2022-2023 | từ 2024 |
| Coin chưa từng xem (XRP, BNB, DOGE, ADA, LINK, LTC) | tới hết 2023 | 2024 | từ 2025 |
| Vàng, bạc, chỉ số, BTC, ETH (đã bị xem) | tới hết 2022 | 2023 tới 2026-09-28 | chỉ từ 2026-09-29 trở đi, dày lên theo thời gian |

Hệ quả: forex có thể ĐẠT ngay từ lịch sử. Vàng, chỉ số, BTC và ETH phải chờ đủ lệnh trên giá mới: ít nhất 60 lệnh và 3 tháng. Trong lúc chờ, chúng hiện nhãn "Ứng viên" và chỉ chạy lệnh giấy.

## Trade-offs
- Tìm theo setup, không theo từng phương pháp: chọn bản tốt nhất trên lớp khám phá rồi mới nhìn lớp xác nhận, tối đa 2 lần mỗi setup. Xác nhận mọi bản thì gặp may cũng đạt.
- Tính may rủi bằng phân phối Student và hiệu chỉnh độ lệch Hall, không dùng phân phối chuẩn: phân phối chuẩn để lọt gấp 2-10 lần với target ngắn. Đổi lại, p cũ không so sánh được với p mới.
- **Xây mới hay sửa engine cũ:** xây mới. Engine cũ chạy một luồng bằng Python thuần và gắn chặt vào cấu hình sẽ bị xóa.
- **Phương pháp dạng dữ liệu hay cho Claude viết code:** dạng dữ liệu. Claude viết code linh hoạt hơn nhưng dễ nhìn trước tương lai và là rủi ro an toàn (SEC-6). Đổi lại, khối mới phải do người hoặc một phiên Claude có kiểm thử thêm vào.
- **Gói `MetaTrader5` hay cầu nối file EA cũ:** gói chính thức. Hỏi đáp trực tiếp và đối chiếu được lệnh. Đổi lại, MT5 phải chạy trên chính máy này.
- **Stop xa hay gần:** thử cả hai, nhưng stop nhỏ hơn 5 lần spread bị loại ngay, vì nghiên cứu cũ cho thấy chi phí nuốt hết loại này.
- **Cửa niêm phong nghiêm hay lỏng:** nghiêm. Có thể bỏ sót lợi thế nhỏ; đổi lại nhãn ĐẠT đáng tin.
- **Claude nghĩ ý tưởng mỗi giờ:** dùng Sonnet 5.5, không cấp công cụ nào, đầu ra ép theo mẫu, trần 0,20 USD mỗi lượt. Cho thông minh hơn thì tốn hơn; có thể đổi trong cấu hình.
- **Tác vụ Windows hay dịch vụ:** tác vụ hẹn giờ khi đăng nhập, vì MT5 cần phiên màn hình. Không chạy khi chưa đăng nhập Windows.
- **Thư viện biểu đồ:** Lightweight Charts đóng gói kèm cho biểu đồ giá, SVG tự vẽ cho phần còn lại. Trang không gọi mạng ngoài.
- **CI:** bốn workflow cũ bị xóa cùng code cũ, thay bằng một workflow chạy kiểm thử trên Windows với quyền chỉ đọc.
- **Mutation testing:** không dùng, vì công cụ phổ biến cho Python không chạy trên Windows. Thay bằng kiểm thử giá ngẫu nhiên, lợi thế cài sẵn và bộ tính độc lập.

## Files Affected
- Mới: `propfinder/**`, `tests/**`, `ops/**`, `pyproject.toml`, `.aidlc.json`, `.github/workflows/tests.yml`
- Sửa: `README.md`, `CLAUDE.md`, `AGENTS.md`, `.gitignore`, `.claude/settings.json` (bỏ hook trỏ tới script cũ)
- Xóa (T21): `scripts/`, `integrations/`, `config/`, `mock/`, `knowledge/`, `trades/`, `data/live/`, `.goal/`, `.playwright-mcp/`, các agent, lệnh và skill cũ trong `.claude/`, workflow cũ, và mọi thứ trong `docs/` trừ `docs/specs/prop-method-search/`
- Giữ nguyên: `data/history/**`, `.claude/rules/`
- Ngoài repo: cài GitHub CLI và gitleaks; tạo tác vụ Windows `PropFinder`; tải dữ liệu vào `data/market/` (tối đa 100 GB)

## Sequencing
1. Khung dự án, kho dữ liệu, các nguồn (T1-T5). Việc tải dữ liệu chạy nền từ đây.
2. Engine, khối tín hiệu, phương pháp (T6-T10).
3. Luật quỹ, thống kê, cửa niêm phong, quy trình (T11-T14).
4. Vòng lặp, trang trên máy, ý tưởng (T15-T17). Từ lúc này bạn theo dõi được kết quả thật.
5. Lệnh giấy, lớp an toàn, demo (T18-T20).
6. Xóa hệ thống cũ sau khi T20 xanh (T21), cài chạy nền (T22), chạy thật một vòng và đưa trang lên Claude (T23), lệnh demo thử (T24).

**Cần bạn làm:** đăng nhập FTMO-Demo mới trước T24, và chạy `gh auth login` trước bước mở PR. Các phần khác không chờ.

**Quay lại:** chạy lệnh gỡ trong `ops/`, rồi revert PR. Hệ thống cũ nằm nguyên ở commit 09fc901.
