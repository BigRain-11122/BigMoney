"""负控：r2271 的窗口敏感性面，十条腿全部在系统临时副本上跑，真面零触碰。

每条腿拷一份新树（scripts/ + results/ + research/），改一处，跑 --check，断言返回码
与输出里的词。JSON 类篡改之后一律先用模块自己重渲染页面（sync_page），否则篡改会先被
「页面与自己渲染不一致」那条弱腿拦下，而真正要测的算术/判词腿从未被 exercise ——
那样负控就测错了守卫。最后 finally 清目录；任何一步失败只影响临时件。

  python qa/two_book_cb_beta_window_negctl.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join("scripts", "two_book_cb_beta_window.py")
FACE_JSON = os.path.join("results", "two_book_cb_beta_window.json")
FACE_MD = os.path.join("research", "TWO-BOOK-CB-BETA-WINDOW.md")
PARENTS = [os.path.join("results", "two_book_cb_beta_stability.json"),
           os.path.join("results", "two_book_cb_factor_overlap.json")]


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
        "import two_book_cb_beta_window as M;"
        "o=json.load(open(sys.argv[1]+'/results/two_book_cb_beta_window.json',encoding='utf-8'));"
        "open(sys.argv[1]+'/research/TWO-BOOK-CB-BETA-WINDOW.md','w',encoding='utf-8')"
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
    tmp = tempfile.mkdtemp(prefix="r2271neg_")
    try:
        build_tree(tmp)
        rc, out = fn(tmp)
        ok = rc == want_rc and (not want_word or want_word in out)
        print("%s %-50s rc=%d want=%d %s"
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
        patch_md(t, "逐日读数的额度误差平均", "逐日读数的额度误差均")
        return run_check(t)
    run("hand-edited page text", hand_edit, 4, "page differs")

    def flip_verdict(t):
        o = load(t, FACE_JSON)
        o["sixty_verdict"] = ("THE_PARENTS_SIXTY_IS_AS_GOOD_AS_THE_BOTTOM"
                              if o["sixty_verdict"] != "THE_PARENTS_SIXTY_IS_AS_GOOD_AS_THE_BOTTOM"
                              else "A_DIFFERENT_WINDOW_BEATS_THE_PARENTS_SIXTY")
        dump(t, FACE_JSON, o)
        sync_page(t)
        return run_check(t)
    run("flipped 60-day verdict", flip_verdict, 4, "its own numbers say")

    def break_decomposition(t):
        o = load(t, FACE_JSON)
        o["curve"][1]["lag_mse_pp2"] = round(float(o["curve"][1]["lag_mse_pp2"]) + 0.40, 8)
        dump(t, FACE_JSON, o)
        sync_page(t)
        return run_check(t)
    run("broken variance decomposition", break_decomposition, 4, "decomposition")

    def lag_outside_interval(t):
        o = load(t, FACE_JSON)
        r = o["curve"][2]
        # move the lag point above its own interval floor, and keep the decomposition intact
        # so this leg exercises the interval guard rather than the arithmetic guard
        lag = round(float(r["lag_ci_hi_pp2"]) + 1.0, 8)
        r["lag_mse_pp2"] = lag
        r["lag_rmse_pp"] = round(lag ** 0.5, 6)
        r["mse_pp2"] = round(float(r["noise_mse"]) + float(r["fwd_mse"]) + lag, 8)
        r["rmse_pp"] = round(float(r["mse_pp2"]) ** 0.5, 6)
        o["curve"][2] = r
        dump(t, FACE_JSON, o)
        sync_page(t)
        return run_check(t)
    run("lag point outside its own interval", lag_outside_interval, 4, "outside its own interval")

    def different_sample(t):
        o = load(t, FACE_JSON)
        o["curve"][3]["n"] = int(o["curve"][3]["n"]) + 1
        dump(t, FACE_JSON, o)
        sync_page(t)
        return run_check(t)
    run("rows read on different days", different_sample, 4, "same days")

    def break_gate(t):
        o = load(t, FACE_JSON)
        o["reuse_gate"]["parent"]["se_mean_parent"] = 0.09
        dump(t, FACE_JSON, o)
        sync_page(t)
        return run_check(t)
    run("reuse gate no longer the parent's number", break_gate, 4, "reuse gate")

    def break_paired_60(t):
        o = load(t, FACE_JSON)
        o["paired_boot_60"]["point_pp"] = round(float(o["paired_boot_60"]["point_pp"]) - 0.9, 6)
        dump(t, FACE_JSON, o)
        sync_page(t)
        return run_check(t)
    run("60-day paired point is not best minus 60", break_paired_60, 4, "not best minus 60")

    def forge_sha(t):
        o = load(t, FACE_JSON)
        o["parents"]["stability"]["sha16"] = "0" * 16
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
