"""How far is the carry-vs-ETF verdict from flipping, and what flipped it?

The desk reads one word per product out of capital_substitution.json: CARRY_BETTER,
TIED or ETF_BETTER, judged by
    sharpe_on_capital  vs  etf_book.sharpe +/- TIE_BAND (0.05).
A word with no distance is a word a reader cannot price. On 2026-12-01 the face printed
IC=TIED where 2026-11-30 printed IC=CARRY_BETTER, and nothing in the face said how close
either reading sat to the line: the gap was +0.0539 (over by 0.0039) and is now +0.0486
(under by 0.0014). The whole flip was 0.0014 of Sharpe.

So this face answers three questions the ruler word cannot:

  1. ROOM     per product, how much per-yuan Sharpe separates it from each side of the
              band, converted into the face's own units (bp of net carry on the lot's
              notional) so the reader can see "the verdict is 1 bp from turning".
  2. ATTRIBUTION which published field moved between the previous committed version and
              this one, and by how much -- so a flip can never be read as "carry got
              worse" when it was the ETF book that got better.
  3. HISTORY  how many times that verdict has actually changed across the committed
              versions of the face, and over what spans. A word that flips every other
              bar is a coin, not a finding, and the count says which it is.

Frozen before any number was read (RULE below; --check re-derives every published figure
from the face's own rows, so a later hand edit cannot pass as the rule):

  R1  verdict = CARRY_BETTER  iff  gap >  band;  ETF_BETTER iff gap < -band;  else TIED
      (gap = sharpe_on_capital - etf_book.sharpe; band imported from the face's own
      module, never typed here)
  R2  one bp of net carry on the lot's notional moves the per-yuan Sharpe by
      vol_per_yuan_pct / (100 * rung_multiple_of_lens * 100) ... i.e. the bp distance is
      dSharpe * vol_per_yuan_pct * 100 * funding_rung_cny / per_lot_notional_cny
  R3  the face is STALE when the upstream face it reads has been regenerated since
      (its own generated stamp differs from the one recorded here) -- never silently ok
  R4  history counts versions from the committed face only; a version whose products block
      is unreadable is named, not skipped silently
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACE = os.path.join(ROOT, "results", "capital_substitution.json")
OUT_JSON = os.path.join(ROOT, "results", "capital_substitution_edge.json")
OUT_MD = os.path.join(ROOT, "research", "CAPITAL_SUBSTITUTION_EDGE.md")
HISTORY_VERSIONS = 24

RULE = {
    "r1_verdict": "CARRY_BETTER iff gap>band; ETF_BETTER iff gap<-band; else TIED",
    "r2_bp": "bp = dSharpe * vol_per_yuan_pct * 100 * funding_rung_cny / per_lot_notional_cny",
    "r3_stale": "upstream generated stamp differs from the recorded one => STALE",
    "r4_history": "committed versions only; unreadable product blocks are named",
}


def _band() -> float:
    """The tie band comes from the face's own module so it can never drift here."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import capital_substitution as cs  # noqa: WPS433

    return float(cs.TIE_BAND)


def _read(rel: str) -> dict:
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return json.load(f)


def _git(*args: str) -> str:
    r = subprocess.run(["git", "-C", ROOT, *args], capture_output=True)
    return r.stdout.decode("utf-8", "replace")


def _versions(path: str, limit: int) -> list[dict]:
    """Committed blobs of one file, newest first, each tagged with its commit."""
    shas = [ln.strip() for ln in _git("log", "--format=%H", "--", path).splitlines() if ln.strip()]
    out = []
    for sha in shas[:limit]:
        raw = _git("show", f"{sha}:{path}")
        try:
            out.append({"sha": sha[:10], "face": json.loads(raw)})
        except Exception as exc:  # R4: name it, do not skip
            out.append({"sha": sha[:10], "face": None, "error": str(exc)[:80]})
    return out


def classify(gap: float, band: float) -> str:
    if gap > band:
        return "CARRY_BETTER"
    if gap < -band:
        return "ETF_BETTER"
    return "TIED"


