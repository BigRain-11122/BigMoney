"""How many of our published faces can even say what day their numbers are from?

Why this exists
---------------
r2296 audited the ten `file_fresh` probes on the block board and found five of
them judged freshness by file mtime because the face never prints a data day.
That finding was scoped to ten blocks. The question a reader actually needs
answered is the size of the hole: across every published face in results/, how
many say which session their numbers come from, how many only say when the file
was written, and how many say neither?

The two stamps are not the same measurement (r2296: an age red can be repaired
by `touch`, a data-day red cannot). So this census never collapses them: every
face lands in one of four cells, and the cells are printed side by side.

Scope rule
----------
Published faces only: top-level `results/*.json`, excluding names that start
with `_` (per-round scratch/probe convention). A nested-only date does not
count -- a reader reading the top of the file must see it.

Outputs results/results_face_dating_census.json + research/RESULTS_FACE_DATING_CENSUS.md.
Deterministic, zero network. `--check` re-derives and, when the face set moved,
says STALE (source moved) rather than pretending the script is wrong.

Usage:
  python scripts/results_face_dating_census.py run [--md]
  python scripts/results_face_dating_census.py --check
  python scripts/results_face_dating_census.py --selftest
"""
import argparse
import glob
import json
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(ROOT, "results")
OUT_JSON = os.path.join(ROOT, "results", "results_face_dating_census.json")
OUT_MD = os.path.join(ROOT, "research", "RESULTS_FACE_DATING_CENSUS.md")

# A key counts as a data day only when its value parses as a calendar date.
DATA_DAY_KEYS = [
    "evidence_cutoff", "cutoff", "asof", "asof_bar", "data_asof", "data_last",
    "last_bar", "bar_date", "panel_cutoff", "last_session", "session",
    "trade_date", "cutoff_date", "data_cutoff", "bars_through", "as_of",
]
# A key counts as a write stamp only when its value parses as a timestamp/date.
STAMP_KEYS = [
    "generated", "generated_at", "ts", "created", "built_at", "run_at",
]

YEAR_MIN, YEAR_MAX = 1990, 2100
DATE_MIN, DATE_MAX = 19900101, 21001231


def _as_date(v):
    """Return a YYYY-MM-DD string when v is a date-ish value, else None.

    Accepts '2026-11-27', '2026-11-27T09:00:00+08:00', '2026-11-27 09:00:00',
    and 8-digit ints/strings. Rejects prose, nulls, bools and out-of-range years
    (a face that says `generated: "yes"` has not said what day it is).
    """
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        s = str(v)
        if len(s) == 8 and s.isdigit() and DATE_MIN <= int(s) <= DATE_MAX:
            return "%s-%s-%s" % (s[:4], s[4:6], s[6:])
        return None
    if not isinstance(v, str):
        return None
    s = v.strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-" and s[:4].isdigit():
        try:
            y = int(s[:4])
        except ValueError:
            return None
        if YEAR_MIN <= y <= YEAR_MAX:
            return s[:10]
    return None


def classify_face(path, base=None):
    """One row per face: which of the two stamps it prints at the top level."""
    base = base or ROOT
    try:
        name = os.path.relpath(path, base)
    except ValueError:  # selftest runs on a temp dir on another drive
        name = os.path.basename(path)
    row = {"face": name.replace("\\", "/")}
    st = os.stat(path)
    row["mtime"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(st.st_mtime))
    row["age_h"] = round((time.time() - st.st_mtime) / 3600.0, 2)
    row["bytes"] = st.st_size
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception as exc:  # unreadable is its own cell, not a silent skip
        row.update(kind="UNREADABLE", data_day=None, stamp=None,
                   reason=type(exc).__name__)
        return row
    if not isinstance(doc, dict):
        row.update(kind="NOT_OBJECT", data_day=None, stamp=None,
                   reason="top level is %s" % type(doc).__name__)
        return row
    data_day = None
    for k in DATA_DAY_KEYS:
        d = _as_date(doc.get(k))
        if d:
            data_day = (k, d)
            break
    stamp = None
    for k in STAMP_KEYS:
        d = _as_date(doc.get(k))
        if d:
            stamp = (k, d)
            break
    if data_day and stamp:
        kind = "BOTH"
    elif data_day:
        kind = "DATA_DAY_ONLY"
    elif stamp:
        kind = "STAMP_ONLY"
    else:
        kind = "NEITHER"
    row.update(kind=kind, data_day=data_day, stamp=stamp)
    return row


