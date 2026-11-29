"""Can the bank be refilled without pouring answered questions back into it? (r2238)

The block board has exactly one red a session can clear: supply. Its own words are
"nobody wrote card #21" -- 20 cards, 18 answered, 2 blocked on data. r2233 drafted three
new cards and stopped there (r1907: another host was live in this tree, so the bank file
was off limits). Four rounds later the bank is still 20 cards and the red is still red.

Two things had to be true before that merge could happen, and neither was checked:

  1. **The drafted cards are not already answered.** r2233 filed `etf_loss_odds_cash_rate`
     at 01:14; r2234 answered that exact question at 01:27 (GC001 leg, 93 -> 76 losing
     starts). Merging it now would buy a second answer to a closed question and put a
     dead row in the queue the scheduler picks from. Every proposal therefore has to be
     laid against the rounds that came after it, with a pointer per card.
  2. **The merge itself must be safe to run, or safe to refuse.** The bank is a shared
     face. This tool refuses when the contention probe says another host is live, and
     refuses when the bank's bytes moved since the plan was published -- so the one
     command it prints can be typed at any later moment without re-deriving anything.

What it does NOT do: it does not judge whether a question is scientifically worth asking.
It judges four mechanical things per card -- schema, duplicate id, whether the declared
evidence it would supersede actually exists on disk, and whether its declared threshold
is above its own MDE at the sample the card names (the `work_bank_power_precheck` rule:
a criterion smaller than its own standard error can never fire).

Usage:
  python scripts/work_bank_apply.py run          # plan + preview, never writes the bank
  python scripts/work_bank_apply.py --apply      # merge; refuses under contention/STALE
  python scripts/work_bank_apply.py --check      # re-derive and compare (rc3 STALE rst)
  python scripts/work_bank_apply.py --selftest
"""
import argparse
import hashlib
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bench_power  # the single source of the power formula

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BANK = os.path.join(ROOT, "research", "WORK-BANK.json")
QUEUE = os.path.join(ROOT, "research", "BENCH-QUEUE.json")
PROPOSAL = os.path.join(ROOT, "research", "WORK-BANK-PROPOSAL-bm-c-r2238.json")
OUT_JSON = os.path.join(ROOT, "results", "work_bank_apply.json")
OUT_MD = os.path.join(ROOT, "research", "WORK_BANK_APPLY.md")
PREVIEW = os.path.join(ROOT, "results", "_work_bank_preview.bm-c.json")
CONTENTION = os.path.join(ROOT, "results", "_repo_write_contention.bm-c.json")

REQUIRED = ("id", "question", "rule", "cost_bp_side", "target_edge_pp", "crit", "decides")
DEFAULT_VOL_PCT = 6.0          # the bank's own target vol when a card does not name one
MDE_TOL = 1e-9
WINDOW_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})\D+(\d{4})-(\d{2})-(\d{2})")
MAX_CONTENTION_AGE_MIN = 45.0  # a probe older than the lookback it was run with says nothing


# ---------------------------------------------------------------- pure helpers
def load_json(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def dump_json(path, obj, indent=1):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent)
        f.write("\n")


def sha_of(path):
    h = hashlib.sha256()
    with io.open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def years_from_window(text):
    """'2013-01-01..2019-12-31' -> 7.0 (calendar years, 365.25 days)."""
    if not isinstance(text, str):
        return None
    m = WINDOW_RE.search(text)
    if not m:
        return None
    y1, m1, d1, y2, m2, d2 = (int(g) for g in m.groups())
    import datetime as _dt
    try:
        a, b = _dt.date(y1, m1, d1), _dt.date(y2, m2, d2)
    except ValueError:
        return None
    days = (b - a).days
    return round(days / 365.25, 3) if days > 0 else None


def card_years(card):
    """The sample the card will be judged on: declared years first, then its window text."""
    y = card.get("sample_years")
    if isinstance(y, (int, float)) and y > 0:
        return float(y), "sample_years"
    for key in ("window", "sample_window"):
        y = years_from_window(card.get(key))
        if y:
            return y, key
    p = card.get("params") or {}
    for key in ("window", "sample_window"):
        y = years_from_window(p.get(key))
        if y:
            return y, "params." + key
    return None, "missing"


