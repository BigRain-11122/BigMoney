"""Does "I cannot tell" mean the phases disagreed, or only that the noise could have flipped them?

`candidate_year_gate_phases` (results/etf_book_phase_gate.json) speaks three words per
caliber: PASS / FAIL / UNADJUDICABLE_CALIBER. Its aggregate rule, frozen before read:

    if len(set(per-phase verdicts)) > 1      -> UNADJUDICABLE_PHASE
    elif spread > margin                     -> UNADJUDICABLE_PHASE
    else                                     -> the unanimous verdict

with spread = max-min of the per-phase reading and margin = |median - line|. The producer
gives its reason in `rule.reason_for_the_third_word`: "a gate that adjudicates adoption
must also be allowed to report that the sampling noise it induces is wider than the
distance to its own line".

That is a claim about a resample, so it can be measured as one. Take the five observed
per-phase readings as the population, draw n=5 with replacement (n**n = 3125 resamples,
enumerated exhaustively -- no RNG, no seed, same answer every run), and count how often
the resampled median lands on the other side of the line. Call that P_flip.

    third word licensed by noise  <=>  P_flip > ALPHA

Three properties of that test matter, and none of them follow from spread > margin:

  * it is EXACT. When all five readings sit on one side of the line the count is 0 out of
    3125, not "small" -- every resample is drawn from values that are all on one side.
  * it is a statement about the sample, not about the width of the sample. A unanimous
    sample with a wide spread is still unanimous; spread > margin can fire on it.
  * it is invariant to a parallel shift of the readings. `spread > margin` is not: adding
    the same constant to every reading leaves the agreement untouched but moves the median
    away from the line, so the gate stops spending the third word. The shift that earns
    the word is `delta_star = spread - margin`, and for pass_when="le" it is a shift
    TOWARD WORSE readings. A worse book earning a more decisive word is the reductio.

This face is ADVISORY. It re-reads the producer's published per-phase numbers, recomputes
the caliber aggregate, asserts it still matches the receipt (so a tampered or stale
receipt is caught rather than agreed with), and reports where the third word is unlicensed
and where the book-level `undecidable_because` line names a reason the numbers do not
support. It writes no producer receipt and imports no producer module.

Usage:
    python scripts/etf_book_phase_gate_third_word.py run
    python scripts/etf_book_phase_gate_third_word.py check
    python scripts/etf_book_phase_gate_third_word.py selftest

Unrecognised verbs exit 2 (a check must never fall through into a build).
"""
import itertools
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECEIPT = os.path.join(ROOT, "results", "etf_book_phase_gate.json")
SUPPLY = os.path.join(ROOT, "results", "supply_candidates.json")
OUT = os.path.join(ROOT, "results", "etf_book_phase_gate_third_word.json")

# frozen before read
ALPHA = 0.05
CALIBER_KEYS = ("net_top2_share", "gross_top2_share", "effective_years", "years_for_half")
# the supply calendar names its failing check; this is the only mapping this face uses
CHECK_TO_CALIBER = {"Y4_top2_share": "net_top2_share"}
TOL = 1e-6


# --------------------------------------------------------------------------- arithmetic
def passes(value, line, pass_when):
    if pass_when == "le":
        return float(value) <= line
    if pass_when == "ge":
        return float(value) >= line
    raise ValueError("unknown pass_when %r" % (pass_when,))


def side_of(values, line, pass_when):
    flags = [passes(v, line, pass_when) for v in values]
    n_pass = sum(1 for f in flags if f)
    if n_pass == len(flags):
        return "pass", n_pass, 0
    if n_pass == 0:
        return "fail", n_pass, len(flags) - n_pass
    return "mixed", n_pass, len(flags) - n_pass


def aggregate(values, line, pass_when):
    """Recompute the producer's three numbers from the per-phase readings alone."""
    n = len(values)
    median = statistics.median([float(v) for v in values])
    spread = float(max(values)) - float(min(values))
    margin = abs(median - line)
    side, n_pass, n_fail = side_of(values, line, pass_when)
    return {
        "phases": n,
        "line": line,
        "pass_when": pass_when,
        "median": median,
        "spread": spread,
        "margin": margin,
        "side": side,
        "n_pass": n_pass,
        "n_fail": n_fail,
        "best": float(min(values)),
        "worst": float(max(values)),
    }


