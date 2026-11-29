"""负控：r2269 的转债 β 稳定性面，九条腿全部在系统临时副本上跑，真面零触碰。

每条腿拷一份新树（scripts/ + results/ + research/），改一处，跑 --check，断言返回码与
输出里的词。JSON 类篡改之后一律先用模块自己重渲染页面（sync_page），否则篡改会先被
「页面与自己渲染不一致」那条弱腿拦下，而真正要测的算术/判词腿从未被 exercise ——
那样负控就测错了守卫。最后 finally 清目录；任何一步失败只影响临时件。

  python qa/two_book_cb_beta_stability_negctl.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join("scripts", "two_book_cb_beta_stability.py")
FACE_JSON = os.path.join("results", "two_book_cb_beta_stability.json")
FACE_MD = os.path.join("research", "TWO-BOOK-CB-BETA-STABILITY.md")
PARENTS = [os.path.join("results", "two_book_cb_factor_overlap.json"),
           os.path.join("results", "two_book_exposure_overlap.json"),
           os.path.join("results", "two_book_risk_budget.json")]
DEPS = [os.path.join("scripts", n) for n in (
    "two_book_cb_factor_overlap.py",
    "two_book_exposure_overlap.py",
    "two_book_risk_budget.py",
    "etf_composite_pf.py",
    "etf_equity_alpha.py",
)]


def build_tree(tmp):
    for rel in [SCRIPT, FACE_JSON, FACE_MD] + PARENTS + DEPS:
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
        "import two_book_cb_beta_stability as M;"
        "o=json.load(open(sys.argv[1]+'/results/two_book_cb_beta_stability.json',encoding='utf-8'));"
        "open(sys.argv[1]+'/research/TWO-BOOK-CB-BETA-STABILITY.md','w',encoding='utf-8')"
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
    tmp = tempfile.mkdtemp(prefix="r2269neg_")
    try:
        build_tree(tmp)
        rc, out = fn(tmp)
        ok = rc == want_rc and (not want_word or want_word in out)
        print("%s %-52s rc=%d want=%d %s"
              % ("PASS" if ok else "FAIL", name, rc, want_rc,
                 ("| " + out.strip().splitlines()[-1][:90]) if out.strip() else ""))
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ok = [0]
    tot = [0]

    def run(name, fn, want_rc, want_word=""):
        tot[0] += 1
        if leg(name, fn, want_rc, want_word):
            ok[0] += 1

    run("clean copy", lambda t: run_check(t), 0, "CHECK OK")

    def hand_edit(t):
        patch_md(t, "β = **", "β = *8")
        return run_check(t)
    run("hand-edited page digit", hand_edit, 4, "page differs")

    def flip_verdict(t):
        o = load(t, FACE_JSON)
        o["money_verdict"] = ("THE_BETA_UNCERTAINTY_COSTS_MORE_THAN_HALF_A_POINT_OF_SLEEVE"
                              if o["money_verdict"].startswith("THE_BETA_UNCERTAINTY_IS")
                              else "THE_BETA_UNCERTAINTY_IS_WORTH_LESS_THAN_HALF_A_POINT_OF_SLEEVE")
        dump(t, FACE_JSON, o)
        sync_page(t)
        return run_check(t)
    run("flipped money verdict", flip_verdict, 4, "its own numbers say")

    def break_se(t):
        o = load(t, FACE_JSON)
        o["pooled"]["se"] = round(float(o["pooled"]["se"]) * 1.07, 6)
        dump(t, FACE_JSON, o)
        sync_page(t)
        return run_check(t)
    run("broken se identity", break_se, 4, "se")

    def break_gap(t):
        o = load(t, FACE_JSON)
        b = [x for x in o["states"]["buckets"] if x.get("gap_vs_rest") is not None][0]
        b["gap_vs_rest"] = round(float(b["gap_vs_rest"]) + 0.031, 6)
        dump(t, FACE_JSON, o)
        sync_page(t)
        return run_check(t)
    run("broken bucket gap identity", break_gap, 4, "gap")

    def break_noise(t):
        o = load(t, FACE_JSON)
        o["time"]["true_sd"] = round(float(o["time"]["true_sd"] or 0.0) + 0.05, 6)
        dump(t, FACE_JSON, o)
        sync_page(t)
        return run_check(t)
    run("broken variance decomposition", break_noise, 4, "true_sd")

    def break_reuse(t):
        o = load(t, FACE_JSON)
        o["parent"]["beta"] = round(float(o["pooled"]["beta"]) + 0.083, 6)
        dump(t, FACE_JSON, o)
        sync_page(t)
        return run_check(t)
    run("pooled beta no longer the parent's", break_reuse, 4, "is not the parent")

    def forge_sha(t):
        o = load(t, FACE_JSON)
        o["parent"]["sha16"] = "0" * 16
        dump(t, FACE_JSON, o)
        sync_page(t)
        return run_check(t)
    run("forged parent digest", forge_sha, 3, "STALE")

    def drop_face(t):
        os.remove(os.path.join(t, FACE_MD))
        return run_check(t)
    run("face missing", drop_face, 3, "face missing")

    print("negctl %d/%d PASS" % (ok[0], tot[0]))
    return 0 if ok[0] == tot[0] else 1


if __name__ == "__main__":
    sys.exit(main())
