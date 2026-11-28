"""Why did the paper ledger print the same bar twice? The answer is an env var.

`paper_ledger_restatement_audit` (r2231) pinned the shape of the wound: five of
six books printed the 2026-11-27 bar twice, -51,395.05 CNY of equity rewritten,
and it closed the reader gap to the cent. It also printed its own blind spot:

    "Cause is not determinable from the ledger alone: the paper books carry no
     trade tape, so this face reports the pocket, never the reason."

This face answers that. `live.paper` chooses its regime-guard mode from the
environment, not from the book:

    mode = os.environ.get("BIGMONEY_REGIME_GUARD", "shadow")

  - `shadow` (the default, and what any run without the variable gets): the v3
    matrix is log-only, zero behaviour change.
  - `enforce`: `_enforce_mask` halves entries on YELLOW exec days and blocks
    them on RED ones, from 2026-10-01 onward -- inside the paper window.

The S6 chain instructs `$env:BIGMONEY_REGIME_GUARD='enforce'` before
`python -m live.paper`. Any run that forgets it silently re-derives the WHOLE
window (paper_run is a fresh full-window replay from the hire date) with a
different sizing rule, and the published bars move. The ledger records which
mode it ran under, but nothing *enforces* that the mode is stable, so the book
has two histories and the operator's shell決定s which one you read.

What this face does
-------------------
Re-derives every paper-tracked book twice from today's panel -- once shadow,
once enforce -- and checks each number against the two printings that actually
exist on disk (committed blob vs working tree). If the shadow run reproduces the
working-tree printing and the enforce run reproduces the committed one, then the
restatement is the mode switch and nothing else.

The pairing is also the proof that no other input moved: both historical numbers
are reproduced from TODAY's price panel, so the panel cannot have changed between
the two printings. A face that could only reproduce one of them would be
reporting a mixed cause; that branch prints PARTIAL and refuses the attribution.

Verdicts
--------
  MODE_IS_THE_RESTATEMENT      every restated book: shadow==disk AND enforce==HEAD
  PARTIAL_MODE_ATTRIBUTION     some books pair, some do not (mixed cause, named)
  RESTATEMENT_NOT_EXPLAINED_BY_MODE   a book moved and neither mode pairs it
  NO_RESTATEMENT_ON_DISK       disk equals the committed blob (nothing to explain)

Honest boundaries, printed on the face:
  - The face prices the mode, not the policy. Whether enforce is the right rule is
    a separate question (REGIME_GUARD s3 / T-21 own it).
  - `shadow` is the shipped default on purpose (r2231's floor: a machine without
    the env must not change behaviour). The defect is that the ledger's identity
    does not include the mode, so a default and a deliberate choice print two
    different books under the same name.
  - Books with no open positions cannot show the mode at all (cash carries no
    sizing); they are reported MODE_INVISIBLE, never silently counted as "agrees".

Usage:
  python scripts/paper_guard_mode_drift.py            # write json + md
  python scripts/paper_guard_mode_drift.py --check    # re-derive + compare (rc3 stale / rc4 drifted)
  python scripts/paper_guard_mode_drift.py --selftest # offline legs
"""
import datetime
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PAPER_DIR = os.path.join(ROOT, "results", "paper")
OUT_JSON = os.path.join(ROOT, "results", "paper_guard_mode_drift.json")
OUT_MD = os.path.join(ROOT, "research", "PAPER-GUARD-MODE-DRIFT.md")

CENT = 0.01          # the ledger prints capital to the cent
RET_TOL = 1e-6       # monthly returns are printed to 4dp
ENV_NAME = "BIGMONEY_REGIME_GUARD"

VERDICT_ALL = "MODE_IS_THE_RESTATEMENT"
VERDICT_PARTIAL = "PARTIAL_MODE_ATTRIBUTION"
VERDICT_NONE = "RESTATEMENT_NOT_EXPLAINED_BY_MODE"
VERDICT_CLEAN = "NO_RESTATEMENT_ON_DISK"
VERDICT_UNMEASURED = "UNMEASURED_NO_LEDGER"

