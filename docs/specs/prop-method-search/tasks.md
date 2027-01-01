# TASKS: prop-method-search

## T1: Khung dự án chạy được kiểm thử
Blocked by: none
Covers: PMS-16
- [x] Bộ kiểm thử ghi báo cáo JUnit bằng lệnh ghim trong .aidlc.json
- [x] Bản thứ hai của vòng lặp bị khóa từ chối
Test: python -m pytest tests/test_lock.py
Files: pyproject.toml, .aidlc.json, propfinder/lock.py, tests/test_lock.py

## T2: Kho nến và kiểm tra chất lượng
Blocked by: T1
Covers: PMS-2
- [x] Nến thiếu, trùng, sai thứ tự, tương lai đều bị đánh dấu
Test: python -m pytest tests/test_quality.py
Files: propfinder/data/store.py, propfinder/data/quality.py, tests/test_quality.py

## T3: Nạp nến FTMO có sẵn kèm danh sách dữ liệu đã bị xem
Blocked by: T2
Covers: PMS-32
- [x] Giai đoạn đã bị xem không thể được gán là niêm phong
Test: python -m pytest tests/test_exposure.py
Files: propfinder/data/legacy.py, propfinder/splits.py, tests/test_exposure.py

## T4: Nạp tick Dukascopy và Binance
Blocked by: T2
Covers: PMS-1
- [x] Tải lại cùng một ngày không tạo bản trùng
- [x] File sai định dạng hoặc quá cỡ bị từ chối
Test: python -m pytest tests/test_sources.py
Files: propfinder/data/dukascopy.py, propfinder/data/binance.py, tests/test_sources.py

## T5: Nạp giá, spread, swap từ MT5
Blocked by: T2
Covers: PMS-1
- [x] Giờ máy chủ đổi đúng sang UTC qua các lần đổi giờ mùa
- [x] Không có số tài khoản trong log
Test: python -m pytest tests/test_mt5_data.py
Files: propfinder/data/mt5.py, tests/test_mt5_data.py

## T6: Footprint từ tick thật
Blocked by: T4
Covers: PMS-3
- [x] Tổng mua và bán khớp tick gốc
- [x] Nguồn không có phía mua/bán bị từ chối
Test: python -m pytest tests/test_footprint.py
Files: propfinder/footprint.py, tests/test_footprint.py

## T7: Engine từng lệnh có chi phí thật
Blocked by: T2
Covers: PMS-10
- [x] Kết quả khớp bộ tính độc lập trên 1000 chuỗi giá ngẫu nhiên
- [x] Chạm stop lẫn target trong một nến được tính là stop
Test: python -m pytest tests/test_engine.py
Files: propfinder/engine.py, propfinder/costs.py, tests/test_engine.py

## T8: Mẫu mô tả phương pháp
Blocked by: T7
Covers: PMS-17
- [x] Bản mô tả sai mẫu bị từ chối kèm lý do
- [x] Hai bản mô tả tương đương có cùng mã nhận dạng
Test: python -m pytest tests/test_grammar.py
Files: propfinder/grammar.py, tests/test_grammar.py

## T9: Nhóm ICT, Wyckoff, Footprint
Blocked by: T6, T8
Covers: PMS-4
- [x] Mỗi khối tín hiệu tìm đúng mẫu hình dựng sẵn
- [x] Đổi dữ liệu tương lai không làm đổi tín hiệu cũ
Test: python -m pytest tests/test_methods_core.py
Files: propfinder/methods/ict.py, propfinder/methods/wyckoff.py, propfinder/methods/orderflow.py, tests/test_methods_core.py

## T10: Nhóm xu hướng, phá vỡ, hồi về trung bình, theo phiên
Blocked by: T8
Covers: PMS-4
- [x] Mỗi khối tín hiệu tìm đúng mẫu hình dựng sẵn
- [x] Đổi dữ liệu tương lai không làm đổi tín hiệu cũ
Test: python -m pytest tests/test_methods_parallel.py
Files: propfinder/methods/classic.py, propfinder/methods/library.py, tests/test_methods_parallel.py

## T11: Luật FTMO và The5ers
Blocked by: T7
Covers: PMS-11
- [x] Mọi luật trong bảng của spec đúng tại ranh giới, tính cả lỗ treo
Test: python -m pytest tests/test_funds.py
Files: propfinder/funds.py, tests/test_funds.py

## T12: Chỉ số và cửa ĐẠT
Blocked by: T3, T11
Covers: PMS-12, PMS-13
- [x] Thiếu một trong ba ngưỡng thì không có nhãn ĐẠT
- [x] Ngưỡng siết lên khi số lần thử tăng
- [x] Khoảng tin cậy có trong mọi kết quả
Test: python -m pytest tests/test_gate.py
Files: propfinder/stats.py, propfinder/gate.py, tests/test_gate.py

