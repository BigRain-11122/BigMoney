"""What moved overnight on the money page, and did it have the right to move? (r1761)

`docs/live_book/LIVE-BOOK-<day>.json` is a snapshot of the CEO page: every number the one-pager
prints, with the bar it was priced on. The page is regenerated every day, and nobody diffs it.
So a number can change overnight for three very different reasons and all three look identical
in the morning:

  * the panel advanced -- a new bar, so every priced reading is allowed to move;
  * the clock moved -- "how long since this machine last wrote its heartbeat" must move;
  * the ruler moved -- the producer changed how it computes a number, and the page now prints a
    new value for the same day at the same cut, with no note that the definition changed.

The third one is how a book quietly rewrites its own history. It is also mechanically
detectable: if a number moved while the bar did not, either the page still contains its old
self somewhere (renamed key / changed ruler sentence), or nobody has explained the move.

This face partitions every numeric leaf of the two most recent published day pages:

  SAME CUT?   priced_bar and evidence_cutoff identical on both days -> no new data.
  CLOCK       path contains a declared clock token (age_h, silent_h, lag_days, elapsed...).
  DATA        the cut advanced -> allowed.
  MOVED       cut identical and not a clock face -> the only bucket that needs an answer.
              Then, for each moved number, the page is searched for its own alibi:
                RECOVERED_OLD_VALUE  yesterday's value still exists today under a *new* key
                                     (that is a rename, not a new measurement);
                DECLARED_RULER       the same block's ruler/basis/convention sentence changed;
                UNEXPLAINED          neither -- the page changed a number and said nothing.

It does not judge whether the move was a good idea. It only refuses to let a page change its
numbers silently while claiming to describe the same day.

Usage:
  python scripts/etf_book_day_delta.py run
  python scripts/etf_book_day_delta.py --selftest
  python scripts/etf_book_day_delta.py --check
  python scripts/etf_book_day_delta.py --md
"""
import argparse
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

PAGES = os.path.join(ROOT, "docs", "live_book")
OUT_JSON = os.path.join(ROOT, "results", "etf_book_day_delta.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_DAY_DELTA.md")

SCHEMA = "etf_book_day_delta/v1"
# r2821: the CLI words are declared, never inferred from whatever falls through. The writer is
# the default action, so a free-form word used to republish the face -- `... check` looked like
# a pass and was in fact a rebuild (r2782 family, third live fire).
CMDS = ("run", "check", "selftest")
# Faces that are *about* the clock: they are supposed to move overnight at an unchanged cut.
# Frozen here, never inferred from the data (a wildcard would swallow the money buckets too).
CLOCK_TOKENS = ("age_h", "age_days", "silent_h", "silence_h", "owner_silent", "lag_days",
                "lag_hours", "elapsed", "generated", "now_unix", "wall_clock")
# Sentences that declare how a block was measured. A changed one is an alibi for its numbers.
RULER_TOKENS = ("ruler", "basis", "convention", "caliber", "口径", "读法")
# r1793: blocks that quote another lane's face name it in one of these fields. A number that
# still equals the cited file's own reading is a copy, and the copyist is not the author.
CITED_FIELDS = ("source", "cited_from", "quoted_from")
_DIGEST_RE = re.compile(r"^[0-9a-f]{16}$")
REL_TOL = 1e-9
ABS_TOL = 1e-9


# ----------------------------------------------------------------------------- page loading
def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def published_pages(pages_dir=None):
    """The two most recent published day pages, newest first. Never today-vs-today."""
    d = pages_dir or PAGES
    names = []
    if not os.path.isdir(d):
        return names
    for name in os.listdir(d):
        m = re.match(r"^LIVE-BOOK-(\d{8})\.json$", name)
        if m:
            names.append((m.group(1), os.path.join(d, name)))
    names.sort()
    return names