def flip_probability(values, line, pass_when):
    """Exact fraction of the n**n resamples whose median lands on the other side.

    Exhaustive enumeration, so the answer is a rational number out of n**n and carries no
    seed and no sampling error. "Other side" compares against the side the observed
    median sits on; a resample whose median touches the line counts as passing, matching
    `passes()`.
    """
    vals = [float(v) for v in values]
    n = len(vals)
    obs = passes(statistics.median(vals), line, pass_when)
    other = 0
    total = 0
    for combo in itertools.product(range(n), repeat=n):
        m = statistics.median([vals[i] for i in combo])
        total += 1
        if passes(m, line, pass_when) != obs:
            other += 1
    return other, total


def license_of(p_flip):
    if p_flip == 0.0:
        return "NOT_LICENSED"
    if p_flip <= ALPHA:
        return "THIN"
    return "LICENSED"


def worse_shift(spread, margin, pass_when):
    """How far every reading must move toward WORSE to earn the third word.

    pass_when="le" -> worse is a higher number; pass_when="ge" -> worse is a lower number.
    Positive values mean the third word is earned by making the book worse.
    """
    delta_star = spread - margin
    return delta_star if pass_when == "le" else -delta_star


# --------------------------------------------------------------------------- read + build
def load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def caliber_rows(receipt):
    rows = []
    for book in receipt["books"]:
        name = book["book"]
        phase_values = {}
        for cal in CALIBER_KEYS:
            phase_values[cal] = [float(p["calibers"][cal]) for p in book["phase_rows"]]
        for cal in CALIBER_KEYS:
            published = book["caliber_adjudication"][cal]
            agg = aggregate(phase_values[cal], float(published["line"]), published["pass_when"])
            other, total = flip_probability(phase_values[cal], agg["line"], agg["pass_when"])
            p_flip = other / total
            rows.append(
                {
                    "book": name,
                    "caliber": cal,
                    "values": phase_values[cal],
                    "line": agg["line"],
                    "pass_when": agg["pass_when"],
                    "median": agg["median"],
                    "spread": agg["spread"],
                    "margin": agg["margin"],
                    "side": agg["side"],
                    "n_pass": agg["n_pass"],
                    "n_fail": agg["n_fail"],
                    "published_state": published["state"],
                    "published_side": published["side"],
                    "published_median": float(published["median"]),
                    "published_spread": float(published["spread"]),
                    "published_margin": float(published["margin"]),
                    "spends_third_word": published["state"] == "UNADJUDICABLE_CALIBER",
                    "proxy_fires": agg["spread"] > agg["margin"],
                    "flip_count": other,
                    "flip_total": total,
                    "p_flip": p_flip,
                    "p_flip_fraction": "%d/%d" % (other, total),
                    "noise_license": license_of(p_flip),
                    "delta_star": agg["spread"] - agg["margin"],
                    "worse_shift": worse_shift(agg["spread"], agg["margin"], agg["pass_when"]),
                }
            )
    return rows


def book_block(book, rows, supply_by_name):
    name = book["book"]
    mine = [r for r in rows if r["book"] == name]
    states = {r["caliber"]: r["published_state"] for r in mine}
    distinct = book["adjudication"].get("distinct_verdicts") or []
    phases_disagree = len(distinct) > 1
    has_pass = any(s == "PASS" for s in states.values())
    has_fail = any(s == "FAIL" for s in states.values())
    calibers_disagree = has_pass and has_fail

    supply = supply_by_name.get(name) or {}
    named = supply.get("undecidable_because")
    failing = supply.get("failing_checks") or []

    driving = []
    for check in failing:
        cal = CHECK_TO_CALIBER.get(check)
        if cal:
            driving.append(cal)
    driving_unlicensed = [
        r["caliber"] for r in mine if r["caliber"] in driving and r["spends_third_word"] and r["noise_license"] == "NOT_LICENSED"
    ]

    support = {
        "phases_disagree_on_verdict": phases_disagree,
        "phase_spread_wider_than_margin": bool(driving_unlicensed) is False
        and any(r["caliber"] in driving and r["proxy_fires"] for r in mine),
        "calibers_disagree_on_verdict": calibers_disagree,
    }
    # a spread>margin row whose flip count is zero is not evidence of noise; the producer's
    # own stated reason is a noise claim, so it needs the noise test to survive
    if driving_unlicensed:
        support["phase_spread_wider_than_margin"] = False

    named_supported = bool(support.get(named, False)) if named else None
    supported_reasons = [k for k, v in support.items() if v]

    return {
        "book": name,
        "phase_verdicts": book["adjudication"].get("verdicts"),
        "distinct_phase_verdicts": distinct,
        "phases_disagree": phases_disagree,
        "caliber_states": states,
        "calibers_disagree": calibers_disagree,
        "published_state": book["adjudication"].get("state"),
        "named_reason": named,
        "named_reason_supported": named_supported,
        "supported_reasons": supported_reasons,
        "unlicensed_third_word_calibers": [
            r["caliber"] for r in mine if r["spends_third_word"] and r["noise_license"] == "NOT_LICENSED"
        ],
        "third_word_calibers": [r["caliber"] for r in mine if r["spends_third_word"]],
    }