def power_of(card):
    """Declared threshold against the MDE at the sample the card names."""
    years, src = card_years(card)
    vol = float(card.get("target_vol", DEFAULT_VOL_PCT / 100.0)) * 100.0
    if years is None:
        return {"years": None, "years_source": src, "vol_pct": vol,
                "mde_pp": None, "target_edge_pp": card.get("target_edge_pp"),
                "verdict": "UNMEASURED_SAMPLE", "underpowered_criteria": []}
    mde_pp = bench_power.mde(vol, years)
    target = card.get("target_edge_pp")
    under, marginal = [], []
    for name, val in sorted((card.get("crit") or {}).items()):
        if not name.endswith("_pp") or not isinstance(val, (int, float)):
            continue
        if val < mde_pp:
            (marginal if val >= mde_pp * 0.75 else under).append({"crit": name, "value": val})
    if not isinstance(target, (int, float)):
        verdict = "TARGET_MISSING"
    elif target + MDE_TOL < mde_pp:
        verdict = "UNPOWERED_BY_CONSTRUCTION"
    elif target + MDE_TOL < mde_pp * 1.25:
        verdict = "MARGINAL"
    else:
        verdict = "POWERED"
    return {"years": years, "years_source": src, "vol_pct": vol, "mde_pp": round(mde_pp, 3),
            "target_edge_pp": target, "verdict": verdict,
            "underpowered_criteria": under, "marginal_criteria": marginal}


def validate(card, bank_ids):
    """Mechanical schema check. Returns a list of problems (empty = clean)."""
    problems = []
    for k in REQUIRED:
        if k not in card:
            problems.append("missing:" + k)
    if not str(card.get("id") or "").strip():
        problems.append("id-empty")
    elif card["id"] in bank_ids:
        problems.append("duplicate-id-in-bank:" + card["id"])
    te = card.get("target_edge_pp")
    if not isinstance(te, (int, float)) or te <= 0:
        problems.append("target_edge_pp-not-positive")
    c = card.get("cost_bp_side")
    if not isinstance(c, (int, float)) or c < 0:
        problems.append("cost_bp_side-missing")
    if not isinstance(card.get("crit"), dict) or not card.get("crit"):
        problems.append("crit-empty")
    if not str(card.get("decides") or "").strip():
        problems.append("decides-empty")
    return problems


def merge(bank, cards):
    """Plan the merge without touching the input bank (pure)."""
    out = json.loads(json.dumps(bank))            # deep copy, no shared references
    ids = [i.get("id") for i in out.get("items", [])]
    added, skipped = [], []
    for card in cards:
        if card.get("id") in ids:
            skipped.append({"id": card.get("id"), "why": "already in bank"})
            continue
        row = dict(card)
        # the reader counts supply as items whose bank status is "open" with no cell;
        # "queued" without a cell reads STRANDED -- the merge would make the red worse
        # while looking like a refill
        row["status"] = "open"
        row["queued_at"] = card.get("proposed_at") or "r2238 proposal"
        out["items"].append(row)
        ids.append(row["id"])
        added.append(row["id"])
    return out, added, skipped


def supply_of(bank, queue):
    """The reader's own arithmetic, not a second implementation (single source)."""
    import work_bank_supply_truth as W
    rep = W.build(bank, queue)
    return {"bank_items": rep["bank_items"], "queue_cells": rep["queue_cells"],
            "counts": rep["counts"], "supply": rep["supply"],
            "evidence_cutoff": rep.get("evidence_cutoff")}


# The probe defines rc=0 as "no shared face is being written": CLEAN (one host) and
# PEER_IDLE_ALIVE (a second host holds a pid but is not working) both mean a write here
# does not race. Reading only the word CLEAN makes this guard permanently red on any
# machine that keeps an interactive second host alive -- the r1789 family.
WORKABLE_VERDICTS = ("CLEAN", "PEER_IDLE_ALIVE")