ATTRIBUTED = "ATTRIBUTED_TO_GUARD_MODE"
INVISIBLE = "MODE_INVISIBLE_NO_POSITIONS"
NOT_MODE = "NOT_EXPLAINED_BY_MODE"


# ---------------------------------------------------------------------- io
def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _git_blob(rel, ref="HEAD"):
    """Read a repo file at a ref. Bytes only -- never through a shell pipe."""
    try:
        r = subprocess.run(["git", "-C", ROOT, "show", "%s:%s" % (ref, rel)],
                           capture_output=True)
    except OSError:
        return None
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout.decode("utf-8", "replace"))
    except ValueError:
        return None


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


# ---------------------------------------------------------------- primitives
def mode_of(block):
    """Which regime-guard mode printed this block? Unknown is its own answer."""
    if not isinstance(block, dict):
        return "unknown"
    m = block.get("mode")
    if m in ("shadow", "enforce"):
        return m
    if "v3_state_tail" in block or "enforced" in block:
        return "enforce"          # pre-`mode`-key printings
    return "unknown"


def near(a, b, tol=CENT):
    """Same printed number? Missing faces never agree (a blank is not a zero)."""
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) <= tol


def month_diff(a, b):
    """Months whose printed return moved between two monthly_returns lists."""
    da = a.get("months_detail") if isinstance(a, dict) else None
    db = b.get("months_detail") if isinstance(b, dict) else None
    if not da or not db:
        return []
    ra = {r.get("month"): r.get("return") for r in da}
    rb = {r.get("month"): r.get("return") for r in db}
    out = []
    for m in sorted(set(ra) | set(rb)):
        x, y = ra.get(m), rb.get(m)
        if x is None or y is None:
            out.append({"month": m, "a": x, "b": y})
        elif abs(float(x) - float(y)) > RET_TOL:
            out.append({"month": m, "a": x, "b": y})
    return out


def trade_diff(a, b):
    """Fills that differ between two replays: same (date, symbol, price, qty)?"""
    ka = {(t.get("date"), t.get("symbol")): (t.get("price"), t.get("qty"))
          for t in (a or [])}
    kb = {(t.get("date"), t.get("symbol")): (t.get("price"), t.get("qty"))
          for t in (b or [])}
    rows = []
    for k in sorted(set(ka) | set(kb)):
        x, y = ka.get(k), kb.get(k)
        if x is None or y is None or abs(float(x[0]) - float(y[0])) > 1e-9 \
                or abs(float(x[1]) - float(y[1])) > 1e-6:
            rows.append({"date": k[0], "symbol": k[1], "a": x, "b": y})
    return rows


def is_halving(row, tol=5e-3):
    """A differing fill that is the SAME price at HALF the quantity.

    That is the signature of `_enforce_mask`'s YELLOW entry_size_scale, not of a
    price move: a resized order at an unchanged open cannot be a data revision.
    """
    x, y = row.get("a"), row.get("b")
    if not x or not y:
        return False
    if abs(float(x[0]) - float(y[0])) > 1e-9:
        return False
    lo, hi = min(float(x[1]), float(y[1])), max(float(x[1]), float(y[1]))
    if hi <= 0:
        return False
    return abs(lo / hi - 0.5) <= tol


def classify(rec):
    """Per-book verdict. A book that never moved cannot testify about the mode."""
    if rec.get("disk_equity") is None or rec.get("head_equity") is None:
        return VERDICT_UNMEASURED
    if not rec.get("restated"):
        if rec.get("no_positions"):
            return INVISIBLE
        return "NO_RESTATEMENT"
    if rec.get("shadow_matches_disk") and rec.get("enforce_matches_head"):
        return ATTRIBUTED
    if rec.get("shadow_matches_head") and rec.get("enforce_matches_disk"):
        # the pairing is inverted: the modes are real but this face has the
        # direction backwards, which is a face defect, not an attribution.
        return NOT_MODE
    return NOT_MODE


