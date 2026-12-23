"""Part C of the one-fund trial: nine blocks of material on 001717 as of 2026-12-21, from saved data only (no requests). Anything that is not there is written as 缺; nothing is filled in or guessed."""
import json, sqlite3, sys
import numpy as np, pandas as pd
import trial as t, trial_stocks as ts
sys.path.insert(0, str(t.ROOT)); from investment_agent.disclosure import parse_report_title
C, ASOF, OUT, LACK = "001717", "2026-12-21", t.HOME / "sample_001717", "缺"; OUT.mkdir(exist_ok=True)
T = lambda n: pd.read_csv(t.ROOT / f"data/equity/tables/{C}_{n}.csv", dtype=str)
con = sqlite3.connect(f"file:{t.ROOT}/data/equity_pit.sqlite?mode=ro", uri=True); EM = "东方财富基金页面，2026-12-22 取得"
INDUSTRY = dict(zip("11 22 23 24 27 28 33 34 35 36 37 41 42 43 45 46 48 49 51 61 62 63 64 65 71 72 73 74 75 76 77".split(), "农林牧渔 基础化工 钢铁 有色金属 电子 汽车 家用电器 食品饮料 纺织服饰 轻工制造 医药生物 公用事业 交通运输 房地产 商贸零售 社会服务 银行 非银金融 综合 建筑材料 建筑装饰 电力设备 机械设备 国防军工 计算机 传媒 通信 煤炭 石油石化 环保 美容护理".split()))
r2 = lambda x: None if x is None or pd.isna(x) else round(float(x), 2)
num = lambda s: pd.to_numeric(s.astype(str).str.replace("%", "").str.replace("---", ""), errors="coerce")
def index(code): return pd.Series({d: json.loads(p)["value"] for d, p in con.execute("select report_date,payload from records where dataset='index' and fund=? order by 1", (code,))})
def write(n, title, **body): (OUT / f"{n}_{title}.json").write_text(json.dumps({"资料": title, "截止日": ASOF, **body}, ensure_ascii=False, indent=1, default=str))

# when each quarter became public: the earliest notice of its periodic report. A half-year or annual report publishes later than the quarterly one and carries the full list.
pub = {}
for r in T("notices").sort_values("PUBLISHDATEDesc").to_dict("records"):
    if k := parse_report_title(r["TITLE"]): pub.setdefault(k, r["PUBLISHDATEDesc"])
END = {"03-31": ("Q1",), "06-30": ("Q2", "H1"), "09-30": ("Q3",), "12-31": ("Q4", "FY")}
def published(day, full=False): c = [pub.get((int(day[:4]), k)) for k in END[day[5:]]]; c = [x for x in (c[-1:] if full else c) if x]; return min(c) if c else LACK

nav = T("nav"); nav = pd.Series(pd.to_numeric(nav.iloc[:, 1]).values, nav.iloc[:, 0]); acc = T("accnav"); acc = pd.Series(pd.to_numeric(acc.iloc[:, 1]).values, acc.iloc[:, 0]); nav, acc = nav[nav.index <= ASOF], acc[acc.index <= ASOF]
same = float((nav - acc.reindex(nav.index)).abs().max()); terms = T("terms").fillna(""); solo = terms.iloc[0]
IDX = {"沪深300": "csi_000300", "中证1000": "csi_000852", "主动股基指数 930950": "csi_930950", "申万医药生物": "sw_801150", "国证成长": "cni_399370", "国证价值": "cni_399371"}; ix = {k: index(v) for k, v in IDX.items()}
def span(s, a, b=ASOF): x = s[(s.index >= a) & (s.index <= b)]; base = s[s.index < a]; return None if not len(base) and a < s.index[0] else r2((x.iloc[-1] / (base.iloc[-1] if len(base) else x.iloc[0]) - 1) * 100)
def risk(a):
    x = nav[nav.index >= a]; ret = x.pct_change().dropna(); dd = x / x.cummax() - 1; low = dd.idxmin(); return {"年化波动%": r2(ret.std() * 252**.5 * 100), "最大回撤%": r2(dd.min() * 100), "回撤最低日": low, "回撤前高点": x[:low].idxmax()}