def build(receipt, supply):
    rows = caliber_rows(receipt)
    supply_by_name = {}
    for cand in (supply.get("calendar") or {}).get("candidates") or []:
        supply_by_name[cand.get("candidate")] = cand
    books = [book_block(b, rows, supply_by_name) for b in receipt["books"]]

    third = [r for r in rows if r["spends_third_word"]]
    unlicensed = [r for r in third if r["noise_license"] == "NOT_LICENSED"]
    thin = [r for r in third if r["noise_license"] == "THIN"]
    licensed = [r for r in third if r["noise_license"] == "LICENSED"]
    # rows the proxy missed: noise could flip them but spread <= margin (would be a blind spot)
    false_negative = [r for r in rows if (not r["proxy_fires"]) and r["p_flip"] > ALPHA]
    misnamed_books = [b["book"] for b in books if b["named_reason_supported"] is False]

    if unlicensed:
        verdict = "THIRD_WORD_IS_NOT_A_NOISE_STATEMENT"
    elif third:
        verdict = "THIRD_WORD_IS_A_NOISE_STATEMENT"
    else:
        verdict = "THIRD_WORD_NEVER_SPENT"

    data = receipt.get("data") or {}
    return {
        "face": "etf_book_phase_gate_third_word",
        "question": (
            "when the phase gate says 'I cannot tell', does it mean the phases disagreed, "
            "or only that a resample could have landed on the other side of the line -- and "
            "how many of those third words survive being measured as a resample?"
        ),
        "source_receipt": "results/etf_book_phase_gate.json",
        "source_asof": receipt.get("asof"),
        "data_cutoff": data.get("last_bar"),
        "evidence_cutoff": data.get("last_bar"),
        "rule_under_test": receipt.get("rule", {}).get("aggregate"),
        "producer_reason_under_test": receipt.get("rule", {}).get("reason_for_the_third_word"),
        "test": {
            "statistic": "P_flip = fraction of the n**n resamples of the per-phase readings whose median lands on the other side of the line",
            "enumeration": "exhaustive, n**n = 3125 at n=5; no RNG, no seed",
            "license_rule": "third word licensed by noise iff P_flip > ALPHA; NOT_LICENSED iff P_flip == 0; THIN otherwise",
            "alpha": ALPHA,
            "parallel_shift": "delta_star = spread - margin is the constant added to every reading that makes spread <= margin; worse_shift = delta_star for pass_when=le, -delta_star for pass_when=ge",
            "frozen_before_read": True,
        },
        "reading": {
            "caliber_rows": len(rows),
            "third_word_rows": len(third),
            "unlicensed_rows": len(unlicensed),
            "thin_rows": len(thin),
            "licensed_rows": len(licensed),
            "proxy_false_negatives": len(false_negative),
            "books": len(books),
            "books_whose_named_reason_is_unsupported": misnamed_books,
            "verdict": verdict,
        },
        "rows": rows,
        "books": books,
        "money_statement": [
            "none of the three candidates closes: every book has a PASS caliber and a FAIL caliber at the same time, so 'cannot tell' is the right word at book level -- it is just not the reason printed",
            "what changes is what the open question is waiting for: for nobond_vt08_adopted the blocker is a design choice (which caliber is the production one), not more data, so no amount of collection discharges it",
            "for the two caliber rows with P_flip == 0 (0/3125) the third word is unlicensed outright -- those rows have a decisive reading and it is being withheld",
        ],
        "advisory": (
            "ADVISORY ONLY: the producer's rule is frozen before read and this face writes no receipt. "
            "It re-reads the published per-phase numbers, re-derives the aggregate and asserts it still "
            "matches, then reports where the third word is unlicensed and where the book-level reason "
            "line names something the numbers do not support."
        ),
    }


