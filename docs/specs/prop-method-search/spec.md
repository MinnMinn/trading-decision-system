# SPEC: prop-method-search

## Goal
Một vòng lặp chạy nền liên tục tìm, kiểm chứng và xếp hạng các phương pháp giao dịch có khả năng vượt qua bài thi FTMO và The5ers, tự chạy demo những phương pháp đạt chuẩn, và hiển thị mọi kết quả trên một trang mà người không biết trading cũng hiểu. Hệ thống này thay thế toàn bộ code cũ trong repo.

## Context
**Quyết định của chủ hệ thống (2027-01-01)**
- Chuẩn ĐẠT: pass từ 70%, thua dưới 10%, vẫn pass từ 50% khi lợi thế bị cắt một nửa; không giới hạn thời gian, có báo số ngày trung vị.
- Phương pháp ĐẠT được tự đặt lệnh demo trên FTMO-Demo. Không có tiền thật.
- Mã được đặt lệnh demo: 7 cặp forex chính, EURJPY, GBPJPY, vàng, bạc, các chỉ số trên FTMO, BTCUSD, ETHUSD. Tối đa 1% mỗi lệnh.
- Phanh: lỗ ngày 2,5%, lỗ tổng 8%, tổng rủi ro đang mở 2%. Chạm phanh lỗ tổng thì chờ người bật lại.
- Xóa toàn bộ hệ thống cũ, chỉ giữ dữ liệu giá. CLAUDE.md rút còn một trang.
- Claude đề xuất ý tưởng mới mỗi giờ, chỉ ghép từ các khối đã kiểm tra, tính vào số lần thử.
- Chủ hệ thống tự tạo và đăng nhập tài khoản FTMO-Demo mới, và tự đăng nhập GitHub CLI.

**Quyết định bổ sung sau khi dùng thử (2027-01-01)**
- Tìm không ngừng cho tới khi có ít nhất 5 setup lãi ổn định trong thời gian dài. Có thể mất nhiều tuần hoặc không bao giờ đạt.
- Chuẩn "Ổn định": có lãi sau phí ở cả ba lớp dữ liệu, có lãi ở ít nhất 70% số năm, qua ngưỡng may rủi, và là setup thật sự khác nhau. Setup ổn định chỉ chạy giấy và ghép bộ; chỉ ĐẠT mới được đặt lệnh demo.
- Khung giờ là một tiêu chí: dùng các killzone và macro ICT. Vòng lặp học từ phép thử lỗ.
- Thêm SMT, iFVG và breaker block. Ưu tiên target từ 3R trở lên.
- Ba setup footprint (hấp thụ, mất cân bằng chồng lớp, bẫy) tạm thời không đặt lệnh demo.
- Siết cách tính may rủi: trả giá cho ít ngày giao dịch và cho kiểu thắng nhỏ nhiều lần, thua lớn hiếm khi.

**Giao diện sử dụng**

| Giao diện | Nguồn hợp đồng |
|---|---|
| MT5 trên máy (giá, spread, swap, lệnh demo) | Gói Python `MetaTrader5` chính thức và tài liệu MQL5 |
| Tick Binance | `data.binance.vision`, bộ `aggTrades` (đã kiểm tra tải được 2027-01-01) |
| Tick Dukascopy | `datafeed.dukascopy.com`, tệp tick theo giờ (đã kiểm tra tải được 2027-01-01) |
| Lịch tin | `nfs.faireconomy.media/ff_calendar_thisweek.json`: `title`, `country`, `date`, `impact` (đã kiểm tra 2027-01-01) |
| Trang Claude | Công cụ artifact của phiên Claude Code |

**Luật quỹ dùng để mô phỏng**

| Chương trình | Mục tiêu | Lỗ ngày | Lỗ tổng | Điều kiện thêm |
|---|---|---|---|---|
| FTMO 2 bước | 10% rồi 5% | 5% | 10% cố định | 4 ngày giao dịch mỗi bước |
| FTMO 1 bước | 10% | 3% | 10% kéo theo cuối ngày | Ngày lãi nhất không quá 50% tổng lãi |
| The5ers High Stakes | 10% rồi 5% | 5%, hoặc 4% với tài khoản 50K trở lên | 10% cố định | 3 ngày có lãi mỗi bước; cấm khớp lệnh 2 phút quanh tin mạnh |
| The5ers Hyper Growth | 10% | 3%, nghỉ hết ngày | 6% cố định | |
| The5ers Pro Growth | 10% | 3% | 6% cố định | 3 ngày có lãi |
| The5ers Bootcamp | 6% ba lần | không có khi thi | 5% cố định | |