# Sina's fund pages, from the archive only (eid's budget set to 0 stops any new request)
import re, sina_fund as sf
sf.eid.BUDGET = 0; SINA = "新浪财经基金页面，2026-12-22 取得"
page = lambda k: (lambda x: x[x.find("查看旗下全部基金"):x.find("新浪财经提醒")])(sf.plain(sf.text(sf.get(sf.VIEW.format(k), symbol=C))))
about = page("JJGK"); part = lambda a, b: about[about.index(a) + len(a):about.index(b)].strip()
who = sf.plain(sf.text(sf.get("http://stock.finance.sina.com.cn/manager/view/mInfo.php", mid="30304227"))); resume = who[who.index("简历 ") + 3:who.index("历史业绩")].replace("…… 详细&gt;&gt;", "").strip()
number = lambda x: float(x.replace(",", ""))
def trades(name): x = page("CCBH"); a = x.index(f"累计{name}金额前二十名"); return [dict(代码=c, 名称=n, 金额_元=number(v), 占期初净值比=float(w)) for c, n, v, w in re.findall(r"(\d{6}) (\S+) ([\d,]+) ([\d.]+)", x[a:x.index("累计卖出") if name == "买入" else None])]
sector = [dict(行业=a, 占净值=float(b)) for a, b in re.findall(r"(\S+) [\d,]+ ([\d.]+) [\d.]+ [\d.]+ -?[\d.]+", page("HYPZ")) if float(b) > 0]
BENCH = [dict(起="合同生效", 止="2026-07-26", 基准="80%×中证医药指数收益率＋20%×中债综合财富（总值）指数收益率"), dict(起="2026-07-27", 止="现在", 基准="中证医药卫生指数收益率×85%+中债-综合财富（1-3年）指数收益率×15%", 公布日期="2026-06-27", 来源="工银瑞信调整业绩比较基准的公告（新浪转载全文）")]

# fund reports: text taken from the PDFs saved from Tonghuashun
import report_text
THS = "基金定期报告原文（PDF 取自同花顺，2026-12-22）"; rep = {k: report_text.read((t.HOME / "ths/text" / f"{C}_{k}.txt").read_text()) for k in ("2026Q3", "2026H1", "2025AR")}
flow = lambda k, day: {"报告": k, "公布日期": published(day, True), **{a: b for a, b in rep[k].items() if a not in ("运作分析", "展望", "基金经理持有本基金_万份区间")}}

# 1-3
write(1, "基金档案", 名称="工银前沿医疗股票A", 代码=C, 类型="股票型", 首个净值日=nav.index[0], 分红=T("dividend").iloc[0, 0], 拆分="待复查（来源返回空）", 业绩比较基准=BENCH, 业绩比较基准说明="旧基准按 2025 年报和 2026 中期报告；变更公告引用原合同时写作“中债综合指数”，两处写法不同；是否更早还改过没有查", 投资目标=part("投资目标", "基金比较基准"), 投资范围=part("投资范围", "风险收益特征"),
      费率={k: T(f"fee_{k}").values.tolist() for k in ("运作费用", "申购费率", "赎回费率", "申购与赎回金额")}, 来源=EM, 公布日期="费率和限额是 2026-12-22 的当日快照，不能当作更早日期的数值")
write(2, "基金经理", 历任=terms.to_dict("records"), 现任独管起点=solo.start, 现任名下基金=T("career").to_dict("records"), 现任累计任职说明="赵蓓从 2016-02-03 起一直在任，其间两段与谭冬寒共管", 独管以来={"基金%": span(nav, solo.start), **{k + "%": span(v, solo.start) for k, v in ix.items()}},
      简历=resume, 基金经理持有本基金={"万份区间": rep["2026H1"]["基金经理持有本基金_万份区间"], "截至": "2026-06-30", "公布日期": published("2026-06-30", True), "来源": THS}, 来源=f"{EM}；简历：{SINA}", 公布日期="历任表没有逐条公布日期，按当前页面")
