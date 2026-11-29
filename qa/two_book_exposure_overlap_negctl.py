#!/usr/bin/env python3
"""Negative controls for `scripts/two_book_exposure_overlap.py --check`.

Every leg runs on a *copy* of the published faces in a temp dir; the real faces are never
written.  A check that cannot go red is not a check.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD_PATH = os.path.join(ROOT, "scripts", "two_book_exposure_overlap.py")


def load_module():
    spec = importlib.util.spec_from_file_location("tbeo", MOD_PATH)
    m = importlib.util.module_from_spec(spec)
    sys.modules["tbeo"] = m
    spec.loader.exec_module(m)
    return m


def run_check(m, js_path, md_path):
    m.OUT_JSON = js_path
    m.OUT_MD = md_path
    return m.check()


def main() -> int:
    m = load_module()
    real_js, real_md = m.OUT_JSON, m.OUT_MD
    if not (os.path.exists(real_js) and os.path.exists(real_md)):
        print("negative control needs the published faces; run --write first")
        return 2

    tmp = tempfile.mkdtemp(prefix="tbeo_negctl_")
    base_js = os.path.join(tmp, "face.json")
    base_md = os.path.join(tmp, "page.md")
    shutil.copyfile(real_js, base_js)
    shutil.copyfile(real_md, base_md)

    legs = []

    def leg(name, rc, want):
        legs.append((name, rc, want, rc == want))

    # L1 untouched copy -> rc0
    leg("untouched copy", run_check(m, base_js, base_md), 0)

    def mutate_face(fn, name, want):
        js = os.path.join(tmp, name.replace(" ", "_") + ".json")
        shutil.copyfile(base_js, js)
        with open(js, "r", encoding="utf-8") as f:
            o = json.load(f)
        fn(o)
        with open(js, "w", encoding="utf-8") as f:
            json.dump(o, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        leg(name, run_check(m, js, base_md), want)

    # L2 mean moved -> exposure arithmetic no longer reproduces
    def m2(o):
        o["wallet_convertible_exposure"]["mean"] = round(o["wallet_convertible_exposure"]["mean"] * 1.1, 6)
    mutate_face(m2, "hand-moved mean", 4)

    # L3 verdict word swapped -> cannot recompute
    def m3(o):
        o["verdicts"][0] = "THE_THIRTY_PERCENT_IS_HONEST_IN_THIS_WINDOW"
    mutate_face(m3, "hand-swapped verdict", 4)

    # L4 sleeve rule arithmetic broken
    def m4(o):
        o["sleeve_rule"]["max_cut_pp"] = round((o["sleeve_rule"]["max_cut_pp"] or 0.1) * 1.5, 6)
    mutate_face(m4, "hand-moved max_cut_pp", 4)

    # L5 forged input digest -> STALE
    def m5(o):
        o["inputs"]["cb_panel"]["sha16"] = "deadbeefdeadbeef"
    mutate_face(m5, "forged input digest", 3)

    # L6 page hand-edited: a digit changed
    md6 = os.path.join(tmp, "page_digit.md")
    txt = open(base_md, "r", encoding="utf-8").read()
    if "%" in txt:
        txt6 = txt.replace("%", "%", 1)
        import re
        txt6 = re.sub(r"(\d)\.(\d{2})%", lambda mo: mo.group(1) + ".9" + mo.group(2) + "%", txt, count=1)
    else:
        txt6 = txt + " "
    with open(md6, "w", encoding="utf-8") as f:
        f.write(txt6)
    leg("hand-edited page digit", run_check(m, base_js, md6), 4)

    # L7 page verbatim lost: a verdict word deleted
    md7 = os.path.join(tmp, "page_no_word.md")
    with open(base_md, "r", encoding="utf-8") as f:
        t7 = f.read()
    with open(real_js, "r", encoding="utf-8") as f:
        v0 = json.load(f)["verdicts"][0]
    t7 = t7.replace(v0, "SOMETHING_ELSE", 1)
    with open(md7, "w", encoding="utf-8") as f:
        f.write(t7)
    leg("page missing a verdict word", run_check(m, base_js, md7), 4)

    # L8 face deleted -> STALE, and it must not crash
    leg("face missing", run_check(m, os.path.join(tmp, "nope.json"), base_md), 3)

    shutil.rmtree(tmp, ignore_errors=True)
    # restore the real paths in the module (hygiene; the process exits anyway)
    m.OUT_JSON, m.OUT_MD = real_js, real_md

    bad = 0
    for name, rc, want, ok in legs:
        if not ok:
            bad += 1
        print("%-32s rc=%s want=%s %s" % (name, rc, want, "PASS" if ok else "FAIL"))
    print("%d/%d PASS" % (len(legs) - bad, len(legs)))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