- Assumption: các luật trên đúng với hiện tại (source: các bài tổng hợp của bên thứ ba tháng 9-12/2026; trang chính thức không mở được từ máy này). Chủ hệ thống phải đối chiếu trước khi trả phí thi. (added)
- Assumption: quỹ cho phép giao dịch tự động (source: no source). Chưa xác nhận; không ảnh hưởng tới demo. (added)
- Assumption: khi nguồn không thống nhất thì dùng luật chặt hơn: High Stakes 4%, Pro Growth chạm 3% là trượt, có yêu cầu 3 ngày lãi. (added)

**Điều đã biết từ nghiên cứu cũ**
- 216 phép thử đăng ký trước: còn sống là xu hướng trong ngày của vàng, bạc và một lợi thế rất mỏng trên FVG (vàng, US500). Bộ tốt nhất được cấp vốn trong 4 tháng khoảng 13-36% số lần thử.
- Wyckoff bản cũ lỗ trước phí; ICT bản cũ mỏng và quá ít lệnh. Footprint thật và forex chưa từng được thử.
- Dữ liệu chỉ số và kim loại tới 2026-09-28 đã bị xem, nên không còn dùng để xác nhận được.
- Assumption: tin tức quá khứ không có nguồn đầy đủ, nên backtest và lệnh giấy không lọc tin; chỉ lệnh demo có. Chênh lệch này được hiển thị. (added)
- Assumption: setup là một mẫu hình trên một nhóm mã; đổi khung thời gian, stop, target hay bộ lọc chỉ tạo ra phiên bản khác của cùng setup. (added)
- Assumption: cần ít nhất 5 năm đủ lệnh; năm dưới 10 lệnh không bao giờ tính là năm thắng, nhưng lỗ thì vẫn tính là năm thua. (added)
- Assumption: mỗi setup được nhìn lớp xác nhận tối đa 2 lần; hai setup có kết quả ngày tương quan từ 0,5 bị coi là một. (added)
- Assumption: khoảng 70% phép thử mới nhắm từ 3R; phần còn lại tự do để so sánh. (added)
- Assumption: nhãn Ổn định có phần may rủi riêng 5% cho mọi lần mở, tách khỏi phần của ĐẠT; mỗi lần mở làm lần sau khó hơn. (added)
- Assumption: mỗi giờ Claude đề xuất tối đa 3 ý tưởng, và bỏ qua lượt khi hàng đợi chưa chạy xong. (added)
- Assumption: máy để bật và chủ hệ thống đang đăng nhập Windows; máy tắt thì vòng lặp dừng và tự tiếp tục khi bật lại. (added)

## Constraints
- **Không hứa lợi nhuận.** "Chưa có phương pháp nào đạt" là một kết quả hợp lệ và phải hiện rõ. Không được hạ chuẩn để có kết quả. (added)
- **Không dùng tương lai:** quyết định chỉ dùng dữ liệu đã có tại thời điểm đó.
- **Ba lớp dữ liệu** theo thời gian: khám phá, xác nhận, niêm phong. Mỗi phương pháp được mở lớp niêm phong đúng một lần. Dữ liệu đã bị xem không được gọi là niêm phong. (added)
- **Thử nhiều thì chuẩn tăng:** mọi phép thử đều bị đếm, kể cả phép thử hỏng, và ngưỡng xác nhận siết theo số lần thử. (added)
- **Học chỉ trên lớp khám phá:** kết quả của lớp xác nhận và niêm phong không bao giờ dẫn đường cho việc tìm. Bản sửa là một phép thử mới và được đếm. (added)
- **Đổi cách tính may rủi thì không so sánh kết quả cũ với mới:** kết quả vòng 1 cũ được xét lại theo luật mới, sổ giữ nguyên. (added)
- **Chi phí thật:** spread, hoa hồng, swap, trượt giá; khi giá chạm cả stop và target trong một nến thì tính là stop.
- Rủi ro mô phỏng mỗi lệnh từ 0,25% tới 1%.
- Nhóm phương pháp bắt buộc: ICT, Wyckoff, Footprint. Nhóm chạy song song: xu hướng, phá vỡ, hồi về trung bình, theo phiên. Có cả scalping và trong ngày. Một phương pháp chỉ cần tốt trên phạm vi nó khai báo. (added)
- Footprint chỉ dùng tick có phía mua/bán thật. Forex và CFD không có khối lượng thật nên không được gắn nhãn footprint. (added)
- Vòng lặp luôn chừa lại ít nhất 2 lõi CPU và dùng không quá 100 GB ổ D. (added)
- Code cũ chỉ bị xóa sau khi lớp an toàn mới đã qua kiểm thử. Dữ liệu giá (`data/history`) không bị sửa.
- Hai dự án khác trên máy (`demo-swarm`, `tds-demo-v4`) và các tác vụ hẹn giờ của chúng không bị đụng tới. (added)

