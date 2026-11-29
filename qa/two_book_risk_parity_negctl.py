"""Negative controls for two_book_risk_parity.check(): every tampering must turn it red."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = r"K:\Fluxgroup\FluxGroup\quant\bigmoney"
JSON_PATH = os.path.join(ROOT, "results", "two_book_risk_parity.json")
SCRIPT = os.path.join(ROOT, "scripts", "two_book_risk_parity.py")


def run_check():
    p = subprocess.run([sys.executable, SCRIPT, "--check"], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "").strip().splitlines()[-1:] or [""]


def main():
    good = json.load(open(JSON_PATH, encoding="utf-8"))
    backup = JSON_PATH + ".negctl.bak"
    shutil.copy2(JSON_PATH, backup)
    results = []
    try:
        def tamper(fn):
            d = json.loads(json.dumps(good))
            fn(d)
            with open(JSON_PATH, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=2, sort_keys=True)
                f.write("\n")

        cases = []

        def c1(d):
            d["verdicts"]["reachable_common"] = "THE_SHALLOWNESS_SURVIVES_AT_THE_SAME_RISK"
        cases.append(("verdict flipped", c1, 3))

        def c2(d):
            blk = d["headline"]["reachable_common"]
            blk["advantage_pp"] = round(blk["advantage_pp"] + 0.02, 6)
        cases.append(("advantage arithmetic", c2, 3))

        def c3(d):
            d["matched"]["production_8pct"]["rows"]["combo_70_30"]["k"] = 1.25
        cases.append(("leverage smuggled in", c3, 3))

        def c4(d):
            d["inputs"]["cb_panel_bytes"] = int(d["inputs"]["cb_panel_bytes"]) + 1
        cases.append(("stale inputs", c4, 3))

        rc, tail = run_check()
        results.append(("untouched", rc, tail))
        for name, fn, want in cases:
            tamper(fn)
            rc, tail = run_check()
            results.append((name, rc, tail))
    finally:
        shutil.copy2(backup, JSON_PATH)
        os.remove(backup)

    rc, tail = run_check()
    results.append(("restored", rc, tail))

    okall = True
    for name, rc, tail in results:
        want = 0 if name in ("untouched", "restored") else 3
        good_ = rc == want
        okall &= good_
        print("%-26s rc=%d want=%d %s | %s" % (name, rc, want, "OK" if good_ else "BAD", tail[0][:90] if tail else ""))
    print("NEGCTL %s" % ("ALL PASS" if okall else "FAILED"))
    return 0 if okall else 1


if __name__ == "__main__":
    sys.exit(main())