years = [str(y) for y in range(2020, 2027)]; yr = lambda s, y: span(s, f"{y}-01-01", min(f"{y}-12-31", ASOF))
write(3, "业绩和风险", 按年收益率={y: {"基金": yr(nav, y), **{k: yr(v, y) for k, v in ix.items()}} for y in years}, 区间收益率={n: {"基金": span(nav, a), **{k: span(v, a) for k, v in ix.items()}} for n, a in (("近1年", "2025-12-22"), ("近3年", "2023-12-22"), ("近5年", "2021-12-22"))},
      风险={n: risk(a) for n, a in (("近1年", "2025-12-22"), ("近3年", "2023-12-22"), ("近5年", "2021-12-22"))}, 说明=f"收益用单位净值计算；没有分红记录，单位净值与累计净值最大相差 {same}。指数为价格指数，不含分红；2026 年只到 {ASOF}。拆分待复查。", 来源=f"{EM}；中证、国证、申万指数", 公布日期="净值按净值日，假定次日可用")

# 4 holdings
h = pd.concat([T(f"stocks_{y}") for y in range(2020, 2027)]); h["day"] = h.季度.str[:4] + "-" + h.季度.str.extract(r"(\d)季度")[0].map({"1": "03-31", "2": "06-30", "3": "09-30", "4": "12-31"}); h["w"] = num(h.占净值比例); h["shares"] = num(h.持股数); h["value"] = num(h.持仓市值); h = h.sort_values(["day", "w"], ascending=[True, False])
def industry(code, day): x = [json.loads(p)["industry_code"] for p, in con.execute("select payload from records where dataset='industry_history' and fund=? and report_date<=? order by report_date desc limit 1", (code, day))]; return INDUSTRY.get(x[0][:2], LACK) if x else LACK
days = sorted(h.day.unique()); top = {d: h[h.day == d].head(10) for d in days}; q = days[-1]; half = [d for d in days if d[5:] in ("06-30", "12-31")][-1]; full = h[h.day == half].assign(ind=lambda x: [industry(c, half) for c in x.股票代码]); now = h[h.day == q].assign(ind=lambda x: [industry(c, q) for c in x.股票代码])
stable = [{"季度末": d, "前十大占净值%": r2(top[d].w.sum()), **({"与上季重合只数": len(set(top[d].股票代码) & set(top[p].股票代码)), "与上季重合权重%": r2(sum(min(a, b) for c, a in zip(top[d].股票代码, top[d].w) for b in top[p].w[top[p].股票代码 == c]))} if p else {})} for p, d in zip([None] + days, days)]
rows = lambda x: [{"代码": a, "名称": b, "占净值%": c, "持股数_万股": s, "市值_万元": v, "行业": i} for a, b, c, s, v, i in zip(x.股票代码, x.股票名称, x.w, x.shares, x.value, x.ind)]
write(4, "持仓", 最近一季={"季度末": q, "公布日期": published(q), "披露范围": "前十大及少量其他，不是全部持仓", "合计占净值%": r2(now.w.sum()), "股票": rows(now)}, 最近一次完整持仓={"季度末": half, "公布日期": published(half, True), "只数": len(full), "合计占净值%": r2(full.w.sum()), "行业占净值%": full.groupby("ind").w.sum().round(2).sort_values(ascending=False).to_dict(), "股票": rows(full)}, 持仓稳定程度=stable, 报告口径行业占净值={"季度末": q, "公布日期": published(q), "行业": sector, "说明": "证监会行业分类，和上面的申万行业不同"}, 上半年累计买入前二十={"期间": "2026-01-01 至 2026-06-30", "公布日期": published(half, True), "股票": trades("买入")}, 上半年累计卖出前二十=trades("卖出"), 买卖总额和换手率=[flow("2026H1", "2026-06-30"), flow("2025AR", "2025-12-31")], 换手率算法="（买入＋卖出）÷2÷平均净资产；没有年化；平均净资产由管理费和年费率倒推，是估算。买卖总额是整只基金（A＋C）", 来源=f"{EM}；{SINA}；申万行业分类历史")

