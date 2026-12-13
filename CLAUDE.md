# 美股深度日报 · 每日运行规程

本仓库每个交易日收盘后由定时任务启动一个新会话，按下面的步骤生成当天的中文美股日报。
现在处于**试运行（影子运行）阶段**：报告只发布到用户本人的私有网页（第 10 步），不要发社媒、不要调用 Metricool、不要分享给其他人。

## 每日步骤

1. 准备：`pip install -q -r requirements.txt`；切到 `shadow-run` 分支（不存在就从 `main` 建），并拉取最新：
   `git fetch origin shadow-run && git checkout shadow-run && git merge --ff-only origin/shadow-run`（远端还没有该分支时，`git checkout -b shadow-run`）。
2. 采集：`python pipeline.py --skip-existing`。
   - 输出 `SKIP` → 今天休市或已生成，直接结束，回复一句“今日休市/已生成，跳过”。
   - 报错 → 把错误写进 `data/run_errors.md`（日期 + 错误摘要），提交推送，结束。
3. 读材料：`data/<日期>/analysis.json` 和 `facts.json`。
   - `fed`：政策利率、下几次议息会议的期货隐含路径（加息 / 降息概率、累计幅度、较前一日变化）；`macro`：最新 CPI / PCE / 就业，以及未来两周的数据发布和议息会议；
     `gold`：黄金位置、美元和利率对当日金价的贡献、以其他货币计价的金价、实际利率。这三块取数失败时会在 `errors` 里写明，照实写进 issues.md。
4. 查原因：用网页搜索查当天的
   - 每只异动股（`analysis.json` 的 `movers`）的直接原因；
   - 美联储官员讲话、经济数据（`macro.upcoming` 里当天或前一天发布的数据，查实际值与预期）；盘后重要财报；
   - 下一交易日的经济数据和财报预期。
   每个用到的网页编进 `sources`（S1、S2…），标明类型：一手官方 / 媒体 / 聚合站。
   **每个媒体来源都要存原文片段**：`quote` 填搜索结果里你实际依据的那段英文原文（照抄，不翻译、不改写），
   `quote_kind` 填“搜索摘要”或“标题”（只拿到标题时）。程序会核对正文里的数字和英文关键词是否出现在片段里。
   搜索结果说的和你要写的不一致时，按搜索结果改写，或者不写；同一说法尽量找两家不同网站，能得到“多源印证”。
4b. 当日财报：看 `analysis.json` 的 `earnings_today`。
   - `今日反应` 的公司：用 `python verify.py --filing <代码> <日期>` 读它的 8-K 业绩公告原文，在 narrative.json 的 `earnings_today.<代码>` 里写
     `results`（收入、利润及同比，照公告原文）、`guidance`（下季或全年指引）、`highlights`（可选，公告里最重要的一两点），
     来源编号指向该 8-K（类型“一手官方”）；再写一条 `view`（【本报判断】，结合程序给的 EPS 超预期幅度、股价反应和期权定价波动）。
   - `今晚盘后` 的公司：多半还没有公告，只写一句 `view` 说明看点；公告已出就照上面写。
   - 公告里没有的数字（电话会内容、媒体估算）不要写进 results / guidance。
   - 日程表 `data/earnings_schedule.json` 由程序维护，不要手改；漏记的财报可以补录，并在 note 里写明依据。
5. 写解读稿 `data/<日期>/narrative.json`。结构照抄 `data/2026-12-09/narrative.json`（字段：headline、key_points、indices、sectors、macro、fed、macro_data、fx、commodities、gold、global、crypto、movers、earnings_today、earnings、history、bull_bear、pivot、next_day、watchlist、watchlist_actions、sources；没有内容的字段可以省略）。
6. 校验：`python validate.py data/<日期> --record`。
   - 第一次运行的结果会被记为“首轮”，用于统计错误率，**不要为了好看而跳过或删除 validation.json**。
   - 有错误就修改 narrative.json 后再跑（每次都带 `--record`），最多 3 轮。
