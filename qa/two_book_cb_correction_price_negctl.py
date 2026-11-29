"""负控：r2272 的「修正值多少钱」面，六条腿全部在系统临时副本上跑，真面零触碰。

每条腿拷一份新树（scripts/ + results/ + research/ + 两份父面），改一处，跑 --check，断言
返回码与输出里的词。JSON 类篡改之后一律先用模块自己重渲染页面（sync_page），否则篡改会先
被「页面与自己渲染不一致」那条弱腿拦下，而真正要测的算术/判词腿从未被 exercise —— 那样负
控就测错了守卫（r2268/r2271 两犯）。

  python qa/two_book_cb_correction_price_negctl.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join("scripts", "two_book_cb_correction_price.py")
FACE_JSON = os.path.join("results", "two_book_cb_correction_price.json")
FACE_MD = os.path.join("research", "TWO-BOOK-CB-CORRECTION-PRICE.md")
PARENTS = [os.path.join("results", "two_book_cb_factor_overlap.json"),
           os.path.join("results", "two_book_joint_drawdown.json")]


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
    """Re-render the page from the mutated JSON so the arithmetic legs must fire."""
    code = (
        "import json,sys;"
        "sys.path.insert(0,sys.argv[1]+'/scripts');"
        "import two_book_cb_correction_price as M;"
        "o=json.load(open(sys.argv[1]+'/results/two_book_cb_correction_price.json',encoding='utf-8'));"
        "open(sys.argv[1]+'/research/TWO-BOOK-CB-CORRECTION-PRICE.md','w',encoding='utf-8')"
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
    tmp = tempfile.mkdtemp(prefix="r2272neg_")
    try:
        build_tree(tmp)
        rc, out = fn(tmp)
        ok = rc == want_rc and (not want_word or want_word in out)
        tail = out.strip().splitlines()[-1][:100] if out.strip() else ""
        print("%s %-46s rc=%d want=%d | %s"
              % ("PASS" if ok else "FAIL", name, rc, want_rc, tail))
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    results = []

    def l_clean(tmp):
        return run_check(tmp)

    def l_page_edited(tmp):
        patch_md(tmp, "R2 按 β=", "R2 按 beta=")
        return run_check(tmp)

    def l_judge_flipped(tmp):
        o = load(tmp, FACE_JSON)
        o["judge"][1] = "THE_CORRECTION_PAYS_9.99_PP"
        dump(tmp, FACE_JSON, o)
        sync_page(tmp)
        return run_check(tmp)

    def l_beta_gate_broken(tmp):
        o = load(tmp, FACE_JSON)
        o["gates"]["beta_gap"] = 0.5
        dump(tmp, FACE_JSON, o)
        sync_page(tmp)
        return run_check(tmp)

    def l_scale_broken(tmp):
        o = load(tmp, FACE_JSON)
        o["arms"]["R2_beta_hat"]["scale_to_target"] = 1.0
        dump(tmp, FACE_JSON, o)
        sync_page(tmp)
        return run_check(tmp)

    def l_parent_forged(tmp):
        p = os.path.join(tmp, PARENTS[0])
        with open(p, "a", encoding="utf-8") as f:
            f.write("\n")
        return run_check(tmp)

    def l_face_missing(tmp):
        os.remove(os.path.join(tmp, FACE_JSON))
        return run_check(tmp)

    results.append(leg("clean copy", l_clean, 0, "CHECK OK"))
    results.append(leg("page edited by hand", l_page_edited, 4, "page is not the re-render"))
    results.append(leg("judge flipped", l_judge_flipped, 4,
                       "judge does not follow from the published numbers"))
    results.append(leg("beta gate broken", l_beta_gate_broken, 4, "published beta"))
    results.append(leg("scale identity broken", l_scale_broken, 4, "scale_to_target"))
    results.append(leg("parent moved underneath", l_parent_forged, 3, "STALE"))
    results.append(leg("face missing", l_face_missing, 3, "face missing"))

    ok = sum(1 for r in results if r)
    print("%d/%d PASS" % (ok, len(results)))
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
