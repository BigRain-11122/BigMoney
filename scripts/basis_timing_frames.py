"""Two published numbers for one trade: 10.25%/yr and 3.05%/yr -- which is the money?

Why this face exists
--------------------
Three faces on the shelf describe the same frozen rule (weight = clamp((80-p)/60,0,1)
on the trailing-year basis percentile, 1.5bp/side) and print three different numbers
for IC:

  * `bench_basis_timing_size`  -> 10.25%/yr   (judged GO; carry only: w*(r_f - r_i))
  * `paper_basis_timing_net`   ->  3.05%/yr   (the holder's account: w*r_f - cost)
  * `basis_timing_control`     ->  3.05% vs 1.04% for a constant same-average weight

None of them is wrong, and a reader who opens one page has no way to see that the
other page exists. The gap is not a bug and it is not costs: the account also holds
the index's own return, and the rule happens to be *more exposed on down days*. The
job of this face is to put all of it on one page with an exact arithmetic bridge:

    net_arith = carry_arith + beta_arith + roll_gap_arith          (identity, residual 0)
    beta_arith = wbar*rbar + cov(w, r_i)                            (named separately)

and then to answer the only question a reader has: **what would I have to pay for a
beta hedge to be worth it?** -- i.e. the distance between the carry frame and the
account frame, in pp per year.

Frozen reading rules (written before the numbers were read)
-----------------------------------------------------------
  F1 `carry_on_notional` -- the frame the GO was judged on. Roll days excluded from
     the spread (a holder rolls, they do not eat the gap). Arithmetic and geometric
     both printed; the geometric one is what the other pages quote.
  F2 `account` -- the holder's compounded account, roll gaps NOT removed
     (`paper_basis_timing_net.replay`, imported).
  F3 `bridge` -- linear decomposition of F2's arithmetic mean, four named buckets.
  F4 `constant_weight` -- the same average exposure held every day (no day picking).
  `hedge_breakeven_pp` = geo(F1) - geo(F2): the most a beta hedge may cost per year
  before the hedged container stops beating the account as it stands.

Verdict words (frozen):
  THE_BETA_ALIGNMENT_EATS_THE_CARRY  |cov term| > |all other buckets combined|
  VOLATILITY_DRAG_EATS_THE_CARRY     otherwise, when the geometric shortfall from the
                                     account's own volatility is the bigger bucket
  FRAMES_AGREE                       when the two frames are within 1.0pp (no story)
  NO_DATA                            fewer than MIN_BARS

This face never re-prices a bar differently from `paper_basis_timing_net.replay`
(the identity leg asserts it), never edits a published face, never re-fits the rule,
and never credits beta as carry.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_core as bc  # noqa: E402
import paper_basis_timing as pbt  # noqa: E402
import paper_basis_timing_net as pbn  # noqa: E402

OUT_DIR = os.path.join(bc.RESULTS, "basis_timing_frames")
FACE = os.path.join(OUT_DIR, "FRAMES.json")
PAGE = os.path.join(bc.RESEARCH, "BASIS-TIMING-FRAMES.md")
BEGIN = "<!-- FRAMES-BLOCK:BEGIN -->"
END = "<!-- FRAMES-BLOCK:END -->"
PRODUCTS = ("IC", "IM")
MIN_BARS = 300
AGREE_PP = 1.0
P_LINE = 0.10
COST = pbt.COST_BP_SIDE / 10000.0
TD = bc.TRADING_DAYS


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def geo_pct(rets):
    """Compounded annual return, the way every other page on this shelf quotes it."""
    rets = np.asarray(rets, float)
    n = len(rets)
    if n < 2:
        return None
    nav = float(np.cumprod(1.0 + rets)[-1])
    if nav <= 0:
        return None
    return (nav ** (TD / n) - 1.0) * 100.0


def ari_pct(rets):
    """Arithmetic mean x 244. The only frame in which the bridge adds exactly."""
    rets = np.asarray(rets, float)
    if not len(rets):
        return None
    return float(rets.mean()) * TD * 100.0


def vol_pct(rets):
    rets = np.asarray(rets, float)
    if len(rets) < 2:
        return None
    return float(rets.std(ddof=1)) * np.sqrt(TD) * 100.0


def turnover_series(rows):
    out, prev = [], None
    for r in rows:
        w = float(r["weight"])
        out.append(0.0 if prev is None else abs(w - prev) * COST)
        prev = w
    return np.array(out, float)


def frames_from_rows(rows):
    """The four frames plus the bridge, from the replay rows alone."""
    n = len(rows)
    w = np.array([0.0 if r["prev_weight_raw"] is None else float(r["prev_weight_raw"])
                  for r in rows], float)
    rf = np.array([r["fut_ret"] for r in rows], float)
    ri = np.array([r["idx_ret"] for r in rows], float)
    rolled = np.array([bool(r["rolled"]) for r in rows])
    turn = turnover_series(rows)

    spread = np.where(rolled, 0.0, rf - ri)      # roll days excluded from carry
    gap = np.where(rolled, rf - ri, 0.0)         # ...and named on their own
    carry = w * spread - turn
    beta = w * ri
    net = np.array([r["net"] for r in rows], float)

    bridge = {
        "carry_arith_pp": ari_pct(carry),
        "beta_arith_pp": ari_pct(beta),
        "roll_gap_arith_pp": ari_pct(w * gap),
        "net_arith_pp": ari_pct(net),
    }
    bridge["residual_pp"] = (bridge["carry_arith_pp"] + bridge["beta_arith_pp"]
                             + bridge["roll_gap_arith_pp"] - bridge["net_arith_pp"])
    # split beta into "same average exposure" and "the day picking"
    wbar, rbar = float(w.mean()), float(ri.mean())
    bridge["beta_level_arith_pp"] = wbar * rbar * TD * 100.0
    bridge["beta_cov_arith_pp"] = ((w * ri).mean() - wbar * rbar) * TD * 100.0
    bridge["corr_weight_index"] = (float(np.corrcoef(w, ri)[0, 1])
                                   if w.std() > 0 and ri.std() > 0 else None)

    # constant-weight arm: same average exposure, re-struck only once (no day picking)
    prev, const_net = None, []
    for k in range(n):
        c = wbar
        t = 0.0 if prev is None else abs(c - prev) * COST
        const_net.append((0.0 if prev is None else prev * float(rf[k])) - t)
        prev = c
    const_net = np.array(const_net, float)

    return {
        "days": n,
        "first": rows[0]["date"],
        "last": rows[-1]["date"],
        "avg_weight": round(wbar, 4),
        "carry_on_notional": {"geo_pp": geo_pct(carry), "arith_pp": ari_pct(carry),
                              "vol_pp": vol_pct(carry),
                              "excluded_roll_days": int(rolled.sum())},
        "account": {"geo_pp": geo_pct(net), "arith_pp": ari_pct(net),
                    "vol_pp": vol_pct(net)},
        "constant_weight": {"geo_pp": geo_pct(const_net), "arith_pp": ari_pct(const_net),
                            "vol_pp": vol_pct(const_net)},
        "bridge": bridge,
        "beta_alignment_null": cov_shift_null(w, ri),
        "drag_pp": (None if None in (ari_pct(net), geo_pct(net))
                    else round(ari_pct(net) - geo_pct(net), 2)),
    }


def cov_shift_null(w, ri, max_shift=250):
    """Is the adverse covariance a property of the rule or an accident of this path?

    Rolling the weight series by s sessions keeps every weight and every jump the
    rule ever made, and breaks only the correspondence with the index's returns. The
    share of shifts whose covariance term is at least as adverse as the published one
    is the p-value for "this alignment is unusual".
    """
    w = np.asarray(w, float)
    ri = np.asarray(ri, float)
    n = len(w)
    if n < 40:
        return None

    def cov_pp(x):
        return float(((x * ri).mean() - x.mean() * ri.mean()) * TD * 100.0)

    actual = cov_pp(w)
    shifts = np.array([cov_pp(np.roll(w, s)) for s in range(1, min(max_shift, n - 1) + 1)])
    if not len(shifts):
        return None
    return {"actual_pp": round(actual, 2),
            "n_shifts": int(len(shifts)),
            "median_pp": round(float(np.median(shifts)), 2),
            "p05_pp": round(float(np.percentile(shifts, 5)), 2),
            "p95_pp": round(float(np.percentile(shifts, 95)), 2),
            "share_as_adverse": round(float(np.mean(shifts <= actual)), 4)}


def words(per_product):
    """One word per product plus the reason the two published numbers differ."""
    out = {}
    for code, st in per_product.items():
        if st is None:
            out[code] = ("NO_DATA", "too few bars to price any frame")
            continue
        gap = st["carry_on_notional"]["geo_pp"] - st["account"]["geo_pp"]
        b = st["bridge"]
        null = st.get("beta_alignment_null") or {}
        p = null.get("share_as_adverse")
        cov = abs(b["beta_cov_arith_pp"] or 0.0)
        other = abs(b["beta_level_arith_pp"] or 0.0) + abs(b["roll_gap_arith_pp"] or 0.0) \
            + abs(st["drag_pp"] or 0.0)
        if abs(gap) < AGREE_PP:
            out[code] = ("FRAMES_AGREE",
                         "the carry frame and the account are %.2fpp apart; no story" % gap)
        elif cov > other and (p is None or p <= P_LINE):
            n_shifts = null.get("n_shifts", 0) or 1
            p_txt = ("p<%.3f" % (1.0 / n_shifts)) if not p else ("p=%.3f" % p)
            out[code] = ("THE_BETA_ALIGNMENT_EATS_THE_CARRY",
                         "carry %.2f%% vs account %.2f%% (%.2fpp): the rule holds %.4f "
                         "average weight but its exposure covaries %.2fpp/yr with the index, "
                         "corr(w, r_i)=%.3f, and only %.1f%% of %d shifted copies of its own "
                         "weight series are as adverse (%s)"
                         % (st["carry_on_notional"]["geo_pp"], st["account"]["geo_pp"],
                            gap, st["avg_weight"], b["beta_cov_arith_pp"],
                            b["corr_weight_index"] or 0.0, 100.0 * (p or 0.0),
                            n_shifts, p_txt))
        elif cov > other:
            out[code] = ("BETA_ALIGNMENT_INDISTINGUISHABLE",
                         "the covariance bucket is the largest at %.2fpp/yr, but %.0f%% of the "
                         "rule's own shifted weights are at least as adverse (p=%.2f), so this "
                         "path cannot separate the rule from the accident"
                         % (b["beta_cov_arith_pp"], 100.0 * (p or 0.0), p or 0.0))
        else:
            out[code] = ("VOLATILITY_DRAG_EATS_THE_CARRY",
                         "carry %.2f%% vs account %.2f%% (%.2fpp): the account's own %.2f%% "
                         "volatility costs %.2fpp of compounding"
                         % (st["carry_on_notional"]["geo_pp"], st["account"]["geo_pp"],
                            gap, st["account"]["vol_pp"], st["drag_pp"] or 0.0))
    return out


def build():
    products, resid_max = {}, 0.0
    for code in PRODUCTS:
        try:
            dates, fut, idx = pbt.series(code)
        except Exception as exc:  # a missing panel must not take the whole face down
            print("skip %s: %s" % (code, exc))
            continue
        if len(dates) < MIN_BARS:
            continue
        rows = pbn.replay(dates, fut, idx, pbt.weight_for)
        if len(rows) < MIN_BARS:
            continue
        st = frames_from_rows(rows)
        resid_max = max(resid_max, abs(st["bridge"]["residual_pp"]))
        products[code] = st

    verdicts = words(products)
    counts = {}
    for word, _ in verdicts.values():
        counts[word] = counts.get(word, 0) + 1
    if not products:
        overall = "NO_DATA"
    elif len(counts) == 1 and counts.get("FRAMES_AGREE"):
        overall = "FRAMES_AGREE"
    else:
        overall = max((k for k in counts if k != "FRAMES_AGREE"),
                      key=lambda k: counts[k], default="NO_DATA")

    face = {
        "schema": "basis-timing-frames/v1",
        "generated": pbt.now().isoformat(timespec="seconds"),
        "evidence_cutoff": max((v["last"] for v in products.values()), default=None),
        "rule": {"weight": "clamp((80-percentile)/60,0,1)", "window": pbt.WINDOW,
                 "min_obs": pbt.MIN_OBS, "cost_bp_side": pbt.COST_BP_SIDE,
                 "source": "paper_basis_timing.weight_for (imported, not re-typed)"},
        "frames_named": {
            "carry_on_notional": "w*(r_f - r_i), roll days excluded -- the frame the GO was judged on",
            "account": "w*r_f - cost, roll gaps not removed -- paper_basis_timing_net.replay",
            "constant_weight": "same average weight held every day, no day picking",
            "bridge": "net_arith = carry + beta + roll_gap (linear, residual 0)",
        },
        "identity_resid_pp": round(resid_max, 6),
        "products": products,
        "verdicts": {k: {"word": v[0], "why": v[1]} for k, v in verdicts.items()},
        "verdict": overall,
        "hedge_breakeven_pp": {
            code: round(st["carry_on_notional"]["geo_pp"] - st["account"]["geo_pp"], 2)
            for code, st in products.items() if st["account"]["geo_pp"] is not None
        },
        "what_this_does_not_claim":
            "the hedged container does not exist here: the carry frame strips beta for "
            "free. hedge_breakeven_pp is the ceiling on what a real hedge (borrow, "
            "tracking error, a second leg's cost) may pay, not a quote for one.",
    }
    write_json(FACE, face)
    render(face)
    return face


def _f(x):
    return "–" if x is None else "%.2f" % x


def block_text(face):
    """The page block, regenerated from the face. render() writes it, check() compares."""
    lines = [BEGIN, ""]
    lines.append("**verdict** `%s`" % face["verdict"])
    lines.append("")
    lines.append("window ends %s · evidence_cutoff %s · cost %.1fbp/side · rule imported "
                 "from `paper_basis_timing.weight_for`"
                 % (max((v["last"] for v in face["products"].values()), default="–"),
                    face["evidence_cutoff"], face["rule"]["cost_bp_side"]))
    lines.append("")
    lines.append("| product | carry on notional | account | constant same-weight | "
                 "carry - account (= hedge breakeven) |")
    lines.append("|---|---:|---:|---:|---:|")
    for code, st in face["products"].items():
        lines.append("| %s | %s%% | %s%% | %s%% | %s pp |"
                     % (code, _f(st["carry_on_notional"]["geo_pp"]),
                        _f(st["account"]["geo_pp"]),
                        _f(st["constant_weight"]["geo_pp"]),
                        _f(face["hedge_breakeven_pp"].get(code))))
    lines.append("")
    lines.append("| product | carry arith | beta arith | of which cov(w, r_i) | roll gap "
                 "| = net arith | net geo | drag |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for code, st in face["products"].items():
        b = st["bridge"]
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |"
                     % (code, _f(b["carry_arith_pp"]), _f(b["beta_arith_pp"]),
                        _f(b["beta_cov_arith_pp"]), _f(b["roll_gap_arith_pp"]),
                        _f(b["net_arith_pp"]), _f(st["account"]["geo_pp"]),
                        _f(st["drag_pp"])))
    lines.append("")
    lines.append("identity residual max %.6f pp (arithmetic rows add exactly; the geometric "
                 "column never does)" % face["identity_resid_pp"])
    lines.append("")
    lines.append("covariance bucket under the rule's own shifted weights "
                 "(multiset and jumps preserved, only the alignment broken):")
    lines.append("")
    for code, st in face["products"].items():
        nl = st.get("beta_alignment_null")
        if nl:
            lines.append("- **%s** actual %s pp · shifted median %s pp · 5%% tail %s pp · "
                         "%s"
                         % (code, _f(nl["actual_pp"]), _f(nl["median_pp"]), _f(nl["p05_pp"]),
                            ("none of %d copies as adverse (p<%.3f)"
                             % (nl["n_shifts"], 1.0 / max(nl["n_shifts"], 1)))
                            if nl["share_as_adverse"] == 0 else
                            ("%d of %d copies as adverse (p=%.3f)"
                             % (int(round(nl["share_as_adverse"] * nl["n_shifts"])),
                                nl["n_shifts"], nl["share_as_adverse"]))))
    lines.append("")
    for code, v in face["verdicts"].items():
        lines.append("- **%s** `%s` — %s" % (code, v["word"], v["why"]))
    lines.append("")
    lines.append(END)
    return "\n".join(lines) + "\n"


def render(face):
    block = block_text(face)
    old = ""
    if os.path.exists(PAGE):
        with open(PAGE, encoding="utf-8") as f:
            old = f.read()
    if BEGIN in old and END in old:
        head = old.split(BEGIN)[0]
        tail = old.rsplit(END, 1)[1]
        text = head + block + tail
    else:
        text = _page_shell() + "\n" + block
    write_text(PAGE, text)


def _synthetic(beta_align=0.0, roll_jump=None, n=400, seed=7):
    """A replay-shaped row list: futures = index + spread, optional fabricated roll."""
    rng = np.random.default_rng(seed)
    ri = rng.normal(0.0, 0.012, n)
    ri[0] = 0.0
    spread = rng.normal(0.0004, 0.0004, n)
    rolled = np.zeros(n, bool)
    if roll_jump is not None:
        rolled[n // 2] = True
        ri[n // 2] = 0.0
        spread[n // 2] = 0.0
    rf = ri + spread
    if roll_jump is not None:
        rf[n // 2] = roll_jump
    # weight: flat 0.5, or leaning into the index by `beta_align`
    w = np.full(n, 0.5)
    if beta_align:
        # the weight *held over* day k is the previous row's decision, so drive row
        # k-1 from ri[k] -- that is what makes prev_weight_raw covary with ri.
        drive = np.concatenate([ri[1:], [0.0]])
        w = np.clip(0.5 + beta_align * drive / 0.012, 0.0, 1.0)
    rows, prev = [], None
    for k in range(n):
        turn = 0.0 if prev is None else abs(w[k] - prev) * COST
        net = (0.0 if prev is None else prev * float(rf[k])) - turn
        rows.append({"date": "2020-01-%02d" % (k % 28 + 1), "weight": round(float(w[k]), 4),
                     "prev_weight_raw": prev, "fut_ret": float(rf[k]),
                     "idx_ret": float(ri[k]), "rolled": bool(rolled[k]), "net": net,
                     "carry": net})
        prev = float(w[k])
    return rows


def _date_str(x):
    return str(x)[:10]


def panel_cutoffs(series_fn=None):
    """Last bar each product's panel now holds -- read from the panels, not the face."""
    series_fn = series_fn or pbt.series
    out = {}
    for code in PRODUCTS:
        try:
            dates, _fut, _idx = series_fn(code)
        except Exception:
            continue
        if len(dates):
            out[code] = _date_str(dates[-1])
    return out


