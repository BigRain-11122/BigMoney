"""负控：r2268 的转债因子重叠面，八条腿全部在系统临时副本上跑，真面零触碰。

每条腿拷一份新树（scripts/ + results/ + research/），改一处，跑 --check，断言返回码与
输出里的词。最后 finally 清目录；任何一步失败只影响临时件。

  python qa/two_book_cb_factor_overlap_negctl.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join("scripts", "two_book_cb_factor_overlap.py")
FACE_JSON = os.path.join("results", "two_book_cb_factor_overlap.json")
FACE_MD = os.path.join("research", "TWO-BOOK-CB-FACTOR-OVERLAP.md")
PARENTS = [os.path.join("results", "two_book_exposure_overlap.json"),
           os.path.join("results", "two_book_risk_budget.json")]


def build_tree(tmp):
    for rel in [SCRIPT, FACE_JSON, FACE_MD] + PARENTS:
        src = os.path.join(ROOT, rel)
        dst = os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)


def run_check(tmp):
    p = subprocess.run([sys.executable, os.path.join(tmp, SCRIPT), "--check"],
                       cwd=tmp, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def load(tmp, rel):
    with open(os.path.join(tmp, rel), encoding="utf-8") as f:
        return json.load(f)


def dump(tmp, rel, o):
    with open(os.path.join(tmp, rel), "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
        f.write("\n")


def sync_page(tmp):
    """Re-render the page from the mutated JSON, so the arithmetic legs have to fire.

    Without this every JSON mutation is caught by the (weaker) page-differs leg and the
    identity/verdict legs are never exercised -- the negative control would be measuring
    the wrong guard.
    """
    code = (
        "import json,sys;"
        "sys.path.insert(0,sys.argv[1]+'/scripts');"
        "import two_book_cb_factor_overlap as M;"
        "o=json.load(open(sys.argv[1]+'/results/two_book_cb_factor_overlap.json',encoding='utf-8'));"
        "open(sys.argv[1]+'/research/TWO-BOOK-CB-FACTOR-OVERLAP.md','w',encoding='utf-8')"
        ".write(M.render_md(o))"
    )
    p = subprocess.run([sys.executable, "-c", code, tmp], cwd=tmp,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, "render failed: %s" % (p.stderr or p.stdout)


def patch_md(tmp, old, new):
    p = os.path.join(tmp, FACE_MD)
    with open(p, encoding="utf-8") as f:
        s = f.read()
    assert s.count(old) >= 1, "md anchor missing: %r" % old[:40]
    with open(p, "w", encoding="utf-8") as f:
        f.write(s.replace(old, new, 1))


def leg(name, fn, want_rc, want_word=""):
    tmp = tempfile.mkdtemp(prefix="cbfo-negctl-")
    try:
        build_tree(tmp)
        if fn is not None:
            fn(tmp)
        rc, out = run_check(tmp)
        good = (rc == want_rc) and (want_word in out if want_word else True)
        print(("  ok   " if good else "  FAIL ") + "%s rc=%d want=%d %s"
              % (name, rc, want_rc, ("| " + out.strip().splitlines()[-1][:90]) if out.strip() else ""))
        return good
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ok = 0
    legs = []

    legs.append(leg("L1 untouched copy is clean", None, 0, "CHECK OK"))

    def l2(tmp):
        patch_md(tmp, "β = 0.517", "β = 0.527")
    legs.append(leg("L2 one digit changed on the page", l2, 4, "page differs"))

    def l3(tmp):
        o = load(tmp, FACE_JSON)
        o["verdict"] = "THE_CB_ETFS_ARE_A_STAND_IN_FOR_THE_CB_BOOK"
        dump(tmp, FACE_JSON, o)
        sync_page(tmp)
    legs.append(leg("L3 flipped verdict", l3, 4, "its own numbers say"))

    def l4(tmp):
        o = load(tmp, FACE_JSON)
        o["duplicate"]["beta_weighted_dup_pp"] = 0.046762
        dump(tmp, FACE_JSON, o)
        sync_page(tmp)
    legs.append(leg("L4 duplicate no longer 0.7*beta*mean_w", l4, 4, "CHECK FAILED"))

    def l5(tmp):
        o = load(tmp, FACE_JSON)
        o["duplicate"]["over_cut_pp"] = 0.0
        dump(tmp, FACE_JSON, o)
        sync_page(tmp)
    legs.append(leg("L5 over_cut no longer nominal minus beta", l5, 4, "over_cut"))

    def l6(tmp):
        o = load(tmp, FACE_JSON)
        o["inputs"]["parent_exposure"] = "0" * 16
        dump(tmp, FACE_JSON, o)
        sync_page(tmp)
    legs.append(leg("L6 forged parent digest", l6, 3, "STALE"))

    def l7(tmp):
        o = load(tmp, FACE_JSON)
        o["rule"]["corrected_min"] = -0.05
        dump(tmp, FACE_JSON, o)
        sync_page(tmp)
    legs.append(leg("L7 sleeve goes negative", l7, 4, "negative"))

    def l8(tmp):
        os.remove(os.path.join(tmp, FACE_MD))
    legs.append(leg("L8 page missing", l8, 3, "STALE"))

    def l9(tmp):
        o = load(tmp, FACE_JSON)
        o["factor"]["beta"] = o["factor"]["beta"] * 1.2
        dump(tmp, FACE_JSON, o)
        sync_page(tmp)
    legs.append(leg("L9 beta no longer rho*s_b/s_a", l9, 4, "rho*s_b/s_a"))

    def l10(tmp):
        o = load(tmp, FACE_JSON)
        o["duplicate"]["parent_gap"] = 0.05
        dump(tmp, FACE_JSON, o)
        sync_page(tmp)
    legs.append(leg("L10 reuse no longer lands on the parent", l10, 4, "reproduce"))

    ok = sum(1 for x in legs if x)
    print("negctl %d/%d PASS" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


if __name__ == "__main__":
    sys.exit(main())
