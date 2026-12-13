"""观察范围配置：指数、板块、跨资产、海外市场、个股池。

方案 A（免费）：全部行情来自雅虎财经公开接口（yfinance）。
"""

# 署名与水印（日报和观察池页面）
WATERMARK = "echoindahouse"
BYLINE = "made by Echo Wang"


def brand_css() -> str:
    """整页斜向平铺的浅色文字水印，不挡点击、不影响打印外的阅读。"""
    import urllib.parse
    svg = ("<svg xmlns='http://www.w3.org/2000/svg' width='320' height='200'>"
           "<text x='160' y='100' text-anchor='middle' dominant-baseline='middle' transform='rotate(-24 160 100)' "
           "font-family='Helvetica,Arial,sans-serif' font-size='22' font-weight='600' fill='#1f2328' fill-opacity='0.07'>"
           f"{WATERMARK}</text></svg>")
    url = "data:image/svg+xml," + urllib.parse.quote(svg)
    return (f"body::after{{content:'';position:fixed;inset:0;pointer-events:none;z-index:9999;"
            f"background-image:url(\"{url}\");background-repeat:repeat}}"
            ".byline{margin:2px 0 8px;color:#656d76;font-size:13px;letter-spacing:.04em}")


SOURCE_NAME = "Yahoo Finance"
SOURCE_URL = "https://finance.yahoo.com/quote/{symbol}/history"

INDICES = {
    "^GSPC": "标普 500",
    "^DJI": "道琼斯",
    "^IXIC": "纳斯达克综指",
    "^NDX": "纳斯达克 100",
    "^RUT": "罗素 2000",
    "^VIX": "VIX 波动率",
}

SECTORS = {
    "XLK": "信息技术",
    "XLC": "通信服务",
    "XLY": "可选消费",
    "XLP": "必需消费",
    "XLF": "金融",
    "XLV": "医疗保健",
    "XLI": "工业",
    "XLE": "能源",
    "XLB": "原材料",
    "XLU": "公用事业",
    "XLRE": "房地产",
}

THEMES = {
    "SMH": "半导体",
    "IGV": "软件",
}

# 跨资产：品种 → (名称, 类型, 分组, 小数位)
# 类型 yield = 收益率（雅虎报价单位是“百分点”，变化用基点表示）；price = 价格（变化用百分比）
CROSS_ASSET = {
    "^IRX": ("3 个月美债收益率", "yield", "rates", 3),
    "^FVX": ("5 年期美债收益率", "yield", "rates", 3),
    "^TNX": ("10 年期美债收益率", "yield", "rates", 3),
    "^TYX": ("30 年期美债收益率", "yield", "rates", 3),
    "DX-Y.NYB": ("美元指数", "price", "fx", 2),
    "JPY=X": ("美元/日元", "price", "fx", 2),
    "CNY=X": ("美元/人民币", "price", "fx", 4),
    "EURUSD=X": ("欧元/美元", "price", "fx", 4),
    "GC=F": ("黄金（美元/盎司）", "price", "commodity", 2),
    "SI=F": ("白银（美元/盎司）", "price", "commodity", 2),
    "HG=F": ("铜（美元/磅）", "price", "commodity", 3),
    "CL=F": ("WTI 原油（美元/桶）", "price", "commodity", 2),
    "BZ=F": ("布伦特原油（美元/桶）", "price", "commodity", 2),
    "NG=F": ("天然气（美元/百万英热）", "price", "commodity", 3),
    "BTC-USD": ("比特币（美元）", "price", "crypto", 2),
    "ETH-USD": ("以太坊（美元）", "price", "crypto", 2),
    "SOL-USD": ("Solana（美元）", "price", "crypto", 2),
}

# 联动标的：商品 / 加密资产 → 受它影响最直接的美股或 ETF。
# 报告里并排显示当天涨跌，并计算 60 日日收益相关系数，判断这层联动今天是否“正常”。
LINKED = {
    "CL=F": ["XLE", "XOM", "CVX"],
    "BZ=F": ["XLE"],
    "NG=F": ["EQT"],
    "GC=F": ["GLD", "GDX"],
    "SI=F": ["GDX"],
    "HG=F": ["FCX", "COPX"],
    "BTC-USD": ["IBIT", "COIN", "MSTR"],
    "ETH-USD": ["COIN"],
}
# 联动标的里不在指数、板块和个股池中的 ETF 和个股
LINKED_ETF = {
    "GLD": "SPDR 黄金 ETF",
    "GDX": "黄金矿业 ETF",
    "COPX": "铜矿股 ETF",
    "IBIT": "贝莱德现货比特币 ETF",
    "EQT": "EQT（天然气生产商）",
}