def overall(traders):
    """Roll the per-book verdicts into the face verdict."""
    def v(t):
        return t.get("verdict") or classify(t)

    if not traders or all(v(t) == VERDICT_UNMEASURED for t in traders):
        return VERDICT_UNMEASURED
    restated = [t for t in traders if t.get("restated")]
    if not restated:
        return VERDICT_CLEAN
    good = [t for t in restated if v(t) == ATTRIBUTED]
    if len(good) == len(restated):
        return VERDICT_ALL
    if good:
        return VERDICT_PARTIAL
    return VERDICT_NONE


# ---------------------------------------------------------------------- run
def _replay(t, prices, P, fill_guard, regime_mask):
    import live.paper as lp
    run = lp.paper_run(t, prices, P, regime_mask=regime_mask,
                       fill_guard=fill_guard)
    eq = (float(run["equity"].iloc[-1])
          if run["equity"] is not None and len(run["equity"]) else None)
    agg = (lp.monthly_aggregate(run["equity"], lp.INITIAL_CASH, t["created"])
           if run["equity"] is not None else None)
    return {"equity": eq, "aggregate": agg, "trades": run.get("trades") or [],
            "open_positions": run.get("open_positions") or [],
            "bars": int(len(run["equity"])) if run["equity"] is not None else 0}