# 5 companies: figures published by ASOF only
cn = {p: pd.read_csv(ts.OUT / f"disclosed_{n}.csv", dtype=str).set_index("股票代码")["实际披露"] for p, n in (("20260930", "2026三季"), ("20260630", "2026半年报"))}; firms, check = [], []
KEEP = ["营业总收入", "归母净利润", "扣非净利润", "经营现金流量净额", "营业总收入增长率", "归属母公司净利润增长率", "净资产收益率(ROE)", "毛利率", "资产负债率", "商誉", "经营活动净现金/归属母公司的净利润"]
for a, b, w in zip(top[q].股票代码, top[q].股票名称, top[q].w):
    f = {"代码": a, "名称": b, "占净值%": w}; s = ("sh" if a[0] == "6" else "sz") + a; p = ts.OUT / f"{a}_finance.csv"
    if not p.exists():
        try: ts.key_figures(s).to_csv(p, index=False)      # answered from the archive; the budget is spent, so nothing new can be asked
        except t.net.Refused: pass
    if p.exists():
        d = pd.read_csv(p, dtype=str).drop_duplicates(["period", "item"]); d = d[d.published <= ASOF.replace("-", "")]; per = sorted(d.period.unique(), reverse=True); pick = [x for x in per[:1] + [per[0][:4] + "0630"] + [f"{y}1231" for y in range(2025, 2021, -1)] if x in per]; g = d.pivot(index="period", columns="item", values="value")
        f["财务"] = [{"报告期": x, "公布日期": d[d.period == x].published.iloc[0], **{k: r2(g.loc[x, k]) if k in g else LACK for k in KEEP}} for x in dict.fromkeys(pick)]
        check += [(a, x, d[d.period == x].published.iloc[0], str(v.get(a)).replace("-", "")) for x, v in cn.items() if x in per]
    else: f["财务"] = LACK
    for k in ("PE", "PB"):
        p = ts.OUT / f"{a}_{k}.csv"
        if not p.exists(): f[k] = LACK; continue
        v = pd.read_csv(p); v = v[v.date <= ASOF]; x = v.value.iloc[-1]; good = v.value[v.value > 0]; f[k] = {"数值": r2(x), "日期": v.date.iloc[-1], "在自己近5年正值里的分位%": r2((good <= x).mean() * 100) if x > 0 else "为负，不适用"}
    p = ts.OUT / f"{a}_price_hfq.csv"
    if p.exists(): v = pd.read_csv(p, dtype={"date": str}).set_index("date").close; f["股价_后复权"] = {"近1年%": span(v, "2025-12-22"), "季度末以来%": span(v, "2026-10-01"), "近3年%": span(v, "2023-12-22")}
    else: f["股价_后复权"] = LACK
    firms.append(f)
write(5, "持有的公司", 范围=f"{q} 前十大持仓", 公司=firms, 单位="金额为元，比率为%；财务为当年累计数", 注意="财务数字是来源现在的数值，公布后可能修订过", 来源="财务和股价：新浪；估值：百度；披露日期核对：巨潮")