def rooms(gap: float, band: float, row: dict) -> dict:
    """Distance from each side of the band, in Sharpe and in bp of the lot's net carry."""
    to_carry = band - gap          # positive => this much Sharpe buys CARRY_BETTER
    to_etf = gap + band            # positive => this much Sharpe loss buys ETF_BETTER

    def bp(dsharpe: float) -> float:
        return abs(
            dsharpe
            * float(row["vol_per_yuan_pct"])
            * 100.0
            * float(row["funding_rung_cny"])
            / float(row["per_lot_notional_cny"])
        )

    return {
        "sharpe_to_carry_better": round(max(to_carry, 0.0), 6),
        "sharpe_to_etf_better": round(max(to_etf, 0.0), 6),
        "bp_to_carry_better": round(bp(max(to_carry, 0.0)), 3),
        "bp_to_etf_better": round(bp(max(to_etf, 0.0)), 3),
    }


def _flip_history(versions: list[dict]) -> dict:
    """Count verdict changes across committed versions (R4: name unreadable ones)."""
    unreadable = [v["sha"] for v in versions if v.get("face") is None]
    seq = []
    for v in versions:  # newest -> oldest
        f = v.get("face") or {}
        probes = f.get("products") or {}
        row = {k: (p or {}).get("per_yuan_verdict") for k, p in probes.items()}
        if row:
            seq.append((v["sha"], f.get("evidence_cutoff"), row))
    per_product = {}
    keys = sorted({k for _, _, row in seq for k in row})
    for k in keys:
        ordered = [(sha, cut, row.get(k)) for sha, cut, row in seq]
        flips = 0
        spans = []
        last = None
        for sha, cut, verdict in ordered:  # newest first: a flip is a change toward newer
            if last is not None and verdict != last[2]:
                flips += 1
                spans.append({"from": last[1], "to": cut, "from_verdict": last[2], "to_verdict": verdict,
                              "same_cutoff": last[1] == cut})
            last = (sha, cut, verdict)
        per_product[k] = {
            "versions_seen": len(ordered),
            "flips": flips,
            "flips_inside_one_cutoff": sum(1 for s in spans if s["same_cutoff"]),
            "spans": spans[:6],
            "newest_committed_verdict": ordered[0][2] if ordered else None,
        }
    return {"versions_considered": HISTORY_VERSIONS, "unreadable": unreadable,
            "per_product": per_product}


def _attribution(prev: dict | None, cur: dict) -> dict:
    """Which published fields moved between the previous committed face and this one."""
    if not prev:
        return {"previous": None, "moved": [], "note": "no committed previous version"}
    rows = []
    pe = prev.get("etf_book") or {}
    ce = cur.get("etf_book") or {}
    for field in ("cagr_pct", "vol_pct", "sharpe"):
        a, b = pe.get(field), ce.get(field)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) > 1e-9:
            rows.append({"scope": "etf_book", "field": field, "prev": a, "now": b, "delta": round(b - a, 6)})
    for prod, cur_row in (cur.get("products") or {}).items():
        prev_row = (prev.get("products") or {}).get(prod) or {}
        for field in ("per_yuan_verdict", "sharpe_on_capital", "return_per_yuan_pct",
                      "net_carry_pct_of_notional", "funding_rung_cny"):
            a, b = prev_row.get(field), cur_row.get(field)
            if a == b:
                continue
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                rows.append({"scope": prod, "field": field, "prev": a, "now": b,
                             "delta": round(b - a, 6)})
            else:
                rows.append({"scope": prod, "field": field, "prev": a, "now": b, "delta": None})
    return {"previous": {"sha": prev.get("_sha"), "cutoff": prev.get("evidence_cutoff"),
                         "generated": prev.get("generated")},
            "moved": rows}


def derive(cur: dict, prev: dict | None, history: dict | None) -> dict:
    band = _band()
    etf = cur.get("etf_book") or {}
    etf_sharpe = float(etf.get("sharpe") or 0.0)
    products = {}
    for prod, row in (cur.get("products") or {}).items():
        gap = float(row["sharpe_on_capital"]) - etf_sharpe
        verdict_now = classify(gap, band)
        products[prod] = {
            "per_yuan_verdict": row.get("per_yuan_verdict"),
            "re_derived_verdict": verdict_now,
            "sharpe_on_capital": row["sharpe_on_capital"],
            "sharpe_gap": round(gap, 6),
            "tie_band": band,
            "vol_per_yuan_pct": row["vol_per_yuan_pct"],
            "funding_rung_cny": row["funding_rung_cny"],
            "per_lot_notional_cny": row["per_lot_notional_cny"],
            "verdict_agrees": verdict_now == row.get("per_yuan_verdict"),
            **rooms(gap, band, row),
        }
    edge = [p for p, v in products.items()
            if v["re_derived_verdict"] == "TIED"
            and min(v["sharpe_to_carry_better"], v["sharpe_to_etf_better"]) < band / 2.0]
    return {
        "artifact": "capital_substitution_edge",
        "evidence_cutoff": cur.get("evidence_cutoff"),
        "upstream_generated": cur.get("generated"),
        "etf_sharpe": etf_sharpe,
        "tie_band": band,
        "products": products,
        "on_the_edge": edge,
        "attribution": _attribution(prev, cur),
        "history": history,
        "rule": RULE,
    }


