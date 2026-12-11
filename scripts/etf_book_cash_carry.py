"""What is the book's cash sleeve earning? (r2740)

The published replay books `port = sum(w_i * r_i)` with `sum(w) = scale <= 1`. Every bar
the book is 16% (today: 15.7%) in cash and that cash earns **zero** -- not because cash
cannot earn, but because the engine has no cash leg. A user who holds the book has the
same cash sitting in a brokerage account and can sweep it into the exchange repo market
(GC001) at tomorrow's open, which is where the rest of this repo's cash products live.

This face prices exactly that: same decision table, same open-to-open channel, same
entry_lag=1, same 10bp per side -- the only difference is that the un-invested slice
accrues GC001's close (annualised %, /365 per calendar day, previous close carried over
weekends and holidays).

Pre-declared reading (fixed before the first run, r1934):
  carry < 0.05pp/yr   -> CASH_CARRY_IS_NOISE
  0.05 .. 0.25pp/yr   -> CASH_CARRY_IS_MINOR
  >= 0.25pp/yr        -> CASH_CARRY_IS_UNPRICED_MONEY
  repo panel missing >10% of the book's days -> REPO_PANEL_TOO_THIN (no verdict printed)

Honesty notes (they belong in the face, not in a footnote):
  * the correction is POSITIVE: the published curve understates a real implementation
    that sweeps its cash. That is the opposite direction of the r2737/r2738 convention
    bias and it must not be netted against it -- one is a bookkeeping freebie, this is
    money a holder can actually collect.
  * frictions not modelled: 100,000-CNY minimum contract size, T+1 availability of the
    proceeds, the GC001-vs-GC007 spread, and the fact that a repo leg is a credit
    exposure to the exchange clearing house rather than a deposit.
  * the decision table is held fixed: adding cash carry does not change what the book
    buys, so this measures a coupon on the same book, not a different strategy.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import etf_composite_pf as E
import etf_equity_alpha as A
import etf_robust_pf as R
import etf_book_rebalance_cost_price as CP

REPO = "data/repo_daily/GC001.csv"
OUT = "results/etf_book_cash_carry.json"
CARD = "research/ETF_BOOK_CASH_CARRY_R2740.md"
REBAL = CP.REBAL
N_HOLD = CP.N_HOLD
COST = CP.COST
VOL_TARGET = CP.VOL_TARGET
CAPITAL = CP.CAPITAL
# GC001 is quoted as an annualised percentage; exchange repo pays rate * days / 365.
BASIS_DAYS = 365.0
THIN_SHARE = 0.10
THRESH_MINOR_PP = 0.05
THRESH_MONEY_PP = 0.25


def load_repo(path=REPO):
    """GC001 close, as a decimal annualised rate. Junk rows are dropped, not repaired."""
    df = pd.read_csv(path, parse_dates=["date"])
    s = pd.Series(df["close"].values / 100.0, index=pd.DatetimeIndex(df["date"]))
    s = s[(s > 0.0) & (s < 0.5)].sort_index()
    s = s[~s.index.duplicated(keep="last")]
    return s


def align_repo(repo, dates):
    """Carry the previous close over days with no quote; count the holes honestly."""
    idx = pd.DatetimeIndex(dates)
    raw = repo.reindex(repo.index.union(idx)).reindex(idx)
    first = repo.index[0]
    before_mask = idx < first
    holes = raw.isna() & ~before_mask
    share = float(holes.mean()) if len(idx) else 0.0
    before = int(before_mask.sum())
    return raw.ffill().bfill(), share, before


def replay_cash(decisions, dates, op, repo, cost, cash=True, rebal=REBAL):
    """CP.replay(mode="engine") plus a coupon on the un-invested slice.

    cash=False must reproduce CP.replay(mode="engine") exactly -- that assertion is the
    only thing that makes the difference between the two arms a cash carry and not a
    second implementation of the book.
    """
    di = 0
    equity = 1.0
    held = {}
    target = {}
    pending = None
    curve, turns, cash_ws = [], [], []
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            if di >= len(decisions):
                break
            row = decisions[di]
            if str(d.date()) != row["date"]:
                raise ValueError("decision list out of step at %s (row %s)"
                                 % (d.date(), row["date"]))
            di += 1
            book = list(row["book"])
            if not book:
                raise ValueError("empty book at %s" % row["date"])
            w = {p: float(row["scale"]) / len(book) for p in book}
            turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
            pending = (w, turn)
        port = 0.0
        if held:
            rets = {}
            for p, wt in held.items():
                a, b = op.at[d, p], op.at[nxt, p]
                if np.isfinite(a) and np.isfinite(b) and a > 0:
                    rets[p] = b / a - 1.0
            port = sum(held[p] * rets.get(p, 0.0) for p in held)
        cash_w = max(0.0, 1.0 - sum(held.values()))
        carry = 0.0
        if cash and cash_w:
            rate = repo.get(d)
            if rate is not None and np.isfinite(rate):
                carry = cash_w * float(rate) / BASIS_DAYS
                cash_ws.append((d, cash_w, float(rate)))
        equity *= (1.0 + port + carry)
        if pending is not None:
            w2, turn2 = pending
            if cost and turn2:
                equity *= (1.0 - cost * turn2)
                turns.append(turn2)
            held = dict(w2)
            target = dict(w2)
            pending = None
        curve.append((nxt, equity))
    return pd.Series(dict(curve)).sort_index(), turns, cash_ws


def _per_year(ser):
    return {int(y): round(float(g.iloc[-1] / g.iloc[0] - 1.0), 6)
            for y, g in ser.groupby(ser.index.year)}


def verdict_of(carry_pp, thin):
    if thin:
        return "REPO_PANEL_TOO_THIN"
    if abs(carry_pp) < THRESH_MINOR_PP:
        return "CASH_CARRY_IS_NOISE"
    if abs(carry_pp) < THRESH_MONEY_PP:
        return "CASH_CARRY_IS_MINOR"
    return "CASH_CARRY_IS_UNPRICED_MONEY"


def build():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)
    diag = []
    R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, REBAL, N_HOLD, 0.0,
                          vol_target=VOL_TARGET, entry_lag=1, diag=diag)
    decisions = CP.build_decisions(diag)
    op = openp[cols]
    dates = CP._dates(op)
    repo = load_repo()
    aligned, hole_share, before_first = align_repo(repo, dates)

    base, base_turns, _ = replay_cash(decisions, dates, op, aligned, COST, cash=False)
    paid, paid_turns, cash_rows = replay_cash(decisions, dates, op, aligned, COST, cash=True)

    # the loop must be the same book as CP.replay(mode="engine"), bit for bit
    ref, _ = CP.replay(decisions, dates, op, cost=COST, mode="engine")
    common = base.index.intersection(ref.index)
    gap_base = float(np.max(np.abs(base[common].values / ref[common].values - 1.0)))
    if gap_base > 1e-12 or len(common) != len(ref):
        raise SystemExit("carry loop is not the published book: rel gap %.3e over %d/%d bars"
                         % (gap_base, len(common), len(ref)))

    years = (paid.index[-1] - paid.index[0]).days / 365.25
    s_base, s_paid = A.stats2(base, "no_cash"), A.stats2(paid, "with_cash")
    carry_pp = round((s_paid["cagr"] - s_base["cagr"]) * 100.0, 4)
    py_base, py_paid = _per_year(base), _per_year(paid)
    years_seen = sorted(set(py_base) & set(py_paid))
    per_year = {y: round((py_paid[y] - py_base[y]) * 100.0, 4) for y in years_seen}
    cash_mean = round(float(np.mean([c for _, c, _ in cash_rows])) if cash_rows else 0.0, 4)
    rate_mean = round(float(np.mean([r for _, _, r in cash_rows])) * 100.0 if cash_rows else 0.0, 4)
    # two rulers for "how invested is this book": per bar (what the coupon is charged on)
    # and per decision (what a reader of the ladder faces sees). They need not agree.
    scales = [float(r["scale"]) for r in decisions]
    scale_bar_mean = round(1.0 - cash_mean, 4)
    scale_dec_mean = round(float(np.mean(scales)), 4) if scales else 0.0
    thin = hole_share > THIN_SHARE
    verdict = verdict_of(carry_pp, thin)

    face = {
        "schema": "etf-book-cash-carry/v1",
        "evidence_cutoff": str(close.index[-1].date()),
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "config": {"rebal": REBAL, "n_hold": N_HOLD, "vol_target": VOL_TARGET,
                   "entry_lag": 1, "cost_per_side": COST, "capital_cny": CAPITAL,
                   "members": len(cols), "flips_repaired": int(n_flip),
                   "decisions": len(decisions), "years": round(years, 3),
                   "repo_source": REPO, "repo_basis_days": BASIS_DAYS,
                   "repo_hole_share": round(hole_share, 4),
                   "repo_days_before_panel": before_first},
        "arms": {
            "no_cash": {"net": s_base, "trades": len(base_turns),
                        "turnover_per_year": round(float(np.sum(base_turns)) / years, 4)
                        if base_turns else 0.0},
            "with_cash": {"net": s_paid, "trades": len(paid_turns),
                          "turnover_per_year": round(float(np.sum(paid_turns)) / years, 4)
                          if paid_turns else 0.0},
        },
        "carry_pp_per_year": carry_pp,
        "carry_cny_per_year_at_capital": round(carry_pp / 100.0 * CAPITAL, 0),
        "cash_share_mean": cash_mean,
        "gross_exposure_bar_mean": scale_bar_mean,
        "gross_exposure_decision_mean": scale_dec_mean,
        "repo_rate_mean_pct": rate_mean,
        "carry_pp_per_year_by_year": per_year,
        "verdict": verdict,
        "replay_engine_max_rel_gap": gap_base,
        "thresholds_pp": {"noise_below": THRESH_MINOR_PP, "money_from": THRESH_MONEY_PP,
                          "repo_hole_share_max": THIN_SHARE},
        "read": (
            "Same decisions, same open-to-open channel, same 10bp per side; the only "
            "difference is that the un-invested slice accrues GC001's close. The "
            "published curve never paid this coupon, so a holder who sweeps the cash "
            "earns strictly more than the face shows. Read the number as a coupon on "
            "the book, not as alpha: it costs no market risk and no extra turnover."),
        "frictions_not_modelled": [
            "100,000 CNY minimum contract size on the exchange repo",
            "T+1 availability: cash freed today is swept tomorrow",
            "GC001 vs GC007 spread (a 7-day contract pays a different rate)",
            "counterparty/clearing exposure, and the brokerage's own cash sweep may pay less",
        ],
    }
    os.makedirs("results", exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
        f.write("\n")
    with open(CARD, "w", encoding="utf-8", newline="\n") as f:
        f.write(_card(face))
    return face


def _card(face):
    c = face["config"]
    a = face["arms"]
    py = face["carry_pp_per_year_by_year"]
    lines = [
        "# ETF 书的现金腿值多少钱（r2740）",
        "",
        "> **先查重**：同一个问题 r1268 已经在**旧生产档**上量过（`research/ETF_BOOK_CASH_CARRY.md`，"
        "+0.55pp/年，1,608 只 ETF、cutoff 2026-10-23、11 名回购梯）。这一面不覆盖它，量的是"
        "**当前这本书**（1,549 只、cutoff 2026-12-10、GC001 单腿），并证明重放逐点等于发布曲线。"
        "两个数不是同一本书、也不是同一条腿，不能相加、不能互抵。",
        "",
        "引擎的发布曲线里，没投出去的那一截现金**收益为零**：`port = Σ wᵢ·rᵢ`，`Σw = 仓位`。",
        "这本书平均有 %.0f%% 的仓位是现金。现金不是不能赚钱——它可以进交易所回购（GC001）。" % (100 * face["cash_share_mean"]),
        "",
        "## 读数",
        "",
        "| 臂 | 年化 | 波动 | 夏普 | 最大回撤 |",
        "|---|---|---|---|---|",
        "| 发布口径（现金 0%%） | %.2f%% | %.2f%% | %.3f | %.2f%% |"
        % (a["no_cash"]["net"]["cagr"] * 100, a["no_cash"]["net"]["vol"] * 100,
           a["no_cash"]["net"]["sharpe"], a["no_cash"]["net"]["maxdd"] * 100),
        "| 现金进 GC001 | %.2f%% | %.2f%% | %.3f | %.2f%% |"
        % (a["with_cash"]["net"]["cagr"] * 100, a["with_cash"]["net"]["vol"] * 100,
           a["with_cash"]["net"]["sharpe"], a["with_cash"]["net"]["maxdd"] * 100),
        "",
        ("现金腿每年值 **%+.2fpp**（2,000 万上 **%s 元/年**），平均现金仓位 %.1f%%，"
         "GC001 期间均值 %.2f%%。")
        % (face["carry_pp_per_year"],
           "{:+,.0f}".format(face["carry_cny_per_year_at_capital"]),
           100 * face["cash_share_mean"], face["repo_rate_mean_pct"]),
        "",
        "判词：`%s`（阈值在首跑前写死在文件里：<%.2fpp=噪声，≥%.2fpp=真钱）。"
        % (face["verdict"], face["thresholds_pp"]["noise_below"], face["thresholds_pp"]["money_from"]),
        "",
        "## 逐年（pp）",
        "",
        "| 年 | 现金腿贡献 |",
        "|---|---|",
    ]
    for y in sorted(py):
        lines.append("| %d | %+.2f |" % (y, py[y]))
    lines += [
        "",
        "## 口径与诚实边界",
        "",
        "- 全程同一张决策表、同一条开盘通道、同一个 entry_lag=1、同样 10bp/边；"
        "`cash=False` 臂逐点等于 `etf_book_rebalance_cost_price.replay(mode=\"engine\")`"
        "（最大相对差 %.1e）。" % face["replay_engine_max_rel_gap"],
        "- GC001 收盘年化利率 / 365 逐日历日计息；无报价日沿用前收（缺口占比 %.2f%%，面板起点前 %d 天）。"
        % (100 * c["repo_hole_share"], c["repo_days_before_panel"]),
        "- 现金仓位两种尺子：逐 bar 平均毛敞口 %.3f（本面计息用的口径），按决策行平均 %.3f"
        "（= r2739 梯子面印的 0.696）。两者都对，但付息是按 bar 付的，所以这一面用前者。"
        % (face["gross_exposure_bar_mean"], face["gross_exposure_decision_mean"]),
        "- 未建模：10 万元整数倍、T+1 可用、GC001 与 GC007 的价差、券商自家现金理财可能给得更低。",
        "- 这是**正的**修正：发布曲线低估了一个会把现金扫进回购的持有人；方向与 r2737/r2738 的"
        "再平衡白送相反，两者不能互相冲抵。",
        "",
    ]
    return "\n".join(lines)


def check():
    if not os.path.exists(OUT):
        print("STALE: no published face")
        return 3
    face = json.load(open(OUT, encoding="utf-8"))
    probs = []
    a = face["arms"]
    carry_pp = round((a["with_cash"]["net"]["cagr"] - a["no_cash"]["net"]["cagr"]) * 100.0, 4)
    if abs(carry_pp - face["carry_pp_per_year"]) > 1e-3:
        probs.append("CHECK FAILED: carry %.4f != stored %.4f"
                     % (carry_pp, face["carry_pp_per_year"]))
    want = verdict_of(carry_pp, face["config"]["repo_hole_share"] > THIN_SHARE)
    if face["verdict"] != want:
        probs.append("CHECK FAILED: verdict %r != rule %r" % (face["verdict"], want))
    if float(face.get("replay_engine_max_rel_gap", 1.0)) > 1e-12:
        probs.append("CHECK FAILED: carry loop was never proved equal to the published book")
    if a["no_cash"]["net"]["cagr"] > a["with_cash"]["net"]["cagr"] + 1e-12:
        probs.append("CHECK FAILED: sweeping cash into repo made the book worse")
    if a["no_cash"]["trades"] != a["with_cash"]["trades"]:
        probs.append("CHECK FAILED: the cash arm traded a different number of times")
    # the panel this face priced on must not have moved past the face's own cutoff
    try:
        repo = load_repo()
        if str(repo.index[-1].date()) > face["evidence_cutoff"]:
            print("STALE: repo panel tail %s is past the face cutoff %s -- re-derive"
                  % (repo.index[-1].date(), face["evidence_cutoff"]))
            return 3
    except Exception as exc:  # noqa: BLE001 - a missing panel is a rebuild request
        print("STALE: repo panel unreadable (%s) -- re-derive" % exc)
        return 3
    if probs:
        print("\n".join(probs))
        return 1
    print("CHECK OK: carry %+.4fpp/yr at %.1f%% cash, verdict=%s, no_cash matches the "
          "published book" % (face["carry_pp_per_year"],
                              100 * face["cash_share_mean"], face["verdict"]))
    return 0


def _synthetic(repo_rows, scale, prices=(10.0, 11.0), periods=41):
    idx = pd.bdate_range("2026-01-05", periods=periods)
    op = pd.DataFrame({"A": list(np.linspace(prices[0], prices[1], periods)),
                       "B": list(np.linspace(prices[1], prices[0], periods))}, index=idx)
    decisions = []
    for i, d in enumerate(idx):
        if i % 20 == 0:
            decisions.append({"date": str(d.date()), "book": ["A", "B"], "scale": scale})
    dates = list(idx)
    repo = pd.Series([r / 100.0 for r in repo_rows], index=idx)
    return decisions, dates, op, repo


def selftest():
    fails = []

    def ok(cond, msg):
        print(("[PASS] " if cond else "[FAIL] ") + msg)
        if not cond:
            fails.append(msg)

    # L1: a zero rate leaves the book bit-identical
    dec, dates, op, repo = _synthetic([0.0] * 41, 0.5)
    z0, _t0, _c0 = replay_cash(dec, dates, op, repo, 0.0, cash=False)
    z1, _t1, _c1 = replay_cash(dec, dates, op, repo, 0.0, cash=True)
    ok(float(np.max(np.abs(z0.values - z1.values))) == 0.0,
       "L1 zero repo rate leaves the curve bit-identical")

    # L2: a flat price with 50% cash and 3.65% repo grows by the coupon, bar by bar.
    # The first bar is 100% cash (nothing is held until the first decision lands), so the
    # exact product is one full-rate day followed by 39 half-rate days -- not (1+0.5r)^40.
    fp = pd.DataFrame({"A": [10.0] * 41, "B": [10.0] * 41},
                      index=pd.bdate_range("2026-01-05", periods=41))
    dec, dates, _op, repo = _synthetic([3.65] * 41, 0.5)
    crv, _t, rows = replay_cash(dec, dates, _op.assign(A=10.0, B=10.0), repo, 0.0, cash=True)
    r = 0.0365 / 365.0
    expect = (1.0 + r) * (1.0 + 0.5 * r) ** 39
    ok(abs(float(crv.iloc[-1]) - expect) < 1e-12,
       "L2 flat prices + 50%% cash at 3.65%% earns exactly the coupon (%.9f)" % expect)
    ok(abs(rows[1][1] - 0.5) < 1e-12 and abs(rows[0][1] - 1.0) < 1e-12,
       "L2b the charged cash weight is 100%% before the first decision, then 1-scale")

    # L3: more rate -> more money, monotone
    c1, _t, _r = replay_cash(dec, dates, _op.assign(A=10.0, B=10.0),
                             pd.Series([1.0 / 100.0] * 41, index=pd.DatetimeIndex(dates)),
                             0.0, cash=True)
    c2, _t, _r = replay_cash(dec, dates, _op.assign(A=10.0, B=10.0), repo, 0.0, cash=True)
    ok(float(c2.iloc[-1]) > float(c1.iloc[-1]), "L3 a higher repo rate earns more")

    # L4: once the book is fully invested it pays no coupon -- and the leg is not vacuous,
    # because the first bar (100% cash, before the first decision) still earns one day.
    # Compare the RATIO, not the level: one bar's coupon compounds into every later bar.
    dec4, dates4, op4, repo4 = _synthetic([3.65] * 41, 1.0)
    f0, _t, _r = replay_cash(dec4, dates4, op4, repo4, 0.0, cash=False)
    f1, _t, _r = replay_cash(dec4, dates4, op4, repo4, 0.0, cash=True)
    ratio = f1.values[1:] / f0.values[1:]
    same_after_first = float(np.max(np.abs(ratio - (1.0 + 0.0365 / 365.0)))) < 1e-15
    first_bar_moved = float(f1.iloc[0]) > float(f0.iloc[0])
    ok(same_after_first and first_bar_moved,
       "L4 a fully invested book earns no coupon after the first bar (which still earns one day)")

    # L5: holes are carried over, not treated as zero and not as NaN
    s = pd.Series([0.01, 0.02], index=pd.to_datetime(["2026-01-05", "2026-01-09"]))
    filled, share, before = align_repo(s, pd.bdate_range("2026-01-05", periods=5))
    ok(list(np.round(filled.values, 6)) == [0.01, 0.01, 0.01, 0.01, 0.02]
       and abs(share - 0.6) < 1e-9 and before == 0,
       "L5 missing quotes carry the previous close (holes counted)")

    # L6: junk rates are dropped rather than repaired
    tmp = ".selftest_gc001.csv"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("date,open,high,low,close,volume\n"
                "2026-01-05,1,1,1,1.5,1\n"
                "2026-01-06,1,1,1,0.0,1\n"
                "2026-01-07,1,1,1,500.0,1\n"
                "2026-01-08,1,1,1,2.0,1\n")
    r6 = load_repo(tmp)
    os.remove(tmp)
    ok(len(r6) == 2 and abs(r6.iloc[-1] - 0.02) < 1e-12,
       "L6 zero and 500%% rows are dropped, good rows kept")

    # L7: the coupon does not change what the book trades
    dec7, dates7, op7, repo7 = _synthetic([2.0] * 41, 0.6)
    _a, t0, _ = replay_cash(dec7, dates7, op7, repo7, 0.001, cash=False)
    _b, t1, _ = replay_cash(dec7, dates7, op7, repo7, 0.001, cash=True)
    ok(t0 == t1, "L7 cash carry leaves the turnover schedule untouched")

    # L8: the verdict ladder is the pre-declared one
    ok(verdict_of(0.01, False) == "CASH_CARRY_IS_NOISE"
       and verdict_of(0.10, False) == "CASH_CARRY_IS_MINOR"
       and verdict_of(0.30, False) == "CASH_CARRY_IS_UNPRICED_MONEY"
       and verdict_of(9.9, True) == "REPO_PANEL_TOO_THIN",
       "L8 verdict ladder follows the pre-declared thresholds")

    print("SELFTEST %s: %d/%d" % ("ALL PASS" if not fails else "FAILED",
                                  max(0, 8 - len(fails)), 8))
    return 0 if not fails else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        face = build()
        print("wrote %s verdict=%s carry=%+.4fpp/yr at %.1f%% cash"
              % (OUT, face["verdict"], face["carry_pp_per_year"],
                 100 * face["cash_share_mean"]))
        return 0
    if cmd == "check":
        return check()
    if cmd == "--selftest":
        return selftest()
    print("usage: etf_book_cash_carry.py [run|check|--selftest]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
