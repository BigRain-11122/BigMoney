#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""exchange_calendar_cliff.py — 官方交易日历走到最后一根之后，那些「盘后验活」的门还能看见什么。

法源：r1850（一条永远不说 STALE 的红，链永远治不好它——这里是反过来的：一条永远
说「没事」的绿）、r2475（判据要能自己说 STALE）、r2772（gate 型面不该做成
check+refresh：拿一个时间戳比另一个时间戳，比的是自己）、r1108（有产无读）。

问题
----
`data/exchange_calendar.csv` 现在是 1990-12-19..**2026-12-31**（8,797 行）。它的
上游是 `akshare.tool_trade_date_hist_sina`，一年一公布：2027 年的休市安排没公布
之前，重新抓一次拿回来的还是同一批 8,797 行。

而 `exchange_calendar_audit.expected_last_day(days, now)` 是这样写的：

    upto = [d for d in days if d <= today]
    return upto[-1]

它**没有越界分支**：2027-01-04 来问，它照样答 2026-12-31。于是：

  * 所有拿它当「现在该有哪根 bar」的门，从 2027-01-01 起都把时间冻在 12-31；
  * `data_lag_audit` 的缺失日 = 日历里末行之后的日子。日历里没有 2027，就没有
    可缺的日子 —— **一份 12-31 就停死的面板，和一份每天都刷新的面板，在 2027-01
    的第一个会话读出来是同一个词**。

本面把它量成可核的三件事：

  1. **覆盖**：日历末行、剩余会话数、抓取戳（上游 8,797 行有没有变）、下一次
     重排落在日历外第几天。
  2. **读数面清单**：仓库里谁在读这份日历（静态扫描，按消费形状分三类：
     会员判定 / 取末行 / 取位置），并如实标注这是文本扫描不是证明。
  3. **实测越界**（沙箱、零网络、零共享面写）：造两份面板 —— 一份在 2027 新会话
     上真的推进了（源活着）、一份冻死在日历末行（源断了没人发现） —— 用真函数在
     2027-01-04 各问一次，看它们是不是同一个判词。同时直接问 `expected_last_day`
     与 `marks_coverage` 要越界那天的答案。

冻结判词（跑之前写死，看结果不改线）
------------------------------------
  SILENT_BLINDNESS      越界后 expected_last_day 仍返回日历末行（饱和），且活面板与
                        死面板在 2027 第一个会话读出同一个 in_sync
                        → 门在 2027-01-01 起看不见新会话，且不报警
  LOUD_STOP             越界后门给出非 in_sync（会喊），或 expected_last_day 返回 None
  CALENDAR_NOT_SHORT    日历末端离 now 还有 >= SHORT_SESSIONS 个会话，尚未到悬崖
                        （合法早期态，不是通过）