def run(write=True):
    import live.paper as lp
    from scripts.t14_rules_fidelity import build_guard
    from scripts.t19_paper_guard import compose_fill_guard

    prices = lp.load_core()
    P = lp.build_panels(prices)
    fill_guard, guard_diag = build_guard(prices)
    fill_guard, _ = compose_fill_guard((fill_guard, guard_diag), prices)
    v3_states = lp.v3_state_series()
    mask = lp._enforce_mask(v3_states, P["close"].index)
    cutoff = str(P["close"].index[-1].date())

    rows = []
    for path in sorted(os.listdir(PAPER_DIR)):
        if not path.endswith("_paper.json") or path.startswith("_"):
            continue
        tid = path[:-len("_paper.json")]
        t = lp.load_trader(tid)
        if t.get("level") not in lp.PAPER_LEVELS:
            continue
        disk = _read_json(os.path.join(PAPER_DIR, path))
        if disk is None:
            continue
        head = _git_blob("results/paper/" + path)
        anchor = lp.anchor_gate(t, prices)

        shadow = _replay(t, prices, P, fill_guard, None)
        enforce = _replay(t, prices, P, fill_guard, mask)

        disk_cap = (disk.get("capital") or {})
        head_cap = ((head or {}).get("capital") or {})
        rec = {
            "trader": tid,
            "level": t.get("level"),
            "anchor_ok": bool(anchor.get("ok")),
            "head_equity": head_cap.get("equity_cny"),
            "disk_equity": disk_cap.get("equity_cny"),
            "head_mode": mode_of((head or {}).get("regime_guard")),
            "disk_mode": mode_of(disk.get("regime_guard")),
            "shadow_equity": shadow["equity"],
            "enforce_equity": enforce["equity"],
            "shadow_matches_disk": near(shadow["equity"], disk_cap.get("equity_cny")),
            "enforce_matches_head": near(enforce["equity"], head_cap.get("equity_cny")),
            "shadow_matches_head": near(shadow["equity"], head_cap.get("equity_cny")),
            "enforce_matches_disk": near(enforce["equity"], disk_cap.get("equity_cny")),
            "months_changed": month_diff(shadow["aggregate"], enforce["aggregate"]),
            "n_trades_shadow": len(shadow["trades"]),
            "n_trades_enforce": len(enforce["trades"]),
            "fills_differing": trade_diff(shadow["trades"], enforce["trades"]),
            "no_positions": (not shadow["open_positions"]
                             and not enforce["open_positions"]),
            "bars": shadow["bars"],
            "head_stamp": (head or {}).get("updated"),
            "disk_stamp": disk.get("updated"),
        }
        rec["restated"] = (rec["head_equity"] is not None
                           and not near(rec["head_equity"], rec["disk_equity"]))
        rec["restated_by"] = (None if not rec["restated"] else
                              round(float(rec["disk_equity"]) - float(rec["head_equity"]), 2))
        rec["mode_delta"] = (None if shadow["equity"] is None or enforce["equity"] is None
                             else round(enforce["equity"] - shadow["equity"], 2))
        rec["n_fills_halved"] = sum(1 for f in rec["fills_differing"]
                                    if is_halving(f))
        rec["n_fills_price_moved"] = sum(
            1 for f in rec["fills_differing"]
            if f.get("a") and f.get("b") and abs(float(f["a"][0]) - float(f["b"][0])) > 1e-9)
        rec["verdict"] = classify(rec)
        rows.append(rec)

    restated = [r for r in rows if r["restated"]]
    payload = {
        "face": "paper_guard_mode_drift",
        "why": ("live.paper picks its regime-guard mode from the environment; the ledger "
                "is a full-window replay, so a run that forgets BIGMONEY_REGIME_GUARD="
                "enforce silently re-prices every published bar"),
        "generated": datetime.datetime.now().astimezone().replace(microsecond=0).isoformat(),
        "evidence_cutoff": cutoff,
        "env_name": ENV_NAME,
        "env_default": "shadow",
        "mask": {"active_from": getattr(lp, "ENFORCE_ACTIVE_FROM", None),
                 "blocked_exec_days": int(mask["blocked_exec_days"]),
                 "yellow_exec_days": int(mask["yellow_exec_days"]),
                 "universe": len(prices)},
        "traders": rows,
        "n_traders": len(rows),
        "n_restated": len(restated),
        "n_attributed": sum(1 for r in restated if r["verdict"] == ATTRIBUTED),
        "restated_total_cny": round(sum(float(r["restated_by"] or 0) for r in restated), 2),
        "n_fills_differing": sum(len(r["fills_differing"]) for r in rows),
        "n_fills_halved": sum(r["n_fills_halved"] for r in rows),
        "n_fills_price_moved": sum(r["n_fills_price_moved"] for r in rows),
        "verdict": overall(rows),
        "limits": [
            "This prices the MODE, not the policy: whether enforce is the right rule belongs to REGIME_GUARD s3 / T-21.",
            "shadow is the shipped default on purpose; the defect is that the ledger's identity does not include the mode, so a default and a deliberate choice print two books under one name.",
            "A book with no open positions cannot show the mode (sizing scales nothing); it is reported MODE_INVISIBLE, never counted as agreement.",
            "Both historical printings being reproduced from TODAY's panel is what rules out a price-panel change; if only one pairs, the cause is mixed and this face refuses the attribution.",
            "anchor_gate is reported, not applied: a book whose anchor drifted would not be rewritten by live.paper, so its disk number is old for a second reason.",
        ],
    }
    if write:
        with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
        render_md(payload)
    return payload