def _verdict_is_workable(v):
    return v in WORKABLE_VERDICTS


def contention_state(path=CONTENTION, now_epoch=None):
    """Verdict + age of the round's contention probe. Missing/old probe is not 'clean'."""
    if not os.path.exists(path):
        return {"verdict": "NO_PROBE", "age_min": None, "probe_verdict": None,
                "clean": False, "why": "no probe file on disk"}
    import time
    age = (time.time() - os.path.getmtime(path)) / 60.0
    try:
        d = load_json(path)
        v = d.get("verdict")
    except Exception as exc:                       # unreadable probe is not clean either
        return {"verdict": "PROBE_UNREADABLE", "age_min": round(age, 1), "probe_verdict": None,
                "clean": False, "why": str(exc)[:120]}
    clean = bool(_verdict_is_workable(v) and age <= MAX_CONTENTION_AGE_MIN)
    return {"verdict": "CLEAN" if clean else (v or "UNKNOWN"), "age_min": round(age, 1),
            "probe_verdict": v, "clean": clean,
            "why": ("probe clean and fresh" if clean else
                    ("probe says %s" % v if not _verdict_is_workable(v) else
                     "probe says %s but older than %d min" % (v, MAX_CONTENTION_AGE_MIN)))}


def evidence_check(superseded):
    """Every 'answered_by' pointer must exist on disk, and the quote must be in it.

    The claim "this question was already answered" is only worth as much as the token
    that closes it: if the quoted verdict is not in the face (or in its page), the row
    is a story, not evidence -- and the card stays a blocker."""
    rows = []
    for s in superseded:
        face = s.get("answered_by")
        page = s.get("evidence_page")
        quote = s.get("quote")
        face_path = os.path.join(ROOT, face) if face else None
        page_path = os.path.join(ROOT, page) if page else None
        row = {"proposal": s.get("proposal"), "card": s.get("card"),
               "answered_by": face, "evidence_page": page, "quote": quote,
               "face_exists": bool(face_path and os.path.exists(face_path)),
               "page_exists": bool(page_path and os.path.exists(page_path)),
               "quote_found_in": None}
        if quote:
            for kind, path in (("face", face_path), ("page", page_path)):
                if path and os.path.exists(path):
                    with io.open(path, encoding="utf-8", errors="replace") as f:
                        if quote in f.read():
                            row["quote_found_in"] = kind
                            break
        rows.append(row)
    return rows


def quote_of(face):
    """The shortest honest pointer a reporter can paste: a verdict token if there is one."""
    for key in ("verdict", "headline", "answer"):
        v = face.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()[:160]
        if isinstance(v, dict):
            for k2, v2 in v.items():
                if isinstance(v2, str) and v2.strip():
                    return "%s=%s" % (k2, v2.strip()[:120])
    return "face on disk (no verdict token)"


# ---------------------------------------------------------------- plan
def plan(bank, queue, proposal, contention, bank_sha):
    bank_ids = [i.get("id") for i in bank.get("items", [])]
    cards = []
    for card in proposal.get("items", []):
        cards.append({"id": card.get("id"),
                      "problems": validate(card, bank_ids),
                      "power": power_of(card)})
    blockable = [c for c in cards if c["problems"]
                 or c["power"]["verdict"] in ("UNPOWERED_BY_CONSTRUCTION", "TARGET_MISSING")]
    merged, added, skipped = merge(bank, proposal.get("items", []))
    before = supply_of(bank, queue)
    after = supply_of(merged, queue)
    sup = evidence_check(proposal.get("superseded_proposals", []))
    blockers = []
    if blockable:
        blockers.append("card(s) not mergeable: " + ", ".join(c["id"] for c in blockable))
    unproven = [s["card"] for s in sup if s.get("quote") and not s.get("quote_found_in")]
    if unproven:
        blockers.append("supersession quote not found in the face it names: "
                        + ", ".join(unproven))
    if not contention["clean"]:
        blockers.append("contention guard: " + contention["why"])
    return {
        "face": "work_bank_apply",
        "evidence_cutoff": before.get("evidence_cutoff") or "undated",
        "bank_sha256": bank_sha,
        "bank_items": len(bank.get("items", [])),
        "proposal_file": os.path.relpath(PROPOSAL, ROOT).replace("\\", "/"),
        "cards": cards,
        "merge": {"added": added, "skipped": skipped,
                  "bank_items_after": len(merged.get("items", []))},
        "supply_before": before,
        "supply_after": after,
        "flip": {"has_work_to_take_before": before["supply"].get("has_work_to_take"),
                 "has_work_to_take_after": after["supply"].get("has_work_to_take"),
                 "untaken_before": before["supply"].get("untaken"),
                 "untaken_after": after["supply"].get("untaken")},
        "superseded": sup,
        "contention": contention,
        "blockers": blockers,
        "mergeable_now": not blockers,
        "apply_command": "python scripts/work_bank_apply.py --apply",
    }


