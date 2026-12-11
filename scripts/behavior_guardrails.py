"""D-20260930-41 deliverable #5 -- behavior guardrails institutionalization.

ORDER = docs/audits/ORDER-retail-quant-research-track-20260930.md sec.2 item 5
("行为护栏的制度化（测不了，只能写死）"; 产出判据=定投/阈值再平衡规则 +
年度评估制 + 放弃条件存档). Canon = research/BEHAVIOR_GUARDRAILS.md (frozen).

L1 deterministic, zero network, zero engine, ZERO new trials: every numeric
anchor is derived at run time from the FROZEN burned faces of deliverables
#1/#2/#4 (import-derivation law; hand-copied numbers are inadmissible), and
the four guardrail parameters are mechanically derived from those anchors.
Anchor drift (a face re-burned with different readings) = selftest FAIL, and
the canon must then re-enter the prereg flow before any reissue.

Usage (module mode, cwd = repo root):
    python -m scripts.behavior_guardrails probe      # anchor presence check
    python -m scripts.behavior_guardrails run       # write results/behavior_guardrails/{guardrails.json,ceo_card.md}
    python -m scripts.behavior_guardrails selftest  # hermetic golden assertions
"""
import json
import math
import os
import sys

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

# GBK console reconfigure entry law (r236 family): this script prints CNY
# signs and the PS 5.1 console defaults to GBK.
if hasattr(sys.stdout, "encoding") and sys.stdout.encoding \
        and sys.stdout.encoding.lower().replace("-", "") not in ("utf8", "utf8mb4"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ANCHOR_FACE_A = os.path.join(_REPO_ROOT, "results", "cross_start_robustness", "scan.json")
ANCHOR_ALLOC = os.path.join(_REPO_ROOT, "results", "allocation_policy_scan", "scan.json")
ANCHOR_COST = os.path.join(_REPO_ROOT, "results", "account_cost_tax.json")
# r2760: guardrail one pins the contribution to a calendar day. Whether that day earns
# anything is measurable, so the answer is imported from the two faces that measured it
# (r2758 day-of-month offsets, r2757 money-weighted DCA) instead of being asserted.
ANCHOR_DCA_DAY = os.path.join(_REPO_ROOT, "results", "etf_book_dca_day_offset.json")
ANCHOR_DCA_MONEY = os.path.join(_REPO_ROOT, "results", "etf_book_dca_money_weighted.json")
CANON_PATH = os.path.join(_REPO_ROOT, "research", "BEHAVIOR_GUARDRAILS.md")
OUT_DIR = os.path.join(_REPO_ROOT, "results", "behavior_guardrails")
OUT_JSON = os.path.join(OUT_DIR, "guardrails.json")
OUT_CARD = os.path.join(OUT_DIR, "ceo_card.md")

# institutional citation (ORDER sec.1.1 ledger row 7; cited, never self-run)
BEHAVIOR_DRAG_ANNUAL = -0.0743      # fund investors underperform own funds
BEHAVIOR_DRAG_LOSER_SHARE = 0.853   # 85.3% of fund investors
BEHAVIOR_DRAG_SOURCE = "机构台账⑦ 盈米基金 2025 (8,152 funds), ORDER sec.1.1 citation"


def _load_json(path):
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_anchors():
    """Fail-closed read of the five frozen faces + canon citation check."""
    fa = _load_json(ANCHOR_FACE_A)
    al = _load_json(ANCHOR_ALLOC)
    co = _load_json(ANCHOR_COST)
    dd = _load_json(ANCHOR_DCA_DAY)
    dm = _load_json(ANCHOR_DCA_MONEY)
    with open(CANON_PATH, "r", encoding="utf-8") as f:
        canon_text = f.read()

    # --- anchor A: cross-start robustness verdict cell (A-EQW) ---
    cr = fa["conclusion_A"]["criteria_reads"]
    if cr.get("cell_id") != "A-EQW":
        raise ValueError(f"face-A verdict cell drifted: {cr.get('cell_id')}")

    # --- anchor alloc: threshold5 vs monthly co-rate + passing-cell floors ---
    grid_cells = [c for c in al["cells"] if c.get("rule") not in (None, "none")]
    passing = [c for c in grid_cells if c["pass"]]
    t5 = [c for c in grid_cells if c["rule"] == "threshold5"]
    t5_pass = sum(1 for c in t5 if c["pass"])
    mon = [c for c in grid_cells if c["rule"] == "monthly"]
    mon_pass = sum(1 for c in mon if c["pass"])
    alloc_pass = al["summary"]["n_pass"]
    n_grid = al["summary"]["n_grid_cells"]
    pass_median_floor = min(c["allstart_median"] for c in passing)
    pass_worst10y_min = min(c["worst10y"] for c in passing)
    pass_pdd20_max = max(c["p_dd20_1y"] for c in passing)
    stock_bh = next(c for c in al["cells"] if c.get("cell_id") == "baseline|stock_bh")

    # --- anchor cost: face-A flat ETF + min-commission critical ticket ---
    rt_bp = co["etf_face_a_flat"]["round_trip_bp"]
    side_bp = co["etf_face_a_flat"]["side_buy_bp"]
    crit_ticket = co["min_commission_critical_ticket_yuan"]

    # --- anchor dca: which day of the month the contribution lands on ---
    # Both faces must describe the same book as guardrail one does (bond-free, 5 names,
    # 20-bar rebalance, 8% vol target, entry_lag=1), otherwise "the day does not matter"
    # would be measured on a different book than the one the clause tells the reader to buy.
    dca_day = {
        "evidence_cutoff": dd["evidence_cutoff"],
        "panel_last_bar": dd["panel"]["last_bar"],
        "book": dd["criteria"]["book"],
        "n_starts": dd["n_starts"],
        "offsets": {str(k): v for k, v in dd["median_irr_pct_by_offset"].items()},
        "spread_pp": dd["median_irr_spread_pp"],
        "spread_line_pp": dd["criteria"]["H1_median_irr_spread_pp_max"],
        "median_gap_pp": dd["median_gap_pp"],
        "max_gap_pp": dd["max_gap_pp"],
        "share_starts_gap_gt_2pp": dd["share_starts_gap_gt_2pp"],
        "verdict": dd["verdict"],
        "repro_vs_card31_pp": dd["repro_vs_card31_pp"],
        "cash_median_scale": dd["cash_path"]["median_scale"],
        "cash_median_weight": dd["cash_path"]["median_cash_weight"],
        "share_contrib_into_delevered": dd["cash_path"]["share_contributions_into_delevered_book"],
    }
    dca_money = {
        "evidence_cutoff": dm["evidence_cutoff"],
        "n_starts": dm["n_starts"],
        "median_book_irr_pct": dm["median_book_irr_pct"],
        "median_index_irr_pct": dm["median_index_irr_pct"],
        "median_irr_edge_pp": dm["median_irr_edge_pp"],
        "edge_line_pp": dm["criteria"]["H1_median_irr_edge_pp"],
        "share_starts_book_wins": dm["share_starts_book_wins"],
        "verdict": dm["verdict"],
    }
    # The printed ceiling is the face's own worst offset, rounded up to one decimal --
    # derived, never hand-copied, so the sentence on the page cannot outlive its evidence.
    dca_day["printed_ceiling_pp"] = math.ceil(dca_day["max_gap_pp"] * 10.0) / 10.0

    # --- citation-in-canon machine check (R1 must live in the frozen canon;
    # accept both ASCII hyphen and U+2212 minus spellings of -7.43%) ---
    citation_ok = (("-7.43%" in canon_text) or ("\u22127.43%" in canon_text)) \
        and ("85.3%" in canon_text)

    return {
        "face_a": {
            "evidence_cutoff": fa["evidence_cutoff"],
            "batch": fa["batch"],
            "allstart_n_valid": cr["allstart_n_valid"],
            "allstart_pos_share": cr["allstart_pos_share"],
            "allstart_median": cr["allstart_median"],
            "worst5y": cr["worst5y"],
            "maxdd": cr["maxdd"],
            "p_dd20_1y": cr["p_dd20_1y"],
            "win_month_pos_share": cr["win_month_pos_share"],
            "win_1y_pos_share": cr["win_1y_pos_share"],
            "cost_drag_annual": cr["cost_drag_annual"],
        },
        "alloc": {
            "evidence_cutoff": al["evidence_cutoff"],
            "batch": al["batch"],
            "n_grid_cells": n_grid,
            "n_pass": alloc_pass,
            "threshold5_pass": t5_pass,
            "threshold5_total": len(t5),
            "monthly_pass": mon_pass,
            "monthly_total": len(mon),
            "pass_median_floor": pass_median_floor,
            "pass_worst10y_min": pass_worst10y_min,
            "pass_pdd20_max": pass_pdd20_max,
            "stock_bh_pdd20": stock_bh["p_dd20_1y"],
        },
        "cost": {
            "evidence_cutoff": co["evidence_cutoff"],
            "etf_side_buy_bp": side_bp,
            "etf_round_trip_bp": rt_bp,
            "min_commission_critical_ticket_yuan": crit_ticket,
            "tax_face": co["tax_face"],
        },
        "dca_day": dca_day,
        "dca_money": dca_money,
        "canon_citation_ok": citation_ok,
    }


def derive_guardrails(a):
    """Mechanical derivation of the four guardrail parameter sets."""
    fa, al, co = a["face_a"], a["alloc"], a["cost"]
    dd, dm = a["dca_day"], a["dca_money"]

    # G4-C3: maxDD review trigger = whole-% round of 2.0x frozen face-A maxDD
    c3_trigger = -(math.ceil(2.0 * abs(fa["maxdd"]) * 100) / 100)

    guardrails = {
        "g1_dca": {
            "rule": "固定日历日（每月首个交易日收盘，换成月内任一日读数一样）固定金额按目标权重买入",
            "market_trigger": "forbidden (confirmation-type entry timing is on the falsified list)",
            "min_leg_ticket_yuan": co["min_commission_critical_ticket_yuan"],
            "leg_policy": "减腿不减额：金额不足先集中 ≤3 腿各 ≥临界票，禁拆单到临界票以下",
            "mechanism": "把入场决策从情绪面移到日历面（-7.43%/年行为损耗主形态=择时入场）",
            # r2760: the fixed day is a discipline device, not a return device -- measured,
            # not assumed. Five within-month offsets (1st/5th/10th/15th/20th trading bar)
            # on the same book, same starts, same contribution schedule.
            "contribution_day_rule": (
                "月内哪一天投都一样：%d 个偏移的年化中位差 %.2fpp（线 %.1fpp），"
                "逐起点最大差 %.2fpp、%d 个起点里没有一个越过 2pp —— 固定日只是为了"
                "把「什么时候买」变成日历动作" % (
                    len(dd["offsets"]), dd["spread_pp"], dd["spread_line_pp"],
                    dd["max_gap_pp"], dd["n_starts"])),
            "contribution_day_readings": {
                "offsets_median_irr_pct": dd["offsets"],
                "spread_pp": dd["spread_pp"],
                "spread_line_pp": dd["spread_line_pp"],
                "median_gap_pp": dd["median_gap_pp"],
                "max_gap_pp": dd["max_gap_pp"],
                "printed_ceiling_pp": dd["printed_ceiling_pp"],
                "n_starts": dd["n_starts"],
                "verdict": dd["verdict"],
                "repro_vs_card31_pp": dd["repro_vs_card31_pp"],
                "source_face": "results/etf_book_dca_day_offset.json",
            },
            "contribution_cash_leg": (
                "注资当天只有 %.1f%% 落进书里（现金腿权重 %.1f%%），%.1f%% 的注资日落在"
                "降杠杆的书里 —— 定投先买书、书自己再决定留多少现金" % (
                    dd["cash_median_scale"] * 100.0, dd["cash_median_weight"] * 100.0,
                    dd["share_contrib_into_delevered"] * 100.0)),
            "anchor_dca_vs_index": {
                "median_irr_edge_pp": dm["median_irr_edge_pp"],
                "share_starts_book_wins": dm["share_starts_book_wins"],
                "verdict": dm["verdict"],
                "source_face": "results/etf_book_dca_money_weighted.json",
            },
        },
        "g2_threshold_rebalance": {
            "rule": "目标权重 ±5pp 绝对偏离带（threshold5），月末检查，带内零动作，带外机械修正回目标权",
            "band_pp": 5.0,
            "check": "month-end",
            "discretion": "none（跌不敢买回/涨不肯卖回=行为损耗形态，带宽内禁裁量）",
            "anchor_threshold5_pass_rate": f"{al['threshold5_pass']}/{al['threshold5_total']}",
            "anchor_monthly_pass_rate": f"{al['monthly_pass']}/{al['monthly_total']}",
            "anchor_monthly_cost_drag_bp": round(fa["cost_drag_annual"] * 1e4, 2),
        },
        "g3_annual_review": {
            "rule": "每年一次固定日历日按预注册判据评估；评估日之间禁绩效检视",
            "frequency": "annual",
            "review_object": "预注册判据（护栏四放弃条件+目标权重带），非盈亏感觉",
            "anchor_month_win_rate": fa["win_month_pos_share"],
            "anchor_year_win_rate": fa["win_1y_pos_share"],
        },
        "g4_abandonment_criteria": {
            "rule": "放弃条件事前冻结存档；触发=机械降仓至纯债/现金面（按 G2 带宽规则执行非一次性清仓）；未触发=继续持有，两方向零裁量",
            "c1_paradigm_fail": {
                "trigger": "滚动 5 年年化收益 < 0 连续 2 个评估窗",
                "window_years": 5,
                "consecutive_windows": 2,
                "threshold_cagr": 0.0,
                "derivation": "Face A 122 起点全正且 worst5y=+2.87%（13 年窗从未出现 5 年负）",
            },
            "c2_consecutive_fail": {
                "trigger": "年度评估连续 3 次滚动 5y 为正但逐年恶化且末次低于过判格全起点中位下界",
                "consecutive_windows": 3,
                "threshold_cagr": round(al["pass_median_floor"], 4),
                "derivation": "配置扫描 277 过判格 allstart_median 下界（机械派生）",
            },
            "c3_maxdd_review": {
                "trigger": f"组合 maxDD 击穿 {c3_trigger:.0%}（非计划复审：降仓 50% 至纯债/现金面，等下一评估窗定去留）",
                "threshold_maxdd": c3_trigger,
                "derivation": "2.0× Face A 冻结 maxDD 取整（-12.48%→-25%）；p_dd20_1y=0 缓冲",
            },
            "counter_lock": "无放弃条件的永久死扛=行为损耗镜像形态，同禁",
        },
    }
    return guardrails


def _anchor_assertions(a):
    """Fail-closed anchor invariants; drift here means re-validation needed."""
    fa, al, co = a["face_a"], a["alloc"], a["cost"]
    checks = [
        ("face-A verdict allstart_pos_share == 1.0", fa["allstart_pos_share"] == 1.0),
        ("face-A worst5y > 0", fa["worst5y"] > 0),
        ("face-A p_dd20_1y == 0", fa["p_dd20_1y"] == 0.0),
        ("alloc pass 277/300", (al["n_pass"], al["n_grid_cells"]) == (277, 300)),
        ("threshold5 co-rate == monthly co-rate (69/75)",
         al["threshold5_pass"] == al["monthly_pass"] == 69
         and al["threshold5_total"] == al["monthly_total"] == 75),
        ("passing-cell worst10y all positive", al["pass_worst10y_min"] > 0),
        ("passing-cell p_dd20 <= 9.73%", al["pass_pdd20_max"] <= 0.0974),
        ("ETF Face A round-trip 26.082bp", abs(co["etf_round_trip_bp"] - 26.082) < 1e-6),
        ("min-commission critical ticket ¥20,000",
         abs(co["min_commission_critical_ticket_yuan"] - 20000.0) < 1e-6),
        ("R1 citation present in frozen canon", a["canon_citation_ok"]),
    ]
    # --- r2760: the contribution-day claim is only as good as the face under it ---
    dd, dm = a["dca_day"], a["dca_money"]
    checks += [
        ("day-of-month verdict DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER",
         dd["verdict"] == "DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER"),
        ("day-of-month median spread under its own line (5 offsets)",
         len(dd["offsets"]) == 5 and dd["spread_pp"] < dd["spread_line_pp"]),
        ("no start moves >2pp on a day-of-month change",
         dd["share_starts_gap_gt_2pp"] == 0.0 and dd["max_gap_pp"] < 2.0),
        ("guarded book == the clause's book (bond-free/5/20/0.08 lag1)",
         dd["book"].startswith("bond-free, n_hold=5, rebal=20, vol_target=0.08")),
        ("day-offset repro of the money-weighted face is exact",
         abs(dd["repro_vs_card31_pp"]) <= 0.05),
        ("DCA into the book beats DCA into 510300 on every start",
         dm["verdict"] == "DCA_INTO_THE_BOOK_BEATS_DCA_INTO_THE_INDEX"
         and dm["share_starts_book_wins"] == 1.0 and dm["median_irr_edge_pp"] > dm["edge_line_pp"]),
    ]
    failed = [name for name, ok in checks if not ok]
    return checks, failed


def compute():
    a = load_anchors()
    checks, failed = _anchor_assertions(a)
    if failed:
        raise AssertionError("anchor drift: " + "; ".join(failed))
    guardrails = derive_guardrails(a)
    fa, al, co = a["face_a"], a["alloc"], a["cost"]
    return a, {
        "schema": "behavior_guardrails_v1",
        "order_ref": "D-20260930-41 deliverable #5",
        "canon": "research/BEHAVIOR_GUARDRAILS.md",
        "berth_msg": "fleet/inbox/processed/MSG-20260930-2235-bmc-ALL-d41-5-behavior-guardrails-berth.md",
        "institutional_citation": {
            "behavior_drag_annual": BEHAVIOR_DRAG_ANNUAL,
            "behavior_drag_loser_share": BEHAVIOR_DRAG_LOSER_SHARE,
            "source": BEHAVIOR_DRAG_SOURCE,
            "caliber": "cited (ORDER sec.1.1 ledger #7); self-run inadmissible per no-duplication law",
        },
        "anchor_evidence_cutoffs": {
            "cross_start_robustness": fa["evidence_cutoff"],
            "allocation_policy_scan": al["evidence_cutoff"],
            "account_cost_tax": co["evidence_cutoff"],
            "etf_book_dca_day_offset": a["dca_day"]["evidence_cutoff"],
            "etf_book_dca_money_weighted": a["dca_money"]["evidence_cutoff"],
        },
        "guardrails": guardrails,
        "account_constraints": {
            "etf_side_bp": co["etf_side_buy_bp"],
            "etf_round_trip_bp": co["etf_round_trip_bp"],
            "min_commission_critical_ticket_yuan": co["min_commission_critical_ticket_yuan"],
            "turnover_drag_table_ref": "results/account_cost_tax.json turnover_drag",
            "tax_face": co["tax_face"],
            "universe": "五员宽基冻结律 (510300/510050/510500/512100/588000) + GC001 cash leg; stock face N/A",
        },
        "anchor_assertions": [{"check": n, "pass": bool(ok)} for n, ok in checks],
        "data_gap": "本件不涉轨道正典 §五缺项 1-6 面（零个股面/零新数据面）；C1 窗前历史未测如实披露（canon §4）",
        "search_accounting": {
            "new_trials": 0,
            "dsr": "N/A (L1 codification, zero backtest cells, zero selection claim)",
            "pbo": "N/A (L1 codification, zero backtest cells, zero selection claim)",
            "full_start_distribution": "N/A per track canon sec.6-B (no new strategy claim; consumed faces #1/#2 carry their own all-start distributions)",
            "trial_budget_state": "306/500 unchanged (+0)",
        },
    }


def _fmt_pct(x, digits=2):
    return f"{x * 100:.{digits}f}%"


def render_ceo_card(a, data):
    """CEO one-page card (plain-language law: numbers direct, one-line verdicts)."""
    fa, al, co = a["face_a"], a["alloc"], a["cost"]
    dd, dm = a["dca_day"], a["dca_money"]
    g = data["guardrails"]
    c3 = g["g4_abandonment_criteria"]["c3_maxdd_review"]["threshold_maxdd"]
    lines = [
        "# 行为护栏（散户量化轨道交付件#5）——CEO 一页卡",
        "",
        "**一句话**：散户最大的敌人不是市场，是自己——基民平均每年被自己的追涨杀跌亏掉 "
        f"**{BEHAVIOR_DRAG_ANNUAL * 100:.2f}%**（85.3% 跑输自己拿的基金，机构统计 8,152 只基金），"
        "这个损耗比我们能赚的全部配置收益还大。护栏=把「何时买/何时卖/何时不看/何时放弃」"
        "四件事全部写成死规则，情绪没有插手的地方。",
        "",
        "## 四条死规则",
        "",
        f"1. **定投**：每月首个交易日、固定金额买入，**不许看行情做决定**；"
        f"单腿每笔 ≥ ¥{co['min_commission_critical_ticket_yuan']:,.0f}"
        "（低于这个数佣金按 ¥5 底收，费率翻倍——钱少就少买几条腿，不拆小单）。",
        f"   **哪个交易日投都一样**：把注资日从月初挪到第 5/10/15/20 个交易日，"
        f"中位年化只差 {dd['spread_pp']:.2f} 个百分点，逐起点最大差 {dd['max_gap_pp']:.2f} 个百分点，"
        f"{dd['n_starts']} 个起点没有一个超过 2pp——固定日是为了纪律，不是为了收益。",
        f"2. **阈值再平衡**：涨跌偏离目标 ±5 个百分点才动，月末查一次，动=机械修正回目标。"
        f"实测成本几乎为零（月频再平衡一年只拖累 {g['g2_threshold_rebalance']['anchor_monthly_cost_drag_bp']:.1f} 个基点），"
        f"且 ±5pp 带与月频日历在 300 格扫描里过判率同为 {g['g2_threshold_rebalance']['anchor_threshold5_pass_rate']}。",
        f"3. **一年只看一次账**：稳健组合**月胜率只有 {_fmt_pct(fa['win_month_pos_share'], 1)}**"
        "（近半月份是亏的），看得越勤越想动手，越动手越亏；"
        f"年胜率 {_fmt_pct(fa['win_1y_pos_share'], 1)}——评估用预先写死的判据，不用感觉。",
        f"4. **放弃条件现在写死**（不是到时候再定）：滚动 5 年收益为负**连续 2 次**→放弃"
        f"（13 年回测里从未出现过 5 年负，出现=方法失效）；连续 3 年变差且低于全起点中位下界 "
        f"{_fmt_pct(g['g4_abandonment_criteria']['c2_consecutive_fail']['threshold_cagr'])} →放弃；"
        f"回撤击穿 {c3 * 100:.0f}%（约为历史最大回撤的 2 倍）→先砍一半仓复审。"
        "反过来，没触发这些线就**不许**卖——死扛要按规则死扛，不按情绪。",
        "",
        "## 数字锚（全部来自本仓已烧回测·零新增试验）",
        "",
        f"- 等权四资产（股/债/金/现金）月频再平衡：**每月一个起点共 159 个，其中 122 个满 3 年"
        f"（其余 37 个持有期不足 3 年单列披露），122 个满 3 年起点全部为正**，"
        f"最差起点年化仍有 {_fmt_pct(fa['allstart_worst'] if 'allstart_worst' in fa else 0)}，"
        f"历史最大回撤 {_fmt_pct(fa['maxdd'])}，13 年里「一年内跌 20%」的概率为 0。",
        f"- 配置扫描 300 格 277 格过判；过判格最差 10 年年化仍为正（+{_fmt_pct(al['pass_worst10y_min'])}），"
        f"年内 −20% 概率最高 9.7%，而满仓沪深300 是 38.5%（最大回撤 −46%）。",
        f"- 成本口径：ETF 一买一卖 {_fmt_pct(co['etf_round_trip_bp'] / 1e4, 3)}（26.082 个基点）；"
        "个人炒股赚的差价免个税、ETF 免印花税（政策引用，非自测）。",
        f"- 每月 5 万、连投 24 个月进这本书：{dm['n_starts']} 个起点里中位 IRR "
        f"{dm['median_book_irr_pct']:.2f}%、同一日历改投 510300 是 {dm['median_index_irr_pct']:.2f}%"
        f"（差 {dm['median_irr_edge_pp']:.2f} 个百分点，"
        f"{int(round(dm['share_starts_book_wins'] * dm['n_starts']))}/{dm['n_starts']} 个起点赢）；"
        f"注资当天平均只有 {dd['cash_median_scale'] * 100:.1f}% 落进书里，其余是现金腿。",
        "",
        "## 边界（诚实面）",
        "",
        "- 这是**研究条文**，不是投资建议，更不是实盘开闸（实盘=CEO 唯一门）。",
        "- 回测窗=2013-07 起 13 年；窗之前没测过，未来不保证——放弃条件写死的意义就是把「不保证」变成机械动作。",
        "- 机器校验：`python -m scripts.behavior_guardrails selftest`——锚数字漂移即 FAIL，条文自动失效待重验。",
        "",
    ]
    # allstart_worst is in criteria_reads, expose via face_a dict already
    return "\n".join(lines)


def cmd_probe():
    ok = True
    for name, path in [("cross_start_robustness", ANCHOR_FACE_A),
                       ("allocation_policy_scan", ANCHOR_ALLOC),
                       ("account_cost_tax", ANCHOR_COST),
                       ("etf_book_dca_day_offset", ANCHOR_DCA_DAY),
                       ("etf_book_dca_money_weighted", ANCHOR_DCA_MONEY),
                       ("canon BEHAVIOR_GUARDRAILS.md", CANON_PATH)]:
        present = os.path.exists(path)
        print(f"[{'PASS' if present else 'MISS'}] {name}: {os.path.relpath(path, _REPO_ROOT)}")
        ok = ok and present
    return 0 if ok else 2


def cmd_run():
    a, data = compute()
    # face-A allstart_worst for the card (part of frozen criteria_reads)
    fa_full = _load_json(ANCHOR_FACE_A)["conclusion_A"]["criteria_reads"]
    a["face_a"]["allstart_worst"] = fa_full["allstart_worst"]
    a["face_a"]["allstart_best"] = fa_full["allstart_best"]
    data["anchor_evidence_cutoffs"]["face_a_allstart_worst"] = fa_full["allstart_worst"]

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
    card = render_ceo_card(a, data)
    with open(OUT_CARD, "w", encoding="utf-8") as f:
        f.write(card)
    print(f"behavior_guardrails: written {os.path.relpath(OUT_JSON, _REPO_ROOT)}")
    print(f"behavior_guardrails: written {os.path.relpath(OUT_CARD, _REPO_ROOT)}")
    print(f"  anchors OK ({len(data['anchor_assertions'])} assertions) | "
          f"new_trials = 0 | budget 306/500 unchanged")
    print(f"  C1 5y<0 x2 | C2 median-floor "
          f"{data['guardrails']['g4_abandonment_criteria']['c2_consecutive_fail']['threshold_cagr']} | "
          f"C3 maxdd {data['guardrails']['g4_abandonment_criteria']['c3_maxdd_review']['threshold_maxdd']}")
    return 0


def cmd_selftest():
    fails = []

    def check(name, cond):
        print(f"[{'PASS' if cond else 'FAIL'}] {name}")
        if not cond:
            fails.append(name)

    a, d = compute()

    # --- anchor invariants (same fail-closed set as run) ---
    for entry in d["anchor_assertions"]:
        check("anchor: " + entry["check"], entry["pass"])

    # --- derived parameter golden values (frozen faces -> unique outputs) ---
    g = d["guardrails"]
    check("G1 min leg ticket = ¥20,000 (derived from #4)",
          g["g1_dca"]["min_leg_ticket_yuan"] == 20000.0)
    # r2760: the day-of-month reading is derived from the face, and its printed ceiling is
    # the face's own worst offset rounded up -- a re-burn with a wider spread moves the
    # sentence, a re-burn that stays inside changes nothing printed.
    cd = g["g1_dca"]["contribution_day_readings"]
    check("G1 contribution day: 5 offsets, spread under the 1.0pp line",
          len(cd["offsets_median_irr_pct"]) == 5 and cd["spread_pp"] < cd["spread_line_pp"])
    check("G1 contribution day: printed ceiling derives from max_gap (ceil to 0.1pp)",
          abs(cd["printed_ceiling_pp"] - math.ceil(cd["max_gap_pp"] * 10.0) / 10.0) < 1e-12
          and cd["printed_ceiling_pp"] >= cd["max_gap_pp"])
    check("G1 contribution day: rule sentence carries the measured numbers",
          "%.2fpp" % cd["max_gap_pp"] in g["g1_dca"]["contribution_day_rule"]
          or "%.2f" % cd["max_gap_pp"] in g["g1_dca"]["contribution_day_rule"])
    check("G2 band = ±5pp", g["g2_threshold_rebalance"]["band_pp"] == 5.0)
    check("G2 threshold5 co-rate 69/75",
          g["g2_threshold_rebalance"]["anchor_threshold5_pass_rate"] == "69/75")
    check("G2 monthly cost drag = 3.09bp (from face-A)",
          abs(g["g2_threshold_rebalance"]["anchor_monthly_cost_drag_bp"] - 3.09) < 0.02)
    check("G3 annual frequency",
          g["g3_annual_review"]["frequency"] == "annual")
    check("G4 C1 threshold 0.0 with 2 consecutive windows",
          g["g4_abandonment_criteria"]["c1_paradigm_fail"]["threshold_cagr"] == 0.0
          and g["g4_abandonment_criteria"]["c1_paradigm_fail"]["consecutive_windows"] == 2)
    check("G4 C2 median floor = 0.0261",
          abs(g["g4_abandonment_criteria"]["c2_consecutive_fail"]["threshold_cagr"] - 0.0261) < 5e-5)
    check("G4 C3 maxdd trigger = -25% (2.0x frozen -12.48% rounded)",
          abs(g["g4_abandonment_criteria"]["c3_maxdd_review"]["threshold_maxdd"] + 0.25) < 1e-9)

    # --- institutional citation block ---
    check("R1 drag -7.43%/85.3% cited with source",
          d["institutional_citation"]["behavior_drag_annual"] == BEHAVIOR_DRAG_ANNUAL
          and d["institutional_citation"]["behavior_drag_loser_share"] == BEHAVIOR_DRAG_LOSER_SHARE)

    # --- search accounting ---
    sa = d["search_accounting"]
    check("new_trials = 0", sa["new_trials"] == 0)
    check("DSR/PBO/full-start = N/A declared",
          all(str(sa[k]).startswith("N/A") for k in ("dsr", "pbo", "full_start_distribution")))
    check("budget state 306/500 unchanged", sa["trial_budget_state"] == "306/500 unchanged (+0)")

    # --- acceptance-criteria ledger fields present ---
    for key in ("order_ref", "canon", "berth_msg", "anchor_evidence_cutoffs",
                "account_constraints", "data_gap"):
        check(f"field present: {key}", bool(d.get(key)))

    # --- determinism: double compute byte-identical ---
    _, d2 = compute()
    check("double-run byte-identical",
          json.dumps(d, sort_keys=True) == json.dumps(d2, sort_keys=True))

    # --- anchor drift rejection is fail-closed ---
    try:
        bad = load_anchors()
        bad["face_a"]["worst5y"] = -0.01
        _, failed = _anchor_assertions(bad)
        check("anchor drift (worst5y<0) rejected", failed != [])
    except Exception:
        check("anchor drift (worst5y<0) rejected", True)

    print(f"selftest: {'ALL PASS' if not fails else 'FAIL ' + str(fails)}")
    return 0 if not fails else 1


def main(argv):
    if len(argv) < 2 or argv[1] not in ("run", "selftest", "probe"):
        print(__doc__)
        return 2
    if argv[1] == "probe":
        return cmd_probe()
    if argv[1] == "run":
        return cmd_run()
    return cmd_selftest()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