# --------------------------------------------------------------------- md
def render_md(p):  # noqa: C901
    m = p["mask"]
    L = ["# 同一根 bar，印了两次——差的是环境变量", "",
         "generated %s | 证据截止 %s | 判决 **%s**" % (p["generated"], p["evidence_cutoff"], p["verdict"]), "",
         "上一面（`paper_ledger_restatement_audit`）把伤口量出来了，也写下了自己的盲区：",
         "「账本自带没有成交流水，所以这张面只报口袋，从不报原因」。",
         "", "原因是这一行：", "",
         "```",
         'mode = os.environ.get("%s", "shadow")' % p["env_name"],
         "```", "",
         "`shadow`＝只记录（默认，任何没设变量的运行都走这条）；`enforce`＝从 %s 起把 YELLOW 日的开仓减半、RED 日不新开。"
         % (m.get("active_from") or "2026-10-01"),
         "而 `paper_run` 每次都从建仓日**全窗重放**。所以忘记设变量＝用另一套仓位规则把整段历史重算一遍，"
         "已发布的 bar 就跟着动。", "",
         "本轮模式的直接读数：窗口内 **%d 个 YELLOW 执行日、%d 个 RED 执行日**（universe %d）。"
         % (m["yellow_exec_days"], m["blocked_exec_days"], m["universe"]), "",
         "## 六本书：两种模式 vs 两个真实印刷", "",
         "| 交易员 | 已提交（HEAD） | 盘上（重写过） | 重述 | shadow 重放 | enforce 重放 | 配哪边 | 判词 |",
         "|---|---|---|---|---|---|---|---|"]
    for r in p["traders"]:
        pair = []
        if r["shadow_matches_disk"]:
            pair.append("shadow=盘上")
        if r["enforce_matches_head"]:
            pair.append("enforce=已提交")
        if r["shadow_matches_head"]:
            pair.append("shadow=已提交")
        if r["enforce_matches_disk"]:
            pair.append("enforce=盘上")
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["trader"],
            _cny(r["head_equity"]), _cny(r["disk_equity"]),
            _cny(r["restated_by"]) if r["restated"] else "—",
            _cny(r["shadow_equity"]), _cny(r["enforce_equity"]),
            " + ".join(pair) if pair else "两边都不配",
            r["verdict"]))
    L += ["",
          "合计：**%d 本重述 / 其中 %d 本由模式解释 / 被改写的权益 %s**。"
          % (p["n_restated"], p["n_attributed"], _cny(p["restated_total_cny"])), "",
          "**成交侧的指纹**：两种模式之间共 %d 处成交不同，其中 **%d 处是「同一个开盘价、手数恰好一半」**"
          "（`_enforce_mask` 的 YELLOW 减半），价格被改动的只有 %d 处——所以这些差异不可能是行情面板修订，"
          "只能是仓位规则。" % (p["n_fills_differing"], p["n_fills_halved"], p["n_fills_price_moved"]), "",
          "读法：一份「盘上」打印是 shadow 重放，一份「已提交」打印是 enforce 重放——**两个历史都由今天的面板逐分复现**，"
          "所以价格面板没动过，动的只是仓位规则。若只有一边能配上，这张面会印 PARTIAL 并拒绝归因。", ""]

    moved = [r for r in p["traders"] if r["months_changed"]]
    if moved:
        L += ["## 被改写的月份与成交", ""]
        for r in moved:
            ms = "、".join("%s（%s → %s）" % (x["month"], _pct(x["a"]), _pct(x["b"]))
                          for x in r["months_changed"]) or "—"
            L.append("- **%s**：%s；成交 %d → %d 笔，成交价/量不同 %d 处"
                     % (r["trader"], ms, r["n_trades_shadow"], r["n_trades_enforce"],
                        len(r["fills_differing"])))
            for f in r["fills_differing"][:4]:
                L.append("  - %s %s：shadow %s → enforce %s"
                         % (f["date"], f["symbol"],
                            _fill(f["a"]), _fill(f["b"])))
        L.append("")

    L += ["## 修哪里（本面不下手，只点名）", "",
          "1. **账本的身份要含模式**：`capital` 块已有 `regime_guard.mode`，但没有任何规则阻止同一 (book, cutoff) 用不同模式再印。"
          "最小改法＝`live.paper` 写盘前读回旧件的 `regime_guard.mode`，模式不同则**拒绝覆盖已发布 bar**并在旧件写 `restated_after` 记录（同 r2231 建议）。",
          "2. **默认值不该改变账本**：`shadow` 作默认是对的（无变量的机器零行为变化），但既然是「零行为变化」，它就不该产出与 enforce 不同的净值。"
          "正解＝模式写进交易员的已注册状态（`firm/traders/*.json`），运行环境只能读，不能改。",
          "3. **读者面**：`strategy_scorecard` 等读者只要晚于账本一次重述就是 STALE-COPY（r2231 已量），驱动清单在 `Tools/stale_face_drivers.py`。",
          "", "## 没有回答的问题", ""] + ["- " + x for x in p["limits"]]

    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")