def verdict_line(pay: dict) -> str:
    parts = []
    for prod, row in pay["products"].items():
        if row["re_derived_verdict"] == "TIED":
            parts.append(
                "%s is %s: gap %+.4f Sharpe against a %.2f band, %+.4f from CARRY_BETTER "
                "(%.2f bp of its net carry) and %+.4f from ETF_BETTER (%.2f bp)"
                % (prod, row["re_derived_verdict"], row["sharpe_gap"], row["tie_band"],
                   -row["sharpe_to_carry_better"], row["bp_to_carry_better"],
                   -row["sharpe_to_etf_better"], row["bp_to_etf_better"]))
        else:
            parts.append("%s %s by %+.4f Sharpe (%.2f bp to the band)"
                         % (prod, row["re_derived_verdict"], row["sharpe_gap"],
                            row["bp_to_etf_better"] if row["sharpe_gap"] > 0
                            else row["bp_to_carry_better"]))
    return "; ".join(parts)


def headline(pay: dict) -> str:
    hist = pay.get("history") or {}
    flips = sum((v.get("flips") or 0) for v in (hist.get("per_product") or {}).values())
    inside = sum((v.get("flips_inside_one_cutoff") or 0) for v in (hist.get("per_product") or {}).values())
    if pay["on_the_edge"]:
        word = "VERDICT_SITS_ON_THE_BAND_EDGE"
    elif any(not v["verdict_agrees"] for v in pay["products"].values()):
        word = "PUBLISHED_WORD_DISAGREES_WITH_ITS_OWN_ROWS"
    else:
        word = "VERDICT_CLEAR_OF_THE_BAND"
    return "%s: %s; %d verdict change(s) across the last %d committed versions, %d of them inside a single cutoff" % (
        word, verdict_line(pay), flips, (hist.get("versions_considered") or 0), inside)


def render(pay: dict) -> str:
    lines = [
        "# Carry vs ETF: how far the verdict is from turning",
        "",
        "Auto-rendered by scripts/capital_substitution_edge.py -- do not hand-edit the block.",
        "",
        "<!-- EDGE:BEGIN -->",
        "cutoff: %s" % pay["evidence_cutoff"],
        "upstream face generated: %s" % pay["upstream_generated"],
        "ETF book Sharpe: %.4f   tie band: %.2f" % (pay["etf_sharpe"], pay["tie_band"]),
        "",
        "| product | word | gap | to CARRY_BETTER | to ETF_BETTER |",
        "|---|---|---|---|---|",
    ]
    for prod, row in pay["products"].items():
        lines.append("| %s | %s | %+.4f | %+.4f Sharpe / %.2f bp | %+.4f Sharpe / %.2f bp |"
                     % (prod, row["re_derived_verdict"], row["sharpe_gap"],
                        -row["sharpe_to_carry_better"], row["bp_to_carry_better"],
                        -row["sharpe_to_etf_better"], row["bp_to_etf_better"]))
    att = pay["attribution"]
    lines += ["", "## What moved since the previous committed face", ""]
    if att.get("previous"):
        lines.append("previous: %s (cutoff %s)" % (att["previous"]["sha"], att["previous"]["cutoff"]))
    if att.get("moved"):
        lines.append("")
        lines.append("| scope | field | prev | now | delta |")
        lines.append("|---|---|---|---|---|")
        for m in att["moved"]:
            lines.append("| %s | %s | %s | %s | %s |"
                         % (m["scope"], m["field"], m["prev"], m["now"],
                            "" if m["delta"] is None else "%+.6f" % m["delta"]))
    else:
        lines.append("(no published field moved)")
    hist = pay.get("history") or {}
    lines += ["", "## Verdict changes in committed history", ""]
    lines.append("the worktree face is the word in the table above; this section reads only "
                 "committed versions, so its newest entry is the last committed word, not today's.")
    lines.append("")
    for prod, h in (hist.get("per_product") or {}).items():
        lines.append("- %s: newest committed %s, %d change(s) in %d version(s), %d inside one cutoff"
                     % (prod, h.get("newest_committed_verdict"), h.get("flips") or 0,
                        h.get("versions_seen") or 0, h.get("flips_inside_one_cutoff") or 0))
        for s in h.get("spans") or []:
            lines.append("  - %s: %s -> %s (%s -> %s)%s"
                         % (s["to"], s["from_verdict"], s["to_verdict"], s["from"], s["to"],
                            " [same cutoff]" if s.get("same_cutoff") else ""))
    if hist.get("unreadable"):
        lines.append("- unreadable version(s), named not skipped: %s" % ", ".join(hist["unreadable"]))
    lines += ["", "<!-- EDGE:END -->", ""]
    return "\n".join(lines)


