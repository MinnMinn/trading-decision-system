"""Plain Vietnamese for everything the page shows."""

FAMILIES = {"ict": "ICT", "wyckoff": "Wyckoff", "footprint": "Footprint", "trend": "Theo xu hướng", "breakout": "Phá vỡ",
            "reversion": "Hồi về trung bình", "session": "Theo phiên"}
SETUPS = {
    "fvg": ("Khoảng trống giá", "giá chạy mạnh để lại khoảng trống, chờ giá quay về khoảng đó rồi vào theo hướng cũ"),
    "sweep": ("Quét thanh khoản", "giá đâm qua đỉnh hoặc đáy cũ để quét stop rồi đóng cửa quay lại, vào theo hướng quay lại"),
    "sweep_shift": ("Quét rồi đổi hướng", "giá quét stop, sau đó bật mạnh phá cấu trúc; vào ở khoảng trống mà cú bật để lại"),
    "order_block": ("Order block", "chờ giá quay về cây nến ngược cuối cùng trước một cú chạy mạnh"),
    "ifvg": ("FVG đảo chiều (iFVG)", "giá đóng cửa xuyên qua một khoảng trống giá, chờ quay lại vùng đó rồi vào theo hướng phá"),
    "breaker": ("Breaker block", "một order block bị phá hỏng, chờ giá quay lại vùng đó rồi vào theo hướng phá"),
    "smt": ("SMT (hai mã lệch nhau)", "một trong hai mã thường đi cùng nhau quét đỉnh/đáy mà mã kia không theo, vào theo hướng quay lại"),
    "spring": ("Spring / Upthrust", "giá phá giả khỏi vùng đi ngang rồi quay lại ngay, vào theo hướng quay lại"),
    "breakout_retest": ("Phá vùng rồi kiểm tra lại", "giá rời vùng đi ngang với khối lượng lớn, chờ quay lại mép vùng để vào"),
    "climax": ("Cao trào", "một nến rất lớn với khối lượng rất lớn sau một đợt chạy dài, đánh ngược lại"),
    "effort_result": ("Nỗ lực không kết quả", "khối lượng lớn mà giá không đi được ở mép vùng, đánh ngược lại"),
    "absorption": ("Hấp thụ", "lệnh bán dồn dập ở đáy nến nhưng giá không xuống, vào theo bên đỡ giá (và ngược lại)"),
    "stacked": ("Mất cân bằng chồng lớp", "nhiều mức giá liên tiếp một bên áp đảo, vào theo bên đó"),
    "trapped": ("Người mua/bán bị kẹt", "đám đông vào ở cực của nến rồi bị kẹt lỗ, vào ngược với họ"),
    "delta_divergence": ("Phân kỳ delta", "giá lập đỉnh/đáy mới nhưng lực mua bán thật không đi cùng, đánh ngược lại"),
    "delta_thrust": ("Lực đẩy một chiều", "lực mua hoặc bán chủ động lớn bất thường, đi theo lực đó"),
    "donchian": ("Vượt đỉnh/đáy nhiều nến", "giá đóng cửa vượt đỉnh hoặc đáy của nhiều nến gần nhất, đi theo"),
    "pullback": ("Nhịp hồi trong xu hướng", "đang có xu hướng, chờ giá hồi nhẹ rồi đi tiếp"),
    "day_break": ("Vượt đỉnh/đáy hôm qua", "giá đóng cửa vượt vùng giá của ngày hôm trước, đi theo"),
    "squeeze": ("Nén rồi bung", "giá dao động hẹp bất thường rồi thoát ra, đi theo"),
    "inside_break": ("Nến trong nến", "một nến nằm gọn trong nến trước, đi theo hướng phá ra"),
    "open_drive": ("Bứt phá từ giá mở cửa", "giá đi khỏi giá mở cửa một đoạn đủ lớn, đi theo"),
    "band_fade": ("Ngược dải giá", "giá lệch quá xa đường trung bình, đánh về trung bình"),
    "rsi_fade": ("Ngược RSI", "chỉ báo RSI ngắn ở mức cực đoan, đánh ngược lại"),
    "vwap_fade": ("Ngược VWAP", "giá lệch xa mức giá trung bình theo khối lượng trong ngày, đánh về mức đó"),
    "opening_range": ("Phá vùng đầu phiên", "giá thoát khỏi vùng giá của những phút đầu phiên, đi theo"),
    "asia_break": ("Vùng giá phiên Á", "phiên London phá khỏi vùng giá phiên Á, đi theo hoặc đánh phá giả"),
    "clock": ("Theo giờ cố định", "vào lệnh ở một giờ cố định, theo hoặc ngược nhịp mấy giờ trước đó"),
}
KILLZONES = {"ny_am": "New York sáng (chỉ số)", "london_open": "London mở cửa", "ny_open": "New York mở cửa (forex)",
             "london_close": "London đóng cửa", "ny_lunch": "New York nghỉ trưa", "ny_pm": "New York chiều",
             "power_hour": "Giờ cuối chứng khoán Mỹ", "cbdr": "CBDR", "asia_range": "Phiên Á", "macro": "Macro"}
FILTERS = {
    "trend": lambda f: "chỉ khi " + ("thuận" if f["way"] == "with" else "ngược") + " xu hướng "
                       + {"1h": "theo giờ", "4h": "4 giờ", "1d": "theo ngày"}[f["tf"]],
    "session": lambda f: "chỉ trong phiên " + {"london": "London", "newyork": "New York", "asia": "Á", "late": "cuối ngày",
                                                 "cash": "chứng khoán Mỹ"}[f["name"]],
    "killzone": lambda f: "chỉ trong khung " + KILLZONES[f["name"]],
    "smt": lambda f: "chỉ khi mã đi cùng vừa không xác nhận đỉnh/đáy mới",
    "volatility": lambda f: "chỉ khi thị trường " + ("biến động mạnh" if f["state"] == "high" else "yên ắng"),
    "discount": lambda f: "chỉ mua ở nửa rẻ, bán ở nửa đắt của vùng giá gần đây",
    "side": lambda f: "chỉ mua" if f["only"] == "long" else "chỉ bán",
    "delta": lambda f: "chỉ khi lực mua bán thật cùng hướng",
}
HOLDS = {"1h": "giữ tối đa 1 giờ", "3h": "giữ tối đa 3 giờ", "day": "đóng trong ngày", "2d": "giữ tối đa 2 ngày",
         "5d": "giữ tối đa 5 ngày"}


def style(spec):
    """Scalping, day trading or swing, from how long a trade may live."""
    hold = spec["exit"]["hold"]
    return "Scalping" if hold == "1h" else "Nhiều ngày" if hold in ("2d", "5d") else "Trong ngày"


def describe(spec):
    """(name, one sentence) for somebody who has never traded."""
    name, how = SETUPS[spec["setup"]["block"]]
    parts = [f(x) for x in spec["filters"] for f in [FILTERS[x["block"]]]]
    target = (f"lãi mục tiêu bằng {spec['target']['rr']:g} lần rủi ro" if spec["target"]["kind"] == "rr"
              else "chốt lãi ở mốc giá của chính mẫu hình")
    text = "; ".join([how[0].upper() + how[1:], *parts, target, HOLDS[spec["exit"]["hold"]]]) + "."
    return name, text