6b. 核对原始公告和来源（**发布门槛**）：`python verify.py data/<日期>` 第一次运行加 `--record`（把首轮结果记入成绩单），改稿后重跑可不加。程序到公司的 SEC 8-K 公告及附件里查找每句外部来源数字，结果写入 verify.json：
   - 已核：不用处理。
   - 原文未找到 / 部分核到：有公告但没有这个数。打开 verify.json 里的原文链接看一遍，然后三选一：
     按原文改写（来源换成原文，标“一手官方”）；数字确实来自电话会或媒体，改成【解读】并写明“据媒体报道”；查不实就删掉。
     不论哪种，都在 issues.md 记一行：原句 → 处理方式。改完重新跑第 6 步和本步。
   - 无可核原文（国会、宏观、未在个股池的公司）：看“来源核对”的结果。
   - 来源核对里的“引文不符”：正文写的数字或关键词不在所引来源的原文片段里，按片段改写或删除，记入 issues.md。
     “缺引文”：补上 quote。“定性陈述”：没有可自动核对的关键词，属于正常情况。
   - 门槛：输出最后的“发布门槛”必须是“通过”。以下任何一项都会让 render.py 拒绝出稿：
     公告原文未找到 / 部分核到、引文不符、缺引文、任何非一手来源没有 quote；
     verify.json 不存在，或 narrative.json 在核对之后又改过（程序比对稿件指纹）。
     最多改 3 轮；3 轮后仍不通过，删掉有问题的句子和来源，在 issues.md 写明，不许用 `--force` 出正式稿。
   - 自查提示：verify.py 同时运行 selfcheck.py 的书面语（R2）和概括性表述（R4）规则，结果写入 verify.json 的 `selfcheck`。
     日报不因此阻断，但应在门槛内的改稿轮次里顺手改掉；改不掉的在 issues.md 记一行。
6c. 观察池：`python watchlist.py data/<日期>`。更新每只股票的指标和财报日期，到期的判断自动检验（结果只追加进 `watchlist/log.jsonl`，不许改写），
   并把 narrative.json 里的 `watchlist_actions` 记入调整记录。
   - 新加入的股票：先在 `watchlist/pool.json` 补完整条目（行业、主题、入选理由、催化、风险；有把握的话加一条带检验日期和检验方法的 thesis），再写 `加入`。
   - 已有条目的入选理由、催化、风险可以更新；thesis 写下后不许改，判断变了就写一条新的 `更新判断`。
7. 出稿：`python render.py data/<日期>`（数字校验和来源门槛都通过才会生成），然后 `python scorecard.py`。
   - render.py 出稿前还会跑渲染规则 R1（与研究报告共用 selfcheck.RENDER）：方向词后又带正负号（“收涨 +1.28%”应写 `{{id|abs}}`）、单位重复、“-0%”等，命中即拒绝写出；按提示改 narrative.json 后重跑 verify.py 和 render.py。确属误报才用 --force，并在 issues.md 记录。
   - 日报自动带图：板块轮动、海外市场、异动个股为横向条形图，美联储路径为累计隐含调整柱状图；均由程序从事实库取数，无需在 narrative 里写。
8. 问题记录：遇到来源互相矛盾、数据异常（如某品种没有数据、涨跌幅异常大）、查不到原因、校验器误判等情况，写进 `data/<日期>/issues.md`，一条一行。
9. 提交并推送到 `shadow-run`：`git add data && git commit -m "Daily report <日期>" && git push -u origin shadow-run`。
10. 更新在线网页（每天都更新同一个网页，不要新建）。观察池页面同理：slug `cb38d661-4d0d-4079-a85e-b88d772f968b`，内容是 `watchlist/index.html`。
    - 网页 slug：`60be9559-daea-43d6-a7d2-aab9ff1b8fdb`，地址 https://claude.ai/artifact/CwtkjbujfQWEP4wNCU9Pjp
    - 先用 get_artifact 取当前 version，再用 publish_version（slug + base_version + content = `data/<日期>/report.html` 的全文，label = 日期）发布；不要传 title。
    - 本会话没有网页发布工具、或发布失败时，跳过此步，在回复里改用 GitHub 链接，并把失败原因写进 issues.md。