def census(folder):
    paths = []
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        base = os.path.basename(path)
        if base.startswith("_"):
            continue
        if os.path.abspath(path) == os.path.abspath(OUT_JSON):
            continue
        paths.append(path)
    rows = [classify_face(p, folder) for p in paths]
    counts = {}
    for r in rows:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    n = len(rows)
    readable = [r for r in rows if r["kind"] in ("BOTH", "DATA_DAY_ONLY",
                                                 "STAMP_ONLY", "NEITHER")]
    says_day = sum(1 for r in readable if r["data_day"])
    says_stamp = sum(1 for r in readable if r["stamp"])
    key_vocab = {}
    for r in readable:
        if r["data_day"]:
            key_vocab[r["data_day"][0]] = key_vocab.get(r["data_day"][0], 0) + 1
    doc = {
        "face": "results_face_dating_census",
        "generated_by": "scripts/results_face_dating_census.py",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S+08:00", time.localtime()),
        "scope": "results/*.json, top-level only, excluding _* scratch and this face",
        "faces": n,
        "counts": counts,
        "shares": {
            "says_a_data_day": round(100.0 * says_day / n, 1) if n else 0.0,
            "says_a_write_stamp": round(100.0 * says_stamp / n, 1) if n else 0.0,
        },
        "data_day_key_vocabulary": dict(sorted(key_vocab.items(),
                                              key=lambda kv: -kv[1])),
        "criteria": {
            "top_level_only": True,
            "date_must_parse": True,
            "scratch_prefixed_with_underscore_excluded": True,
        },
        "rows": rows,
    }
    return doc


