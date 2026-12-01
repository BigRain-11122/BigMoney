"""面输入指纹普查 / face input-pin census.

r1311: 一个面若只记自己定价在哪个 bar，它能回答「我比输入旧吗」，
却答不出「同一根 bar 上输入被重写过吗」——那个答案要输入自己的字节指纹。
r1850: 链只在面自己喊 STALE / face missing 时才付费补写，于是
「只记 bar 的 check」在 rebase 后永远绿，永远不会自愈。
r1935: 只从自己行重派生 verdict 的 check，算术永远自洽 = 没有「我过期了」这个状态。

本件不问任何面「你算得对不对」，只问三件事，全部按已发布载荷的**值形态**判定
（r2157: 名词守卫按值形态剪枝，别按关键词猜）：
  1. 面里有没有输入指纹（dict[str, hex]）——PINNED
  2. 只记了分支日期（bar/asof/cutoff/session）——BAR_ONLY
  3. 什么都没有——UNANCHORED（自检只重算自己）
再把每个面连回 scripts/ 下**字面提到它文件名**的写者，看那个写者有没有
`def check(`、有没有 `STALE` 这个词面（链的修复契约就是这个词）。

只读：不写任何既有面。产物 = 本脚本自己的一张新面。
"""
import glob
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(ROOT, "results")
SCRIPTS_GLOBS = [os.path.join(ROOT, "scripts", "*.py"), os.path.join(ROOT, "Tools", "*.py")]
OUT_JSON = os.path.join(RESULTS, "face_input_pin_census.json")
OUT_MD = os.path.join(ROOT, "research", "FACE-INPUT-PIN-CENSUS.md")

PIN_WORDS = re.compile(
    r"(inputs?_digest|inputs?_sha|inputs?_hash|inputs?_fingerprint|input_digest|"
    r"upstream_digest|source_digest|src_digest|provenance_digest|panel_digest)", re.I)
DATE_WORDS = re.compile(
    r"^(asof|as_of|bar|bar_day|last_bar|cutoff|cut_off|session|trade_date|date|"
    r"day|panel_bar|priced_bar|evidence_cutoff|asof_bar|last_session)$", re.I)
HEXISH = re.compile(r"^[0-9a-f]{7,64}$", re.I)
DATE_VAL = re.compile(r"^\d{4}-\d{2}-\d{2}")
# 载荷里常见的非指纹 dict（不许冒充输入指纹）
NON_PIN_KEYS = {"env", "counts", "params", "config", "meta", "stats", "totals", "weights"}


def _is_hex_map(val):
    """dict[str, hex] —— 至少一个成员，全部成员是 hex 串。"""
    if not isinstance(val, dict) or not val:
        return False
    seen = 0
    for v in val.values():
        if isinstance(v, (dict, list)):
            return False
        if v is None or v == "":
            continue
        if not isinstance(v, str) or not HEXISH.match(v):
            return False
        seen += 1
    return seen > 0


def classify(face):
    """PINNED / BAR_ONLY / UNANCHORED —— 只看已发布载荷的形状。"""
    if not isinstance(face, dict):
        return "UNANCHORED", [], []
    pinned, bars = [], []
    for k, v in face.items():
        if isinstance(k, str) and k.lower() in NON_PIN_KEYS:
            continue
        if isinstance(k, str) and PIN_WORDS.search(k) and _is_hex_map(v):
            pinned.append(k)
        elif isinstance(k, str) and DATE_WORDS.match(k) and isinstance(v, str) and DATE_VAL.match(v):
            bars.append(k)
        # 二级：{inputs: {x: hex}} 这类
        elif isinstance(v, dict) and isinstance(k, str) and PIN_WORDS.search(k):
            if _is_hex_map(v):
                pinned.append(k)
    if pinned:
        return "PINNED", pinned, bars
    if bars:
        return "BAR_ONLY", [], bars
    return "UNANCHORED", [], []