11. 最后的回复（会推送到手机）：四行以内 ——
    - 当天一句话结论；
    - 首轮 / 最终错误数和待核句数；有无问题记录；
    - 在线报告：https://claude.ai/artifact/CwtkjbujfQWEP4wNCU9Pjp （网页更新失败时改为 https://github.com/wangningran/us-stock-daily/blob/shadow-run/data/<日期>/report.md ）。

## 写作规则（违反会被校验器拦下或在复盘中扣分）

- **数字不手打。** 事实库里有的数字一律写 `{{事实 id}}`，可加 `|abs` 取绝对值。事实 id 在 `facts.json` 里查。
- **行情类数字一律用事实库**，不要从新闻抄：前一交易日涨跌 `{{GSPC.prev_chg_pct}}`、本周累计 `{{GSPC.wtd_pct}}`、本月累计 `{{GSPC.mtd_pct}}`
  （每个指数、板块、商品、海外市场都有）；未来 7 天财报的一致预期 `{{ORCL.eps_est}}`、`{{ORCL.rev_est}}`、分析师人数 `{{ORCL.eps_n}}`、
  期权隐含波动 `{{ORCL.implied_move}}`。校验器发现手打的数字与事实库一致会报错。
- **外汇、商品、加密资产**各写一两句：先【事实】（当日 / 本周 / 本月，用 `{{JPYX.mtd_pct}}`、`{{BZF.chg_pct}}`、`{{BTC_USD.chg_pct}}` 这类 id），
  再【本报判断】说明它和美股的关系。联动是否正常看 `analysis.json` 里 `linked` 的 60 日相关系数（`{{LINK.CLF.XLE.corr60}}`）：
  相关系数高而今天方向相反，才值得写成“异常”。外汇和加密资产取的是美东 16:00 的报价，与美股同一时点。
- **美联储**（`fed`）写一两句：先【事实】当前利率和下次会议的市场定价（`{{FED.m1.prob}}`、`{{FED.m1.cum_bp}}`、较前一日 `{{FED.m1.cum_chg_1d}}`），
  再【本报判断】说明定价变化和美股（尤其是成长股、小盘股、美元）的关系。宏观数据（`macro_data`）只写当天或前一天发布的数据，数值用 `{{MACRO.cpi_yoy}}` 这类 id；市场预期值来自新闻，要带来源。
- **黄金**（`gold`）写一两句：用 `GOLD.contrib_dxy`、`GOLD.contrib_tnx`、`GOLD.resid` 说明今天的金价是美元、利率还是其他因素推动；
  “其他因素”占大头时，再去新闻里找避险事件或央行购金的消息，查不到就写“未查到明确原因”。
- **观察池复盘**：数字用 `{{WL.excess}}`、`{{WL.excess_wtd}}`、`{{WL.<代码>.excess_since_added}}`（这些在第 6c 步之后才有，写稿时先运行一次 `python watchlist.py data/<日期>`）。
  每周最后一个交易日在 `watchlist` 里写一段周复盘：哪些主题跑赢、哪些判断到期、要不要调整。
- **新闻里的数字**（加息幅度、财报收入、指引、回购金额等）可以直接写，但同一句话必须带来源编号 `[S1]`。
- **三种标签**：【事实】可核对的数据或公告；【解读】机构或媒体的观点，必须带来源；【本报判断】日报自己的推断，要写成日后能验证对错的句子。
- **来源矛盾时**：列出分歧、写“本报暂不归因”，不要挑一个说法当结论。
- **查不到原因时**：写“未查到公司层面消息”，再用板块或大盘联动做判断，不要编原因。
- **相关不是因果**：归因用“与…有关”“市场普遍认为”，不要把同一天发生的事直接写成因果。
- **不构成投资建议**：不写买入、卖出、目标价、仓位建议。观察池只用“加入 / 保留 / 复盘 / 移出 / 更新判断”这几个动作，写在 `watchlist_actions` 里。
- **篇幅**：headline 一句；key_points 3 条；每条异动股的原因和判断各一句。
- 先给结论再给依据；句子短；数字带单位。