# 6-8
write(6, "经理原话", 说明="以下是基金报告里的原文，是经理自己的说法，不是事实核实", 内容=[{"报告": k, "公布日期": published(d, k != "2026Q3"), "运作分析": rep[k]["运作分析"], "展望": rep[k]["展望"] or "季报没有这一节"} for k, d in (("2026Q3", "2026-09-30"), ("2026H1", "2026-06-30"), ("2025AR", "2025-12-31"))], 来源=THS)
size, hold = T("size"), T("holders"); col = {c: c for c in size.columns[1:]}
write(7, "规模和持有人", 规模和份额=[{"公布日期": published(r["日期"]) if r["日期"][5:] in END else LACK, **r} for r in size[size.日期 >= "2020"].to_dict("records")], 持有人结构=[{"报告期": r["公告日期"], "公布日期": published(r["公告日期"], True), **{k: v for k, v in r.items() if k != "公告日期"}} for r in hold[hold.公告日期 >= "2020"].to_dict("records")], 说明="来源把持有人结构的报告期写成「公告日期」，这里已改正；公布日期用对应定期报告的公告日", 来源=EM)
iv = pd.DataFrame([dict(date=d, **json.loads(p)) for d, p in con.execute("select report_date,payload from records where dataset='industry_value' and fund='sw_801150' order by 1")])
write(8, "同类和大盘背景", 指数区间收益率={k: {n: span(v, a) for n, a in (("近1年", "2025-12-22"), ("近3年", "2023-12-22"), ("近5年", "2021-12-22"))} for k, v in ix.items()}, 医药生物估值={"日期": iv.date.iloc[-1], "市盈率": iv.pe.iloc[-1], "市净率": iv.pb.iloc[-1], "市盈率分位%": r2((iv.pe <= iv.pe.iloc[-1]).mean() * 100), "市净率分位%": r2((iv.pb <= iv.pb.iloc[-1]).mean() * 100), "分位范围": f"{iv.date.iloc[0]} 起 {len(iv)} 个月末"}, 同类基金中位数=LACK, 同类排名=LACK, 原因="同类基金的数据还没取够", 来源="中证、国证、申万")

# 9 estimates
have = [f for f in firms if isinstance(f["PE"], dict)]; pos = [f for f in have if f["PE"]["数值"] > 0]; pbs = [f for f in firms if isinstance(f["PB"], dict)]; R = pd.DataFrame({"fund": nav, "沪深300": ix["沪深300"], "申万医药生物": ix["申万医药生物"]}).dropna(); W = R[R.index >= "2023-12-21"].pct_change().dropna()
b = np.linalg.lstsq(np.c_[np.ones(len(W)), W[["沪深300", "申万医药生物"]]], W.fund, rcond=None)[0]; fit = np.c_[np.ones(len(W)), W[["沪深300", "申万医药生物"]]] @ b; hm = lambda x, k: r2(sum(f["占净值%"] for f in x) / sum(f["占净值%"] / f[k]["数值"] for f in x))
write(9, "程序估算", 提示="以下都是程序估算，不是披露的数字", 前十大加权市盈率={"数值": hm(pos, "PE"), "覆盖占净值%": r2(sum(f["占净值%"] for f in pos)), "未计入": [f["名称"] for f in firms if f not in pos], "方法": "按持仓权重调和平均；亏损和缺数据的不计入，所以会偏低"}, 前十大加权市净率={"数值": hm(pbs, "PB"), "覆盖占净值%": r2(sum(f["占净值%"] for f in pbs)), "未计入": [f["名称"] for f in firms if f not in pbs]},
      近3年日收益回归={"对沪深300的系数": r2(b[1]), "对医药行业的系数": r2(b[2]), "解释比例%": r2(100 * (1 - ((W.fund - fit) ** 2).sum() / ((W.fund - W.fund.mean()) ** 2).sum())), "剩余部分年化%": r2(b[0] * 252 * 100), "天数": len(W), "注意": "剩余部分不等于经理能力，指数不含分红，也没有检验显著性"},
      近3年相对医药行业多赚的百分点=r2(span(nav, "2023-12-22") - span(ix["申万医药生物"], "2023-12-22")), 平均每季与上季重合只数=r2(np.mean([x["与上季重合只数"] for x in stable[1:]])), 选股和择时拆分=LACK, 来源="由第 3、4、5、8 块计算")
print("publication dates, Sina against cninfo:", sum(x[2] == x[3] for x in check), "of", len(check), [x for x in check if x[2] != x[3]])