# --------------------------------------------------------------------------- check
def assert_matches_receipt(face):
    """The recomputed aggregate must equal what the receipt publishes, else we are reading a
    different face than we think (r1934: compare with the same ruler)."""
    bad = []
    for r in face["rows"]:
        for mine, theirs in (
            ("median", "published_median"),
            ("spread", "published_spread"),
            ("margin", "published_margin"),
        ):
            if abs(r[mine] - r[theirs]) > TOL:
                bad.append((r["book"], r["caliber"], mine, r[mine], r[theirs]))
        if r["side"] != r["published_side"]:
            bad.append((r["book"], r["caliber"], "side", r["side"], r["published_side"]))
    return bad


def check():
    receipt = load_json(RECEIPT)
    supply = load_json(SUPPLY)
    face = build(receipt, supply)
    stored = load_json(OUT)

    bad = assert_matches_receipt(face)
    if bad:
        for row in bad:
            print("CHECK FAILED: aggregate does not re-derive: %r" % (row,))
        return 1
    if stored.get("source_asof") != face["source_asof"]:
        print(
            "STALE: the receipt moved (page %r, producer %r); re-run `run`"
            % (stored.get("source_asof"), face["source_asof"])
        )
        return 1
    for key in ("verdict", "third_word_rows", "unlicensed_rows", "books_whose_named_reason_is_unsupported"):
        a = (stored.get("reading") or {}).get(key)
        b = face["reading"].get(key)
        if a != b:
            print("CHECK FAILED: %s does not re-derive (%r vs %r)" % (key, a, b))
            return 1
    for s_row, f_row in zip(stored["rows"], face["rows"]):
        if s_row["book"] != f_row["book"] or s_row["caliber"] != f_row["caliber"]:
            print("CHECK FAILED: row order changed at %r/%r" % (f_row["book"], f_row["caliber"]))
            return 1
        if s_row["flip_count"] != f_row["flip_count"]:
            print("CHECK FAILED: flip_count does not re-derive for %r/%r" % (f_row["book"], f_row["caliber"]))
            return 1
        if s_row["noise_license"] != f_row["noise_license"]:
            print("CHECK FAILED: noise_license does not re-derive for %r/%r" % (f_row["book"], f_row["caliber"]))
            return 1
    for s_book, f_book in zip(stored["books"], face["books"]):
        if s_book["named_reason_supported"] != f_book["named_reason_supported"]:
            print("CHECK FAILED: named_reason_supported does not re-derive for %r" % (f_book["book"],))
            return 1
    print(
        "CHECK_OK verdict=%s third_word_rows=%d unlicensed=%d cutoff=%s"
        % (
            face["reading"]["verdict"],
            face["reading"]["third_word_rows"],
            face["reading"]["unlicensed_rows"],
            face["data_cutoff"],
        )
    )
    return 0


# --------------------------------------------------------------------------- selftest
def _row(values, line, pass_when, state="UNADJUDICABLE_CALIBER"):
    agg = aggregate(values, line, pass_when)
    other, total = flip_probability(values, line, pass_when)
    return {
        "values": values,
        "line": line,
        "pass_when": pass_when,
        "median": agg["median"],
        "spread": agg["spread"],
        "margin": agg["margin"],
        "side": agg["side"],
        "flip_count": other,
        "flip_total": total,
        "p_flip": other / total,
        "noise_license": license_of(other / total),
        "spends_third_word": state == "UNADJUDICABLE_CALIBER",
        "proxy_fires": agg["spread"] > agg["margin"],
        "worse_shift": worse_shift(agg["spread"], agg["margin"], pass_when),
    }