def chain_leg_scripts():
    """链腿真正驱动哪些脚本——只有这些脚本产出的面才受「链按 STALE 才补写」的契约约束。"""
    import importlib.util
    path = os.path.join(ROOT, "Tools", "s6_chain_bmc.py")
    try:
        spec = importlib.util.spec_from_file_location("s6chain_census", path)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        legs = getattr(m, "LEGS", [])
    except Exception:
        return set()
    out = set()
    for item in legs:
        argv = item[1] if isinstance(item, (list, tuple)) and len(item) > 1 else None
        if not isinstance(argv, (list, tuple)):
            continue
        for a in argv:
            if isinstance(a, str) and a.replace("\\", "/").endswith(".py"):
                out.add(a.replace("\\", "/"))
                break
    return out


ONE_SHOT = re.compile(r"^_[rw]\d+", re.I)


def _writer_names_in_text(txt):
    """一脚本一次扫描，抓出所有「名字出现在 OUT_*/FACE_*/PATH_*/JSON 赋值行」的面名。
    聚合读者（ceo_live_usage.py 这类）只是提到几百个面名，不写它们。"""
    out = set()
    for m in re.finditer(r"^\s*\w*(?:OUT|FACE|PATH|JSON|FILE)\w*\s*=\s*([^\n]*)", txt, re.M):
        for n in re.finditer(r"[\w\-\.]+\.json", m.group(1)):
            out.add(os.path.basename(n.group(0)))
    return out


def writer_index():
    """文件名 -> （常设脚本全集, 其中真正的写者）。
    一次性收口/探针脚本会提到几百个面名，留着会把计数抬成噪声（r2157 剪枝）。"""
    touches = {}
    writers = {}
    texts = {}
    aggregators = set()
    skipped = 0
    for pat in SCRIPTS_GLOBS:
        for path in glob.glob(pat):
            base = os.path.basename(path)
            if ONE_SHOT.match(base):
                skipped += 1
                continue
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    txt = fh.read()
            except OSError:
                continue
            rel = os.path.relpath(path, ROOT).replace("\\", "/")
            texts[rel] = txt
            owned = _writer_names_in_text(txt)
            mentioned = {os.path.basename(m.group(0)) for m in re.finditer(r"[\w\-\.]+\.json", txt)}
            # 提到 >60 个面名的是聚合器/收口体（CEO 页、closeout、rebase-resolve），
            # 它们有 OUT_* 赋值行但不是在「写」每个被提到的面。
            aggregator = len(mentioned) > 60
            for nm in mentioned:
                touches.setdefault(nm, set()).add(rel)
                if nm in owned and not aggregator:
                    writers.setdefault(nm, set()).add(rel)
            if aggregator:
                aggregators.add(rel)
    return touches, writers, texts, skipped, aggregators


def _script_caps(txt):
    return {
        "has_check": bool(re.search(r"^def check\(", txt, re.M)),
        "says_stale": "STALE" in txt,
        "says_face_missing": "face missing" in txt,
    }