def _cny(v):
    if v is None:
        return "—"
    return "{:,.2f}".format(float(v))


def _pct(v):
    if v is None:
        return "—"
    return "{:.4f}".format(float(v))


def _fill(x):
    if not x:
        return "缺"
    return "%.4f x %.2f" % (float(x[0]), float(x[1]))


# --------------------------------------------------------------------- check
def check():
    """Re-derive and compare. Drift says STALE so a chain leg pays for a rewrite."""
    if not os.path.exists(OUT_JSON):
        print("STALE face missing: %s" % OUT_JSON)
        return 3
    saved = _read_json(OUT_JSON) or {}
    # freshness anchor: the ledger can be rewritten by any paper run, and every
    # number here is a function of it. Younger face than ledger = stale.
    face_mt = _mtime(OUT_JSON) or 0
    newer = [f for f in sorted(os.listdir(PAPER_DIR))
             if f.endswith("_paper.json")
             and (_mtime(os.path.join(PAPER_DIR, f)) or 0) > face_mt + 1e-6]
    if newer:
        print("STALE FACE_BEHIND_LEDGER: %d ledger file(s) newer than the face (%s)"
              % (len(newer), ", ".join(newer[:3])))
        return 3

    fresh = run(write=False)
    bad = []
    if fresh.get("verdict") != saved.get("verdict"):
        bad.append("verdict: %s vs %s" % (saved.get("verdict"), fresh.get("verdict")))
    a = {r["trader"]: r for r in saved.get("traders") or []}
    b = {r["trader"]: r for r in fresh.get("traders") or []}
    if set(a) != set(b):
        bad.append("traders: %s vs %s" % (sorted(a), sorted(b)))
    for tid in sorted(set(a) & set(b)):
        for key in ("head_equity", "disk_equity", "shadow_equity", "enforce_equity"):
            x, y = a[tid].get(key), b[tid].get(key)
            if x is None or y is None:
                if x != y:
                    bad.append("%s %s: %s vs %s" % (tid, key, x, y))
            elif abs(float(x) - float(y)) > 1e-6:
                bad.append("%s %s: %.6f vs %.6f" % (tid, key, x, y))
        if a[tid].get("verdict") != b[tid].get("verdict"):
            bad.append("%s verdict: %s vs %s"
                       % (tid, a[tid].get("verdict"), b[tid].get("verdict")))
    if bad:
        print("CHECK FAILED:")
        for x in bad:
            print("  " + x)
        return 4
    print("CHECK OK verdict=%s restated=%d/%d attributed=%d cutoff=%s"
          % (fresh["verdict"], fresh["n_restated"], fresh["n_traders"],
             fresh["n_attributed"], fresh["evidence_cutoff"]))
    return 0