def run() -> int:
    cur = json.load(open(FACE, encoding="utf-8"))
    versions = _versions("results/capital_substitution.json", HISTORY_VERSIONS)
    prev = None
    for v in versions:
        if v.get("face") is not None:
            prev = dict(v["face"])
            prev["_sha"] = v["sha"]
            break
    pay = derive(cur, prev, _flip_history(versions))
    pay["headline"] = headline(pay)
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(pay, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(pay))
    print(pay["headline"])
    return 0


def _blocked(text: str) -> str:
    a = text.find("<!-- EDGE:BEGIN -->")
    b = text.find("<!-- EDGE:END -->")
    if a < 0 or b < 0:
        return ""
    return text[a:b + len("<!-- EDGE:END -->")]


def check() -> int:
    problems = []
    if not os.path.exists(OUT_JSON):
        print("STALE: %s missing (run its writer)" % os.path.relpath(OUT_JSON, ROOT))
        return 3
    pay = json.load(open(OUT_JSON, encoding="utf-8"))
    cur = json.load(open(FACE, encoding="utf-8"))
    if (pay.get("upstream_generated") or "") != (cur.get("generated") or ""):
        problems.append("STALE upstream face regenerated since (%s -> %s)"
                        % (pay.get("upstream_generated"), cur.get("generated")))
    band = _band()
    etf_sharpe = float((cur.get("etf_book") or {}).get("sharpe") or 0.0)
    for prod, row in pay["products"].items():
        src = (cur.get("products") or {}).get(prod)
        if not src:
            problems.append("STALE product %s no longer on the upstream face" % prod)
            continue
        gap = float(src["sharpe_on_capital"]) - etf_sharpe
        if abs(gap - float(row["sharpe_gap"])) > 1e-4:
            problems.append("gap %s disk=%.6f fresh=%.6f" % (prod, row["sharpe_gap"], gap))
        if classify(gap, band) != row["re_derived_verdict"]:
            problems.append("word %s disk=%s fresh=%s"
                            % (prod, row["re_derived_verdict"], classify(gap, band)))
        fresh = rooms(gap, band, src)
        for k, v in fresh.items():
            if abs(float(row[k]) - v) > 1e-3:
                problems.append("%s.%s disk=%s fresh=%s" % (prod, k, row[k], v))
    # the page must carry the block this face would render now (r1860: read the rendered page)
    if os.path.exists(OUT_MD):
        with open(OUT_MD, encoding="utf-8") as f:
            page = f.read()
        if _blocked(page) != _blocked(render(pay)):
            problems.append("page block differs from a fresh render")
    else:
        problems.append("STALE page %s missing" % os.path.relpath(OUT_MD, ROOT))
    if problems:
        for p in problems[:12]:
            print("-- " + p)
        print("-- check %d problem(s)" % len(problems))
        return 3 if any(p.startswith("STALE") for p in problems) else 1
    print("check OK %d product(s), %d edge row(s)" % (len(pay["products"]), len(pay["on_the_edge"])))
    return 0


