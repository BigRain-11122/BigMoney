"""Which faces does the smoke cover but the chain never refreshes?

r2822: two faces fell into the same hole for weeks and both looked green.
`idx_fut_proxy_noise` was adopted as UNVERIFIED on two consecutive suites because the
panels it prices moved while it ran; `three_book_size_tape` sat three bars behind
(12-07 vs 12-11) with a smoke leg that printed "(chain will refresh)" and then judged
PASS -- nothing on the chain refreshed it, and its own check exited 0 while saying
STALE, so even a declared refresh could never be paid (r2766).

This tool asks the class question, not the two instances: for every
`("product: ...", "scripts/x.py", [...])` tuple in smoke_test.py, does the chain LEGS
table ever run that script?  It is a TRIAGE LIST, not a verdict: most smoke-only
scripts are tools or static probes, and only a check that speaks STALE on a moved
panel -- plus a writer leg to pay it -- turns one of these rows into a rot risk.

Usage:  python Tools/smoke_chain_gap_probe.py
        python Tools/smoke_chain_gap_probe.py --selftest   (offline, synthetic)
Exit:   0 = report printed (informational), 2 = cannot read the two sources.
"""
import ast
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SMOKE = os.path.join(ROOT, "smoke_test.py")
CHAIN = os.path.join(ROOT, "Tools", "s6_chain_bmc.py")

PRODUCT_RE = re.compile(r'\(\s*"product:[^"]*"\s*,\s*"([^"]+\.py)"')


def smoke_product_scripts(text):
    return {m.group(1).replace("\\", "/") for m in PRODUCT_RE.finditer(text)}


def chain_scripts(text):
    legs = None
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "LEGS":
            legs = ast.literal_eval(node.value)
    if legs is None:
        raise ValueError("no LEGS table in the chain source")
    out = set()
    for t in legs:
        for cmd in (t[1], t[2] if len(t) > 2 else None):
            if not cmd:
                continue
            for a in cmd[1:]:
                if str(a).endswith(".py"):
                    out.add(str(a).replace("\\", "/"))
    return out


def smoke_only(smoke_text, chain_text):
    sm = smoke_product_scripts(smoke_text)
    ch = chain_scripts(chain_text)
    return sorted(s for s in sm if s not in ch)


def main(argv):
    if "--selftest" in argv:
        return selftest()
    try:
        with open(SMOKE, encoding="utf-8") as fh:
            smoke_text = fh.read()
        with open(CHAIN, encoding="utf-8") as fh:
            chain_text = fh.read()
    except OSError as exc:
        print("cannot read sources: %s" % exc)
        return 2
    sm = smoke_product_scripts(smoke_text)
    ch = chain_scripts(chain_text)
    missing = smoke_only(smoke_text, chain_text)
    print("smoke product scripts=%d chain scripts=%d smoke-only=%d"
          % (len(sm), len(ch), len(missing)))
    print("(triage list, not a verdict: a row matters only when its check speaks STALE"
          " on a moved panel and no leg pays it)")
    for s in missing:
        face = os.path.join(ROOT, "results", os.path.basename(s)[:-3] + ".json")
        print("  %-46s face_on_disk=%s" % (s, os.path.exists(face)))
    return 0


def selftest():
    legs = []
    fake_smoke = (
        'LEGS = (\n'
        '    ("product: a face the chain owns", "scripts/owned.py", ["--selftest"]),\n'
        '    ("product: a face nobody refreshes", "scripts/orphan.py", ["check"]),\n'
        ')\n'
    )
    fake_chain = (
        "LEGS = [\n"
        '    ("owned", ["python", "scripts/owned.py", "check"],\n'
        '     ["python", "scripts/owned.py", "run"]),\n'
        "]\n"
    )
    miss = smoke_only(fake_smoke, fake_chain)
    legs.append(("a face with a chain leg is not listed", "scripts/owned.py" not in miss,
                 repr(miss)))
    legs.append(("a face with no chain leg is listed", miss == ["scripts/orphan.py"],
                 repr(miss)))
    # a bare-word product tuple without the args list still counts (regex stops at the path)
    bare = '("product: x", "scripts/orphan2.py")'
    legs.append(("a tuple without an args list is still found",
                 smoke_product_scripts(bare) == {"scripts/orphan2.py"}, ""))
    # LEGS with a refresh half: the refresh script counts as owned too
    chain2 = 'LEGS = [("w", ["python","scripts/a.py","check"], ["python","scripts/b.py"])]\n'
    sm2 = '("product: b", "scripts/b.py", ["run"])'
    legs.append(("the refresh half also owns its script",
                 smoke_only(sm2, chain2) == [], repr(smoke_only(sm2, chain2))))
    try:
        chain_scripts("LEGS = None")
    except Exception as exc:  # noqa: BLE001
        legs.append(("a chain without a literal LEGS table fails loudly",
                     "LEGS" in str(exc) or isinstance(exc, ValueError), repr(exc)))
    else:
        legs.append(("a chain without a literal LEGS table fails loudly", False, "no raise"))

    bad = [n for n, ok, _ in legs if not ok]
    for name, ok, detail in legs:
        print(("PASS " if ok else "FAIL ") + name + ((" -- " + detail) if detail else ""))
    print("selftest %d/%d" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