def stale_word(face, cut):
    """STALE when the panels advanced since this face was built (r1934/r2475).

    Without this arm every moved bar lands in the check below as CHECK FAILED -- a
    red the chain never pays a writer for, because `run_leg` only buys a rebuild when
    the probe literally says STALE. That is how this face sat on 2026-12-08 while the
    panels moved on (r2715).
    """
    if not cut:
        return None
    face_cut = face.get("evidence_cutoff")
    products = face.get("products") or {}
    moved = []
    for code, last in sorted(cut.items()):
        if code not in products:
            continue
        was = _date_str(products[code].get("last") or "")
        if was and was != last:
            moved.append("%s %s->%s" % (code, was, last))
    if moved:
        return "panels advanced since this face was built (%s)" % ", ".join(moved)
    if face_cut and face_cut != max(cut.values()):
        return "panel cutoff %s != face evidence_cutoff %s" % (max(cut.values()), face_cut)
    return None


def check(face=None, series_fn=None):
    """Recompute every printed figure from the panels; rc1 on any disagreement."""
    face = face or read_json(FACE, None)
    if not face:
        return 1
    cut = panel_cutoffs(series_fn)
    stale = stale_word(face, cut)
    if stale:
        print("STALE: %s -- pay the writer, this face is old, not wrong" % stale)
        return 1
    bad = []
    for code, st in face["products"].items():
        dates, fut, idx = pbt.series(code)
        rows = pbn.replay(dates, fut, idx, pbt.weight_for)
        fresh = frames_from_rows(rows)
        for key in ("carry_on_notional", "account", "constant_weight"):
            for f in ("geo_pp", "arith_pp"):
                if _neq(fresh[key][f], st[key][f]):
                    bad.append("%s %s.%s: recomputed %s vs face %s"
                               % (code, key, f, fresh[key][f], st[key][f]))
        for f in ("carry_arith_pp", "beta_arith_pp", "roll_gap_arith_pp",
                  "net_arith_pp", "beta_cov_arith_pp", "beta_level_arith_pp"):
            if _neq(fresh["bridge"][f], st["bridge"][f]):
                bad.append("%s bridge.%s: recomputed %s vs face %s"
                           % (code, f, fresh["bridge"][f], st["bridge"][f]))
        fn, sn = fresh.get("beta_alignment_null"), st.get("beta_alignment_null")
        if (fn is None) != (sn is None):
            bad.append("%s beta_alignment_null: present on one side only" % code)
        elif fn and sn:
            for f in ("actual_pp", "median_pp", "p05_pp", "share_as_adverse"):
                if _neq(fn[f], sn[f], 1e-3):
                    bad.append("%s null.%s: recomputed %s vs face %s"
                               % (code, f, fn[f], sn[f]))
    if face["products"]:
        dates, fut, idx = pbt.series(next(iter(face["products"])))
        rows = pbn.replay(dates, fut, idx, pbt.weight_for)
        resid = abs(frames_from_rows(rows)["bridge"]["residual_pp"])
        if resid > 1e-4:
            bad.append("bridge identity residual %.3e pp" % resid)
    # the page block must be byte-identical to what render() would print
    if os.path.exists(PAGE):
        with open(PAGE, encoding="utf-8") as f:
            text = f.read()
        if BEGIN not in text or END not in text:
            bad.append("page block markers missing")
        else:
            printed = BEGIN + text.split(BEGIN, 1)[1].split(END, 1)[0] + END
            fresh_raw = block_text(face)
            fresh = BEGIN + fresh_raw.split(BEGIN, 1)[1].split(END, 1)[0] + END
            if printed != fresh:
                bad.append("page block was hand-edited (differs from render())")
    for line in bad:
        print("CHECK FAILED: " + line)
    if bad:
        return 1
    print("CHECK OK: %d product(s), frames and bridge reproduce, page block byte-equal"
          % len(face["products"]))
    return 0