## T13: Sổ phép thử chỉ-thêm
Blocked by: T12
Covers: PMS-7, PMS-8, PMS-9
- [x] Lần mở niêm phong thứ hai bị từ chối
- [x] Sửa một dòng cũ bị phát hiện
- [x] Chạy lại từ bản ghi cho cùng con số
Test: python -m pytest tests/test_ledger.py
Files: propfinder/ledger.py, tests/test_ledger.py

## T14: Quy trình trọn vẹn có ghép bộ
Blocked by: T9, T10, T13
Covers: PMS-5, PMS-6
- [x] Giá ngẫu nhiên cho tỉ lệ ĐẠT nhầm không quá 5%
- [x] Lợi thế cài sẵn được tìm ra ít nhất 80% số lần
Test: python -m pytest tests/test_pipeline.py
Files: propfinder/pipeline.py, propfinder/book.py, tests/test_pipeline.py

## T15: Vòng lặp tự tiếp tục
Blocked by: T14
Covers: PMS-14, PMS-15
- [x] Tắt đột ngột rồi bật lại không mất kết quả
- [x] Một phương pháp lỗi không làm dừng vòng lặp
Test: python -m pytest tests/test_loop.py
Files: propfinder/loop.py, tests/test_loop.py

## T16: Trang theo dõi trên máy
Blocked by: T15
Covers: PMS-27, PMS-28, PMS-29
- [x] Kết quả mới hiện trong 10 giây
- [x] Ngừng quá 5 phút hiện "mất tín hiệu"
- [x] Nhãn backtest, giấy, demo tách riêng
- [x] Ảnh chụp bốn khổ không có lỗi console
Test: python -m pytest tests/test_web.py
Files: propfinder/web/snapshot.py, propfinder/web/server.py, propfinder/web/index.html, tests/test_web.py

## T17: Ý tưởng của Claude mỗi giờ
Blocked by: T15
Covers: PMS-17
- [x] Ý tưởng trùng hoặc vượt 3 mỗi giờ bị từ chối
- [x] Ý tưởng hợp lệ được đếm là phép thử
- [x] Claude được gọi không kèm công cụ nào
Test: python -m pytest tests/test_ideas.py
Files: propfinder/ideas.py, tests/test_ideas.py

## T18: Lệnh giấy trên giá mới
Blocked by: T15
Covers: PMS-19, PMS-26
- [x] Lệnh giấy trùng với backtest trên cùng dữ liệu
- [x] Phương pháp tệ hơn mức ghi trước tự bị dừng
Test: python -m pytest tests/test_paper.py
Files: propfinder/live/paper.py, propfinder/live/decay.py, tests/test_paper.py

## T19: Lớp chặn, phanh, lịch tin
Blocked by: T7
Covers: PMS-20, PMS-21, PMS-22
- [x] Bốn loại lệnh cấm bị từ chối trước khi gửi
- [x] Ba phanh đúng tại ranh giới
- [x] Thiếu lịch tin thì chặn lệnh
Test: python -m pytest tests/test_safety.py
Files: propfinder/live/guards.py, propfinder/live/brakes.py, propfinder/live/news.py, tests/test_safety.py

## T20: Đặt lệnh demo qua MT5
Blocked by: T5, T18, T19
Covers: PMS-23, PMS-24
- [x] Mất kết nối rồi chạy lại không tạo lệnh thứ hai
- [x] STOP hủy lệnh chờ trong một phút
- [x] Lệnh đóng hết đóng mọi vị thế của hệ thống
Test: python -m pytest tests/test_executor.py
Files: propfinder/live/broker.py, propfinder/live/executor.py, tests/test_executor.py

## T21: Xóa hệ thống cũ
Blocked by: T20
Covers: PMS-31
- [x] Không còn file nào trỏ tới phần đã xóa
- [x] Mã băm của data/history không đổi
- [x] CLAUDE.md còn một trang
Test: python -m pytest tests/test_cleanup.py
Files: scripts/**, integrations/**, config/**, mock/**, knowledge/**, trades/**, data/live/**, docs/**, .claude/**, .github/workflows/**, CLAUDE.md, README.md, AGENTS.md, tests/test_cleanup.py

## T22: Cài chạy nền trên Windows
Blocked by: T16, T21
Covers: PMS-33
- [x] Cài, gỡ, cài lại để lại đúng một tác vụ PropFinder
- [x] Tác vụ của dự án khác không đổi
Test: python -m pytest tests/test_ops.py
Files: ops/install.ps1, ops/uninstall.ps1, tests/test_ops.py

## T23: Chạy thật một vòng
Blocked by: T17, T22
Covers: PMS-18, PMS-30
- [ ] Mọi nhóm phương pháp có số phép thử lớn hơn 0 trên dữ liệu thật
- [ ] Trang Claude khớp ảnh chụp của trang trên máy
Test: python -m propfinder status
Files: propfinder/__main__.py, propfinder/web/publish.py

## T24: Lệnh thử trên FTMO-Demo
Blocked by: T20
Covers: PMS-25
- [ ] Một lệnh có stop được đặt rồi đóng trên FTMO-Demo
Test: python -m propfinder demo-check
Files: propfinder/live/democheck.py