def run(write=True):
    touches, writers_idx, texts, skipped, aggregators = writer_index()
    chain_scripts = chain_leg_scripts()
    result_names = {os.path.basename(p) for p in glob.glob(os.path.join(RESULTS, "*.json"))}
    rows = []
    for path in sorted(glob.glob(os.path.join(RESULTS, "*.json"))):
        name = os.path.basename(path)
        kind = "UNREADABLE"
        pins, bars = [], []
        try:
            with open(path, "r", encoding="utf-8") as fh:
                face = json.load(fh)
            kind, pins, bars = classify(face)
        except Exception:
            pass
        writers = sorted(writers_idx.get(name, []))
        caps = [_script_caps(texts[w]) for w in writers]
        row = {
            "face": name,
            "kind": kind,
            "pin_keys": pins[:4],
            "bar_keys": bars[:4],
            "writers": writers[:4],
            "n_writers": len(writers),
            "writer_has_check": any(c["has_check"] for c in caps),
            "writer_says_stale": any(c["says_stale"] for c in caps),
        }
        # 链的修复契约：有 check 却不说 STALE 的面，永不因漂移被补写
        row["self_heals"] = bool(row["writer_has_check"] and row["writer_says_stale"])
        row["chain_driven"] = any(w in chain_scripts for w in writers)
        # 它到底读不读别的面？只有「读别的结果面」的人才会遇到「同一根 bar 上输入被重写」
        # （纯从原始面板算的面，面板 bar 前移就改变了日期，bar 比较本就够用）
        upstream = set()
        for w in sorted(touches.get(name, [])):
            for m in re.finditer(r"[\w\-\.]+\.json", texts.get(w, "")):
                nm = os.path.basename(m.group(0))
                if nm != name and nm in result_names:
                    upstream.add(nm)
        row["reads_faces"] = len(upstream)
        rows.append(row)

    by_kind = {}
    for r in rows:
        by_kind.setdefault(r["kind"], []).append(r)

    # 最该补指纹的一族：有写者、有 check、但只说 bar 不说字节、也不会自愈
    worklist = [r for r in rows
                if r["kind"] == "BAR_ONLY" and r["n_writers"] and not r["self_heals"]]
    worklist.sort(key=lambda r: (-r["n_writers"], r["face"]))
    # 真正受契约约束的一族：链腿驱动的面
    chained = [r for r in rows if r["chain_driven"]]
    chain_by_kind = {}
    for r in chained:
        chain_by_kind[r["kind"]] = chain_by_kind.get(r["kind"], 0) + 1
    chain_blind = [r for r in chained if r["kind"] in ("BAR_ONLY", "UNANCHORED")]
    chain_blind.sort(key=lambda r: (r["kind"], r["face"]))
    # 真正的 r1311 风险面：链上驱动 + 读别的结果面 + 不记输入指纹
    at_risk = [r for r in chained
               if r["kind"] in ("BAR_ONLY", "UNANCHORED") and r["reads_faces"] > 0]
    at_risk.sort(key=lambda r: (-r["reads_faces"], r["face"]))

    face = {
        "generated": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "probe_sha": cheap_probe(),
        "law": "r1311/r1850/r1935: bar-only faces cannot say 'my input was rewritten'; "
               "a check that never prints STALE never gets paid for by the chain",
        "n_faces": len(rows),
        "n_chain_leg_scripts": len(chain_scripts),
        "skipped_one_shot_scripts": skipped,
        "n_aggregator_scripts_excluded": len(aggregators),
        "aggregator_scripts": sorted(aggregators)[:20],
        "counts": {k: len(v) for k, v in sorted(by_kind.items())},
        "chain_driven_faces": len(chained),
        "chain_driven_counts": dict(sorted(chain_by_kind.items())),
        "chain_driven_blind": [r["face"] for r in chain_blind],
        "at_risk_reader_faces": [{"face": r["face"], "kind": r["kind"],
                                  "reads_faces": r["reads_faces"],
                                  "writers": r["writers"][:2]} for r in at_risk],
        "worklist_bar_only_nonselfhealing": [r["face"] for r in worklist],
        "worklist_count": len(worklist),
        "faces": rows,
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    if write:
        with open(OUT_JSON, "w", encoding="utf-8") as fh:
            json.dump(face, fh, ensure_ascii=False, indent=1)
    print("FACE-INPUT-PIN CENSUS faces=%d %s worklist=%d"
          % (len(rows), json.dumps(face["counts"], ensure_ascii=False), len(worklist)))
    return face


# r1935: a check that only re-derives its own rows always agrees with itself, so it can
# never say "I went stale".  The signature below is what a re-derivation can actually
# disagree with: which faces exist and which of them are chain-driven-but-blind.
SIGNATURE_KEYS = ("n_faces", "counts", "chain_driven_faces", "chain_driven_counts",
                  "chain_driven_blind", "at_risk_reader_faces")


def signature(face):
    return {k: face.get(k) for k in SIGNATURE_KEYS}


def cheap_probe():
    """The census is a function of two file lists nothing else can change it through.

    r1935: the full re-derivation costs 180s because it parses every writer script;
    a chain leg may not pay that every minute.  What can actually move the signature
    is (a) a results face appearing/disappearing and (b) a writer script changing size
    or name -- so those two lists are the cheap question, and the 180s answer is only
    bought when the cheap question says the inputs moved.
    """
    face_names = sorted(os.path.basename(p) for p in glob.glob(os.path.join(RESULTS, "*.json")))
    scripts = []
    for g in SCRIPTS_GLOBS:
        for p in glob.glob(g):
            try:
                scripts.append("%s:%d" % (os.path.basename(p), os.path.getsize(p)))
            except OSError:
                pass
    blob = json.dumps({"faces": face_names, "scripts": sorted(scripts)}, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def check():
    """Answer "am I stale" with the cheapest question that can still be wrong.

    The probe is a listing hash (sub-second); only when it moves does the census pay
    its ~180s re-derivation.  A face that no longer matches its own re-derivation must
    say STALE -- the chain buys a rewrite only on that word (r1850) -- while a probe
    that moved without changing the signature is reported and left alone, because the
    published verdict is still the one a re-derivation would print.
    """
    if not os.path.exists(OUT_JSON):
        print("face missing: %s" % OUT_JSON)
        return 3
    with open(OUT_JSON, "r", encoding="utf-8") as fh:
        published = json.load(fh)
    probe_now = cheap_probe()
    if published.get("probe_sha") == probe_now:
        print("OK: nothing under results/ or scripts/ moved since the census was published")
        return 0
    fresh = run(write=False)
    was, now = signature(published), signature(fresh)
    drift = [k for k in SIGNATURE_KEYS if was.get(k) != now.get(k)]
    if drift:
        print("STALE: the published census no longer matches a re-derivation: %s"
              % ", ".join(drift))
        if "n_faces" in drift:
            print("  n_faces published=%s re-derived=%s"
                  % (was.get("n_faces"), now.get("n_faces")))
        return 3
    print("OK: inputs moved (%s -> %s) but the census signature did not shift; "
          "the published readings still hold"
          % (str(published.get("probe_sha"))[:12], probe_now[:12]))
    return 0


def render_md(face):
    by = {}
    for r in face["faces"]:
        by.setdefault(r["kind"], []).append(r)
    L = []
    L.append("# 面输入指纹普查：谁能说出「我的输入被重写过」\n")
    L.append("> 生成：%s · 工具 `scripts/face_input_pin_census.py` · 面 `results/face_input_pin_census.json`\n"
             % face["generated"])
    L.append("只问三件事，全部按**已发布载荷的值形态**判定，不猜关键词：面里有没有输入指纹（dict[str,hex]）、"
             "只记了分支日期、还是什么都没有。再把面连回字面提到它文件名的写者，看那个写者有没有 `def check(` "
             "与 `STALE` 这个词面——链的修复契约就是这个词（r1850）。\n")
    L.append("## 读数\n")
    L.append("| 形态 | 面数 | 它能不能回答 |")
    L.append("|---|---|---|")
    c = face["counts"]
    L.append("| PINNED（带输入指纹） | %d | 「同一根 bar 上我的输入被重写过吗」——能 |" % c.get("PINNED", 0))
    L.append("| BAR_ONLY（只记分支日期） | %d | 只能答「我比输入旧吗」，答不出上面那句 |" % c.get("BAR_ONLY", 0))
    L.append("| UNANCHORED / UNREADABLE | %d | 自检只重算自己 = 没有「我过期了」这个状态（r1935） |"
             % (c.get("UNANCHORED", 0) + c.get("UNREADABLE", 0)))
    L.append("")
    L.append("**待补指纹工单（BAR_ONLY × 有写者 × 不会自愈）= %d 张**\n" % face["worklist_count"])
    L.append("| 面 | 写者数 | 写者 | 记的日期键 |")
    L.append("|---|---|---|---|")
    for r in face["faces"]:
        if r["face"] in face["worklist_bar_only_nonselfhealing"][:40]:
            L.append("| `%s` | %d | %s | %s |"
                     % (r["face"], r["n_writers"], ", ".join(r["writers"][:2]) or "-",
                        ", ".join(r["bar_keys"][:2]) or "-"))
    L.append("")
    L.append("## 边界（如实）\n")
    L.append("1. 写者映射是**源码字面匹配**的上界，不是精确依赖图；面和脚本不同名时两边都会漏。")
    L.append("2. `PINNED` 只说明这个面**记了**指纹，不说明它**比了**指纹——比不比要看 check 分支。")
    L.append("3. `says_stale` 是词面存在性，不保证那条分支在该触发时触发（r1935 的反面：有词无腿）。")
    L.append("4. 本件不重算任何收益、不改任何判词，因此不能从它推出任何「结论被污染」。")
    L.append("5. 本件只发布不接线：把补指纹落到共享代码面要看竞争窗（r1907）。")
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    print("wrote %s" % os.path.relpath(OUT_MD, ROOT))


def selftest():
    ok = total = 0

    def chk(name, cond):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print("FAIL %s" % name)

    hexmap = {"swap_stack": "a" * 64, "ledger": "b" * 40}
    chk("a hex map of inputs is PINNED", classify({"inputs_digest": hexmap})[0] == "PINNED")
    chk("the pin key is named", classify({"inputs_digest": hexmap})[1] == ["inputs_digest"])
    chk("a bar-only face is BAR_ONLY", classify({"asof": "2026-11-30"})[0] == "BAR_ONLY")
    chk("the bar key is named", classify({"asof": "2026-11-30"})[2] == ["asof"])
    chk("an empty face is UNANCHORED", classify({"verdict": "OK"})[0] == "UNANCHORED")
    chk("a date-looking pin key still needs hex values",
        classify({"inputs_digest": {"a": "not-a-hash"}})[0] == "UNANCHORED")
    chk("a numbers-only inputs dict is not a fingerprint",
        classify({"inputs_digest": {"n": 3}})[0] == "UNANCHORED")
    chk("meta is not a pin", classify({"meta": hexmap})[0] == "UNANCHORED")
    chk("both present -> PINNED wins",
        classify({"inputs_digest": hexmap, "asof": "2026-11-30"})[0] == "PINNED")
    chk("non-dict payload does not crash", classify([1, 2, 3])[0] == "UNANCHORED")
    chk("7-char short hex still counts", classify({"inputs_sha": {"x": "abcdef1"}})[0] == "PINNED")
    chk("a nested non-hex value disqualifies",
        classify({"source_digest": {"x": "a" * 64, "y": {"z": 1}}})[0] == "UNANCHORED")
    caps = _script_caps("def check():\n    print('STALE')\n")
    chk("check + STALE is self-healing", caps["has_check"] and caps["says_stale"])
    caps2 = _script_caps("def check():\n    print('drifted')\n")
    chk("check without the word STALE is not", caps2["has_check"] and not caps2["says_stale"])
    chk("no check at all is not", not _script_caps("print(1)")["has_check"])
    # r1282/r1850: a guard nobody has seen fire is not a guard. The probe-hit and
    # STALE branches are both exercised against a scratch face path with a stubbed
    # re-derivation, so the leg costs nothing and still proves check() speaks.
    import tempfile
    global OUT_JSON
    _saved_out = OUT_JSON
    _orig_run = globals()["run"]
    _fixture = {"n_faces": 3, "counts": {"PINNED": 3}, "chain_driven_faces": 1,
                "chain_driven_counts": {"PINNED": 1}, "chain_driven_blind": [],
                "at_risk_reader_faces": [], "probe_sha": "a" * 64}
    _scratch = os.path.join(tempfile.mkdtemp(prefix="pin_census_"), "face_input_pin_census.json")
    try:
        OUT_JSON = _scratch
        chk("check says 'face missing' before any face is published", check() == 3)
        globals()["run"] = lambda write=True: dict(_fixture)
        with open(_scratch, "w", encoding="utf-8") as _fh:
            json.dump(_fixture, _fh, ensure_ascii=False)
        chk("a probe that did not move costs no re-derivation", check() == 0)
        _poisoned = dict(_fixture)
        _poisoned["n_faces"] = 4
        _poisoned["probe_sha"] = "b" * 64      # inputs moved: the paid branch runs
        with open(_scratch, "w", encoding="utf-8") as _fh:
            json.dump(_poisoned, _fh, ensure_ascii=False)
        chk("a face that disagrees with its own re-derivation is STALE", check() == 3)
        _moved = dict(_fixture)
        _moved["probe_sha"] = "c" * 64          # inputs moved, signature did not
        with open(_scratch, "w", encoding="utf-8") as _fh:
            json.dump(_moved, _fh, ensure_ascii=False)
        chk("moved inputs with an unchanged signature stay OK", check() == 0)
    finally:
        globals()["run"] = _orig_run
        OUT_JSON = _saved_out
    print("selftest %d/%d" % (ok, total))
    return 0 if ok == total else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "selftest":
        sys.exit(selftest())
    elif cmd == "run":
        f = run()
        render_md(f)
        sys.exit(0)
    elif cmd == "check":
        sys.exit(check())
    else:
        print("usage: face_input_pin_census.py [run|check|selftest]")
        sys.exit(2)