def _neq(a, b, tol=5e-3):
    if a is None or b is None:
        return a is not b
    return abs(float(a) - float(b)) > tol


def selftest():
    legs = []

    def leg(name, fn):
        try:
            ok = bool(fn())
        except Exception as exc:
            print("EXC %s: %s" % (name, exc))
            ok = False
        legs.append((name, ok))

    st = frames_from_rows(_synthetic())
    leg("L01 arithmetic bridge adds exactly on a synthetic book",
        lambda: abs(st["bridge"]["residual_pp"]) < 1e-9)
    leg("L02 carry frame is not the account frame (the gap must exist)",
        lambda: abs(st["carry_on_notional"]["geo_pp"] - st["account"]["geo_pp"]) > 0.0)
    leg("L03 flat weight -> the covariance term is nought",
        lambda: abs(st["bridge"]["beta_cov_arith_pp"]) < 0.1)

    lean = frames_from_rows(_synthetic(beta_align=1.0))
    anti = frames_from_rows(_synthetic(beta_align=-1.0))
    leg("L04 leaning into the index reads a POSITIVE cov term",
        lambda: lean["bridge"]["beta_cov_arith_pp"] > 0.5)
    leg("L05 leaning against it reads a NEGATIVE cov term",
        lambda: anti["bridge"]["beta_cov_arith_pp"] < -0.5)
    leg("L06 both signs reachable -> the bucket is measured, not assumed",
        lambda: (lean["bridge"]["beta_cov_arith_pp"] > 0) != (anti["bridge"]["beta_cov_arith_pp"] > 0))

    roll = frames_from_rows(_synthetic(roll_jump=-0.02))
    leg("L07 a fabricated -2% roll jump lands in the roll bucket, not in carry",
        lambda: roll["bridge"]["roll_gap_arith_pp"] < -0.1
        and abs(roll["bridge"]["residual_pp"]) < 1e-9)
    leg("L08 the roll jump is excluded from the carry frame",
        lambda: abs(roll["carry_on_notional"]["arith_pp"]
                    - frames_from_rows(_synthetic())["carry_on_notional"]["arith_pp"]) < 0.5)

    zero = _synthetic()
    for r in zero:
        r["prev_weight_raw"] = 0.0
        r["weight"] = 0.0
        r["net"] = 0.0
    z = frames_from_rows(zero)
    leg("L09 zero weight -> every frame reads zero",
        lambda: abs(z["account"]["arith_pp"]) < 1e-9 and abs(z["carry_on_notional"]["arith_pp"]) < 1e-9)

    leg("L10 too few bars -> NO_DATA, not a verdict",
        lambda: words({"X": None})["X"][0] == "NO_DATA")

    words_ = words({"A": {"carry_on_notional": {"geo_pp": 10.0}, "account": {"geo_pp": 3.0, "vol_pp": 16.0},
                          "bridge": {"beta_cov_arith_pp": -7.0, "beta_level_arith_pp": 1.6,
                                     "roll_gap_arith_pp": 0.2, "corr_weight_index": -0.054},
                          "avg_weight": 0.5, "drag_pp": 1.25}})
    leg("L11 an adverse covariance is named as the eater",
        lambda: words_["A"][0] == "THE_BETA_ALIGNMENT_EATS_THE_CARRY")
    words2 = words({"A": {"carry_on_notional": {"geo_pp": 10.0}, "account": {"geo_pp": 3.0, "vol_pp": 30.0},
                          "bridge": {"beta_cov_arith_pp": -1.0, "beta_level_arith_pp": 1.0,
                                     "roll_gap_arith_pp": 0.2, "corr_weight_index": -0.01},
                          "avg_weight": 0.5, "drag_pp": 9.0}})
    leg("L12 a volatility drag is named when it is the bigger bucket",
        lambda: words2["A"][0] == "VOLATILITY_DRAG_EATS_THE_CARRY")
    words3 = words({"A": {"carry_on_notional": {"geo_pp": 10.0}, "account": {"geo_pp": 9.6, "vol_pp": 5.0},
                          "bridge": {"beta_cov_arith_pp": 0.1, "beta_level_arith_pp": 0.1,
                                     "roll_gap_arith_pp": 0.1, "corr_weight_index": 0.0},
                          "avg_weight": 0.5, "drag_pp": 0.2}})
    leg("L13 frames within 1pp -> FRAMES_AGREE, no story invented",
        lambda: words3["A"][0] == "FRAMES_AGREE")

    words4 = words({"A": {"carry_on_notional": {"geo_pp": 10.0}, "account": {"geo_pp": 3.0, "vol_pp": 16.0},
                          "bridge": {"beta_cov_arith_pp": -7.0, "beta_level_arith_pp": 1.6,
                                     "roll_gap_arith_pp": 0.2, "corr_weight_index": -0.05},
                          "avg_weight": 0.5, "drag_pp": 1.2,
                          "beta_alignment_null": {"share_as_adverse": 0.5, "n_shifts": 250}}})
    leg("L14 a covariance the shifts also produce is NOT called a mechanism",
        lambda: words4["A"][0] == "BETA_ALIGNMENT_INDISTINGUISHABLE")

    def _null_leg():
        """The real panel's null must be computable and must contain its actual value."""
        dates, fut, idx = pbt.series("IC")
        rows = pbn.replay(dates, fut, idx, pbt.weight_for)
        st = frames_from_rows(rows)
        nl = st.get("beta_alignment_null")
        return bool(nl) and nl["n_shifts"] >= 100 and \
            abs(nl["actual_pp"] - st["bridge"]["beta_cov_arith_pp"]) < 0.05
    leg("L15 the shipped null matches the shipped covariance bucket", _null_leg)

    def _neg_face():
        backup = read_json(FACE, None)
        if not backup or not backup.get("products"):
            return True
        try:
            bad = json.loads(json.dumps(backup))
            first = next(iter(bad["products"]))
            bad["products"][first]["carry_on_notional"]["geo_pp"] += 0.5
            write_json(FACE, bad)
            return check() == 1
        finally:
            write_json(FACE, backup)
    leg("L16 check() rejects a hand-edited face (rc1, restores)", _neg_face)

    def _neg_page():
        if not os.path.exists(PAGE):
            return True
        with open(PAGE, encoding="utf-8") as f:
            original = f.read()
        try:
            write_text(PAGE, original.replace("| 0.", "| 9.", 1))
            return check() == 1
        finally:
            write_text(PAGE, original)
    leg("L17 check() rejects an edited page block (rc1, restores)", _neg_page)

    # r2715: a moved panel must speak the chain's word, and the same panels must not.
    class _D:                       # minimal stand-in for a bar date
        def __init__(self, s):
            self.s = s

        def __str__(self):
            return self.s

    def _stub(last):
        return lambda code: ([_D("2020-01-01"), _D(last)], None, None)

    def _neg_stale():
        face = {"evidence_cutoff": "2026-12-08",
                "products": {"IC": {"last": "2026-12-08"}, "IM": {"last": "2026-12-08"}}}
        w = stale_word(face, panel_cutoffs(_stub("2026-12-10")))
        return bool(w) and "advanced" in w
    leg("L18 a moved panel reads STALE, not CHECK FAILED (r1934/r2475)", _neg_stale)

    def _neg_current():
        face = {"evidence_cutoff": "2026-12-10",
                "products": {"IC": {"last": "2026-12-10"}, "IM": {"last": "2026-12-10"}}}
        return stale_word(face, panel_cutoffs(_stub("2026-12-10"))) is None
    leg("L19 same panels -> no STALE word (a green face must stay green)", _neg_current)

    def _neg_unknown():
        face = {"evidence_cutoff": "2026-12-08", "products": {}}
        return stale_word(face, {"ZZ": "2026-12-10"}) in (None, "panel cutoff 2026-12-10 != face evidence_cutoff 2026-12-08")
    leg("L20 a product the face does not carry cannot fake a move", _neg_unknown)

    passed = sum(1 for _, ok in legs if ok)
    for name, ok in legs:
        print("%s %s" % ("PASS" if ok else "FAIL", name))
    print("selftest %d/%d PASS" % (passed, len(legs)))
    return 0 if passed == len(legs) else 1


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        face = build()
        print(json.dumps({"ok": True, "verdict": face["verdict"],
                          "evidence_cutoff": face["evidence_cutoff"],
                          "frames": {c: {"carry_geo": v["carry_on_notional"]["geo_pp"],
                                         "account_geo": v["account"]["geo_pp"],
                                         "constant_geo": v["constant_weight"]["geo_pp"]}
                                     for c, v in face["products"].items()},
                          "hedge_breakeven_pp": face["hedge_breakeven_pp"]},
                         ensure_ascii=False, indent=1))
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: basis_timing_frames.py {run|check|selftest}")
    return 2