### Security
Tài sản: tài khoản giao dịch, thông tin đăng nhập, lịch sử kết quả, máy của chủ hệ thống.
Mối đe dọa: đặt nhầm lệnh tiền thật, lệnh trùng, lệnh không có stop, lộ mật khẩu, AI tự nới luật, dữ liệu tải về chứa nội dung xấu, sửa kết quả đã ghi.

- SEC-1: Chỉ gửi lệnh khi MT5 báo tài khoản là demo; kiểm tra lại trước mỗi lệnh. Không có công tắc nào bật tiền thật.
- SEC-2: Hệ thống không đọc, lưu hay ghi log mật khẩu và số tài khoản. Đăng nhập do người làm trong MT5.
- SEC-3: Mọi lệnh phải có stop gửi kèm ngay khi đặt, và rủi ro không quá 1%.
- SEC-4: Mã ngoài danh sách được duyệt bị từ chối.
- SEC-5: Một file STOP chặn lệnh mới và hủy lệnh chờ trong tối đa một phút; có một lệnh đóng hết.
- SEC-6: Claude chạy nền chỉ nộp được ý tưởng theo mẫu cố định; không chạy lệnh, không sửa code, chuẩn đạt, danh sách mã hay phanh.
- SEC-7: Trang trên máy chỉ mở được từ chính máy này và chỉ để xem.
- SEC-8: Dữ liệu tải về được kiểm tra định dạng, giới hạn kích thước và không bao giờ được chạy như code.
- SEC-9: Trang Claude không chứa số tài khoản, số dư tuyệt đối, đường dẫn máy hay thông tin cá nhân; mặc định chỉ chủ hệ thống xem được.

## Acceptance Criteria
**Dữ liệu**
- [x] PMS-1: Dữ liệu từ bốn nguồn được đưa về một dạng chung theo giờ UTC, có ghi nguồn, và chạy lại không tạo bản trùng; test_pms_1_data_normalized.
- [x] PMS-2: Nến thiếu, trùng, sai thứ tự hoặc ở tương lai bị phát hiện và đánh dấu, không bị lấp im lặng; test_pms_2_data_quality.
- [x] PMS-3: Footprint dựng từ tick khớp tổng khối lượng mua và bán của tick gốc, và bị từ chối với nguồn không có phía mua/bán; test_pms_3_footprint.

**Tính trung thực**
- [x] PMS-4: Thay đổi dữ liệu sau thời điểm quyết định không làm đổi bất kỳ tín hiệu nào trước đó, với mọi phương pháp trong thư viện; test_pms_4_no_lookahead.
- [x] PMS-5: Trên giá ngẫu nhiên không có lợi thế, không quá 5% số lần chạy trọn quy trình cho ra một phương pháp ĐẠT; test_pms_5_false_discovery.
- [x] PMS-6: Trên giá được cài sẵn một lợi thế đủ lớn, quy trình tìm ra phương pháp đó trong ít nhất 80% số lần chạy; test_pms_6_power.
- [x] PMS-7: Lớp niêm phong chỉ mở một lần cho mỗi phương pháp; lần hai bị từ chối và được ghi lại; test_pms_7_sealed_once.
- [x] PMS-8: Mọi phép thử được ghi vào sổ chỉ-thêm; sửa hoặc xóa một dòng bị phát hiện; test_pms_8_ledger.
- [x] PMS-9: Chạy lại một kết quả từ bản ghi của nó cho ra đúng các con số cũ; test_pms_9_reproducible.
- [x] PMS-10: Kết quả từng lệnh khớp với một bộ tính độc lập viết riêng, gồm phí, swap và trường hợp chạm stop lẫn target; test_pms_10_engine_parity.

