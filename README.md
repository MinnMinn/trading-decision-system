# PropFinder

Một vòng lặp chạy nền tự tìm phương pháp giao dịch có khả năng qua bài thi quỹ (FTMO, The5ers), tự loại những phương pháp ăn may, và chạy thử phương pháp đạt chuẩn trên tài khoản **demo**. Không có đường nào đặt lệnh bằng tiền thật.

## Xem kết quả

Mở http://127.0.0.1:8787 trên máy đang chạy. Trang tự cập nhật và có giải thích từng từ.

## Cài đặt

Cần Windows, Python 3.12 và MetaTrader 5 đang đăng nhập tài khoản demo.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m propfinder.data.pull mt5
.venv\Scripts\python -m propfinder.data.pull klines
.venv\Scripts\python -m propfinder.data.pull footprints
powershell -ExecutionPolicy Bypass -File ops\install.ps1
```

Lần tải dữ liệu đầu mất vài giờ. Để gửi được lệnh demo, bật nút **Algo Trading** trong MT5.

## Điều khiển

`.venv\Scripts\python -m propfinder` liệt kê các lệnh: xem tình trạng, chặn lệnh, đóng hết lệnh, bật lại.

Gỡ chạy nền: `powershell -ExecutionPolicy Bypass -File ops\uninstall.ps1`

## Một phương pháp được gọi là ĐẠT khi

1. Có lãi sau phí trên dữ liệu tìm kiếm, ở cả hai nửa.
2. Lặp lại được trên dữ liệu kiểm tra lại, với chuẩn tự siết theo số lần đã thử.
3. Qua dữ liệu niêm phong, chỉ được mở một lần.
4. Mô phỏng bài thi: qua từ 70%, cháy dưới 10%, và vẫn qua từ 50% khi lợi thế chỉ còn một nửa.

## Mục tiêu: 5 setup ổn định

Một setup là một mẫu hình trên một nhóm mã, các cách vào, thoát và lọc là biến thể của nó. Máy thử rộng trước, đào sâu
setup có triển vọng, rồi chỉ đưa biến thể tốt nhất đi kiểm tra lại, tối đa 2 lần mỗi setup. Nhãn **Ổn định** cần:

1. Có lãi sau phí ở cả ba phần dữ liệu.
2. Có lãi ở ít nhất 70% số năm, tính trên ít nhất 5 năm đủ lệnh.
3. Qua ngưỡng may rủi ở vòng kiểm tra lại và ở phần niêm phong.
4. Không trùng với setup ổn định đã có.

Máy học từ các phép thử trước, chỉ trên phần giá dùng để tìm kiếm: nửa số lượt chọn ưu tiên các phần hay có lãi, và
phương pháp có triển vọng nhưng lỗ ở một khung giờ được thử lại chỉ với khung giờ tốt của nó (ICT killzone, macro).
Lần thử lại vẫn tính là một phép thử mới.

Setup ổn định chạy giấy và được ghép thành bộ. Chỉ nhãn ĐẠT mới được đặt lệnh demo. Máy tìm tiếp cả khi đã đủ 5.

Hệ thống cũ nằm trong lịch sử Git, trước commit "remove the old system".

Đây là nghiên cứu, không phải lời khuyên đầu tư. Quá khứ không bảo đảm tương lai.