# ---------------------------------------------------------------- selftest
def selftest():
    ok, fails = 0, []

    def chk(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fails.append(name)

    good = {"id": "x1", "question": "q", "rule": "r", "cost_bp_side": 1.5,
            "target_edge_pp": 5.0, "crit": {"H1_net_pp": 5.0}, "decides": "d",
            "target_vol": 0.06, "sample_years": 9.4}
    bank = {"items": [{"id": "old", "status": "queued"}]}

    # 1. a clean card validates clean
    chk("clean-card-validates", validate(good, ["old"]) == [])
    # 2. each required key is actually required
    for k in REQUIRED:
        bad = dict(good)
        bad.pop(k)
        chk("require-" + k, any(p.startswith("missing:" + k) for p in validate(bad, ["old"])))
    # 3. duplicate id in bank is refused
    chk("duplicate-id", "duplicate-id-in-bank:old" in validate(dict(good, id="old"), ["old"]))
    # 4. merge is idempotent and does not mutate its input
    snapshot = json.dumps(bank, sort_keys=True)
    m1, added1, _ = merge(bank, [good])
    m2, added2, skipped2 = merge(m1, [good])
    chk("merge-adds-once", added1 == ["x1"] and added2 == [] and skipped2)
    chk("merge-idempotent", len(m1["items"]) == len(m2["items"]) == 2)
    chk("merge-pure", json.dumps(bank, sort_keys=True) == snapshot)
    chk("merge-sets-open", m1["items"][-1]["status"] == "open")
    # 5. power: same card at 9.4 years, vol 6% -> MDE 3.83pp
    p = power_of(good)
    chk("power-mde-value", abs(p["mde_pp"] - bench_power.mde(6.0, 9.4)) < 1e-3)
    chk("power-powered", p["verdict"] == "POWERED")
    # 6. a threshold below MDE is unpowered, and the criterion is named
    low = power_of(dict(good, target_edge_pp=1.0, crit={"H1_net_pp": 1.0}))
    chk("power-unpowered", low["verdict"] == "UNPOWERED_BY_CONSTRUCTION")
    chk("power-names-criterion", [c["crit"] for c in low["underpowered_criteria"]] == ["H1_net_pp"])
    # 7. marginal band is inside 25% of the line
    marg = power_of(dict(good, target_edge_pp=p["mde_pp"] * 1.1))
    chk("power-marginal", marg["verdict"] == "MARGINAL")
    # 8. no declared sample is UNMEASURED_SAMPLE, never silently powered
    chk("power-unmeasured", power_of({k: v for k, v in good.items()
                                      if k != "sample_years"})["verdict"] == "UNMEASURED_SAMPLE")
    # 9. window text parses
    chk("years-window", abs(years_from_window("2013-01-01..2019-12-31") - 7.0) < 0.01)
    chk("years-junk", years_from_window("no dates here") is None)
    # 10. contention guard: CONTENTION and stale probes are both not clean
    clean = contention_state()
    chk("contention-shape", set(clean) >= {"verdict", "clean", "why"})
    chk("contention-not-assumed-clean", isinstance(clean["clean"], bool))
    # 10b. the probe's own rc=0 states are workable; rc3/rc4 are not (r1789 family)
    import time as _t
    import tempfile

    def _probe(verdict, age_min=1.0):
        fd, tp = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            dump_json(tp, {"verdict": verdict})
            old = _t.time() - age_min * 60.0
            os.utime(tp, (old, old))
            return contention_state(tp)
        finally:
            os.remove(tp)

    chk("contention-clean-workable", _probe("CLEAN")["clean"] is True)
    chk("contention-peer-idle-workable", _probe("PEER_IDLE_ALIVE")["clean"] is True)
    chk("contention-rc3-blocked", _probe("CONTENTION")["clean"] is False)
    chk("contention-rc4-blocked", _probe("MULTI_HOST_QUIET")["clean"] is False)
    chk("contention-stale-workable-blocked",
        _probe("PEER_IDLE_ALIVE", age_min=MAX_CONTENTION_AGE_MIN + 5)["clean"] is False)
    # 11. quote_of survives a face with no verdict token
    chk("quote-fallback", "face on disk" in quote_of({"foo": 1}))
    chk("quote-verdict", quote_of({"verdict": "REPRODUCED"}) == "REPRODUCED")

    print("selftest %d/%d PASS" % (ok, ok + len(fails)))
    if fails:
        print("FAILED: " + ", ".join(fails))
        return 1
    return 0


# ---------------------------------------------------------------- render
def pct(x):
    return "n/a" if x is None else "%.2f%%" % (x * 100.0)


def render(p):
    L = []
    c = p["contention"]
    f = p["flip"]
    L.append("# 银行补卡：可以补，但不是补这三张（%s）" % p["evidence_cutoff"])
    L.append("")
    L.append("面：`results/work_bank_apply.json` · 脚本：`scripts/work_bank_apply.py` · "
             "数字由数据渲染，`--check` 逐字比对")
    L.append("")
    L.append("## 一句话")
    L.append("")
    L.append("银行今天是 **%d 张**（%s），合入这张提议后 **%d 张**、可取的题 "
             "**%s → %s**。合入动作现在%s：%s。"
             % (p["bank_items"],
                "已答 %d / 数据阻塞 %d" % (p["supply_before"]["counts"].get("ANSWERED", 0),
                                          p["supply_before"]["counts"].get("BLOCKED", 0)),
                p["merge"]["bank_items_after"], f["untaken_before"], f["untaken_after"],
                "**可以跑**" if p["mergeable_now"] else "**不能跑**",
                "、".join(p["blockers"]) if p["blockers"] else "无阻断"))
    L.append("")
    L.append("## 提议的这张卡")
    L.append("")
    L.append("| 卡 | 判词 | 样本 | MDE | 目标边际 | 问题 |")
    L.append("|---|---|---|---|---|---|")
    for row in p["cards"]:
        pw = row["power"]
        L.append("| `%s` | %s | %s 年（%s） | %s | %s pp | %s |"
                 % (row["id"], pw["verdict"],
                    "n/a" if pw["years"] is None else "%.1f" % pw["years"], pw["years_source"],
                    "n/a" if pw["mde_pp"] is None else "%.2f pp" % pw["mde_pp"],
                    pw["target_edge_pp"],
                    "字段齐全" if not row["problems"] else "缺：" + ", ".join(row["problems"])))
    L.append("")
    L.append("判据读法：一张卡的 `target_edge_pp` 低于它自己在那个样本上的 MDE，就是一张**永远开不了火**的卡"
             "——`work_bank_power_precheck` 的规矩。本面用 `bench_power.mde` 同一个公式，不另造尺子。")
    L.append("")
    L.append("## 为什么不补 r2233 那三张")
    L.append("")
    L.append("| 卡 | 之后被谁答掉 | 证据在盘 | 闭题的那个词（在哪找到） |")
    L.append("|---|---|---|---|")
    for s in p["superseded"]:
        L.append("| `%s` | `%s` | %s | `%s`（%s） |"
                 % (s["card"], s["answered_by"],
                    "在" if (s["face_exists"] and s["page_exists"]) else "**缺**",
                    s["quote"] or "—", s["quote_found_in"] or "**不在**"))
    L.append("")
    L.append("r2233 在 01:14 写下三张卡后没有合入（当时本树有另一宿主在动共享面）；十三分钟后"
             " r2234 就用 GC001 腿答掉了第一张，pre-2020 前史面与 r2235 又答掉另外两张。"
             "**四轮之后这三张已经不是供给，是存档**："
             "把它们灌回队列，调度器会去跑一道已经有答案的题，然后拿第二个 NO_EDGE 回来。")
    L.append("")
    L.append("## 真正还缺的那张")
    L.append("")
    L.append("看板不缺口号，缺的是一句**看板自己写成待办的缺口**：`research/BENCH-VERDICT-BOOK.md` 在"
             "「离下单还差什么」里对 `basis_timing_perm/size` 这两个活结论写着「按 1.5 bp/边计；"
             "**无冲击曲线、无保证金资金成本**」。GO 是净成本之前的 GO，而 100 万本金离首档 1 手还差 "
             "15.96%（IC）/17.00%（IM）。所以第 21 张卡就是这一句：")
    L.append("")
    L.append("> 把保证金资金成本（GC001 年化）与冲击成本（按 ADV 比例）计进去之后，基差择时的加权 carry "
             "还守得住首档门槛吗？")
    L.append("")
    L.append("它需要的每一样东西都在盘上：期货日线带 volume（`data/futures_daily/IC.csv` 2,393 bar，"
             "2017-01-17 → 2026-11-27）、GC001 日线在 `data/repo_daily/`、两个 GO 的已发布面在 `results/`。"
             "它改变的决定也很具体：**这张 GO 票能不能直接下单，还是订单面必须先把融资与冲击写进去**。")
    L.append("")
    L.append("## 合入怎么跑")
    L.append("")
    L.append("- 现在：竞争探针判 **%s**（%s；探针龄与 %d 分钟线见 JSON）→ 本面**只出计划、不写银行**。"
             % (c["probe_verdict"] or "n/a", c["why"], MAX_CONTENTION_AGE_MIN))
    L.append("- 可以在任何一轮直接跑的一条命令：`%s`。它会自己再读一次竞争探针与银行字节，"
             "探针非 CLEAN 或银行字节已变（`STALE_FACE_BANK_MOVED`）就拒绝并说明原因，"
             "**不需要重新推导任何数字**。" % p["apply_command"])
    L.append("- 银行是共享面：本面在竞争窗里一个字节都不写，只写自己的 `results/` 计划面与这一页。")
    L.append("")
    L.append("## 口径")
    L.append("")
    L.append("- 银行 `%s`（sha256 `%s…`）· 队列 `research/BENCH-QUEUE.json`（%d 格）"
             % ("research/WORK-BANK.json", p["bank_sha256"][:12], p["supply_before"]["queue_cells"]))
    L.append("- 供给判词不是本面算的：直接调 `work_bank_supply_truth.build()`（该面自己的算术）。")
    L.append("- MDE = 1.96 × 目标波动 / √样本年数（`scripts/bench_power.mde`，与本行其余闸同一块尺子）。")
    L.append("- 卡的样本年数取卡自己声明的 `sample_years`；没声明就先从窗文里解，解不出判 `UNMEASURED_SAMPLE`"
             "——**不替它猜一个样本量**。")
    L.append("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- modes
def build_plan():
    bank = load_json(BANK)
    queue = load_json(QUEUE)
    proposal = load_json(PROPOSAL)
    p = plan(bank, queue, proposal, contention_state(), sha_of(BANK))
    if not p.get("evidence_cutoff"):
        p["evidence_cutoff"] = "undated"
    return p


def run():
    p = build_plan()
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    merged, _added, _skipped = merge(load_json(BANK), load_json(PROPOSAL).get("items", []))
    dump_json(PREVIEW, merged, indent=1)
    dump_json(OUT_JSON, p)
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(p))
    print("[work_bank_apply] bank=%d -> %d cards, supplied_before=%s after=%s, mergeable_now=%s (%s)"
          % (p["bank_items"], p["merge"]["bank_items_after"],
             p["flip"]["has_work_to_take_before"], p["flip"]["has_work_to_take_after"],
             p["mergeable_now"], "、".join(p["blockers"]) or "no blockers"))
    return 0


def apply_merge():
    """The merge itself. Refuses on contention or on a bank whose bytes moved."""
    p = build_plan()
    with io.open(OUT_JSON, encoding="utf-8") as f:
        published = json.load(f)
    if sha_of(BANK) != published.get("bank_sha256"):
        print("STALE_FACE_BANK_MOVED: research/WORK-BANK.json changed since the plan was "
              "published -- rerun `python scripts/work_bank_apply.py run` first")
        return 3
    if not p["contention"]["clean"]:
        print("BLOCKED: contention guard -- %s (probe %s, age %.0f min). Re-run when the "
              "probe says CLEAN." % (p["contention"]["why"],
                                     p["contention"]["probe_verdict"], p["contention"]["age_min"] or -1))
        return 3
    if p["blockers"]:
        print("BLOCKED: " + "、".join(p["blockers"]))
        return 3
    bank = load_json(BANK)
    merged, added, skipped = merge(bank, load_json(PROPOSAL).get("items", []))
    if not added:
        print("no-op: nothing to add (%d skipped)" % len(skipped))
        return 0
    dump_json(BANK, merged, indent=1)
    # the reader's own face is refreshed by the reader's own builder
    import work_bank_supply_truth as W
    W.main([])
    print("APPLIED: added %s -> bank %d cards; supply reader refreshed"
          % (", ".join(added), len(merged["items"])))
    return 0


def _comparable(plan_dict):
    """Everything except the contention block: its age is a clock, not a reading.

    `clean` flips by itself at the 45-minute line, so comparing it byte-wise would make
    this face permanently red. The window is checked separately, against the published
    copy, and reported as STALE (r1934: drift text has to say what moved)."""
    return {k: v for k, v in plan_dict.items() if k != "contention"}


def check():
    p = build_plan()
    with io.open(OUT_JSON, encoding="utf-8") as f:
        published = json.load(f)
    if sha_of(BANK) != published.get("bank_sha256"):
        print("STALE_FACE_BANK_MOVED: research/WORK-BANK.json bytes differ from the "
              "published plan -- rerun `python scripts/work_bank_apply.py run`")
        return 3
    if p["contention"]["clean"] != published.get("contention", {}).get("clean"):
        print("STALE_CONTENTION_WINDOW: the probe window moved (published clean=%s, now %s) "
              "-- rerun `python scripts/work_bank_apply.py run`"
              % (published.get("contention", {}).get("clean"), p["contention"]["clean"]))
        return 3
    mine, theirs = _comparable(p), _comparable(published)
    if json.dumps(mine, sort_keys=True) != json.dumps(theirs, sort_keys=True):
        for k in sorted(mine):
            if json.dumps(mine[k], sort_keys=True) != json.dumps(theirs.get(k), sort_keys=True):
                print("CHECK FAILED @%s" % k)
                return 4
        print("CHECK FAILED @shape")
        return 4
    with io.open(OUT_MD, encoding="utf-8") as f:
        got = f.read()
    want = render(published)
    if got != want:
        for i, (a, b) in enumerate(zip(want, got)):
            if a != b:
                print("CHECK FAILED @char%d" % i)
                break
        print("CHECK FAILED @doc")
        return 4
    print("CHECK OK %s + %s" % (os.path.relpath(OUT_JSON, ROOT), os.path.relpath(OUT_MD, ROOT)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="run",
                    choices=("run", "apply", "check", "selftest"))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest or a.mode == "selftest":
        return selftest()
    if a.apply or a.mode == "apply":
        return apply_merge()
    if a.check or a.mode == "check":
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main())