**Mô phỏng quỹ và chuẩn đạt**
- [x] PMS-11: Mỗi chương trình trong bảng luật được kiểm tra đúng tại ranh giới của mục tiêu, lỗ ngày, lỗ tổng và điều kiện thêm, tính cả lỗ đang treo; test_pms_11_fund_rules.
- [x] PMS-12: Nhãn ĐẠT chỉ xuất hiện khi đủ cả ba ngưỡng của chuẩn đạt trên dữ liệu niêm phong, sau khi siết theo số lần thử; test_pms_12_pass_gate.
- [x] PMS-13: Kết quả luôn kèm tỉ lệ thắng, R:R, lãi trung bình mỗi lệnh, số lệnh, sụt giảm tối đa, số ngày trung vị để pass và khoảng tin cậy; test_pms_13_metrics.

**Vòng lặp**
- [x] PMS-14: Vòng lặp bị tắt đột ngột rồi bật lại thì tiếp tục, không mất kết quả và không chạy trùng; test_pms_14_resume.
- [x] PMS-15: Một phương pháp, nguồn dữ liệu hoặc lượt Claude bị lỗi không làm dừng phần còn lại; lỗi hiện trên trang; test_pms_15_isolation.
- [x] PMS-16: Hai bản vòng lặp không thể chạy cùng lúc; test_pms_16_single_instance.
- [x] PMS-17: Ý tưởng sai mẫu, trùng, hoặc vượt giới hạn mỗi giờ bị từ chối kèm lý do; ý tưởng hợp lệ được đếm là phép thử; test_pms_17_ideas.
- [x] PMS-18: Lượt chạy thật trên dữ liệu thật hoàn tất ít nhất một vòng qua tất cả các nhóm phương pháp bắt buộc và song song. (Verify: check — lệnh báo cáo trạng thái liệt kê từng nhóm với số phép thử lớn hơn 0)

**Lệnh giấy và demo**
- [x] PMS-19: Phương pháp ĐẠT tự chuyển sang lệnh giấy và demo, dùng cùng logic tín hiệu với backtest; test_pms_19_signal_parity.
- [x] PMS-20: Tài khoản không phải demo, mã ngoài danh sách, thiếu stop hoặc rủi ro trên 1% đều bị từ chối trước khi gửi; test_pms_20_order_guards.
- [x] PMS-21: Phanh ngày, phanh tổng và trần rủi ro đang mở hoạt động đúng tại ranh giới; phanh tổng chỉ người mới mở lại được; test_pms_21_brakes.
- [x] PMS-22: Không vào lệnh mới trong 10 phút trước và sau tin mạnh liên quan; thiếu hoặc quá hạn lịch tin cũng chặn lệnh; test_pms_22_news.
- [x] PMS-23: Mất kết nối giữa lúc gửi lệnh rồi chạy lại không tạo lệnh thứ hai, và lệnh đang mở được đối chiếu với MT5; test_pms_23_idempotent_orders.
- [x] PMS-24: File STOP và lệnh đóng hết hoạt động như SEC-5; test_pms_24_stop.
- [x] PMS-25: Một lệnh thử trên FTMO-Demo được đặt với stop rồi đóng lại, sau khi chủ hệ thống đã đăng nhập. (Verify: manual — cần tài khoản demo do người tạo)
- [x] PMS-26: Phương pháp có kết quả giấy hoặc demo tệ hơn mức dự kiến đã ghi trước thì tự bị dừng và hiện lý do; test_pms_26_decay.