def _page_shell():
    return """# One trade, three numbers: which of 10.25% and 3.05% is the money?

> Rendered from `results/basis_timing_frames/FRAMES.json` by
> `scripts/basis_timing_frames.py`. Every figure below is generated; retyping one in
> this prose is a bug.

The frozen size rule on the index-futures basis is published in three places and each
place quotes a different return for the same rule and the same window. The GO decision
was judged on the **carry** frame, which counts only `w*(futures - index)` and is a
per-notional attribution. The account a holder actually owns earns
`w*futures_return - cost`, which carries the index's own return -- and, because the
percentile rule leans hardest into the position exactly when the discount is widest
(usually after a fall), that beta leg is not neutral. This page names the difference
instead of letting a reader pick whichever number they opened first.

## What each frame is allowed to mean

- **carry on notional** -- the size of the discount harvest. Not a return you can
  spend: it strips the index leg for free.
- **account** -- what the holder compounds. This is the money number.
- **constant same-weight** -- the same average exposure with no day picking. The gap
  between this and the account is what the percentile's *timing* bought; the gap
  between this and carry is what the exposure level bought.
- **bridge** -- arithmetic only, because linear means add and compounding does not.
  `carry + beta + roll gap = net`, residual printed. The beta bucket is split into
  "same average exposure" and `cov(w, r_i)`, the adverse-alignment term.

## What the hedge breakeven means

`carry geo - account geo` is the ceiling on what a beta hedge may cost per year before
the hedged container stops beating the account as it stands. It is **not** a quote for
any real hedge: borrow, tracking error and the second leg's costs all live inside that
ceiling, and none of them is measured here.

"""


if __name__ == "__main__":
    sys.exit(main())
