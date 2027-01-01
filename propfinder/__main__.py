"""python -m propfinder <command>. `run` keeps everything going; the other commands are for a person."""
import logging
import os
import sys
import time
from pathlib import Path

from . import run

HELP = """Lệnh:
  run          chạy tất cả: tìm kiếm, theo dõi giá mới, trang xem, tải dữ liệu mỗi ngày
  status       tình trạng và số phép thử của từng nhóm phương pháp
  stop-orders  chặn lệnh demo mới và hủy lệnh đang chờ
  close-all    như trên, đồng thời đóng mọi lệnh demo đang mở của hệ thống này
  resume       cho đặt lệnh demo trở lại sau stop-orders hoặc close-all
  release      bật lại sau phanh lỗ tổng 8%, cần gõ câu xác nhận
  demo-check   đặt một lệnh demo nhỏ nhất có stop rồi đóng ngay, để kiểm tra đường đặt lệnh
  page         ghi trang cho Claude vào data/state/page"""


def main(argv):
    os.chdir(Path(__file__).resolve().parents[1])
    for out in (sys.stdout, sys.stderr):
        if out is not None:
            out.reconfigure(encoding="utf-8", errors="replace")
    command = argv[0] if len(argv) == 1 else ""
    state = run.STATE
    if command in run.PARTS:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        run.leave_with_parent()
        run.PARTS[command](state)
    elif command == "run":
        state.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                            filename=state / "run.log")  # the background task has no window to complain in
        try:
            run.supervise(state)
        except Exception:
            logging.exception("the supervisor ended")
            raise
    elif command == "status":
        print(run.report(state, time.time()))
    elif command == "page":
        from .web.publish import write_page
        print(write_page(state, time.time()))
    elif command == "stop-orders":
        (state / "STOP").touch()
        print("Đã chặn lệnh mới. Lệnh chờ sẽ bị hủy trong vòng một phút nếu hệ thống đang chạy.")
    elif command == "resume":
        (state / "STOP").unlink(missing_ok=True)
        print("Đã cho đặt lệnh demo trở lại.")
    elif command == "close-all":
        left = run.executor(state)[0].close_all(int(time.time()))
        print("Đã đóng hết." if not left else f"Còn {left} lệnh chưa đóng được, hãy kiểm tra trong MT5.")
        return int(left > 0)
    elif command == "release":
        from .live.brakes import PHRASE
        trader, _ = run.executor(state)
        trader.brakes.release(input(f"Gõ đúng câu này để bật lại: {PHRASE}\n> ").strip(),
                              trader.broker.account().equity)
        print("Đã bật lại. Mức lỗ tổng được tính từ số dư hiện tại.")
    elif command == "demo-check":
        from .live.democheck import check
        return check(run.executor(state)[0], print)
    else:
        print(HELP)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