**Setup ổn định**
- [ ] PMS-34: Setup chỉ được gọi là ổn định khi đủ mọi điều kiện của chuẩn; thiếu một điều thì không; test_pms_34_a_setup_is_steady.
- [ ] PMS-35: Phần may rủi cho nhãn Ổn định chỉ giảm dần và không làm ĐẠT dễ hơn; test_pms_35_luck_allowed.
- [ ] PMS-36: Hai bản gần giống nhau không bao giờ được đếm thành hai setup; test_pms_36_the_same_setup.
- [ ] PMS-37: Mỗi setup được nhìn lớp xác nhận không quá 2 lần; test_pms_37_few_looks.
- [ ] PMS-38: Lợi thế thật được nhận ra là ổn định, và việc tìm không dừng lại; test_pms_38_the_goal.
- [ ] PMS-39: Killzone theo đúng giờ New York, cả mùa hè và mùa đông; test_pms_39_killzones.
- [ ] PMS-40: Phép thử lỗ ở một khung giờ hoặc chiều lệnh dẫn tới một phép thử đã sửa; test_pms_40_corrected_trial.
- [ ] PMS-41: SMT đọc đúng mã đi cặp, tín hiệu trực tiếp khớp backtest, và thiếu nến của mã đó thì không vào lệnh; test_pms_41_partner.
- [ ] PMS-42: Đa số phương pháp mới nhắm từ 3R; test_pms_42_three_times_the_risk.
- [ ] PMS-43: Trong trò chơi công bằng, tỉ lệ qua ngưỡng nhờ may không vượt 1,15 lần mức cho phép ở các ca đã kiểm (20, 60, 150 ngày; R:R từ 0,2 tới 4); test_pms_43_edge_p_is_honest.
- [ ] PMS-44: Kết quả vòng 1 cũ được xét lại theo luật may rủi hiện tại mà không sửa sổ; test_pms_44_judged_again.

**Trang theo dõi**
- [x] PMS-27: Trang trên máy phản ánh kết quả mới trong vòng 10 giây, và hiện "mất tín hiệu" khi vòng lặp ngừng quá 5 phút; test_pms_27_local_page.
- [x] PMS-28: Trang có trạng thái chung bằng một câu dễ hiểu, phễu phép thử, bảng xếp hạng, đường vốn, tỉ lệ pass theo từng quỹ, lệnh giấy/demo, biểu đồ giá có điểm vào, stop, target, và giải thích thuật ngữ bằng tiếng Việt. (Verify: check — chụp trang ở khổ máy tính và điện thoại, sáng và tối, không có lỗi console)
- [x] PMS-29: Kết quả backtest, lệnh giấy và demo luôn có nhãn riêng; phương pháp chưa đạt không bao giờ trông như đã đạt; test_pms_29_labels.
- [x] PMS-30: Trang Claude hiện cùng số liệu với trang trên máy tại lần cập nhật gần nhất, kèm giờ cập nhật, và cập nhật mỗi giờ khi có cửa sổ Claude Code mở. (Verify: check — so sánh bản dữ liệu của hai trang)

**Thay thế hệ thống cũ**
- [x] PMS-31: Sau khi xóa, không còn đường đặt lệnh cũ nào, không file nào còn trỏ tới phần đã xóa, và dữ liệu giá còn nguyên từng byte; test_pms_31_old_removed.
- [x] PMS-32: Một danh sách ngắn về phép thử cũ và giai đoạn dữ liệu đã bị xem được vòng lặp dùng để chặn việc gọi dữ liệu đó là niêm phong; test_pms_32_exposure.
- [x] PMS-33: Một lệnh gỡ tác vụ chạy nền và đưa máy về trạng thái trước khi cài; quay lại commit trước khôi phục được hệ thống cũ. (Verify: check — chạy gỡ rồi cài lại, liệt kê tác vụ)

## Non-Goals
- Tiền thật, tự mua bài thi, hoặc giao dịch trên tài khoản được cấp vốn. (added)
- Bảo đảm có lãi hoặc bảo đảm pass.
- Bán tín hiệu hoặc cho nhiều người dùng. (added)
- Giữ tương thích với hệ thống cũ.
- Cập nhật trang Claude khi không có cửa sổ Claude Code nào mở: công cụ nền hiện không làm được. (added)