# ------------------------------------------------------------------ selftest
def selftest():
    """Offline legs: the classifier, the tolerances, the pairing directions."""
    fails = []

    def leg(name, cond):
        if not cond:
            fails.append(name)

    # L1-L3 mode_of reads the block, and an unknown block is not a mode
    leg("L1_mode_shadow", mode_of({"mode": "shadow"}) == "shadow")
    leg("L2_mode_legacy_enforce", mode_of({"v3_state_tail": {}}) == "enforce")
    leg("L3_mode_unknown", mode_of({}) == "unknown" and mode_of(None) == "unknown")

    # L4-L5 a blank is not a zero, and the cent is the ruler
    leg("L4_near_cent", near(979634.08, 979634.08) and near(979634.08, 979634.085)
        and not near(979634.08, 979634.09))
    leg("L5_blank_never_agrees", not near(None, 0.0) and not near(0.0, None))

    # L6 attributed: shadow==disk AND enforce==head
    rec = {"head_equity": 982830.47, "disk_equity": 979634.08, "restated": True,
           "shadow_matches_disk": True, "enforce_matches_head": True,
           "shadow_matches_head": False, "enforce_matches_disk": False,
           "no_positions": False}
    leg("L6_attributed", classify(rec) == ATTRIBUTED)

    # L7 inverted pairing is a face defect, never an attribution
    inv = dict(rec, shadow_matches_disk=False, enforce_matches_head=False,
               shadow_matches_head=True, enforce_matches_disk=True)
    leg("L7_inverted_is_not_mode", classify(inv) == NOT_MODE)

    # L8 a book that never moved cannot testify about the mode
    flat = dict(rec, restated=False, head_equity=979634.08, disk_equity=979634.08,
                no_positions=True)
    leg("L8_invisible_no_positions", classify(flat) == INVISIBLE)

    # L9 no ledger = unmeasured, not "clean"
    leg("L9_unmeasured", classify({"head_equity": None, "disk_equity": None})
        == VERDICT_UNMEASURED)

    # L10-L12 overall roll-up branches
    leg("L10_overall_all", overall([rec]) == VERDICT_ALL)
    leg("L11_overall_partial", overall([rec, inv]) == VERDICT_PARTIAL)
    leg("L12_overall_clean", overall([flat]) == VERDICT_CLEAN)

    # L13-L14 month_diff looks at the printed returns, not at bar counts
    m1 = {"months_detail": [{"month": "2026-10", "return": -0.0134},
                            {"month": "2026-11", "return": -0.0048}]}
    m2 = {"months_detail": [{"month": "2026-10", "return": -0.0167},
                            {"month": "2026-11", "return": -0.0048}]}
    leg("L13_month_moved", [x["month"] for x in month_diff(m1, m2)] == ["2026-10"])
    leg("L14_month_same", month_diff(m1, m1) == [])

    # L15-L16 trade_diff is by (date, symbol) and notices a re-priced fill
    ta = [{"date": "2026-10-15", "symbol": "159980", "price": 2.112, "qty": 87436.72}]
    tb = [{"date": "2026-10-15", "symbol": "159980", "price": 2.150, "qty": 87436.72}]
    leg("L15_trade_same", trade_diff(ta, ta) == [])
    leg("L16_trade_reprice", len(trade_diff(ta, tb)) == 1)

    # L17-L18 the halving signature: same open, half the size -- and a price
    # move at the same size must NOT be read as a resize.
    halves = [{"date": d, "symbol": s, "a": (p, q), "b": (p, q / 2.0)}
              for d, s, p, q in (("2026-11-10", "513500", 2.655, 70869.08),)]
    leg("L17_halving_signature", all(is_halving(r) for r in halves))
    leg("L18_price_move_is_not_halving",
        not is_halving({"a": (2.112, 100.0), "b": (2.150, 100.0)})
        and not is_halving({"a": (2.112, 100.0), "b": None}))

    if fails:
        print("SELFTEST FAIL: " + ", ".join(fails))
        return 1
    print("SELFTEST PASS 18/18")
    return 0


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "run"
    if arg == "--selftest":
        sys.exit(selftest())
    if arg == "--check":
        sys.exit(check())
    res = run()
    print("paper_guard_mode_drift: verdict=%s restated=%d/%d attributed=%d "
          "rewritten=%s -> %s"
          % (res["verdict"], res["n_restated"], res["n_traders"],
             res["n_attributed"], _cny(res["restated_total_cny"]), OUT_JSON))
    sys.exit(0 if res["verdict"] != VERDICT_UNMEASURED else 1)