def render_md(doc):
    c = doc["counts"]
    n = doc["faces"]
    lines = [
        "# 我们发布的面，有几个说得出自己数的是哪一天",
        "",
        "面：`results/results_face_dating_census.json` · 脚本：`scripts/results_face_dating_census.py`",
        "",
        "r2296 只审了块看板上十条 `file_fresh` 探针，发现五条判的是文件钟不是数据日。本条问的是这个洞有多大：",
        "`results/` 下每一个**已发布**的面（顶层 `*.json`，去掉 `_` 开头的轮内草稿），在文件顶上有没有印「这数是哪天」和「这文件是哪天写的」。",
        "两个戳不是同一个测量——年龄能靠 `touch` 修，数据日不能（r2296）——所以这里不合并、不折算，四格并排印。",
        "",
        "<!-- RESULTS-FACE-DATING-CENSUS:BEGIN -->",
        "",
        "## 一句话",
        "",
        "%d 张面里，**%d 张（%.1f%%）说得出自己数的是哪一天**；%d 张（%.1f%%）在顶上印了写作时间戳"
        "（其中 %d 张同时印了数据日，%d 张只有时间戳）；**%d 张两个都没有**。"
        % (n, c.get("BOTH", 0) + c.get("DATA_DAY_ONLY", 0), doc["shares"]["says_a_data_day"],
           c.get("BOTH", 0) + c.get("STAMP_ONLY", 0), doc["shares"]["says_a_write_stamp"],
           c.get("BOTH", 0), c.get("STAMP_ONLY", 0), c.get("NEITHER", 0)),
        "",
        "## 四格",
        "",
        "| 格 | 含义 | 张数 |",
        "|---|---|---|",
        "| BOTH | 数据日 + 写作时间戳都有 | %d |" % c.get("BOTH", 0),
        "| DATA_DAY_ONLY | 只有数据日 | %d |" % c.get("DATA_DAY_ONLY", 0),
        "| STAMP_ONLY | 只有写作时间戳（年龄不等于数据日） | %d |" % c.get("STAMP_ONLY", 0),
        "| NEITHER | 两个都没有 | %d |" % c.get("NEITHER", 0),
        "| UNREADABLE / NOT_OBJECT | 读不开 / 顶层不是对象 | %d |"
        % (c.get("UNREADABLE", 0) + c.get("NOT_OBJECT", 0)),
        "",
        "## 数据日到底写在哪个键上",
        "",
    ]
    vocab = doc["data_day_key_vocabulary"]
    if vocab:
        lines += ["| 键 | 用它印数据日的面 |", "|---|---|"]
        for k, v in vocab.items():
            lines.append("| `%s` | %d |" % (k, v))
    else:
        lines.append("（没有任何面在顶层印数据日。）")
    lines += [
        "",
        "## 读法",
        "",
        "- 一张 `STAMP_ONLY` 的面**不是错的**：常量面、判决面可以没有数据日。但凡是「数字会随行情推进而变」的面，"
        "`STAMP_ONLY` 就意味着读者只能猜它读的是哪一天的盘——而这个猜法在周末必然说谎（r2296：C1 滞后 0 session 却红）。",
        "- `NEITHER` 是最贵的一格：连写作时间都没有，任何新鲜度检查都只能靠文件 mtime，也就是靠「有没有人碰过这个文件」。",
        "- 本面只量「有没有印」，**不判**印得对不对；`DATA_DAY_ONLY` 也照样可能是印错的日子（见 r1788/E685 族）。",
        "",
        "<!-- RESULTS-FACE-DATING-CENSUS:END -->",
        "",
        "`generated %s` · 范围：`%s`" % (doc["generated"], doc["scope"]),
        "",
    ]
    return "\n".join(lines)


def run(write_md):
    doc = census(RESULTS)
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    if write_md:
        with open(OUT_MD, "w", encoding="utf-8") as fh:
            fh.write(render_md(doc))
    print("FACES %d  BOTH %d  DATA_DAY_ONLY %d  STAMP_ONLY %d  NEITHER %d  "
          "(says_day %.1f%%)"
          % (doc["faces"], doc["counts"].get("BOTH", 0),
             doc["counts"].get("DATA_DAY_ONLY", 0),
             doc["counts"].get("STAMP_ONLY", 0),
             doc["counts"].get("NEITHER", 0), doc["shares"]["says_a_data_day"]))
    return 0


def check():
    """Re-derive. Same numbers = rc0; moved = STALE (so a chain legs repays it)."""
    old = None
    if os.path.exists(OUT_JSON):
        with open(OUT_JSON, encoding="utf-8") as fh:
            old = json.load(fh)
    new = census(RESULTS)
    if old is None:
        print("STALE face missing: %s" % os.path.relpath(OUT_JSON, ROOT))
        return 3
    deltas = []
    for k in ("faces", "counts", "shares", "data_day_key_vocabulary"):
        if old.get(k) != new.get(k):
            deltas.append(k)
    if deltas:
        print("STALE source moved: %s changed (was faces=%s %s, now faces=%s %s)"
              % (",".join(deltas), old.get("faces"), old.get("counts"),
                 new.get("faces"), new.get("counts")))
        return 3
    print("OK faces=%d counts=%s" % (new["faces"], new["counts"]))
    return 0