def page_identity(path):
    """Byte identity of one page: r1834, so 'the page moved' stops looking like 'the face is wrong'.

    The face prices ~23k leaves off two 1.2MB pages that are rewritten during the day (the
    CEO page has a producer in the same chain). Without this identity a check that runs after
    the rewrite prints a dozen `counts.*` mismatches -- the same output it prints for a face
    that genuinely does not reproduce. r1311 family: the judgement has to be "are the bytes
    still the bytes this face read", not "did I happen to touch this file".

    r2815: line endings are transport, not content. This machine checks out with
    `core.autocrlf=true`, so a fresh clone smudges every page LF -> CRLF (825,230 -> 863,972
    bytes on the 12-11 page) and a raw-byte ruler calls the same page "moved". Both identities
    are recorded; the check treats a pair that agrees after CRLF->LF normalisation as the same
    page.
    """
    with open(path, "rb") as fh:
        raw = fh.read()
    norm = raw.replace(b"\r\n", b"\n")
    return {"day": os.path.basename(path)[len("LIVE-BOOK-"):-len(".json")],
            "file": os.path.basename(path), "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "norm_bytes": len(norm), "norm_sha256": hashlib.sha256(norm).hexdigest()}


# ----------------------------------------------------------------------------- leaf walking
def numeric_leaves(obj, prefix=""):
    """path -> value for every int/float leaf (bools excluded: True is not a number here)."""
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(numeric_leaves(v, prefix + "/" + str(k)))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.update(numeric_leaves(v, prefix + "/" + str(i)))
    elif isinstance(obj, bool):
        pass
    elif isinstance(obj, (int, float)):
        out[prefix] = obj
    return out


def text_leaves(obj, prefix=""):
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(text_leaves(v, prefix + "/" + str(k)))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.update(text_leaves(v, prefix + "/" + str(i)))
    elif isinstance(obj, str):
        out[prefix] = obj
    return out


def _close(a, b):
    if a == b:
        return True
    scale = max(abs(float(a)), abs(float(b)))
    return abs(float(a) - float(b)) <= max(ABS_TOL, REL_TOL * scale)


def _clock_face(path):
    low = path.lower()
    return any(tok in low for tok in CLOCK_TOKENS)


def _parent(path):
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _section_key(path):
    """`/derisk/instrument/vt08/top2_min` -> `derisk` (the page key a section is named by)."""
    p = str(path or "").strip("/")
    return p.split("/", 1)[0] if p else ""


def section_bars_of(doc):
    """section key -> the bar that section was priced on (r1532's one implementation).

    Returns None when the producer cannot be read at all: an unreadable guard is not
    permission to call a move explained, so every caller keeps its strict behaviour.
    """
    try:
        import live_book_section_bars as _SB
    except Exception:
        return None
    try:
        return (_SB.section_bars(doc) or {}).get("by_key") or None
    except Exception:
        return None


def _ruler_sentences(texts, parent):
    """Declared-ruler sentences that sit in the block the number came from."""
    out = {}
    for p, v in texts.items():
        if _parent(p) != parent:
            continue
        tail = p.rsplit("/", 1)[-1].lower()
        if any(tok in tail for tok in RULER_TOKENS):
            out[p] = v
    return out


def _section_digests(doc):
    """section key -> the set of 16-hex panel digests that section names anywhere inside it.

    r1793: the family-coherence block reprices "a few arms per cycle", so on any given morning
    some arms are priced on one panel and the rest on another -- the face says so in its own
    `panels` list. When that set changes, the section's numbers are allowed to move *because
    the thing they were priced on changed*, and saying so is not the same as letting a number
    move silently. Only a 16-hex token counts: an 8-hex prefix in prose is a name, not an id.
    """
    out = {}
    for p, v in text_leaves(doc or {}).items():
        k = _section_key(p)
        if not k:
            continue
        for tok in re.split(r"[^0-9a-f]+", v.lower()):
            if _DIGEST_RE.match(tok):
                out.setdefault(k, set()).add(tok)
    return out


def _block_at(doc, parent):
    """The block a leaf sits in, so its own declared source can be read."""
    cur = doc
    for part in [x for x in str(parent or "").split("/") if x]:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur if isinstance(cur, dict) else None


def _cited_value(block):
    """`results/x.json:fresh_pairs` -> the value that file holds there right now (r1793).

    A page that quotes another lane's status face is not the author of that number. If the
    cited file still reads exactly what the page prints, the page is a copyist, and accusing
    it of editing its own history is the wrong finding -- the upstream face moved.
    """
    if not isinstance(block, dict):
        return None, None
    for name in CITED_FIELDS:
        spec = block.get(name)
        if not isinstance(spec, str) or ":" not in spec:
            continue
        rel, _, field = spec.partition(":")
        full = os.path.join(ROOT, rel.strip())
        if not os.path.isfile(full):
            continue
        try:
            with open(full, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        cur = doc
        for part in field.strip().split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                cur = None
                break
        if isinstance(cur, (int, float)) and not isinstance(cur, bool):
            return cur, spec
    return None, None


# ----------------------------------------------------------------------------- the diff
def _verdict_of(counts, same_cut):
    """One implementation of the precedence, so run() and the selftest cannot disagree."""
    if counts["unexplained"]:
        return "UNEXPLAINED_MOVES"
    if same_cut and (counts["recovered_old_value"] + counts["declared_ruler"]
                     + counts.get("input_identity_changed", 0)
                     + counts.get("quoted_from_source", 0)
                     + counts["section_advanced"]):
        return "EXPLAINED_MOVES"
    if same_cut and counts["moved"] == 0:
        return "CLEAN"
    if not same_cut:
        return "DATA_ADVANCED"
    return "EXPLAINED_MOVES"


def delta(today, prev, sec_a=None, sec_b=None):
    ta, tb = numeric_leaves(today), numeric_leaves(prev)
    xa, xb = text_leaves(today), text_leaves(prev)
    cut_a = (today.get("priced_bar"), today.get("evidence_cutoff"))
    cut_b = (prev.get("priced_bar"), prev.get("evidence_cutoff"))
    same_cut = cut_a == cut_b

    appeared = sorted(p for p in ta if p not in tb)
    vanished = sorted(p for p in tb if p not in ta)
    shared = [p for p in ta if p in tb]
    moved = sorted(p for p in shared if not _close(ta[p], tb[p]))
    dig_a, dig_b = _section_digests(today), _section_digests(prev)

    moves = []
    for p in moved:
        m = {"path": p, "prev": tb[p], "today": ta[p], "delta": ta[p] - tb[p]}
        if _clock_face(p):
            m["kind"] = "CLOCK"
        elif not same_cut:
            m["kind"] = "DATA_ADVANCED"
        else:
            # r1532 the headline bar is not the page's only bar: the 11-16 page carried a
            # derisk section priced on 11-13, so 258 leaves moved "at the same cut" only
            # because the sections were a different generation. Ask the section face which
            # bar each block was priced on before accusing the page of changing its numbers.
            _k = _section_key(p)
            _ba = (sec_a or {}).get(_k)
            _bb = (sec_b or {}).get(_k)
            if _ba and _bb and str(_ba) != str(_bb):
                m["kind"] = "SECTION_ADVANCED"
                m["evidence"] = ("这一节自己换了代：`%s` %s → %s（标题那根 bar 两天相同，这一节不同）"
                                 "；分节 bar 面：results/live_book_section_bars.json"
                                 % (_k, _bb, _ba))
            else:
                old = tb[p]
                # r1800: the section face now writes down which bar EACH leg was priced on
                # (`leg_bars` / `legs_behind`). A page generated before that declaration
                # existed priced its legs on whatever bar the panel then held while still
                # stamping the newest bar on the block -- so the same section can move
                # without its date moving. One side declaring leg bars and the other not is
                # exactly that generation change: name it instead of letting the number
                # move with no alibi, and do not let a same-generation move slip through
                # (both sides declared, or neither, keeps the strict path below).
                if m.get("kind") is None:
                    _decl_a = (_block_at(today, _k) or {}).get("leg_bars")
                    _decl_b = (_block_at(prev, _k) or {}).get("leg_bars")
                    if isinstance(_decl_a, dict) != isinstance(_decl_b, dict):
                        if isinstance(_decl_a, dict):
                            _have, _have_side, _miss = _decl_a, "今天", "昨天"
                        else:
                            _have, _have_side, _miss = _decl_b, "昨天", "今天"
                        _bars = sorted({str(v) for v in _have.values()})
                        m["kind"] = "INPUT_IDENTITY_CHANGED"
                        m["evidence"] = (
                            "这一节只在%s写了腿级价格日：`%s` 的 %d 条腿各自标在 %s，%s"
                            "那一版没写——没写的那版是拿面板当时最后一根 bar 定价、却按最新"
                            " bar 落章。数字换的是「腿价来自哪根 bar」，不是同一根 bar 上的读数"
                            % (_have_side, _k, len(_have), "、".join(_bars) or "（空）", _miss))
                _da = dig_a.get(_k) or set()
                _db = dig_b.get(_k) or set()
                _gain = sorted(_da - _db)
                _lost = sorted(_db - _da)
                cited, cited_from = _cited_value(_block_at(today, _parent(p)))
                alibi = None
                if _gain or _lost:
                    m["kind"] = "INPUT_IDENTITY_CHANGED"
                    m["evidence"] = (
                        "这一节的输入身份变了：`%s` 昨天按 %s 定价、今天按 %s 定价"
                        "——数字换的是「拿什么算的」，不是同一根 bar 上的读数"
                        % (_k, "、".join(sorted(_db)) or "（未声明）",
                           "、".join(sorted(_da)) or "（未声明）"))
                elif cited is not None and _close(cited, ta[p]):
                    m["kind"] = "QUOTED_FROM_SOURCE"
                    m["evidence"] = ("这个数不是这页算的：`%s` 现在读 %s，与今天印的 %s 相同"
                                     "——页只是转抄，动的是被引用的那张面"
                                     % (cited_from, cited, ta[p]))
                if m.get("kind") in ("INPUT_IDENTITY_CHANGED", "QUOTED_FROM_SOURCE"):
                    moves.append(m)
                    continue
                for q in appeared:                  # the old number survives under a NEW name
                    if _close(ta[q], old):
                        alibi = q
                        break
                if alibi:
                    m["kind"] = "RECOVERED_OLD_VALUE"
                    m["evidence"] = ("昨天的 %s 今天仍在这页上：`%s`（改名，不是重算）"
                                     % (old, alibi))
                else:
                    par_a = _ruler_sentences(xa, _parent(p))
                    par_b = _ruler_sentences(xb, _parent(p))
                    changed = [k for k in par_a if k in par_b and par_a[k] != par_b[k]]
                    if changed:
                        m["kind"] = "DECLARED_RULER"
                        m["evidence"] = "同块口径句改了：`%s`" % changed[0]
                    else:
                        m["kind"] = "UNEXPLAINED"
                        m["evidence"] = "没有旧值留存，也没有口径声明"
        moves.append(m)

    counts = {
        "leaves_today": len(ta),
        "leaves_prev": len(tb),
        "shared": len(shared),
        "identical": len(shared) - len(moved),
        "moved": len(moved),
        "clock": sum(1 for m in moves if m["kind"] == "CLOCK"),
        "data_advanced": sum(1 for m in moves if m["kind"] == "DATA_ADVANCED"),
        "recovered_old_value": sum(1 for m in moves if m["kind"] == "RECOVERED_OLD_VALUE"),
        "declared_ruler": sum(1 for m in moves if m["kind"] == "DECLARED_RULER"),
        "input_identity_changed": sum(1 for m in moves
                                     if m["kind"] == "INPUT_IDENTITY_CHANGED"),
        "quoted_from_source": sum(1 for m in moves if m["kind"] == "QUOTED_FROM_SOURCE"),
        "section_advanced": sum(1 for m in moves if m["kind"] == "SECTION_ADVANCED"),
        "unexplained": sum(1 for m in moves if m["kind"] == "UNEXPLAINED"),
        "appeared": len(appeared),
        "vanished": len(vanished),
    }
    if counts["unexplained"]:
        verdict = "UNEXPLAINED_MOVES"
    elif same_cut and (counts["recovered_old_value"] + counts["declared_ruler"]
                       + counts["input_identity_changed"] + counts["quoted_from_source"]
                       + counts["section_advanced"]):
        verdict = "EXPLAINED_MOVES"
    elif same_cut and counts["moved"] == 0:
        verdict = "CLEAN"
    elif not same_cut:
        verdict = "DATA_ADVANCED"
    else:
        verdict = "EXPLAINED_MOVES"
    assert verdict == _verdict_of(counts, same_cut), "two implementations of the precedence"

    money_leaves = [m for m in moves if m["kind"] in ("RECOVERED_OLD_VALUE", "DECLARED_RULER",
                                                      "INPUT_IDENTITY_CHANGED",
                                                      "QUOTED_FROM_SOURCE",
                                                      "SECTION_ADVANCED", "UNEXPLAINED")]
    blocks = sorted({"/".join(p.split("/")[:3]) for p in appeared})
    return {
        "same_cut": same_cut,
        "verdict": verdict,
        "cut_today": {"priced_bar": cut_a[0], "evidence_cutoff": cut_a[1]},
        "cut_prev": {"priced_bar": cut_b[0], "evidence_cutoff": cut_b[1]},
        "counts": counts,
        "moves": moves,
        "money_moves": money_leaves,
        "appeared_blocks": blocks,
        "appeared_paths": appeared[:40],
        "vanished_paths": vanished[:40],
    }


def run(pages_dir=None):
    names = published_pages(pages_dir)
    if len(names) < 2:
        return {"schema": SCHEMA, "verdict": "NO_SECOND_PAGE", "note":
                "只有一张已发布日页：没有第二个可比的快照，本面拒绝编造隔夜差"}
    (day_a, path_a), (day_b, path_b) = names[-1], names[-2]
    today, prev = _load(path_a), _load(path_b)
    # r1793: the headline bar is not the page's only bar (r1532). Hand the diff each
    # section's own bar so a section that changed generation is named as such instead of
    # being reported as a page that moved 258 numbers at an unchanged cut.
    sec_a = section_bars_of(today)
    sec_b = section_bars_of(prev)
    d = delta(today, prev, sec_a=sec_a, sec_b=sec_b)
    payload = {
        "schema": SCHEMA,
        "today": {"day": day_a, "file": os.path.basename(path_a),
                  "priced_bar": today.get("priced_bar"),
                  "evidence_cutoff": today.get("evidence_cutoff")},
        "prev": {"day": day_b, "file": os.path.basename(path_b),
                 "priced_bar": prev.get("priced_bar"),
                 "evidence_cutoff": prev.get("evidence_cutoff")},
        "section_bars_read": bool(sec_a and sec_b),
        "section_bars_ref": "results/live_book_section_bars.json",
        "evidence_cutoff": today.get("evidence_cutoff"),
        # r1834: the two pages' own bytes, so --check can say "the page moved under me"
        # instead of printing a dozen counts mismatches that read as a broken face.
        "inputs": {"today": page_identity(path_a), "prev": page_identity(path_b)},
    }
    payload.update(d)
    payload["verdict"] = (
        "UNEXPLAINED_MOVES" if d["counts"]["unexplained"] else
        ("CLEAN" if d["same_cut"] and d["counts"]["moved"] == 0 else
         ("DATA_ADVANCED" if not d["same_cut"] else "EXPLAINED_MOVES")))
    return payload


# ----------------------------------------------------------------------------- md
def write_md(p):
    lines = ["# 隔夜差：同一根 bar 上，这页动了哪些数（r1761）", ""]
    if p.get("verdict") == "NO_SECOND_PAGE":
        lines += ["- 只有一张已发布日页，没有可比的隔夜快照：本面不产出任何位移判读。"]
        _write(OUT_MD, lines)
        return
    c = p["counts"]
    lines += [
        "- 比较：`%s` → `%s`" % (p["prev"]["file"], p["today"]["file"]),
        "- 价格依据：%s（前一天 %s）｜数据截止：%s（前一天 %s）"
        % (p["cut_today"]["priced_bar"], p["cut_prev"]["priced_bar"],
           p["cut_today"]["evidence_cutoff"], p["cut_prev"]["evidence_cutoff"]),
        "- 判决：**%s**" % p["verdict"],
        "",
        "## 一句话",
    ]
    if p["same_cut"]:
        _expl = (c["recovered_old_value"] + c["declared_ruler"] + c["section_advanced"]
                 + c.get("input_identity_changed", 0) + c.get("quoted_from_source", 0))
        lines.append(
            "两天**是同一根 bar**（没有新数据进来），这页有 **%d** 个数变了；其中 **%d** 个是钟面"
            "（机器多久没说话之类，本来就该走）、**%d** 个能给出解释（旧数还在页上／口径句改了／"
            "这一节换了代／这一节换了定价的输入／这个数只是转抄别面）、**%d** 个没解释。"
            "新增 **%d** 个数字叶子、消失 **%d** 个。"
            % (c["moved"], c["clock"], _expl, c["unexplained"], c["appeared"], c["vanished"]))
    else:
        lines.append(
            "两天**不是同一根 bar**（%s → %s），数据推进了，先分不清“数据动”和“口径动”；"
            "这一面在数据日推进的隔夜不给任何指控，只记录 **%d** 个位移与 **%d** 个新增叶子。"
            % (p["cut_prev"]["priced_bar"], p["cut_today"]["priced_bar"],
               c["moved"], c["appeared"]))

    lines += ["", "## 动的数（全部 %d 个）" % c["moved"], "",
              "| 数字 | 昨天 | 今天 | 判读 | 依据 |", "|---|---|---|---|---|"]
    for m in p["moves"]:
        lines.append("| `%s` | %s | %s | %s | %s |"
                     % (m["path"], m["prev"], m["today"], m["kind"], m.get("evidence", "")))
    if not p["moves"]:
        lines.append("| — | — | — | — | 一个都没动 |")

    if p.get("vanished_paths"):
        lines += ["", "## 今天没有了的数（%d 个，列前 40）" % c["vanished"], ""]
        lines += ["- `%s`" % v for v in p["vanished_paths"]]
    if p.get("appeared_blocks"):
        lines += ["", "## 今天新出现的数（%d 个）落在这几块上" % c["appeared"], ""]
        lines += ["- `%s`" % b for b in p["appeared_blocks"][:20]]

    if p["money_moves"]:
        lines += ["", "## 钱的两处（同一根 bar 上改了定价口径）", ""]
        for m in p["money_moves"]:
            lines.append("- `%s`：**%s → %s**（差 %s）｜%s｜%s"
                         % (m["path"], m["prev"], m["today"],
                            round(m["delta"], 6), m["kind"], m.get("evidence", "")))
        lines += ["",
                  "同一个隔夜、同一根 bar、同一笔钱，这页昨天给一个答案、今天给另一个。"
                  "两个答案不可能都对：走 `RECOVERED_OLD_VALUE`／`DECLARED_RULER` 的那一条说明"
                  "**是新答案改了算法**（旧数还在页上或口径句改了），读的人要按新口径重读昨天的判断；"
                  "没有这两条说明的，就是这页偷偷换了数。"]

    un = [m for m in p["moves"] if m["kind"] == "UNEXPLAINED"]
    if un:
        cnt = {}
        for m in un:
            cnt[_section_key(m["path"])] = cnt.get(_section_key(m["path"]), 0) + 1
        lines += ["", "## 还有哪些节在同 bar 上改了数（%d 个）" % len(un), ""]
        for k in sorted(cnt, key=lambda x: (-cnt[x], x)):
            lines.append("- `%s`：%d 个" % (k, cnt[k]))
        lines += ["",
                  "这几节的位移**没有任何解释**（不是转抄、不是换输入、不是换代）。"
                  "页要在同一根 bar 上改这些数，就得自己写出理由；写不出来，读的人就分不清"
                  "「今天变了」和「口径变了」。"]

    lines += ["", "## 这张面自己什么时候算陈旧（r1834）", "",
              "- 本面在产物里记下它读的那两张日页的字节指纹（`inputs.today` / `inputs.prev`："
              "`day`／`file`／`bytes`／`sha256`）。`--check` **先比字节，再比数字**："
              "日页在写完面之后被重写过（CEO 页有同链生成腿，这是常态）→ 报 `STALE` 并点名是哪张页、"
              "指纹从哪个前缀换到哪个前缀；最新两张日页已经换了一对 → 同样 `STALE`；"
              "**面里没有指纹**（早于本版写的面）→ 也报 `STALE`，不当作通过。",
              "- 换行符不算内容（r2815）：本机 `core.autocrlf=true`，全新检出会把日页 LF→CRLF"
              "（12-11 页 825,230→863,972 字节），同一张页会被裸字节尺判成「动过」。指纹因此"
              "同时记 `norm_bytes`／`norm_sha256`（CRLF→LF 归一后）；归一后一致=同一张页，"
              "旧面（只记 `sha256`）也一样按归一后比，不必重写。",
              "- 只有字节仍然对得上、数字却对不上，才是 `FACE_DOES_NOT_REPRODUCE`——那才是本面算错了。",
              "- 为什么要分开：两种失败以前都印成一串 `counts.*`，读的人分不清「页动过」和「面坏了」，"
              "而链上的修复规则只对写着 stale 的那种付重算（别的重算=把闸变成抹红机器）。"]

    lines += ["", "## 怎么读", "",
              "- `CLOCK`＝钟面（`age_h`/`silent_h`/`lag_days` 这类）：没有新 bar 也该走，不构成问题；"
              "但它的存在说明「哪些数允许自己走」是**名单制**的，名单写在本脚本顶部，不由数据推出来。",
              "- `DATA_ADVANCED`＝数据推进了，所有定价读数都允许动。",
              "- `RECOVERED_OLD_VALUE`＝昨天那个数今天还在页上，只是换了名字——那是**改名**不是重算；"
              "读的人必须知道这一点，否则会把「口径换了」读成「今天变了」。",
              "- `DECLARED_RULER`＝同一块里的口径句（`ruler`/`basis`/`convention`）改了，"
              "位移由它自己声明；句子改了而读者没看见，等于数被悄悄换了定义。",
              "- `SECTION_ADVANCED`＝这一**节**自己换了代（标题那根 bar 两天相同，这一节不同，"
              "按 `results/live_book_section_bars.json` 判）：不是同 bar 重算漂移，而是页面里"
              "混着两代数据（页面本身另有 `PAGE_MIXES_BARS` 面在报）。",
              "- `INPUT_IDENTITY_CHANGED`＝这一节**拿什么算**变了：它在自己身上写下的面板指纹"
              "（16 位十六进制）两天不同。族面是按「几个臂已重算」分批定价的，换一批臂，"
              "同一根 bar 上这一节的数就会动——这是它自己的输入变了，不是它在同一天改了口径。"
              "本档与 `DECLARED_RULER` 同一弱点：它信的是这一节自己的宣告，不独立复算。",
              "- `QUOTED_FROM_SOURCE`＝这个数不是这页算的：它的块里写着 `source`（如"
              "`results/x.json:fresh_pairs`），而那个文件**现在**读到的值正好等于今天印的值。"
              "页只是转抄，动的是被引用的那张面（另一条车道）；写这张面的人不是改数的人。",
              "- `UNEXPLAINED`＝既没有旧值留存、也没有口径声明——**这一档非零就是本面要报的事**。",
              "", "## 未验证（如实）", "",
              "- 只比**相邻两天**：更早的口径变更若在两页之前发生，本面看不见（可手工指定更多日页，未做）。",
              "- 「旧值仍在」靠数值相等判定（相对 1e-9）：两个无关的数恰好相等的概率不低，"
              "所以 `RECOVERED_OLD_VALUE` 是**线索**不是证明，行里同时印出它在哪个键上，供人核。",
              "- 钟面名单是写死的：新出现的钟面字段会被算成 `MOVED`，本面会如实报（宁可多报）。",
              "- 本面不判「这个改动是否合理」，也不碰任何生产件；它只读已发布日页。"]
    _write(OUT_MD, lines)


def _write(path, lines):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


# ----------------------------------------------------------------------------- selftest
def _page(bar, gap, ruler, age, extra=None):
    p = {"priced_bar": bar, "evidence_cutoff": bar,
         "cash_money": {"forward": {"gap_bp": gap, "ruler": ruler}},
         "fleet": {"rows": [{"age_h": age}]}}
    if extra:
        p["cash_money"]["forward"].update(extra)
    return p


def selftest():
    fails = [0]
    total = [0]

    def check(name, cond, got=""):
        total[0] += 1
        if cond:
            print("  OK   %s" % name)
        else:
            fails[0] += 1
            print("  FAIL %s  %s" % (name, got))

    # L1 identical pages -> nothing moved
    p = _page("2026-11-13", 50.81, "rate only", 40.5)
    d = delta(p, json.loads(json.dumps(p)))
    check("L1 same page: zero moves", d["counts"]["moved"] == 0, d["counts"])
    check("L1 verdict CLEAN", (d["counts"]["unexplained"] == 0 and d["same_cut"]) is True)

    # L2 money number moves at the same cut, no alibi -> UNEXPLAINED
    a = _page("2026-11-13", 77.79, "rate only", 41.4)
    b = _page("2026-11-13", 50.81, "rate only", 40.5)
    d = delta(a, b)
    kinds = {m["path"]: m["kind"] for m in d["moves"]}
    check("L2 money move flagged", kinds.get("/cash_money/forward/gap_bp") == "UNEXPLAINED", kinds)
    check("L2 clock face exempt", kinds.get("/fleet/rows/0/age_h") == "CLOCK", kinds)
    check("L2 unexplained counted", d["counts"]["unexplained"] == 1, d["counts"])

    # L3 old value survives under a new key -> RECOVERED, not an accusation
    a = _page("2026-11-13", 77.79, "rate only", 41.4, {"gap_bp_gross": 50.81})
    d = delta(a, b)
    m = [x for x in d["moves"] if x["path"] == "/cash_money/forward/gap_bp"][0]
    check("L3 rename recognised", m["kind"] == "RECOVERED_OLD_VALUE", m)
    check("L3 alibi names the new key", "gap_bp_gross" in (m.get("evidence") or ""), m)
    check("L3 nothing unexplained", d["counts"]["unexplained"] == 0, d["counts"])

    # L4 ruler sentence changed in the same block -> DECLARED
    a = _page("2026-11-13", 77.79, "rate only, net of per-roll commission", 41.4)
    d = delta(a, b)
    m = [x for x in d["moves"] if x["path"] == "/cash_money/forward/gap_bp"][0]
    check("L4 declared ruler recognised", m["kind"] == "DECLARED_RULER", m)

    # L5 new bar -> priced readings are allowed to move, the clock face keeps its own label
    a = _page("2026-11-16", 77.79, "rate only", 41.4)
    b = _page("2026-11-13", 50.81, "rate only", 40.5)
    d = delta(a, b)
    kinds = {m["path"]: m["kind"] for m in d["moves"]}
    check("L5 cut advanced bucket",
          kinds.get("/cash_money/forward/gap_bp") == "DATA_ADVANCED", kinds)
    check("L5 clock still named clock", kinds.get("/fleet/rows/0/age_h") == "CLOCK", kinds)
    check("L5 nothing accused on a data day", d["counts"]["unexplained"] == 0, d["counts"])
    check("L5 same_cut false", d["same_cut"] is False)

    # L6 tolerance: float noise below 1e-9 relative is not a move
    a = _page("2026-11-13", 50.8100000000001, "rate only", 40.5)
    d = delta(a, b)
    check("L6 float noise ignored", d["counts"]["moved"] == 0, d["counts"])

    # L7 int/float same value is not a move; bool is not a number
    a = {"x": 5.0, "flag": True, "y": 1}
    b = {"x": 5, "flag": False, "y": 1.0}
    d = delta(a, b)
    check("L7 int==float and bool excluded", d["counts"]["moved"] == 0, d["moves"])

    # L8 vanished key is reported (history dropped, not a move)
    a = {"keep": 1.0}
    b = {"keep": 1.0, "gone": 42.0}
    d = delta(a, b)
    check("L8 vanished reported", d["counts"]["vanished"] == 1, d["counts"])
    check("L8 vanished not a move", d["counts"]["moved"] == 0, d["counts"])

    # L9 appeared key with no move is counted separately
    a = {"keep": 1.0, "new": 7.0}
    b = {"keep": 1.0}
    d = delta(a, b)
    check("L9 appeared counted", d["counts"]["appeared"] == 1 and d["counts"]["moved"] == 0, d["counts"])

    # L10 verdict precedence: one unexplained beats any number of explained moves
    a = _page("2026-11-13", 77.79, "new ruler", 41.4, {"gap_bp_gross": 50.81})
    b = _page("2026-11-13", 50.81, "rate only", 40.5)
    a["other"] = {"note_num": 9.0}
    b["other"] = {"note_num": 3.0}
    d = delta(a, b)
    check("L10 unexplained dominates", d["counts"]["unexplained"] == 1 and
          d["counts"]["recovered_old_value"] + d["counts"]["declared_ruler"] >= 1, d["counts"])

    # L11 clock token must not swallow money paths that merely contain similar words
    a = {"cash": {"cagr_pct": 9.12}, "fleet": {"age_h": 40.0}}
    b = {"cash": {"cagr_pct": 8.0}, "fleet": {"age_h": 30.0}}
    d = delta(a, b)
    kinds = {m["path"]: m["kind"] for m in d["moves"]}
    check("L11 money path not treated as clock", kinds.get("/cash/cagr_pct") == "UNEXPLAINED", kinds)

    # L12 no second page -> refuse to invent a delta
    r = run(pages_dir=os.path.join(ROOT, "results", "_selftest_no_such_dir"))
    check("L12 single page refused", r.get("verdict") == "NO_SECOND_PAGE", r.get("verdict"))

    # L13 a section that changed generation explains its own leaves (r1793)
    a = {"priced_bar": "2026-11-16", "derisk": {"x": 2.0}}
    b = {"priced_bar": "2026-11-16", "derisk": {"x": 1.0}}
    d = delta(a, b, sec_a={"derisk": "2026-11-16"}, sec_b={"derisk": "2026-11-13"})
    kinds = {m["path"]: m["kind"] for m in d["moves"]}
    check("L13 section generation named",
          kinds.get("/derisk/x") == "SECTION_ADVANCED", kinds)
    check("L13 not an accusation", d["counts"]["unexplained"] == 0, d["counts"])
    check("L13 verdict explained", d["verdict"] == "EXPLAINED_MOVES", d["verdict"])

    # L14 same section bar on both days -> the move stays unexplained (the guard must bite)
    d = delta(a, b, sec_a={"derisk": "2026-11-16"}, sec_b={"derisk": "2026-11-16"})
    check("L14 same-section move still accused",
          d["counts"]["unexplained"] == 1, d["counts"])

    # L15 an unreadable section face is not permission: old strict behaviour survives
    d = delta(a, b, sec_a=None, sec_b=None)
    check("L15 no section face -> still accused",
          d["counts"]["unexplained"] == 1, d["counts"])

    # L16 r1793: the section's own declared world-set changed -> its numbers may move
    a = {"priced_bar": "2026-11-16",
         "family_coherence": {"panels": ["0988c6530a481fa1", "e6f9d0e81a64ec75"],
                              "verdict": "MIXED_WORLDS", "gap_pp": 2.0}}
    b = {"priced_bar": "2026-11-16",
         "family_coherence": {"panels": ["0988c6530a481fa1"],
                              "verdict": "ONE_WORLD", "gap_pp": 1.0}}
    d = delta(a, b)
    k = {m["path"]: m["kind"] for m in d["moves"]}
    check("L16 input identity change recognised",
          k.get("/family_coherence/gap_pp") == "INPUT_IDENTITY_CHANGED", k)
    check("L16 alibi names both digests",
          ("e6f9d0e81a64ec75" in (d["moves"][0].get("evidence") or "")
           and "0988c6530a481fa1" in (d["moves"][0].get("evidence") or "")), d["moves"])
    check("L16 nothing unexplained", d["counts"]["unexplained"] == 0, d["counts"])

    # L17 same world-set on both days -> the move is still an accusation (the guard must bite)
    a2 = json.loads(json.dumps(a))
    a2["family_coherence"]["panels"] = ["0988c6530a481fa1"]
    d = delta(a2, b)
    check("L17 same world-set -> still accused",
          d["counts"]["unexplained"] == 1, d["counts"])

    # L19 r1800: one side writes down which bar EACH leg was priced on, the other does not.
    # A page generated before that declaration existed priced its legs on the panel's
    # then-last bar while stamping the newest bar on the block, so the same section can
    # move without its date moving. That generation change is named, not silently allowed.
    a4 = {"priced_bar": "2026-11-16",
          "lot_floor": {"shares_at_1m": {"AU": 0.83056},
                        "leg_bars": {"AU": "2026-11-16", "IC": "2026-11-16"},
                        "legs_behind": []}}
    b4 = {"priced_bar": "2026-11-16", "lot_floor": {"shares_at_1m": {"AU": 0.839}}}
    d = delta(a4, b4)
    k = {m["path"]: m for m in d["moves"]}
    check("L19 leg-bar declaration change named",
          (k.get("/lot_floor/shares_at_1m/AU") or {}).get("kind") == "INPUT_IDENTITY_CHANGED", k)
    check("L19 alibi names the side that declared",
          "昨天" in ((k.get("/lot_floor/shares_at_1m/AU") or {}).get("evidence") or ""), k)
    check("L19 not an accusation", d["counts"]["unexplained"] == 0, d["counts"])

    # L20 both sides declaring keeps the strict path -- the guard must still bite
    b5 = {"priced_bar": "2026-11-16",
          "lot_floor": {"shares_at_1m": {"AU": 0.839},
                        "leg_bars": {"AU": "2026-11-16", "IC": "2026-11-16"},
                        "legs_behind": []}}
    d = delta(a4, b5)
    check("L20 same declaration -> still accused", d["counts"]["unexplained"] == 1, d["counts"])
    # ...and so must a page that declares legs on NEITHER side
    d = delta({"priced_bar": "2026-11-16", "lot_floor": {"shares_at_1m": {"AU": 0.83056}}}, b4)
    check("L20 neither declares -> still accused", d["counts"]["unexplained"] == 1, d["counts"])

    # L18 r1793: a number copied from a cited face is not this page's to explain
    cited = os.path.join(ROOT, "results", "_selftest_cited_day_delta.json")
    try:
        with open(cited, "w", encoding="utf-8") as fh:
            json.dump({"fresh_pairs": 185}, fh)
        a3 = {"priced_bar": "2026-11-16",
              "roster": {"rows": [{"laneside": {"value": 185,
                                                "source": "results/_selftest_cited_day_delta.json:fresh_pairs"}}]}}
        b3 = {"priced_bar": "2026-11-16",
              "roster": {"rows": [{"laneside": {"value": 187,
                                                "source": "results/_selftest_cited_day_delta.json:fresh_pairs"}}]}}
        d = delta(a3, b3)
        check("L18 quoted value recognised",
              d["moves"][0]["kind"] == "QUOTED_FROM_SOURCE", d["moves"])
        check("L18 nothing unexplained", d["counts"]["unexplained"] == 0, d["counts"])
        # L18b the cited face no longer says what the page prints -> back to an accusation
        with open(cited, "w", encoding="utf-8") as fh:
            json.dump({"fresh_pairs": 99}, fh)
        d = delta(a3, b3)
        check("L18b cited face disagrees -> accused",
              d["counts"]["unexplained"] == 1, d["counts"])
    finally:
        try:
            os.remove(cited)
        except OSError:
            pass

    # L21 r1834: a page rewritten after the face was written is STALE by name, never a
    # `counts.*` accusation -- the ordinary case here, because this page has a same-chain
    # producer, and the difference decides whether the chain may pay a rebuild (r1345).
    import tempfile

    def _dump_page(path, obj):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False)

    with tempfile.TemporaryDirectory() as td:
        p_prev = os.path.join(td, "LIVE-BOOK-20261113.json")
        p_today = os.path.join(td, "LIVE-BOOK-20261114.json")
        face = os.path.join(td, "face.json")
        _dump_page(p_prev, _page("2026-11-13", 50.81, "rate only", 40.5))
        _dump_page(p_today, _page("2026-11-13", 50.81, "rate only", 40.5))
        _dump_page(face, run(pages_dir=td))
        out = []
        rc = check_published(pages_dir=td, out_json=face, say=out.append)
        check("L21 a face that matches its own bytes passes", rc == 0 and "check OK" in out[0],
              (rc, out[-1:]))

        # the page moves (same bar, one number rewritten) -> stale, and the file is named
        _dump_page(p_today, _page("2026-11-13", 60.0, "rate only", 40.5))
        out = []
        rc = check_published(pages_dir=td, out_json=face, say=out.append)
        check("L21b a rewritten page is STALE and names the file",
              rc == 1 and "STALE" in out[0] and "LIVE-BOOK-20261114" in out[0], (rc, out[-1:]))
        check("L21c stale is not printed as a counts mismatch",
              "counts." not in out[0], out[-1:])

        # same bytes, a count edited by hand -> the face does not reproduce its own page
        wrong = run(pages_dir=td)
        wrong["counts"]["unexplained"] = wrong["counts"]["unexplained"] + 1
        _dump_page(face, wrong)
        out = []
        rc = check_published(pages_dir=td, out_json=face, say=out.append)
        check("L21d same bytes, wrong count -> DOES_NOT_REPRODUCE",
              rc == 1 and "FACE_DOES_NOT_REPRODUCE" in out[0], (rc, out[-1:]))

        # a face written before the identity block existed is refused, not passed
        legacy = json.loads(json.dumps(wrong))
        legacy.pop("inputs", None)
        _dump_page(face, legacy)
        out = []
        rc = check_published(pages_dir=td, out_json=face, say=out.append)
        check("L21e no identity -> STALE, never a pass", rc == 1 and "STALE" in out[0],
              (rc, out[-1:]))

        # a third day page landing under a priced pair makes that pair stale too
        _dump_page(face, run(pages_dir=td))
        _dump_page(os.path.join(td, "LIVE-BOOK-20261117.json"),
                   _page("2026-11-13", 50.81, "rate only", 40.5))
        out = []
        rc = check_published(pages_dir=td, out_json=face, say=out.append)
        check("L21f a new day page makes the priced pair stale",
              rc == 1 and "STALE" in out[0], (rc, out[-1:]))

    # L22 r2815: line endings are transport, not content. A clone with core.autocrlf=true
    # smudges every page LF -> CRLF (the 12-11 page goes 825,230 -> 863,972 bytes), which used
    # to read as "the page moved" on a page nobody edited. The same failure that hid a face
    # whose input was never committed (round 2814) would otherwise be indistinguishable from it.
    with tempfile.TemporaryDirectory() as td2:
        p_prev2 = os.path.join(td2, "LIVE-BOOK-20261113.json")
        p_today2 = os.path.join(td2, "LIVE-BOOK-20261114.json")
        face2 = os.path.join(td2, "face.json")
        body = json.dumps(_page("2026-11-13", 50.81, "rate only", 40.5), ensure_ascii=False)

        def _write_page(path, text, eol):
            with open(path, "wb") as fh:
                fh.write(text.replace("\n", eol).encode("utf-8"))

        _write_page(p_prev2, body, "\n")
        _write_page(p_today2, body, "\n")
        _dump_page(face2, run(pages_dir=td2))
        out = []
        rc = check_published(pages_dir=td2, out_json=face2, say=out.append)
        check("L22 an LF page pair passes", rc == 0 and "check OK" in out[0], (rc, out[-1:]))

        _write_page(p_prev2, body, "\r\n")
        _write_page(p_today2, body, "\r\n")
        out = []
        rc = check_published(pages_dir=td2, out_json=face2, say=out.append)
        check("L22b a CRLF smudge is not a moved page",
              rc == 0 and "check OK" in out[0], (rc, out[-1:]))

        # a face written before the normalised identity existed (raw sha only) is lifted too
        legacy2 = _load(face2)
        for side in ("today", "prev"):
            legacy2["inputs"][side].pop("norm_sha256", None)
            legacy2["inputs"][side].pop("norm_bytes", None)
        _dump_page(face2, legacy2)
        out = []
        rc = check_published(pages_dir=td2, out_json=face2, say=out.append)
        check("L22c a legacy raw-only identity survives the smudge",
              rc == 0 and "check OK" in out[0], (rc, out[-1:]))

        # ...and the normalisation is not a blanket pass: a real edit under CRLF is still stale
        _dump_page(face2, run(pages_dir=td2))
        _write_page(p_today2, json.dumps(_page("2026-11-13", 61.0, "rate only", 40.5),
                                         ensure_ascii=False), "\r\n")
        out = []
        rc = check_published(pages_dir=td2, out_json=face2, say=out.append)
        check("L22d an edited CRLF page is still stale",
              rc == 1 and "STALE" in out[0], (rc, out[-1:]))

    # L23 r2821: asking "is the face current?" must not republish the face. The bare word
    # `check` used to fall through to the writer, so every question was silently an answer --
    # the face was rewritten by the leg that was supposed to only read it.
    with tempfile.TemporaryDirectory() as tdc:
        p_prev = os.path.join(tdc, "LIVE-BOOK-20261113.json")
        p_today = os.path.join(tdc, "LIVE-BOOK-20261114.json")
        face = os.path.join(tdc, "face.json")
        _dump_page(p_prev, _page("2026-11-13", 50.81, "rate only", 40.5))
        _dump_page(p_today, _page("2026-11-13", 50.81, "rate only", 40.5))
        _dump_page(face, run(pages_dir=tdc))
        with open(face, "rb") as fh:
            before = hashlib.sha256(fh.read()).hexdigest()
        quiet = sys.stdout
        try:
            with open(os.devnull, "w", encoding="utf-8") as dn:
                sys.stdout = dn
                rc_word = main(["check", "--out", face, "--pages", tdc])
                rc_bad = main(["chek", "--out", face, "--pages", tdc])
        finally:
            sys.stdout = quiet
        with open(face, "rb") as fh:
            after = hashlib.sha256(fh.read()).hexdigest()
        check("L23 the word `check` reads the face and never rewrites it",
              rc_word == 0 and before == after, (rc_word, before[:8], after[:8]))
        check("L23b an unknown word fails closed (rc2) and writes nothing",
              rc_bad == 2 and before == after, (rc_bad, before[:8], after[:8]))
        check("L23c no argument resolves to the writer, not to a reader",
              _parser().parse_args([]).cmd == "run", _parser().parse_args([]).cmd)

    print("selftest %d/%d %s" % (total[0] - fails[0], total[0], "PASS" if not fails[0] else "FAIL"))
    return 0 if not fails[0] else 1


# ----------------------------------------------------------------------------- check
def check_published(pages_dir=None, out_json=None, say=print):
    """Re-derive from disk and compare with the published payload, number for number.

    r1834: two different failures used to print as one. "The page moved after this face was
    written" and "this face does not reproduce the page it describes" both came out as a list
    of `counts.*` mismatches, so a reader could not tell a stale face from a wrong one -- and
    the first is the ordinary case, since the CEO page has a producer in the same chain. The
    face now records the bytes of the two pages it read (r1311 family: the judgement is
    "are the bytes still mine", not "did anyone touch the file"), a moved page is reported as
    STALE by name, and only a face whose inputs still match is judged on its numbers.
    """
    published = _load(out_json or OUT_JSON)
    names = published_pages(pages_dir)
    if published.get("verdict") == "NO_SECOND_PAGE":
        fresh = run(pages_dir)
        if fresh.get("verdict") == "NO_SECOND_PAGE":
            say("check OK: NO_SECOND_PAGE still true (one published day page)")
            return 0
        say("check STALE: a second day page landed since this face wrote NO_SECOND_PAGE "
            "(%s); re-run to price the pair" % os.path.basename(fresh["today"]["file"]))
        return 1
    rec = published.get("inputs") or {}
    if not (rec.get("today") or {}).get("sha256") or not (rec.get("prev") or {}).get("sha256"):
        say("check STALE: the published face records no input identity, so 'the page moved "
            "under it' cannot be told from 'the face is wrong'; re-run to price today's pages")
        return 1
    newest = [d for d, _ in names[-2:]]
    if [rec["prev"].get("day"), rec["today"].get("day")] != newest:
        say("check STALE: the newest two day pages are %s but this face priced %s"
            % ("/".join(newest) or "none", "/".join([rec["prev"].get("day") or "?",
                                                    rec["today"].get("day") or "?"])))
        return 1
    for side in ("prev", "today"):
        r = rec[side]
        on_disk = dict(names).get(r.get("day"))
        if not on_disk:
            say("check STALE: the %s page %s this face priced is no longer on disk"
                % (side, r.get("file")))
            return 1
        got = page_identity(on_disk)
        if got["sha256"] != r["sha256"]:
            # r2815: a page that only changed line endings is the same page. Two ways to say
            # it -- the recorded identity carries its own normalised digest (faces written from
            # this version on), or the raw digest recorded earlier already equals this file's
            # normalised digest (faces written before it existed, still valid after a smudge).
            same_content = (
                (r.get("norm_sha256") and got["norm_sha256"] == r["norm_sha256"])
                or got["norm_sha256"] == r["sha256"])
            if not same_content:
                say("check STALE: %s moved since this face priced it (%s: %s -> %s, %d -> %d bytes)"
                    % (r["file"], r["day"], str(r["sha256"])[:8], got["sha256"][:8],
                       int(r.get("bytes") or 0), got["bytes"]))
                return 1
    fresh = run(pages_dir)
    bad = []
    for k in ("verdict", "same_cut"):
        if published.get(k) != fresh.get(k):
            bad.append(k)
    for k, v in fresh["counts"].items():
        if published["counts"].get(k) != v:
            bad.append("counts.%s" % k)
    if len(published.get("moves") or []) != len(fresh["moves"]):
        bad.append("moves.len")
    if bad:
        say("check FAIL (FACE_DOES_NOT_REPRODUCE): %s" % ", ".join(bad))
        return 1
    say("check OK: verdict=%s moved=%d unexplained=%d (re-derived from the published pages)"
        % (fresh["verdict"], fresh["counts"]["moved"], fresh["counts"]["unexplained"]))
    return 0


def _parser():
    ap = argparse.ArgumentParser(description="what moved overnight on the money page")
    ap.add_argument("cmd", nargs="?", default="run")
    ap.add_argument("--out", default=OUT_JSON)
    ap.add_argument("--pages", default=None)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--md", action="store_true")
    return ap


def main(argv=None):
    a = _parser().parse_args(argv)
    # r2821 (r2782 family): only the three declared words are accepted. Anything else fails
    # closed with rc2 *before* any write -- an unknown word must never reach the writer.
    if a.cmd not in CMDS:
        print("etf_book_day_delta: unknown command %r (expected one of %s) -- refusing to "
              "guess; nothing was written" % (a.cmd, "/".join(CMDS)))
        return 2
    if a.selftest or a.cmd == "selftest":
        return selftest()
    if a.check or a.cmd == "check":
        return check_published(pages_dir=a.pages, out_json=a.out)
    if a.md:
        write_md(_load(a.out))
        return 0
    payload = run()
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    write_md(payload)
    if payload.get("verdict") == "NO_SECOND_PAGE":
        print("NO_SECOND_PAGE %s" % payload.get("note"))
        return 0
    c = payload["counts"]
    print("%s moved=%d clock=%d explained=%d unexplained=%d appeared=%d vanished=%d"
          % (payload["verdict"], c["moved"], c["clock"],
             c["recovered_old_value"] + c["declared_ruler"], c["unexplained"],
             c["appeared"], c["vanished"]))
    for m in payload["moves"]:
        print("  %-22s %s  %s -> %s  %s"
              % (m["kind"], m["path"], m["prev"], m["today"], m.get("evidence", "")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