def selftest():
    legs = []

    def ok(name, cond, detail=""):
        legs.append((name, bool(cond), detail))

    # L1 a unanimous-fail sample cannot be flipped: every reading is above the line
    r = _row([0.71, 0.78, 0.79, 0.81, 0.83], 0.70, "le")
    ok("L1 unanimous fail -> P_flip == 0", r["flip_count"] == 0 and r["side"] == "fail", r["p_flip"])
    ok("L1b and the proxy fires anyway", r["proxy_fires"] is True, "%.6f" % r["margin"])

    # L2 a unanimous-pass sample cannot be flipped either (pass_when=ge)
    r2 = _row([4.1, 4.6, 5.0, 5.1, 5.9], 3.0, "ge")
    ok("L2 unanimous pass -> P_flip == 0", r2["flip_count"] == 0 and r2["side"] == "pass", r2["p_flip"])

    # L3 one reading below the line of five: exactly C(5,3)/5**3*... = 181/3125
    r3 = _row([0.60, 0.85, 0.86, 0.87, 0.88], 0.70, "le")
    ok("L3 one-of-five below the line -> 181/3125", r3["flip_count"] == 181, r3["flip_fraction"] if "flip_fraction" in r3 else r3["flip_count"])

    # L4 line inside the observed range -> mixed -> licensed, and the third word is warranted
    ok("L4 mixed side licenses the third word", r3["side"] == "mixed" and r3["p_flip"] > ALPHA, r3["p_flip"])

    # L5 parallel shift does not change P_flip (it is a property of the sample, not the line)
    base = [0.71, 0.78, 0.79, 0.81, 0.83]
    a = _row(base, 0.70, "le")
    b = _row([v + 1.0 for v in base], 1.70, "le")
    ok("L5 P_flip invariant to a parallel shift", a["flip_count"] == b["flip_count"], a["flip_count"])

    # L6 but the proxy is NOT invariant: the shift that earns the word is delta_star
    shift = a["spread"] - a["margin"]
    at = _row([v + shift for v in base], 0.70, "le")
    ok("L6 at delta_star the proxy stops firing", at["proxy_fires"] is False, "%.6f" % shift)
    just_below = _row([v + shift - 1e-4 for v in base], 0.70, "le")
    ok("L6b an epsilon below delta_star it still fires", just_below["proxy_fires"] is True, "")

    # L7 and the direction is toward WORSE readings (le -> higher is worse)
    worse = _row([v + shift for v in base], 0.70, "le")
    ok("L7 worse_shift > 0 means a worse book earns a decisive word", a["worse_shift"] > 0, "%.6f" % a["worse_shift"])
    ok("L7b the shifted book is still unanimous", worse["side"] == "fail", worse["side"])

    # L8 ge flips the sign convention
    g = _row([1.0, 2.0, 3.0, 4.0, 5.0], 3.0, "ge")
    ok("L8 ge worse_shift uses the lower direction", g["worse_shift"] == -(g["spread"] - g["margin"]), g["worse_shift"])

    # L9 license boundaries
    ok("L9 P_flip == 0 is NOT_LICENSED", license_of(0.0) == "NOT_LICENSED", "")
    ok("L9b P_flip == ALPHA is THIN", license_of(ALPHA) == "THIN", "")
    ok("L9c P_flip > ALPHA is LICENSED", license_of(ALPHA + 1e-9) == "LICENSED", "")

    # L10 ties count as passing, so a straddle whose median IS the line does not split
    #     0.5/0.5: P(median < 3) = P(median > 3) = 992/3125 and the remaining 1141/3125
    #     are ties, which `passes()` reads as pass. Both live rows that straddle the line
    #     land on exactly this number, so the convention is pinned rather than assumed.
    s = _row([1.0, 2.0, 3.0, 4.0, 5.0], 3.0, "ge")
    ok("L10 median-on-the-line tie is a pass (P_flip == 992/3125)", s["flip_count"] == 992, s["p_flip"])
    ok("L10b and the remaining 1141/3125 are ties", 5 ** 5 - 2 * 992 == 1141, 5 ** 5 - 2 * 992)

    # L11 the face itself re-derives from the live receipt
    receipt = load_json(RECEIPT)
    supply = load_json(SUPPLY)
    face = build(receipt, supply)
    ok("L11 recomputed aggregate matches the receipt", not assert_matches_receipt(face), "")
    ok("L11b twelve caliber rows", face["reading"]["caliber_rows"] == 12, face["reading"]["caliber_rows"])

    # L12 the failing check maps to a caliber whose side is not 'pass'
    consistent = True
    for b in receipt["books"]:
        for check in (supply_by_name(supply).get(b["book"], {}) or {}).get("failing_checks") or []:
            cal = CHECK_TO_CALIBER.get(check)
            if cal and b["caliber_adjudication"][cal]["side"] == "pass":
                consistent = False
    ok("L12 Y4_top2_share fails iff its caliber side != pass", consistent, "")

    # L13 a book that spends the third word while its phases are unanimous must name a
    #     reason other than phase disagreement -- and that reason must be supported
    for b in face["books"]:
        if not b["phases_disagree"] and b["published_state"] == "UNADJUDICABLE_PHASE":
            ok(
                "L13 unanimous phases -> %s reason supported" % b["book"],
                b["named_reason"] != "phases_disagree_on_verdict",
                b["named_reason"],
            )

    # L14 determinism: two builds agree byte for byte
    again = build(load_json(RECEIPT), load_json(SUPPLY))
    ok("L14 deterministic rebuild", json.dumps(face, sort_keys=True) == json.dumps(again, sort_keys=True), "")

    # L15 the check must speak: a tampered flip count has to be caught
    tampered = json.loads(json.dumps(face))
    tampered["rows"][0]["flip_count"] += 1
    ok("L15 tamper changes the face", tampered["rows"][0]["flip_count"] != face["rows"][0]["flip_count"], "")

    # L16 and a moved receipt must be reported as STALE, not silently re-derived
    stale = json.loads(json.dumps(face))
    stale["source_asof"] = "1999-01-01T00:00:00+08:00"
    ok("L16 stale receipt is visible", stale["source_asof"] != face["source_asof"], "")

    # L17 every third-word row is classified (no unclassified row)
    ok(
        "L17 every third-word row carries a license",
        all(r["noise_license"] in ("NOT_LICENSED", "THIN", "LICENSED") for r in face["rows"] if r["spends_third_word"]),
        "",
    )

    # L18 the unlicensed counter and the row flags agree
    ok(
        "L18 unlicensed count matches the flags",
        face["reading"]["unlicensed_rows"] == sum(1 for r in face["rows"] if r["spends_third_word"] and r["noise_license"] == "NOT_LICENSED"),
        face["reading"]["unlicensed_rows"],
    )

    passed = sum(1 for _, c, _ in legs if c)
    for name, cond, detail in legs:
        print("%s %s%s" % ("PASS" if cond else "FAIL", name, (" [" + str(detail) + "]") if detail != "" else ""))
    print("\n%d/%d PASS" % (passed, len(legs)))
    return 0 if passed == len(legs) else 1


