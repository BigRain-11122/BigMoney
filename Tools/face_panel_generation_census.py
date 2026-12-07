"""Panel-generation census: which product faces are still priced on an older panel?

r2583 bm-c.  Born from r2582's addendum.  When the wide panel jumped 2026-12-04 ->
2026-12-07, the full smoke went red on 49 legs, and the honest question -- "how many
faces are still on the 12-04 panel, and which ones?" -- took forty minutes of
leg-by-leg archaeology.  Every face already writes `panel.digest` (r1249) and nothing
read them all back at once.

This face is a CENSUS, not a gate.  It answers three things and refuses to answer a
fourth:

  * live generation  = the canonical reader's digest (`etf_book_forward.panel_stamp`),
                       never a second digest implementation (r1249)
  * per-face generation = `panel.digest` or `panel_digest` (dict or bare string) and
                       the face's own `evidence_cutoff` / `as_of` / `asof`
  * verdict          = ONE_GENERATION | GENERATIONS_DIVERGE | NO_STAMPS

and it refuses to call an unreadable face fresh: a file that will not parse, or a face
that carries no digest, is UNSTAMPED.  "I could not check" and "I checked and it is
fine" must never be printed by the same word (r98 / E318 family).

What it deliberately does NOT do: it does not judge whether a laggard is *wrong*.  A
face priced on 12-04 may be honestly describing a 12-04 decision (a monthly book, a
frozen adjudication).  The census says which generation each face names; whether that
generation is the right one for that face is the face's own check (r1852: the producer
already judged, a reader must not re-judge it).

Usage
    python Tools/face_panel_generation_census.py run        # write json + md
    python Tools/face_panel_generation_census.py --check     # rc3 on md drift
    python Tools/face_panel_generation_census.py --selftest  # offline legs, no tree write
    python Tools/face_panel_generation_census.py --json      # print the face to stdout
    python Tools/face_panel_generation_census.py run --laggards 25

Exit: 0 ok, 2 mechanism failure, 3 --check drift.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import io
import json
import os
import sys
import tempfile
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_JSON = os.path.join(ROOT, "results", "face_panel_generation_census.json")
OUT_MD = os.path.join(ROOT, "research", "FACE-PANEL-GENERATION-CENSUS.md")

# Directories that are not product faces: scratch, quarantined, or smoke transcripts.
SKIP_PARTS = (
    os.sep + "_quarantine" + os.sep,
    os.sep + "logs" + os.sep,
    os.sep + "paper_export" + os.sep,
)
SKIP_PREFIX = ("_smoke_", "_r2", "_gate_origin", "_lyr_names")

# Every spelling this repo really emits on a priced face, most specific first.
# `last_bar` is what the panel block itself carries (r1249 stamp shape).
CUTOFF_KEYS = ("evidence_cutoff", "as_of", "asof", "cutoff", "priced_last_bar", "last_bar", "bar")


# --------------------------------------------------------------------- helpers
def _now_iso():
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def _digest_of(doc):
    """`panel.digest` (preferred) or a `panel_digest` that may be a dict or a
    bare string.  Returns (digest, panel_block) -- panel_block is whatever the
    face published under `panel`, or {} when it published none."""
    pan = doc.get("panel")
    block = pan if isinstance(pan, dict) else {}
    dg = block.get("digest")
    if not isinstance(dg, str) or not dg:
        alt = doc.get("panel_digest")
        if isinstance(alt, dict):
            alt = alt.get("digest")
        dg = alt if isinstance(alt, str) and alt else None
    return dg, block


def _cutoff_of(doc, block):
    for key in CUTOFF_KEYS:
        for src in (block, doc):
            v = src.get(key) if isinstance(src, dict) else None
            if isinstance(v, str) and v.strip():
                return v.strip()[:10]
    return None


def _skip(rel):
    low = rel.replace("/", os.sep)
    if any(part in os.sep + low for part in SKIP_PARTS):
        return True
    base = os.path.basename(rel)
    return base.startswith(SKIP_PREFIX)


def scan_faces(root=None):
    """Every results/**/*.json that is a product face.  Returns a list of dicts
    with path/digest/cutoff, plus an `unstamped` count and `unreadable` list."""
    root = root or ROOT
    rows, unstamped, unreadable = [], 0, []
    for path in sorted(glob.glob(os.path.join(root, "results", "**", "*.json"), recursive=True)):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        if _skip(rel):
            continue
        try:
            with io.open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except Exception:                                            # noqa: BLE001
            unreadable.append(rel)
            continue
        if not isinstance(doc, dict):
            continue
        dg, block = _digest_of(doc)
        if not dg:
            unstamped += 1
            continue
        rows.append({
            "face": rel,
            "digest": dg,
            "generation": dg[:16],
            "cutoff": _cutoff_of(doc, block),
            "bytes": os.path.getsize(path),
            "mtime": datetime.fromtimestamp(os.path.getmtime(path)).astimezone()
                            .replace(microsecond=0).isoformat(),
        })
    return rows, unstamped, unreadable


def live_generation():
    """The live panel digest from the canonical reader (r1249).  Never a second
    implementation.  Returns (digest, last_bar, how) where how names the source."""
    try:
        import etf_book_forward as F                                # noqa: WPS433
        stamp = F.panel_stamp(load=True) or {}
        if stamp.get("digest"):
            return stamp["digest"], stamp.get("last_bar"), "canonical_reader"
    except Exception:                                                # noqa: BLE001
        pass
    return None, None, "canonical_reader_unavailable"


def majority_generation(rows):
    """Fallback only: the generation most faces name, tie-broken by the newest
    cutoff it carries.  Labelled as a fallback in the face -- a census that
    silently promoted a majority to 'live' would be inventing a verdict."""
    tally = {}
    for r in rows:
        key = r["generation"]
        item = tally.setdefault(key, {"n": 0, "cutoff": ""})
        item["n"] += 1
        if r["cutoff"] and r["cutoff"] > item["cutoff"]:
            item["cutoff"] = r["cutoff"]
    if not tally:
        return None, None
    best = sorted(tally.items(), key=lambda kv: (kv[1]["cutoff"], kv[1]["n"]), reverse=True)[0]
    return best[0], (best[1]["cutoff"] or None)


def build(rows, live_digest, live_bar, how, laggards_n=20):
    """Assemble the face.  Pure function of its inputs so selftest can drive every
    branch with synthetic rows and no tree access."""
    live_gen = live_digest[:16] if isinstance(live_digest, str) and live_digest else None
    generations = {}
    for r in rows:
        g = generations.setdefault(r["generation"], {
            "generation": r["generation"],
            "n_faces": 0,
            "cutoffs": set(),
            "is_live": r["generation"] == live_gen,
        })
        g["n_faces"] += 1
        if r["cutoff"]:
            g["cutoffs"].add(r["cutoff"])
    gen_rows = []
    for g in generations.values():
        gen_rows.append({
            "generation": g["generation"],
            "n_faces": g["n_faces"],
            "cutoffs": sorted(g["cutoffs"]),
            "is_live": g["is_live"],
        })
    gen_rows.sort(key=lambda g: (not g["is_live"], -g["n_faces"], g["generation"]))

    laggards = [r for r in rows if live_gen and r["generation"] != live_gen]
    laggards.sort(key=lambda r: (r["cutoff"] or "", r["face"]), reverse=True)

    if not rows:
        verdict = "NO_STAMPS"
    elif live_gen is None:
        verdict = "LIVE_GENERATION_UNKNOWN"
    elif not laggards:
        verdict = "ONE_GENERATION"
    else:
        verdict = "GENERATIONS_DIVERGE"

    return {
        "tool": "face_panel_generation_census",
        "generated": _now_iso(),
        "question": "which product faces are still priced on an older panel generation?",
        "live": {
            "digest": live_digest,
            "generation": live_gen,
            "last_bar": live_bar,
            "source": how,
        },
        "n_faces": len(rows),
        "n_generations": len(gen_rows),
        "n_laggards": len(laggards),
        "verdict": verdict,
        "generations": gen_rows,
        "laggards": laggards[:laggards_n],
        "laggards_total": len(laggards),
    }


def render_md(face):
    """Byte-stable markdown: no wall-clock field, so --check can compare renders.
    (`generated` lives in the json only -- r2386: a wall clock inside a checked
    page makes every run a drift.)"""
    live = face["live"]
    out = []
    out.append("# 面代际普查 · Panel-generation census")
    out.append("")
    out.append("> 一个问题：**还有多少张产品面停在旧面板上，是哪几张？**")
    out.append("> 这是普查不是门 —— 停在旧代的面可能正在诚实描述旧代的决定（月度书、冻结裁定）。")
    out.append("> 判它「对不对」是那张面自己的 check（r1852）。")
    out.append("")
    out.append("## 活面板")
    out.append("")
    out.append("| 字段 | 值 |")
    out.append("| --- | --- |")
    out.append("| 代际 | `%s` |" % (live.get("generation") or "UNKNOWN"))
    out.append("| digest | `%s` |" % (live.get("digest") or "UNKNOWN"))
    out.append("| 尾 bar | %s |" % (live.get("last_bar") or "—"))
    out.append("| 来源 | %s |" % live.get("source"))
    out.append("")
    out.append("## 判词")
    out.append("")
    out.append("**%s** — %d 张带戳面 / %d 个代际 / %d 张落后。"
               % (face["verdict"], face["n_faces"], face["n_generations"],
                  face["n_laggards"]))
    out.append("")
    out.append("## 代际分布")
    out.append("")
    out.append("| 代际 | 面数 | evidence_cutoff | 活代 |")
    out.append("| --- | --- | --- | --- |")
    for g in face["generations"]:
        out.append("| `%s` | %d | %s | %s |"
                   % (g["generation"], g["n_faces"],
                      ", ".join(g["cutoffs"]) or "—",
                      "**是**" if g["is_live"] else ""))
    out.append("")
    if face["laggards"]:
        out.append("## 落后清单（前 %d / 共 %d）" % (len(face["laggards"]), face["laggards_total"]))
        out.append("")
        out.append("| 面 | 代际 | 定价日 | 落盘 |")
        out.append("| --- | --- | --- | --- |")
        for r in face["laggards"]:
            out.append("| `%s` | `%s` | %s | %s |"
                       % (r["face"], r["generation"], r["cutoff"] or "—", r["mtime"]))
        out.append("")
    else:
        out.append("没有落后面 —— 所有带戳面都写着同一个代际。")
        out.append("")
    out.append("## 怎么读这张面")
    out.append("")
    out.append("* 落后 ≠ 坏面。先看那张面自己的 `--check`：它若说 STALE，写手就在链上，重跑它；")
    out.append("  它若说 CHECK OK，那它描述的世界就是那个代际，**别为了变绿去改它的口径**。")
    out.append("* 一张面**没有** `panel.digest` 时本普查不猜它的代际（UNSTAMPED 计数在 json 里）。")
    out.append("* 活代际只认 `etf_book_forward.panel_stamp` 这一个读者（r1249），本工具不实现第二份摘要。")
    out.append("")
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------- selftest
def _row(face, gen, cutoff=None):
    return {"face": face, "digest": gen + "0" * max(0, 16 - len(gen)),
            "generation": gen, "cutoff": cutoff, "bytes": 10, "mtime": "2026-12-07T20:00:00+08:00"}


def selftest():
    """Every branch driven by synthetic rows; no tree write, no panel load."""
    legs, n = [], 0

    def chk(name, cond):
        nonlocal n
        n += 1
        legs.append((n, name, bool(cond)))

    live = "aaaaaaaaaaaaaaaa"

    # L1 all live -> ONE_GENERATION
    f = build([_row("results/a.json", live), _row("results/b.json", live)], live, "2026-12-07", "canonical_reader")
    chk("L1 全在活代 = ONE_GENERATION", f["verdict"] == "ONE_GENERATION" and f["n_laggards"] == 0)

    # L2 one laggard -> GENERATIONS_DIVERGE and it is named
    f = build([_row("results/a.json", live), _row("results/old.json", "bbbbbbbbbbbbbbbb", "2026-12-04")],
              live, "2026-12-07", "canonical_reader")
    chk("L2 一张落后 = GENERATIONS_DIVERGE", f["verdict"] == "GENERATIONS_DIVERGE" and f["n_laggards"] == 1)
    chk("L2b 落后清单点名到具体面", f["laggards"][0]["face"] == "results/old.json")

    # L3 no faces -> NO_STAMPS (not "one generation")
    f = build([], live, "2026-12-07", "canonical_reader")
    chk("L3 零张带戳面 = NO_STAMPS", f["verdict"] == "NO_STAMPS")

    # L4 live unknown -> never claims a verdict it cannot defend
    f = build([_row("results/a.json", live)], None, None, "canonical_reader_unavailable")
    chk("L4 活代读不到 = LIVE_GENERATION_UNKNOWN（不冒充通过）",
        f["verdict"] == "LIVE_GENERATION_UNKNOWN")

    # L5 digest in a dict-shaped panel_digest
    doc = {"panel_digest": {"digest": "cccccccccccccccc"}}
    chk("L5 panel_digest 为 dict 时仍能读出代际", _digest_of(doc)[0] == "cccccccccccccccc")

    # L6 panel.digest wins over panel_digest
    doc = {"panel": {"digest": "dddddddddddddddd"}, "panel_digest": "eeeeeeeeeeeeeeee"}
    chk("L6 panel.digest 优先于 panel_digest", _digest_of(doc)[0] == "dddddddddddddddd")

    # L7 cutoff falls back through the spellings this repo really emits
    chk("L7 cutoff 能读 as_of", _cutoff_of({"as_of": "2026-12-04T00:00:00"}, {}) == "2026-12-04")
    chk("L7b cutoff 能读 panel.last_bar",
        _cutoff_of({"panel": {"last_bar": "2026-12-07"}}, {"last_bar": "2026-12-07"}) == "2026-12-07")
    chk("L7c 没有 cutoff = None 而不是空串", _cutoff_of({}, {}) is None)

    # L8 一张面没戳 = 不猜代际
    chk("L8 无 digest 面不进入带戳集", _digest_of({"foo": 1})[0] is None)

    # L9 render is byte-stable across two calls (no wall clock in the md)
    f = build([_row("results/a.json", live), _row("results/old.json", "bbbbbbbbbbbbbbbb", "2026-12-04")],
              live, "2026-12-07", "canonical_reader")
    chk("L9 渲染两次字节恒等（md 里没有墙钟）", render_md(f) == render_md(f))

    # L10 md carries the verdict word and the laggard path
    md = render_md(f)
    chk("L10 md 印出判词与落后面", "GENERATIONS_DIVERGE" in md and "results/old.json" in md)

    # L11 skip rules: smoke transcripts and quarantines are not product faces
    chk("L11 _smoke_ 转录不算产品面", _skip("results/_smoke_r2583.out.txt"))
    chk("L11b _quarantine 不算产品面", _skip("results/_quarantine/x.json"))
    chk("L11c 普通产品面不被跳过", not _skip("results/etf_book_vol_target_gate.json"))

    # L12 majority fallback is labelled, never silently promoted
    gen, cut = majority_generation([_row("a", live, "2026-12-07"), _row("b", "bbbbbbbbbbbbbbbb", "2026-12-04")])
    chk("L12 多数兜底取 cutoff 最新那一代", gen == live and cut == "2026-12-07")

    # L13 laggard cap keeps the face readable but the total honest
    many = [_row("results/f%02d.json" % i, "bbbbbbbbbbbbbbbb", "2026-12-04") for i in range(30)]
    f = build(many, live, "2026-12-07", "canonical_reader", laggards_n=5)
    chk("L13 落后清单可截断但总数如实", len(f["laggards"]) == 5 and f["laggards_total"] == 30)

    ok = all(c for _, _, c in legs)
    print("face_panel_generation_census selftest: %d/%d %s"
          % (sum(1 for _, _, c in legs if c), len(legs), "PASS" if ok else "FAIL"))
    for num, name, cond in legs:
        if not cond:
            print("  FAIL L%d %s" % (num, name))
    return 0 if ok else 1


# --------------------------------------------------------------------- commands
def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def run(laggards_n=20, quiet=False):
    rows, unstamped, unreadable = scan_faces()
    digest, bar, how = live_generation()
    if digest is None and rows:
        gen, cut = majority_generation(rows)
        how = "majority_fallback (canonical reader unavailable)"
        face = build(rows, gen + "0" * max(0, 16 - len(gen)), cut, how, laggards_n)
    else:
        face = build(rows, digest, bar, how, laggards_n)
    face["unstamped_faces"] = unstamped
    face["unreadable_faces"] = unreadable[:20]
    face["n_unreadable"] = len(unreadable)
    _write(OUT_JSON, json.dumps(face, ensure_ascii=False, indent=1) + "\n")
    _write(OUT_MD, render_md(face))
    if not quiet:
        print("%s — %d 张带戳面 / %d 代 / %d 落后 (活代 %s)"
              % (face["verdict"], face["n_faces"], face["n_generations"],
                 face["n_laggards"], face["live"]["generation"]))
        print("evidence -> %s" % os.path.relpath(OUT_JSON, ROOT))
    return 0


def check():
    """rc0 when the committed page still equals a fresh render, rc3 on drift."""
    if not os.path.isfile(OUT_MD):
        print("MISSING: %s" % os.path.relpath(OUT_MD, ROOT))
        return 3
    rows, unstamped, unreadable = scan_faces()
    digest, bar, how = live_generation()
    if digest is None and rows:
        gen, cut = majority_generation(rows)
        face = build(rows, gen + "0" * max(0, 16 - len(gen)), cut, how, 20)
    else:
        face = build(rows, digest, bar, how, 20)
    fresh = render_md(face)
    with io.open(OUT_MD, encoding="utf-8") as fh:
        on_disk = fh.read()
    if fresh != on_disk:
        print("DRIFT: %s != a fresh render" % os.path.relpath(OUT_MD, ROOT))
        print("  run `python Tools/face_panel_generation_census.py run` to re-publish")
        return 3
    print("CHECK OK: %s — %d 张带戳面 / %d 落后"
          % (face["verdict"], face["n_faces"], face["n_laggards"]))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="panel-generation census")
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--check", action="store_true", help="alias for the check subcommand")
    ap.add_argument("--selftest", action="store_true", help="offline legs")
    ap.add_argument("--json", action="store_true", help="print the face to stdout")
    ap.add_argument("--laggards", type=int, default=20)
    args = ap.parse_args(argv)
    try:
        if args.selftest or args.cmd == "selftest":
            return selftest()
        if args.check or args.cmd == "check":
            return check()
        if args.json:
            return run(laggards_n=args.laggards, quiet=True) or _print_face()
        return run(laggards_n=args.laggards)
    except Exception as exc:                                         # noqa: BLE001
        print("MECHANISM FAILURE: %s: %s" % (type(exc).__name__, exc))
        return 2


def _print_face():
    with io.open(OUT_JSON, encoding="utf-8") as fh:
        print(fh.read())
    return 0


if __name__ == "__main__":
    sys.exit(main())
