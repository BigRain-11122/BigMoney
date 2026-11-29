#!/usr/bin/env python3
"""Negative controls for `scripts/two_book_width_sweep.py --check`.

Runs on throwaway copies: the published face is never touched.  Every control must
turn the check red for the *right* reason, and the restored copy must turn it green
again -- a check that cannot fail is not a check.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import two_book_width_sweep as S  # noqa: E402

results = []


def control(name, mutate, expect_rc, expect_word=None):
    tmp = tempfile.mkdtemp(prefix="tbws-negctl-")
    j = os.path.join(tmp, "face.json")
    m = os.path.join(tmp, "face.md")
    shutil.copyfile(S.OUT_JSON, j)
    shutil.copyfile(S.OUT_MD, m)
    old = (S.OUT_JSON, S.OUT_MD)
    S.OUT_JSON, S.OUT_MD = j, m
    try:
        if mutate:
            face = json.load(open(j, encoding="utf-8"))
            page = open(m, encoding="utf-8").read()
            face, page = mutate(face, page)
            if face is not None:
                json.dump(face, open(j, "w", encoding="utf-8"), ensure_ascii=False, indent=2,
                          sort_keys=True)
            if page is not None:
                open(m, "w", encoding="utf-8").write(page)
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = S.check()
        out = buf.getvalue().strip()
    finally:
        S.OUT_JSON, S.OUT_MD = old
        shutil.rmtree(tmp, ignore_errors=True)
    ok = (rc == expect_rc) and (expect_word is None or expect_word in out)
    results.append((name, ok, "rc=%d" % rc, out.splitlines()[0] if out else ""))
    print("%s %s -- %s | %s" % ("PASS" if ok else "FAIL", name,
                                "rc=%d" % rc, (out.splitlines()[0] if out else "")))


# 0. untouched copy must be green
control("untouched copy is green", None, 0, "OK two_book_width_sweep")

# 1. a flipped verdict token
control("a flipped verdict token is caught",
        lambda f, p: (dict(f, verdicts=dict(f["verdicts"], shape="THE_BEST_WIDTH_IS_A_POINT")), p),
        3, "verdict shape")

# 2. the peak width cannot be moved by hand
control("a hand-moved peak width is caught",
        lambda f, p: (dict(f, verdicts=dict(f["verdicts"], peak_width="0.9")), p),
        3, "peak_width")

# 3. a levered stream must never pass
def lever(f, p):
    f = json.loads(json.dumps(f))
    f["matched"]["grid_reachable"]["rows"]["0.7"]["k"] = 1.25
    return f, p


control("a k above one is caught", lever, 3, "leveraged")

# 4. a matched row that does not sit on the ruler
def off_ruler(f, p):
    f = json.loads(json.dumps(f))
    f["matched"]["grid_reachable"]["rows"]["0.3"]["vol"] = 0.0912
    return f, p


control("a row off the ruler is caught", off_ruler, 3, "vs target")

# 5. the ruler-free Sharpe claim: matched Sharpe must equal the raw Sharpe
def bad_sharpe(f, p):
    f = json.loads(json.dumps(f))
    f["matched"]["production_8pct"]["rows"]["0.5"]["sharpe"] = 1.234
    return f, p


control("a matched Sharpe that ignores the ruler-free identity is caught",
        bad_sharpe, 3, "ruler-free")

# 6. a stale input digest must say STALE (the chain's repair contract)
def stale(f, p):
    f = json.loads(json.dumps(f))
    f["inputs_digest"]["cb_panel_bytes"] = 1234
    return f, p


control("a stale input digest says STALE", stale, 3, "STALE FACE_BEHIND_INPUT")

# 7. the page must carry the verdict, not just the json
def page_drops_token(f, p):
    tok = f["verdicts"]["crosscheck"]
    return f, p.replace(tok, "REDACTED")


control("a page that dropped a verdict token is caught",
        page_drops_token, 3, "not printed on the page")

# 8. a face file that is not there at all
def missing(f, p):
    os.remove(S.OUT_JSON)
    return None, p


control("a missing face is caught", missing, 3, "STALE")

ok = all(r[1] for r in results)
print("%d/%d PASS" % (sum(1 for r in results if r[1]), len(results)))
raise SystemExit(0 if ok else 1)