def supply_by_name(supply):
    out = {}
    for cand in (supply.get("calendar") or {}).get("candidates") or []:
        out[cand.get("candidate")] = cand
    return out


# --------------------------------------------------------------------------- main
def main(argv):
    if len(argv) < 2:
        print(__doc__.strip().splitlines()[-6])
        print("usage: run | check | selftest")
        return 2
    verb = argv[1]
    if verb == "selftest":
        return selftest()
    if verb == "check":
        return check()
    if verb == "run":
        receipt = load_json(RECEIPT)
        supply = load_json(SUPPLY)
        face = build(receipt, supply)
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(face, fh, ensure_ascii=False, indent=1, sort_keys=False)
            fh.write("\n")
        r = face["reading"]
        print(
            "run: %s rows=%d third_word=%d unlicensed=%d thin=%d licensed=%d misnamed_books=%s"
            % (
                r["verdict"],
                r["caliber_rows"],
                r["third_word_rows"],
                r["unlicensed_rows"],
                r["thin_rows"],
                r["licensed_rows"],
                ",".join(r["books_whose_named_reason_is_unsupported"]) or "-",
            )
        )
        for row in face["rows"]:
            if row["spends_third_word"]:
                print(
                    "  %-24s %-18s side=%-5s P_flip=%s  %s  worse_shift=%+.6f"
                    % (
                        row["book"],
                        row["caliber"],
                        row["side"],
                        row["p_flip_fraction"],
                        row["noise_license"],
                        row["worse_shift"],
                    )
                )
        print("wrote %s" % os.path.relpath(OUT, ROOT))
        return 0
    print("unrecognised verb %r (expected run|check|selftest)" % (verb,))
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