口径：只读已发布件（日历 CSV / 抓取戳 / 下一决策面投影）。不重抓、不写共享面、
不重算权限面。退出码：run 0 / check 0=OK 3=STALE 1=MISMATCH / selftest 0 or 1。
"""
import argparse
import datetime as dt
import glob
import io
import json
import os
import re
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
TOOLS = os.path.join(ROOT, "Tools")
CAL_PATH = os.path.join(ROOT, "data", "exchange_calendar.csv")
FETCH_STAMP = os.path.join(ROOT, "data", "exchange_calendar._fetch.json")
NEXT_DECISION = os.path.join(ROOT, "results", "etf_book_next_decision.json")
OUT_PATH = os.path.join(ROOT, "results", "exchange_calendar_cliff.json")

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SHORT_SESSIONS = 3          # 末行之后还剩不到 3 个会话才算「到悬崖」

# 越界探针日期：2027 年第一个工作日（周五元旦，周一即首个交易日）+ 其后一天
PROBE_DATES = ("2026-12-31", "2027-01-04", "2027-01-05")

# 静态扫描的三类消费形状（文本判定，如实标注为启发式）
SHAPES = (
    ("membership", re.compile(r"(\bin\s+(?:days|cal|calendar|dates|cal_days|calendar_days)\b"
                              r"|\.isin\(|set\(\s*(?:days|cal|calendar)\s*\))")),
    ("last_row", re.compile(r"(days\[-1\]|cal\[-1\]|calendar\[-1\]|expected_last_day\()")),
    ("position", re.compile(r"(bisect|\.index\(\s*(?:today|d)\b|calendar_days\.index)")),
)

COMMANDS = ("run", "check", "selftest")


# ------------------------------------------------------------------ calendar

def load_calendar(path=CAL_PATH):
    """单源：日历解析复用 exchange_calendar_audit，别处不重写一份。"""
    sys.path.insert(0, SCRIPTS)
    import exchange_calendar_audit as E   # noqa: E402  (path set above)
    return E.load_calendar(path)


def load_stamp(path=FETCH_STAMP):
    try:
        with io.open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def coverage(days, now, stamp=None, next_decision=None):
    """日历覆盖 + 抓取戳 + 下一次重排落在日历外第几根。"""
    today = now.date().isoformat()
    future = [d for d in days if d > today]
    out = {
        "calendar_first": days[0] if days else None,
        "calendar_last": days[-1] if days else None,
        "rows": len(days),
        "as_of": today,
        "sessions_after_as_of": len(future),
        "last_row_is_behind_now": bool(days and days[-1] < today),
        "fetch_stamp": stamp,
        "fetch_rows_match_artifact": bool(stamp and stamp.get("rows") == len(days)),
    }
    if next_decision:
        grid = next_decision.get("grid") or {}
        proj = grid.get("projection") or {}
        out["next_decision_bar"] = grid.get("next_bar")
        out["next_decision_projected"] = proj.get("date")
        out["next_decision_needed_sessions"] = proj.get("needed_sessions")
        out["next_decision_covered_sessions"] = proj.get("covered_sessions")
        out["next_decision_missing_sessions"] = proj.get("missing_sessions")
        out["next_decision_sits_outside_calendar"] = bool(
            grid.get("next_bar") is None and proj.get("date"))
    return out


# ------------------------------------------------------------------- readers

def reader_inventory(dirs=(SCRIPTS, TOOLS)):
    """静态扫描：谁在读这份日历，按消费形状分三类（文本启发式，不是证明）。"""
    files = {}
    for d in dirs:
        for path in sorted(glob.glob(os.path.join(d, "*.py"))):
            try:
                with io.open(path, "r", encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue
            if "exchange_calendar" not in text:
                continue
            shapes = [name for name, rx in SHAPES if rx.search(text)]
            files[os.path.basename(path)] = {
                "shape": shapes or ["other"],
                "degrades_silently": bool(shapes and "last_row" in shapes),
            }
    counts = {"membership": 0, "last_row": 0, "position": 0, "other": 0}
    for info in files.values():
        for s in info["shape"]:
            counts[s] = counts.get(s, 0) + 1
    return {"n_files": len(files), "counts": counts, "files": files,
            "note": ("text scan over scripts/ and Tools/: a file that merely mentions the "
                     "calendar in a docstring classifies the same as one that uses it, and the "
                     "count includes the auditor itself and this face")}


# -------------------------------------------------------------------- probes

def _write_panel(dirpath, sessions, n_symbols=6):
    """沙箱面板：每只名一份 csv，尾巴停在给定会话。"""
    lines = ["date,open,high,low,close,volume,amount"]
    for i, d in enumerate(sessions):
        lines.append("%s,1.0,1.0,1.0,1.0,%d,1000000" % (d, 1000 + i))
    body = "\n".join(lines) + "\n"
    for k in range(n_symbols):
        with io.open(os.path.join(dirpath, "sh5100%02d.csv" % k), "w",
                     encoding="utf-8", newline="\n") as fh:
            fh.write(body)
    return n_symbols


def probe_out_of_range(days, dates=PROBE_DATES):
    """用真函数问越界那天：expected_last_day / data_lag_audit / marks_coverage。

    零网络（allow_network=False 时不抓）、零共享面写（write=False）、面板全在
    临时目录里。返回逐日读数，供判词用。
    """
    sys.path.insert(0, SCRIPTS)
    import exchange_calendar_audit as E   # noqa: E402
    import marks_coverage as M            # noqa: E402

    tmpdir = tempfile.mkdtemp(prefix="calcliff_")
    rows = []
    try:
        for i_iso in dates:
            now = dt.datetime.fromisoformat(i_iso + "T16:00:00")
            # 活面板：源活着，2027 的新会话照常落 bar（尾巴就是探针那天）
            alive_dir = os.path.join(tmpdir, "alive_%d" % dates.index(i_iso))
            os.makedirs(alive_dir)
            alive_sessions = [d for d in days if d <= days[-1]][-3:]
            if i_iso > days[-1]:
                alive_sessions = alive_sessions + [i_iso]
            _write_panel(alive_dir, alive_sessions)

            # 死面板：源在日历末行那天断了，之后再没新 bar
            dead_dir = os.path.join(tmpdir, "dead_%d" % dates.index(i_iso))
            os.makedirs(dead_dir)
            _write_panel(dead_dir, [d for d in days if d <= days[-1]][-3:])

            alive_tails = E.panel_tails(alive_dir)
            dead_tails = E.panel_tails(dead_dir)

            exp, _past = E.expected_last_day(days, now)
            a = E.audit(days, alive_tails, now)
            dface = E.audit(days, dead_tails, now)
            mc = M.classify(days, {days[-2]: {}, days[-1]: {}}, now=now)
            marks_rows = mc.get("days", [])
            rows.append({
                "as_of": i_iso,
                "expected_last_day": exp,
                "expected_saturates_at_last_row": exp == days[-1],
                "alive_panel": {"tail": max(alive_tails.values()) if alive_tails else None,
                                "verdict": a.get("verdict"),
                                "missing": a.get("missing_official_days")},
                "dead_panel": {"tail": max(dead_tails.values()) if dead_tails else None,
                               "verdict": dface.get("verdict"),
                               "missing": dface.get("missing_official_days")},
                "alive_and_dead_indistinguishable": (
                    a.get("verdict") == dface.get("verdict")
                    and (a.get("missing_official_days") or [])
                    == (dface.get("missing_official_days") or [])),
                "marks_rows_n": len(marks_rows),
                "marks_last_trading_day_seen": mc.get("last_trading_day_seen"),
                "marks_has_a_row_for_a_2027_session": any(
                    str(r.get("date", "")).startswith("2027") for r in marks_rows),
            })
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return rows


# ------------------------------------------------------------------- verdict

def judge(cov, probes):
    """冻结判词：先看有没有到悬崖，再看越界那天的读数形状。"""
    if not cov.get("calendar_last"):
        return "MECHANISM_UNREADABLE"
    last = cov["calendar_last"]
    beyond = [p for p in probes if p["as_of"] > last]
    if not beyond:
        if cov.get("sessions_after_as_of", 0) >= SHORT_SESSIONS:
            return "CALENDAR_NOT_SHORT"
        return "CALENDAR_NEAR_THE_EDGE"
    blind_same = [p for p in beyond if p["alive_and_dead_indistinguishable"]]
    saturated = [p for p in beyond if p["expected_saturates_at_last_row"]]
    if blind_same and saturated:
        return "SILENT_BLINDNESS"
    if saturated or not blind_same:
        return "LOUD_STOP"
    return "LOUD_STOP"


def answer_sentence(verdict, cov, probes, readers):
    last = cov.get("calendar_last")
    beyond = [p for p in probes if p["as_of"] > last]
    if verdict == "SILENT_BLINDNESS":
        p = beyond[0]
        return (
            "The official calendar stops at %s, and the function every freshness gate uses "
            "(exchange_calendar_audit.expected_last_day) has no out-of-range branch: asked on "
            "%s it still answers %s. The probe shows what that costs -- a panel that is perfectly "
            "up to date (tail %s) and a panel that died on %s both read `%s` with missing=%s. "
            "So from the first session after %s the gate that is supposed to notice a dead feed "
            "cannot tell it from a live one, and it cannot say so: %d of %d calendar readers "
            "take the last row."
            % (last, p["as_of"], p["expected_last_day"],
               p["alive_panel"]["tail"], p["dead_panel"]["tail"], p["alive_panel"]["verdict"],
               (p["alive_panel"]["missing"] or "none"), last,
               readers["counts"].get("last_row", 0), readers["n_files"]))
    if verdict == "CALENDAR_NOT_SHORT":
        return ("The calendar still has %d sessions after today; the cliff at %s is not yet "
                "the honest question of this round."
                % (cov.get("sessions_after_as_of"), last))
    if verdict == "CALENDAR_NEAR_THE_EDGE":
        return ("The calendar ends at %s with only %d sessions left after today -- inside the "
                "near-the-edge band, before the first 2027 session makes the blindness visible."
                % (last, cov.get("sessions_after_as_of")))
    if verdict == "LOUD_STOP" and beyond and all(
            p["expected_last_day"] is None
            and p["alive_panel"]["verdict"] == p["dead_panel"]["verdict"] == "calendar_too_short"
            for p in beyond):
        try:
            sys.path.insert(0, SCRIPTS)
            import exchange_calendar_audit as E   # noqa: E402
            headroom = E.COVERAGE_MIN_DAYS
        except Exception:                                    # noqa: BLE001
            headroom = 30
        return (
            "The official calendar stops at %s and the out-of-range branch now exists: past "
            "its last published day expected_last_day answers None and every freshness gate "
            "prints `calendar_too_short`. A live panel and a dead one still read the same "
            "word from %s -- but that word is now `I cannot judge`, not `all good`, so the "
            "outage can no longer hide behind a green. The remaining work is to extend the "
            "calendar (the fetch side rejects a list that does not reach today + %d days and "
            "records why), and it is now a loud task instead of a silent one."
            % (last, beyond[0]["as_of"], headroom))
    return ("Out-of-range reads: %s." % ("; ".join(
        "%s -> expected %s, alive %s / dead %s" % (p["as_of"], p["expected_last_day"],
                                                   p["alive_panel"]["verdict"],
                                                   p["dead_panel"]["verdict"])
        for p in beyond) or "no date past the calendar"))


# -------------------------------------------------------------------- commands

def build(now=None):
    now = now or dt.datetime.now()
    days = load_calendar()
    stamp = load_stamp()
    nd = None
    try:
        with io.open(NEXT_DECISION, "r", encoding="utf-8") as fh:
            nd = json.load(fh)
    except (OSError, ValueError):
        nd = None
    cov = coverage(days, now, stamp=stamp, next_decision=nd)
    readers = reader_inventory()
    probes = probe_out_of_range(days)
    verdict = judge(cov, probes)
    return {
        "schema": "exchange-calendar-cliff/v1",
        "face": "exchange_calendar_cliff",
        "question": ("When the official trading calendar ends, can the gates that check whether "
                     "the panel is alive still see a new session -- and can they say they cannot?"),
        "evidence_cutoff": cov.get("calendar_last"),
        "as_of": now.date().isoformat(),
        "sources": {
            "calendar": "data/exchange_calendar.csv",
            "fetch_stamp": "data/exchange_calendar._fetch.json",
            "next_decision": "results/etf_book_next_decision.json",
            "probes_use": "scripts/exchange_calendar_audit.py + scripts/marks_coverage.py",
        },
        "coverage": cov,
        "readers": readers,
        "probes": probes,
        "verdict": verdict,
        "answer_sentence": answer_sentence(verdict, cov, probes, readers),
        "not_measured": [
            "whether the upstream (akshare.tool_trade_date_hist_sina) has already published 2027 "
            "-- this face runs offline and only reads the local artifact and its fetch stamp",
            "the reader inventory is a text scan, not a proof: a file that mentions the calendar "
            "in a docstring is counted the same way as one that uses it",
            "nothing here is a forecast of the 2027 sessions; the projection in next_decision is "
            "weekday arithmetic minus published holidays and is quoted, not recomputed",
        ],
    }


def cmd_run():
    face = build()
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    tmp = OUT_PATH + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT_PATH)
    cov = face["coverage"]
    beyond = [p for p in face["probes"] if p["as_of"] > (cov.get("calendar_last") or "")]
    tail = ("%s expected %s alive %s dead %s" % (
        beyond[0]["as_of"], beyond[0]["expected_last_day"],
        beyond[0]["alive_panel"]["verdict"], beyond[0]["dead_panel"]["verdict"])
        if beyond else "no probe past the calendar")
    print("exchange_calendar_cliff: %s | calendar %s..%s (%d rows, %d after today) | %s"
          % (face["verdict"], cov.get("calendar_first"), cov.get("calendar_last"),
             cov.get("rows") or 0, cov.get("sessions_after_as_of") or 0, tail))
    return 0


def cmd_check():
    """复现：同一份日历重推一遍，逐项比。日历动了=STALE（输入换了日子），
    同日历下数字不等=MISMATCH（r1934 的正反面）。"""
    try:
        with io.open(OUT_PATH, "r", encoding="utf-8") as fh:
            pub = json.load(fh)
    except (OSError, ValueError):
        print("CHECK MISSING: results/exchange_calendar_cliff.json absent -- run the writer")
        return 3
    fresh = build()
    if fresh["coverage"]["rows"] != pub["coverage"]["rows"] or \
            fresh["coverage"]["calendar_last"] != pub["coverage"]["calendar_last"]:
        print("CHECK STALE: calendar moved %s..%s (%s rows) -> %s..%s (%s rows)"
              % (pub["coverage"].get("calendar_first"), pub["coverage"].get("calendar_last"),
                 pub["coverage"].get("rows"), fresh["coverage"].get("calendar_first"),
                 fresh["coverage"].get("calendar_last"), fresh["coverage"].get("rows")))
        return 3
    for key in ("verdict", "probes"):
        if fresh[key] != pub.get(key):
            print("CHECK FAILED: %s differs at the same calendar end %s"
                  % (key, pub["coverage"].get("calendar_last")))
            return 1
    print("CHECK OK: %s at calendar end %s (%d rows, %d probes)"
          % (fresh["verdict"], fresh["coverage"]["calendar_last"],
             fresh["coverage"]["rows"], len(fresh["probes"])))
    return 0


def cmd_selftest():
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    # L1 判词：越界 + 活死同判 → SILENT_BLINDNESS
    cov = {"calendar_last": "2026-12-31", "sessions_after_as_of": 12}
    probes = [{"as_of": "2027-01-04", "expected_last_day": "2026-12-31",
               "expected_saturates_at_last_row": True,
               "alive_panel": {"tail": "2026-12-31", "verdict": "in_sync", "missing": []},
               "dead_panel": {"tail": "2026-12-24", "verdict": "in_sync", "missing": []},
               "alive_and_dead_indistinguishable": True}]
    leg("L1 silent blindness", judge(cov, probes) == "SILENT_BLINDNESS", judge(cov, probes))

    # L2 只要有一边能分开，就不许叫「看不见」
    probes2 = [dict(probes[0], alive_and_dead_indistinguishable=False,
                    dead_panel={"tail": "2026-12-24", "verdict": "panel_gap",
                                "missing": ["2026-12-25"]})]
    leg("L2 distinguishable -> loud", judge(cov, probes2) == "LOUD_STOP", judge(cov, probes2))

    # L3 日历还长：没到悬崖就别喊悬崖
    cov3 = {"calendar_last": "2027-06-30", "sessions_after_as_of": 120}
    leg("L3 not short", judge(cov3, []) == "CALENDAR_NOT_SHORT", judge(cov3, []))

    # L4 近边缘带（还剩 1 个会话）
    cov4 = {"calendar_last": "2026-12-31", "sessions_after_as_of": 1}
    leg("L4 near the edge", judge(cov4, []) == "CALENDAR_NEAR_THE_EDGE", judge(cov4, []))

    # L5 日历读不动 = 机制失败，不是通过
    leg("L5 unreadable", judge({"calendar_last": None}, []) == "MECHANISM_UNREADABLE")

    # L6 消费形状分类：三种都要认得出
    r = reader_inventory()
    leg("L6 shapes seen", r["n_files"] > 0 and r["counts"].get("last_row", 0) > 0,
        repr(r["counts"]))

    # L7 coverage：末行在 now 之前 = last_row_is_behind_now
    days = ["2026-12-30", "2026-12-31"]
    c = coverage(days, dt.datetime(2027, 1, 4, 16, 0))
    leg("L7 behind now", c["last_row_is_behind_now"] is True and c["sessions_after_as_of"] == 0,
        repr(c))

    # L8 coverage：末行在 now 之后 = 未来会话计数正确
    days2 = ["2026-12-30", "2026-12-31", "2027-01-04"]
    c2 = coverage(days2, dt.datetime(2026, 12, 31, 16, 0))
    leg("L8 future counted", c2["sessions_after_as_of"] == 1
        and c2["last_row_is_behind_now"] is False, repr(c2))

    # L9 真函数越界断言（r2818 修后）：越界后 expected_last_day 必须返 None，
    # 且 audit 的判词必须是 calendar_too_short —— 这条腿就是「门会说自己不知道」的锚。
    try:
        sys.path.insert(0, SCRIPTS)
        import exchange_calendar_audit as E
        got, _past = E.expected_last_day(["2026-12-30", "2026-12-31"],
                                         dt.datetime(2027, 1, 5, 16, 0))
        word = E.audit(["2026-12-30", "2026-12-31"],
                       {"sh510300": "2026-12-31"}, dt.datetime(2027, 1, 5, 16, 0))["verdict"]
        leg("L9 real function stops", got is None and word == "calendar_too_short",
            "expected=%r verdict=%s" % (got, word))
    except Exception as exc:                                  # noqa: BLE001
        leg("L9 real function stops", False, "%s: %s" % (type(exc).__name__, exc))

    # L10 沙箱探针不写共享面：跑完日历行数不变
    before = len(load_calendar())
    probe_out_of_range(load_calendar(), dates=("2027-01-04",))
    leg("L10 probe leaves calendar alone", len(load_calendar()) == before)

    # L11 沙箱探针给出的判词形状：活/死两面必须都读出来
    p = probe_out_of_range(load_calendar(), dates=("2027-01-04",))
    leg("L11 probe returns both panels", bool(p) and p[0]["alive_panel"]["verdict"]
        and p[0]["dead_panel"]["verdict"], repr(p)[:200])

    # L12 unknown subcommand -> rc2（main 里分派，这里只钉住白名单）
    leg("L12 command whitelist", set(COMMANDS) == {"run", "check", "selftest"})

    # L13 r2818 修后判词形状：越界两面同读 calendar_too_short + expected 为 None
    # 时，判词必须是 LOUD_STOP，且句子要把「我不能判」写出来（不许退回沉默）。
    cov13 = {"calendar_last": "2026-12-31", "sessions_after_as_of": 0}
    probe13 = [{"as_of": "2027-01-04", "expected_last_day": None,
                "expected_saturates_at_last_row": False,
                "alive_panel": {"tail": "2027-01-04", "verdict": "calendar_too_short",
                                "missing": []},
                "dead_panel": {"tail": "2026-12-31", "verdict": "calendar_too_short",
                               "missing": []},
                "alive_and_dead_indistinguishable": True}]
    v13 = judge(cov13, probe13)
    s13 = answer_sentence(v13, cov13, probe13, {"counts": {}, "n_files": 0})
    leg("L13 loud stop after the fix", v13 == "LOUD_STOP" and "I cannot judge" in s13,
        "%s | %s" % (v13, s13[:120]))

    fails = [l for l in legs if not l[1]]
    for name, ok, detail in legs:
        print("%s %s %s" % ("PASS" if ok else "FAIL", name, "" if ok else detail))
    print("SELFTEST %d/%d" % (len(legs) - len(fails), len(legs)))
    return 0 if not fails else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd not in COMMANDS:
        print("usage: %s {%s}" % (os.path.basename(argv[0]), "|".join(COMMANDS)),
              file=sys.stderr)
        return 2
    if cmd == "run":
        return cmd_run()
    if cmd == "check":
        return cmd_check()
    return cmd_selftest()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
