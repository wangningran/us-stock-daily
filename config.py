"""观察范围配置：指数、板块、跨资产、海外市场、个股池。

方案 A（免费）：全部行情来自雅虎财经公开接口（yfinance）。
"""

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

# 收益率类品种：雅虎报价单位是“百分点”，变化用基点表示
CROSS_ASSET = {
    "^IRX": ("3 个月美债收益率", "yield"),
    "^FVX": ("5 年期美债收益率", "yield"),
    "^TNX": ("10 年期美债收益率", "yield"),
    "^TYX": ("30 年期美债收益率", "yield"),
    "DX-Y.NYB": ("美元指数", "price"),
    "GC=F": ("黄金期货（美元/盎司）", "price"),
    "CL=F": ("WTI 原油期货（美元/桶）", "price"),
    "BTC-USD": ("比特币（美元）", "price"),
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
    "CAT": ("卡特彼勒", "XLI"), "BA": ("波音", "XLI"), "GE": ("GE 航空", "XLI"),
}

# 异动阈值
MOVER_MIN_ABS_PCT = 3.0      # 绝对涨跌幅 ≥ 3%
MOVER_MIN_ABNORMAL = 2.5     # 或剔除大盘后的超额涨跌 ≥ 2.5 个百分点
MOVER_EACH = 5            # 两份名单各取前 5，合并去重

# 历史对照：最少样本数，不足则只列个例
HISTORY_MIN_SAMPLES = 8