## 目录

| 路径 | 内容 |
| --- | --- |
| `pipeline.py` / `validate.py` / `verify.py` / `render.py` / `scorecard.py` | 采集分析 / 校验 / 对照原始公告 / 出稿 / 试运行成绩单 |
| `config.py` | 观察范围和阈值 |
| `watchlist.py`、`watchlist/` | 观察池：pool.json（条目）、log.jsonl（调整记录，只追加）、index.html（页面） |
| `data/<日期>/` | facts.json、analysis.json、narrative.json、validation.json、verify.json、report.html、report.md、issues.md |
| `data/scorecard.md` | 试运行成绩单：连续 10 个交易日首轮 0 错误即达标 |


## 研究报告（个股前瞻 / 点评）

目录 `research/<报告>/`：`build.py` 取数 → `facts.json`；手写 `narrative.json`（含 `window: {start, end}`，即上次财报日至数据截止日）；
`search_log.json` 登记每个主题的检索（keywords、from、to、method、result）。出稿：`python research.py research/<报告>`。

发布门槛（全部为阻断项，不许用 `--force` 出正式稿）：
1. 数字校验（validate.py）与来源核对：公告原文按四舍五入核对，媒体按 quote 核对。
2. 自查（selfcheck.py），规则均来自实际出过的错误：
   - R1 渲染：正负号重复、单位重复、未替换的事实 id（检查成品文字）；
   - R2 书面语：口语化表述按词表给出替换建议，必须改为书面语；
   - R3 检索覆盖：每处“未查到 / 未能核实”须在 search_log.json 有对应条目，检索区间须覆盖整个窗口期（针对具体说法的核实可标 `scope: claim`）；
   - R4 概括性表述：“多数”“全部”“没有一家”等须带来源、事实 id 或指向表格；
   - R5 数据时效：facts.json 的 `coverage` 中某数据集最后记录距报告日超过阈值时，正文须写明截止日期；
   - R6 版式（提示）：表格不超过 5 列，段落不超过 280 字。
3. 口径检验（basis.py，经 selfcheck 调用，阻断项）。build.py 须为事实写入口径元数据：
   - `period`：FY26Q4（财年季度）/ CY26Q3（自然季度）/ FY26（财年）；行情与一致预期不标；
   - `kind`：yoy / qoq；
   - 派生数字用 `calc(fid, expr, align, note)` 登记算式，align 取 same / yoy / qoq / span / mixed，mixed 必须写 note；
   - facts.json 顶层 `checks`：恒等式（分部之和 = 总收入等）与双源核对（公告 vs 雅虎财务报表）。
   规则：R7 派生数字按算式重算；R8 输入期间对齐；R9 同比/环比用语、混合口径须在句中或表注披露、财年与自然季度同句须披露；
   R10 表头/行首期间与单元格数字一致；R11 恒等式与双源；R12 比率范围。
   反向测试：`python tests/test_basis.py`（逐条植入错误，确认能拦下）；改 basis.py 后必须跑。改 selfcheck.RENDER 后跑 `python tests/test_render_rules.py`。
4. 图表（research.py，内联 SVG）：narrative 里用 `cols`（柱状图：cats、series[{name, ids, style, styles, signed}]、marks 横线标记、band 正负误差线、legend、caption）
   和表格的 `heat`（与 rows 同形的事实 id 矩阵，按值红涨绿跌着色）。图里的每个数都写事实 id，由程序取值和格式化，不手填；
   validate.py 检查这些 id 必须存在；图注里的外部数字照正文规则带来源编号。
5. 发现新的错误类型时，先在 selfcheck.py 或 basis.py 加规则并写明来源，再改稿。