def selftest():
    tmp = tempfile.mkdtemp(prefix="face_dating_")
    legs = []

    def leg(name, ok, note=""):
        legs.append((name, bool(ok), note))

    try:
        def put(name, obj):
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as fh:
                if isinstance(obj, str):
                    fh.write(obj)
                else:
                    json.dump(obj, fh)

        put("both.json", {"evidence_cutoff": "2026-11-27",
                          "generated": "2026-11-28T01:00:00+08:00", "x": 1})
        put("stamp_only.json", {"generated": "2026-11-28T01:00:00+08:00"})
        put("data_only.json", {"asof_bar": "2026-11-27"})
        put("neither.json", {"generated": "yes", "cutoff": "latest", "v": 3})
        put("nested.json", {"meta": {"evidence_cutoff": "2026-11-27"}})
        put("list.json", [1, 2, 3])
        put("broken.json", "{not json")
        put("_scratch.json", {"generated": "2026-11-28"})
        put("epoch_int.json", {"cutoff": 20261127})
        put("bad_year.json", {"cutoff": "1826-11-27"})

        doc = census(tmp)
        by = {r["face"].split("/")[-1]: r for r in doc["rows"]}
        leg("both", by["both.json"]["kind"] == "BOTH",
            by["both.json"]["kind"])
        leg("stamp_only", by["stamp_only.json"]["kind"] == "STAMP_ONLY")
        leg("data_only", by["data_only.json"]["kind"] == "DATA_DAY_ONLY")
        leg("neither_prose_dates", by["neither.json"]["kind"] == "NEITHER")
        leg("nested_does_not_count", by["nested.json"]["kind"] == "NEITHER")
        leg("top_level_list_is_not_object",
            by["list.json"]["kind"] == "NOT_OBJECT")
        leg("broken_is_unreadable", by["broken.json"]["kind"] == "UNREADABLE")
        leg("scratch_excluded", "_scratch.json" not in by)
        leg("8digit_int_is_a_day",
            (by["epoch_int.json"]["data_day"] or (None, None))[1] == "2026-11-27")
        leg("out_of_range_year_rejected",
            by["bad_year.json"]["kind"] == "NEITHER")
        leg("shares_are_percentages",
            0.0 <= doc["shares"]["says_a_data_day"] <= 100.0)

        # negative control: a face that gains a data day must move the verdict
        put("stamp_only.json", {"asof": "2026-11-27",
                                "generated": "2026-11-28T01:00:00+08:00"})
        doc2 = census(tmp)
        leg("adding_a_day_moves_it",
            doc2["counts"].get("BOTH", 0) == doc["counts"].get("BOTH", 0) + 1)

        # --check must not call a moved face set a defect, but must not stay silent
        old = json.loads(json.dumps(doc))
        old["faces"] = doc["faces"]
        global OUT_JSON
        saved = OUT_JSON
        try:
            OUT_JSON = os.path.join(tmp, "census.json")
            with open(OUT_JSON, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            put("late.json", {"generated": "2026-11-29T01:00:00+08:00"})
            rc = check_silent(tmp)
            leg("check_reports_stale_not_failure", rc == 3, "rc=%d" % rc)
        finally:
            OUT_JSON = saved
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    bad = [l for l in legs if not l[1]]
    for name, ok, note in legs:
        print(("PASS " if ok else "FAIL ") + name + (("  " + note) if note else ""))
    print("selftest %d/%d" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 1


def check_silent(folder):
    """check() against an explicit folder, used only by the selftest."""
    global RESULTS
    saved = RESULTS
    try:
        RESULTS = folder
        return check()
    finally:
        RESULTS = saved


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest"])
    ap.add_argument("--md", action="store_true", help="rewrite the page")
    ap.add_argument("--check", action="store_true", dest="check_flag")
    ap.add_argument("--selftest", action="store_true", dest="selftest_flag")
    a = ap.parse_args()
    if a.selftest_flag or a.cmd == "selftest":
        return selftest()
    if a.check_flag or a.cmd == "check":
        return check()
    return run(a.md)


if __name__ == "__main__":
    sys.exit(main())