def selftest() -> int:
    global OUT_JSON, OUT_MD
    errs = []
    seen = [0]

    def chk(ok, msg):
        seen[0] += 1
        if not ok:
            errs.append(msg)
            print("FAIL " + msg)

    band = _band()
    # L1 the word follows its own rule on both sides and inside the band
    chk(classify(band + 1e-6, band) == "CARRY_BETTER", "L1a above band must be CARRY_BETTER")
    chk(classify(-band - 1e-6, band) == "ETF_BETTER", "L1b below band must be ETF_BETTER")
    chk(classify(band - 1e-6, band) == "TIED", "L1c inside band must be TIED")
    chk(classify(-band + 1e-6, band) == "TIED", "L1d inside band must be TIED (negative)")
    # L2 the bp conversion reproduces sharpe = ret/vol on a synthetic lot
    row = {"vol_per_yuan_pct": 8.0, "funding_rung_cny": 1_174_471.62, "per_lot_notional_cny": 1_275_000.0}
    r = rooms(0.0486, 0.05, row)
    expected_bp = 0.0014 * 8.0 * 100 * 1_174_471.62 / 1_275_000.0
    chk(abs(r["bp_to_carry_better"] - round(expected_bp, 3)) < 1e-3,
        "L2 bp conversion %.4f != %.4f" % (r["bp_to_carry_better"], expected_bp))
    chk(r["sharpe_to_carry_better"] > 0 and r["sharpe_to_etf_better"] > 0,
        "L2b a TIED row must have positive room on both sides")
    # L3 a row already past a line has no room on that side
    r2 = rooms(0.20, 0.05, row)
    chk(r2["sharpe_to_carry_better"] == 0.0, "L3 CARRY_BETTER row must show zero room to itself")
    # L4 flip history counts a change and refuses to skip an unreadable version
    fake = [
        {"sha": "a", "face": {"evidence_cutoff": "2026-12-01", "products": {"IC": {"per_yuan_verdict": "TIED"}}}},
        {"sha": "b", "face": {"evidence_cutoff": "2026-11-30", "products": {"IC": {"per_yuan_verdict": "CARRY_BETTER"}}}},
        {"sha": "e", "face": {"evidence_cutoff": "2026-11-30", "products": {"IC": {"per_yuan_verdict": "TIED"}}}},
        {"sha": "c", "face": None, "error": "boom"},
        {"sha": "d", "face": {"evidence_cutoff": "2026-11-29", "products": {"IC": {"per_yuan_verdict": "TIED"}}}},
    ]
    h = _flip_history(fake)
    chk(h["per_product"]["IC"]["flips"] == 2, "L4a expected two flips, got %r"
        % (h["per_product"]["IC"]["flips"],))
    chk(h["per_product"]["IC"]["flips_inside_one_cutoff"] == 1,
        "L4c a flip inside one cutoff must be counted, got %r"
        % (h["per_product"]["IC"]["flips_inside_one_cutoff"],))
    chk(h["unreadable"] == ["c"], "L4b unreadable version must be named, got %r" % (h["unreadable"],))
    # L5 end-to-end: drive the REAL check() over a copy of the REAL face -- a leg that only
    # re-derives arithmetic would miss the stale branch entirely (r1861 family)
    if os.path.exists(OUT_JSON) and os.path.exists(FACE):
        import contextlib
        import io as _io
        import shutil

        tmpd = tempfile.mkdtemp(prefix="csubedge_")
        try:
            real_json, real_md = OUT_JSON, OUT_MD
            OUT_JSON = os.path.join(tmpd, "edge.json")
            OUT_MD = os.path.join(tmpd, "edge.md")
            shutil.copyfile(real_json, OUT_JSON)
            shutil.copyfile(real_md, OUT_MD)
            with contextlib.redirect_stdout(_io.StringIO()):
                green = check()
            # a moved upstream stamp must be read as STALE, not as a clean pass
            pay = json.load(open(OUT_JSON, encoding="utf-8"))
            pay["upstream_generated"] = "1999-01-01T00:00:00+08:00"
            json.dump(pay, open(OUT_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
            with contextlib.redirect_stdout(_io.StringIO()):
                stale = check()
            chk(green == 0, "L5a real check() on the real face answered %r" % (green,))
            chk(stale == 3, "L5b moved upstream stamp must be STALE(3), got %r" % (stale,))
        finally:
            OUT_JSON, OUT_MD = real_json, real_md
            shutil.rmtree(tmpd, ignore_errors=True)
    print("selftest %d/%d" % (seen[0] - len(errs), seen[0]))
    return 0 if not errs else 1


def main(argv) -> int:
    mode = argv[1] if len(argv) > 1 else "run"
    if mode == "selftest":
        return selftest()
    if mode == "check":
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