GLOBAL = {
    "^STOXX50E": "欧洲斯托克 50",
    "^GDAXI": "德国 DAX",
    "^FTSE": "英国富时 100",
    "^N225": "日经 225",
    "^HSI": "恒生指数",
    "000001.SS": "上证综指",
    "^KS11": "韩国综合",
}

# 个股池：大市值权重股 + 观察池。异动扫描只在这个范围内做。
STOCKS = {
    "AAPL": ("苹果", "XLK"), "MSFT": ("微软", "IGV"), "NVDA": ("英伟达", "SMH"),
    "AVGO": ("博通", "SMH"), "AMD": ("AMD", "SMH"), "MU": ("美光", "SMH"),
    "INTC": ("英特尔", "SMH"), "QCOM": ("高通", "SMH"), "TXN": ("德州仪器", "SMH"),
    "AMAT": ("应用材料", "SMH"), "LRCX": ("泛林", "SMH"), "KLAC": ("科磊", "SMH"),
    "TSM": ("台积电", "SMH"), "ARM": ("Arm", "SMH"),
    "SNPS": ("Synopsys", "XLK"), "CDNS": ("Cadence", "XLK"),
    "ORCL": ("甲骨文", "IGV"), "CRM": ("Salesforce", "IGV"), "ADBE": ("Adobe", "IGV"),
    "NOW": ("ServiceNow", "IGV"), "INTU": ("Intuit", "IGV"), "PLTR": ("Palantir", "IGV"),
    "OKTA": ("Okta", "IGV"), "CRWD": ("CrowdStrike", "IGV"), "PANW": ("Palo Alto", "IGV"),
    "IBM": ("IBM", "XLK"), "CSCO": ("思科", "XLK"),
    "GOOGL": ("谷歌", "XLC"), "META": ("Meta", "XLC"), "NFLX": ("奈飞", "XLC"),
    "DIS": ("迪士尼", "XLC"),
    "AMZN": ("亚马逊", "XLY"), "TSLA": ("特斯拉", "XLY"), "HD": ("家得宝", "XLY"),
    "MCD": ("麦当劳", "XLY"), "CHWY": ("Chewy", "XLY"), "UBER": ("Uber", "XLI"),
    "COST": ("Costco", "XLP"), "WMT": ("沃尔玛", "XLP"), "PG": ("宝洁", "XLP"),
    "KO": ("可口可乐", "XLP"), "PEP": ("百事", "XLP"),
    "JPM": ("摩根大通", "XLF"), "BAC": ("美国银行", "XLF"), "GS": ("高盛", "XLF"),
    "V": ("Visa", "XLF"), "MA": ("万事达", "XLF"), "BRK-B": ("伯克希尔", "XLF"),
    "COIN": ("Coinbase", "XLF"),
    "LLY": ("礼来", "XLV"), "UNH": ("联合健康", "XLV"), "JNJ": ("强生", "XLV"),
    "ABBV": ("艾伯维", "XLV"),
    "XOM": ("埃克森美孚", "XLE"), "CVX": ("雪佛龙", "XLE"),
    "FCX": ("自由港麦克莫兰", "XLB"), "MSTR": ("Strategy", "XLK"),
    "CAT": ("卡特彼勒", "XLI"), "BA": ("波音", "XLI"), "GE": ("GE 航空", "XLI"),
}

# 异动阈值
MOVER_MIN_ABS_PCT = 3.0      # 绝对涨跌幅 ≥ 3%
MOVER_MIN_ABNORMAL = 2.5     # 或剔除大盘后的超额涨跌 ≥ 2.5 个百分点
MOVER_EACH = 5            # 两份名单各取前 5，合并去重

# 历史对照：最少样本数，不足则只列个例
HISTORY_MIN_SAMPLES = 8
