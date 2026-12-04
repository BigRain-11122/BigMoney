# -*- coding: utf-8 -*-
"""gpu_face.py -- one authoritative GPU face for fleet/machines/<id>.json.

WHY (O-20261026-0810-bm-a 4: "bm-c heartbeat gpu_util_pct stuck at 0 while the
GPU is actually at 100%"):
  The heartbeat is merge-only by law (Tools/heartbeat_write.py, r1110), so every
  round that ever wrote a GPU field left its key behind. A dozen per-round closeout
  scripts each invented their own spelling -- gpu_free_vram_mb / gpu_free_mib /
  gpu_idle_vram_gb / gpu_free_gb / gpu_used_mib / gpu_vram_free_mb -- and each
  wrote it ONCE, at that round's reading. The live face now carries 25 GPU keys
  whose values disagree by up to 13 GB (free 13.72 GB beside free 1.31 GB beside
  781 MB), plus gpu_util_pct pinned to a literal 0 by _r1029bmc_close.py. A fleet
  audit reading any one of those keys is reading a random round's snapshot, not
  the machine. That is not a stale number: it is an unowned face.

LAW this tool enforces:
  1. ONE PROBE: every GPU field comes from one nvidia-smi call, so the fields are
     consistent with each other by construction rather than by hope.
  2. ONE SPELLING TABLE: the canonical keys plus every legacy alias observed on
     the live face are written together from the same probe, so a consumer cannot
     read the wrong generation of the face.
  3. AUDIT IS A PURE FUNCTION: audit(face) returns the disagreements; it is what
     the selftest pins, and it never repairs anything on its own.
  4. FAILURE IS LOUD: no nvidia-smi / unparsable output -> rc 2 and NOTHING is
     written (a heartbeat with a fresh ts and an invented GPU number is worse than
     an old one).

CLI:
  python Tools/gpu_face.py probe      # json probe only, no writes
  python Tools/gpu_face.py audit      # disagreements on the live heartbeat
  python Tools/gpu_face.py apply      # probe -> heartbeat (merge-only writer)
  python Tools/gpu_face.py selftest
Exit: 0 ok, 2 probe/mechanism fault, 3 face refused by writer.
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# free/used families: (canonical value selector, unit divisor)
FREE_KEYS = (
    "gpu_free_mib", "gpu_free_mb", "gpu_free_vram_mb", "gpu_free_vram_mib",
    "gpu_free_mem_mib", "gpu_free_vram_gb", "gpu_free_gb", "gpu_idle_mb",
    "gpu_idle_mib", "gpu_idle_vram_mb", "gpu_idle_vram_mib",
    # r1278: the same words in the other order. apply() covered the face but left
    # these two at a random round's snapshot, which is how a fleet audit could read
    # 2008 MiB used beside a 1354 MiB probe -- a half-owned face is still unowned.
    "gpu_vram_free_mb", "gpu_vram_free_mib", "gpu_vram_free_gb",
    # r1299: a round wrote the spelling with NO gpu prefix. It sat outside both the
    # table and the unowned detector (which keyed on a 'gpu' prefix), so the smoke
    # face counted 14 keys and disagreed by 242 MiB while nothing pointed at the key
    # responsible. A GPU-memory key is owned by this tool whatever its prefix.
    "free_vram_mb",
    # r1169: the GB spellings of the same two orders were still outside the table,
    # so a heartbeat carrying free_vram_gb / vram_free_gb audited as "unowned" and
    # could keep a random round's number while every MiB sibling was rewritten.
    "free_vram_gb", "vram_free_gb",
)

# Keys whose value is a formatted pair rather than a scalar (r1299: the live face
# carried gpu_free = "14111, 16384" -- free, total -- written once by an inline
# round script and never refreshed, i.e. invisible to every numeric audit).
PAIR_FREE_TOTAL = ("gpu_free",)
USED_KEYS = (
    "gpu_used_mib", "gpu_used_mb", "gpu_used_vram_mb", "gpu_used_vram_mib",
    "gpu_mem_used_mib", "gpu_vram_used_mb", "gpu_vram_used_mib",
)
TOTAL_KEYS = ("gpu_mem_total_mib", "gpu_total_vram_mib")
GB_KEYS = ("gpu_free_gb", "gpu_free_vram_gb", "free_vram_gb", "vram_free_gb")

# r1177: the spelling table has now been widened by ENUMERATION three times (the
# prefix rule r1299, the RAM list r1169, the free GB pair r1169b) and each time a
# new spelling landed on the live face with a random round's number. The durable
# form is to derive family and unit from the tokens, then let apply() restate
# whatever spelling the face actually carries.
_FILLER_TOKENS = {"gpu", "vram", "mem", "memory", "v", "mb", "mib", "gb", "gib"}

# r1909: the face is not only English. bm-c's heartbeat carried
# "GPU空闲VRAM": "8.6 GB free / 16 GB" beside 33 keys from one probe saying 5.6 GB
# free -- a 3 GB disagreement nothing could address, because the *name* is localised
# and the *value* is prose. Same defect as r1299 (no gpu prefix) and r1334 (nesting),
# one axis over: the reader can read the sentence, the audit could not.
_CJK_FAMILY = (("总计", "total"), ("总共", "total"), ("全部", "total"),
               ("已用", "used"), ("占用", "used"), ("使用", "used"),
               ("空闲", "free"), ("可用", "free"), ("剩余", "free"))


def _cjk_family(k):
    """'free'|'used'|'total' from a localised key body, else None."""
    low = k.lower()
    for word, fam in _CJK_FAMILY:
        if word in low:
            return fam
    return None


def gpu_mem_family(k):
    """('free'|'used'|'total', 'gb'|'mib') for a GPU-memory spelling, else (None, None)."""
    if not gpu_mem_key(k):
        return (None, None)
    # a localised name carries no unit token, so the nominal unit is only a default;
    # a prose value is measured from the units inside the string, not from the name.
    _fam = _cjk_family(k)
    if _fam:
        return (_fam, "gb" if "gb" in k.lower() else "mib")
    toks = [t for t in k.lower().split("_") if t]
    if not toks:
        return (None, None)
    # r2149: `gpu_free_gib` promised GiB in its name while this table answered 'mib'
    # (only the exact token "gb" counted), so apply() wrote 13752 into it and every
    # reader -- and Tools/heartbeat_alias_audit.py, which multiplies `*_gib` by 1024 --
    # was handed 13,752 GiB. The two spellings of the same unit must resolve the same.
    unit = "gb" if toks[-1] in ("gb", "gib") else "mib"
    body = set(toks) - _FILLER_TOKENS
    if "total" in body:
        return ("total", unit)
    if "used" in body:
        return ("used", unit)
    if "free" in body or "idle" in body:
        return ("free", unit)
    return (None, None)


def deep_family(face):
    """[(parent, sub, family, unit, value)] for one-level NESTED GPU-memory numbers.

    r1334: the flat spelling table owned every `gpu_free_*` scalar while the live
    face carried a nested `"gpu": {"free_gb": 14.36, ...}` written by a different
    round. audit() walked only top-level keys, so a 236 MiB stale number sat inside
    the face and the consistency leg called the face clean -- the r1299 hole one
    level down. The nesting is not a detail: a consumer that reads
    face["gpu"]["free_gb"] gets a random round's snapshot.
    """
    out = []
    for k, v in (face or {}).items():
        if not isinstance(v, dict):
            continue
        for sk, sv in v.items():
            if not isinstance(sv, (int, float)) or isinstance(sv, bool):
                continue
            fam, unit = gpu_mem_family("%s_%s" % (k, sk))
            if fam:
                out.append((k, sk, fam, unit, float(sv)))
    return out


def _deep_unowned(face):
    """Nested GPU-memory values a numeric pass cannot restate (formatted strings)."""
    out = []
    for k, v in (face or {}).items():
        if not isinstance(v, dict):
            continue
        for sk, sv in v.items():
            if isinstance(sv, (int, float)) and not isinstance(sv, bool):
                continue
            if gpu_mem_family("%s_%s" % (k, sk))[0]:
                out.append("%s.%s" % (k, sk))
    return sorted(out)


def restate(face, fields):
    """Fields for every numeric GPU-memory spelling the face already carries.

    apply() writes the canonical aliases; this covers the aliases nobody tabulated
    (vram_used_gb was the live one) so a spelling cannot age just by being new.
    String-valued keys are left alone: the '<free>, <total>' pair has its own leg.
    """
    total = fields["gpu_mem_total_mib"]
    used = fields["gpu_used_mib"]
    value = {"free": total - used, "used": used, "total": total}
    extra = {}
    for k, v in face.items():
        if k in fields or k in PAIR_FREE_TOTAL:
            continue
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            continue
        fam, unit = gpu_mem_family(k)
        if fam is None:
            continue
        extra[k] = round(value[fam] / 1024.0, 1) if unit == "gb" else value[fam]
    # r1334: nested one-level dicts (the live `gpu` block) are restated the same way,
    # keeping every sub-key the other writer put there.
    for k, v in face.items():
        if not isinstance(v, dict):
            continue
        upd = {}
        for sk, sv in v.items():
            if not isinstance(sv, (int, float)) or isinstance(sv, bool):
                continue
            fam, unit = gpu_mem_family("%s_%s" % (k, sk))
            if not fam:
                continue
            upd[sk] = round(value[fam] / 1024.0, 1) if unit == "gb" else value[fam]
        if upd:
            extra[k] = dict(v, **upd)
    # r1909: a readable sentence is restated in its own words from the same probe.
    # Naming a disagreement and then leaving it on the face is r1185's mistake --
    # a merge-only face is never revisited unless a probe rewrites it.
    for k, v in face.items():
        if k in extra or not gpu_mem_key(k):
            continue
        if _prose_free_total(v) is None:
            continue
        extra[k] = _rewrite_prose(v, value["free"], total)
    return extra

# one disagreement of this size or more is a defect (probe granularity is 1 MiB)
TOL_MIB = 64.0


def key_unit(k):
    """'gb' or 'mib' for a GPU-memory spelling, derived from the tokens.

    r1311: `gpu_vram_free_gb` was on FREE_KEYS but not on GB_KEYS, so apply() wrote the
    MiB number 15099 into a key whose name promises GB, and audit() read it back as MiB --
    writer and checker agreed with each other and the reader got a face that said 15099 GB.
    The unit is in the spelling, so ask the spelling instead of maintaining a second list.
    """
    _fam, unit = gpu_mem_family(k)
    if unit:
        return unit
    return "gb" if k in GB_KEYS else "mib"


def _mb(key, value):
    """Value in MiB for a family key (whatever unit its name promises)."""
    return float(value) * 1024.0 if key_unit(key) == "gb" else float(value)


def parse_smi(text):
    """Parse 'util, used, total' CSV. Raises ValueError on anything else."""
    line = [l for l in (text or "").splitlines() if l.strip()]
    if not line:
        raise ValueError("empty nvidia-smi output")
    nums = [p.strip() for p in line[0].split(",")]
    if len(nums) < 3:
        raise ValueError("expected 3 CSV fields, got %r" % line[0])
    util = float(nums[0].replace("%", ""))
    used = int(float(nums[1].replace("MiB", "").strip()))
    total = int(float(nums[2].replace("MiB", "").strip()))
    if total <= 0 or used < 0 or used > total:
        raise ValueError("incoherent memory: used=%d total=%d" % (used, total))
    return {"util_pct": util, "used_mib": used, "total_mib": total}


def _run_smi(smi=None):
    exe = smi or os.environ.get("GPU_FACE_SMI") or "nvidia-smi"
    if exe != "nvidia-smi" and not os.path.exists(exe):
        raise RuntimeError("nvidia-smi not found: %s" % exe)
    out = subprocess.run(
        [exe, "--query-gpu=utilization.gpu,memory.used,memory.total",
         "--format=csv,noheader"],
        capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise RuntimeError("nvidia-smi rc=%d: %s"
                           % (out.returncode, (out.stderr or "").strip()[:120]))
    return out.stdout


def fields_from(probe, stamp):
    """Canonical + legacy alias fields, all from one probe."""
    free = probe["total_mib"] - probe["used_mib"]
    f = {
        "gpu_util_pct": probe["util_pct"],
        "gpu_mem_total_mib": probe["total_mib"],
        "gpu_total_vram_mib": probe["total_mib"],
        "gpu_face": "nvidia-smi %d%% / %d MiB used of %d MiB"
                    % (int(probe["util_pct"]), probe["used_mib"],
                       probe["total_mib"]),
        # r1241: a round had written free-form prose into gpu_note ("94% / 1537 MiB
        # free") and nothing owned it, so the face carried two contradicting
        # descriptions of the same GPU with a fresh stamp on one of them. Text that
        # states numbers is as much a GPU field as the numbers themselves.
        "gpu_note": "nvidia-smi %d%% util / %d MiB free of %d MiB"
                    % (int(probe["util_pct"]),
                       probe["total_mib"] - probe["used_mib"],
                       probe["total_mib"]),
        "gpu_face_ts": stamp,
        "gpu_face_source": "nvidia-smi",
    }
    for k in FREE_KEYS:
        f[k] = round(free / 1024.0, 1) if key_unit(k) == "gb" else free
    for k in USED_KEYS:
        f[k] = probe["used_mib"]
    for k in PAIR_FREE_TOTAL:
        f[k] = "%d, %d" % (free, probe["total_mib"])
    return f


def gpu_mem_key(k):
    """Is this key a GPU-memory spelling, with or without the 'gpu' prefix?

    r1299: the prefix-based rule was the hole -- `free_vram_mb` was neither in the
    table nor reported, so it kept a 14-round-old number on a face that audited
    clean apart from its siblings."""
    k = k.lower()
    if k in ("total_ram_gb", "free_ram_gb", "idle_ram_gb", "ram_free_gb",
             "ram_load_pct", "ram_critical_face"):
        return False
    # r1169: the exclusion above was a frozen list of exact spellings, so the MB
    # spells of SYSTEM RAM (free_ram_mb / ram_free_mb) fell through and were
    # reported as unowned GPU keys. A RAM key is RAM in any unit: 'vram' keeps its
    # own rule, so match 'ram' only when it is not preceded by a letter.
    if re.search(r"(?<![a-z])ram", k):
        return False
    if not re.search(r"(vram|gpu|mib|mb|gb|显存)", k):
        return False
    # r1909: a localised spelling is a GPU-memory key when it names the device.
    if _cjk_family(k) and re.search(r"(vram|gpu|显存)", k):
        return True
    return bool(re.match(r"^(gpu)?[a-z_]*(free|used|idle)", k)) or \
        bool(re.search(r"(free|used|idle)_(vram|gpu)", k))


def _pair(value):
    """Parse a 'free, total' pair; None if it is anything else."""
    if not isinstance(value, str):
        return None
    parts = [p.strip() for p in value.split(",")]
    if len(parts) != 2:
        return None
    try:
        return (float(parts[0]), float(parts[1]))
    except ValueError:
        return None


# The one prose shape the live face actually carries: '<x> GB free / <y> GB'.
# Anything else stays 'unowned' -- widening this to "any sentence with numbers"
# would start measuring numbers the author did not mean as this quantity.
_PROSE_FREE_TOTAL = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*(GB|GiB|MiB|MB)\s*(?:free|空闲|可用)\s*[/,]\s*"
    r"(\d+(?:\.\d+)?)\s*(GB|GiB|MiB|MB)\s*$", re.I)


def _as_mib(num, unit):
    return float(num) * 1024.0 if unit.upper().startswith("G") else float(num)


def _prose_free_total(value):
    """(free_mib, total_mib) for the readable shape, else None."""
    if not isinstance(value, str):
        return None
    m = _PROSE_FREE_TOTAL.match(value)
    if not m:
        return None
    return (_as_mib(m.group(1), m.group(2)), _as_mib(m.group(3), m.group(4)))


def _gb_text(mib):
    g = mib / 1024.0
    return ("%d" % int(round(g))) if abs(g - round(g)) < 1e-9 else ("%.1f" % g)


def _rewrite_prose(value, free_mib, total_mib):
    """Same sentence, same units, same words -- only its two numbers replaced."""
    m = _PROSE_FREE_TOTAL.match(value)
    if not m:
        return value
    return (value[:m.start(1)] + _gb_text(free_mib)
            + value[m.end(1):m.start(3)] + _gb_text(total_mib)
            + value[m.end(3):])


def face_family_keys(face, fam):
    """Numeric spellings on THIS face that resolve to `fam`.

    r2149: the spread legs walked the enumerated FREE_KEYS/USED_KEYS/TOTAL_KEYS lists, so a
    spelling outside the table was not merely mis-unit-ed -- it was invisible. `gpu_free_gib`
    carried 13752 (a MiB number) and audit() agreed with the face it was supposed to check.
    Ownership is already derived (gpu_mem_family); the reader must ask the same question.
    """
    return [k for k in (face or {})
            if isinstance(face.get(k), (int, float)) and not isinstance(face.get(k), bool)
            and gpu_mem_family(k)[0] == fam]


def audit(face):
    """Disagreements on an existing heartbeat face. Pure; returns a list of dicts."""
    out = []
    deep = deep_family(face)
    # r1909: readable sentences carrying this quantity are readings, not decoration.
    prose = {}
    for k in face:
        r = _prose_free_total(face.get(k))
        if r and gpu_mem_key(k):
            prose[k] = r

    def spread(keys, unit):
        got = [(k, _mb(k, face[k])) for k in keys
               if isinstance(face.get(k), (int, float))]
        got += [("%s.%s" % (p, s), v * 1024.0 if u == "gb" else v)
                for (p, s, f, u, v) in deep if f == unit]
        if unit == "free":
            got += [(k, r[0]) for k, r in prose.items()]
        if len(got) < 2:
            return
        hi = max(got, key=lambda kv: kv[1])
        lo = min(got, key=lambda kv: kv[1])
        if hi[1] - lo[1] >= TOL_MIB:
            out.append({"family": unit, "spread_mib": round(hi[1] - lo[1], 1),
                        "high": hi[0], "low": lo[0],
                        "n_keys": len(got)})

    spread(face_family_keys(face, "free"), "free")
    spread(face_family_keys(face, "used"), "used")
    spread(face_family_keys(face, "total"), "total")
    free = [(_mb(k, face[k]), k) for k in face_family_keys(face, "free")]
    used = [(_mb(k, face[k]), k) for k in face_family_keys(face, "used")]
    total = [(_mb(k, face[k]), k) for k in face_family_keys(face, "total")]
    free += [(v * 1024.0 if u == "gb" else v, "%s.%s" % (p, s))
             for (p, s, f, u, v) in deep if f == "free"]
    free += [(r[0], k) for k, r in prose.items()]
    used += [(v * 1024.0 if u == "gb" else v, "%s.%s" % (p, s))
             for (p, s, f, u, v) in deep if f == "used"]
    total += [(v * 1024.0 if u == "gb" else v, "%s.%s" % (p, s))
              for (p, s, f, u, v) in deep if f == "total"]
    if free and used and total:
        f = sorted(free)[len(free) // 2][0]
        u = sorted(used)[len(used) // 2][0]
        t = sorted(total)[len(total) // 2][0]
        if abs((f + u) - t) >= TOL_MIB:
            out.append({"family": "balance", "free_mib": round(f, 1),
                        "used_mib": round(u, 1), "total_mib": round(t, 1),
                        "gap_mib": round((f + u) - t, 1)})
    known = set(FREE_KEYS) | set(USED_KEYS) | set(TOTAL_KEYS) | set(PAIR_FREE_TOTAL) | {
        "gpu_util_pct", "gpu_face", "gpu_face_ts", "gpu_face_source", "gpu_note"}
    # r1177: ownership is "apply() will refresh it", not "somebody tabulated it".
    # A numeric spelling with a derivable family is restated by the probe, so it
    # can no longer age; what still ages is a GPU-memory key whose value is a
    # formatted string (numeric pass cannot touch it) and is not the known pair.
    unowned = sorted(k for k in face
                     if k not in known and gpu_mem_key(k) and k not in prose
                     and (not isinstance(face.get(k), (int, float))
                          or isinstance(face.get(k), bool)
                          or gpu_mem_family(k)[0] is None))
    if unowned:
        out.append({"family": "unowned",
                    "keys": unowned,
                    "note": "GPU-memory key the probe cannot restate (formatted value "
                            "or underivable family): normalise it or consumers read a "
                            "random round"})
    deep_bad = _deep_unowned(face)
    if deep_bad:
        out.append({"family": "unowned", "keys": deep_bad,
                    "note": "nested GPU-memory value the numeric pass cannot restate "
                            "(r1334: nesting hid a whole generation of the face)"})
    # pair keys are invisible to the numeric pass, so they get their own leg
    for k in PAIR_FREE_TOTAL:
        if k not in face:
            continue
        parsed = _pair(face.get(k))
        if parsed is None:
            out.append({"family": "pair", "key": k, "value": face.get(k),
                        "note": "not a '<free>, <total>' pair"})
            continue
        free_med = [(_mb(x, face[x]), x) for x in face_family_keys(face, "free")]
        tot_med = [(_mb(x, face[x]), x) for x in face_family_keys(face, "total")]
        if free_med and abs(parsed[0] - sorted(free_med)[len(free_med) // 2][0]) >= TOL_MIB:
            out.append({"family": "pair", "key": k, "free_mib": parsed[0],
                        "note": "pair free value disagrees with the free family"})
        if tot_med and abs(parsed[1] - sorted(tot_med)[len(tot_med) // 2][0]) >= TOL_MIB:
            out.append({"family": "pair", "key": k, "total_mib": parsed[1],
                        "note": "pair total value disagrees with the total family"})
    if "gpu_util_pct" in face and face.get("gpu_face_ts") is None:
        out.append({"family": "provenance",
                    "note": "gpu_util_pct present with no gpu_face_ts: "
                            "written before this tool owned the face"})
    return out


def _paths(project):
    with io.open(os.path.join(project, "fleet", "machine.json"),
                 encoding="utf-8-sig") as fh:
        mid = json.load(fh)["machine_id"]
    return mid, os.path.join(project, "fleet", "machines", mid + ".json")


def _load(path):
    with io.open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def probe_live(smi=None):
    return parse_smi(_run_smi(smi))


def cmd_probe():
    p = probe_live()
    print(json.dumps(p, sort_keys=True))
    return 0


def cmd_audit(project=ROOT):
    mid, hb_path = _paths(project)
    if not os.path.exists(hb_path):
        print(json.dumps({"error": "heartbeat missing: %s" % hb_path}))
        return 2
    face = _load(hb_path)
    findings = audit(face)
    print(json.dumps({"machine_id": mid, "findings": findings,
                      "n_gpu_keys": len([k for k in face if k.startswith("gpu")])},
                     sort_keys=True))
    return 0


def judge_staged_faces(pairs):
    """Disagreements per staged heartbeat blob. Pure: [(path, bytes)] in, list out.

    r1413: the choke point (heartbeat_write.gpu_chokepoint) cannot own a face that
    nobody routes through the writer -- r1412's closeout wrote 13.9 GB beside 14.2
    and shipped it, and the only detector was a full smoke run. A commit is the one
    place every writer must pass, so the judgement belongs there too, on the STAGED
    blob (r1406: a worktree copy is a different file from the one readers open).
    """
    bad = []
    for path, raw in pairs:
        try:
            face = json.loads(raw.decode("utf-8-sig"))
        except Exception as ex:
            bad.append({"path": path, "error": "unreadable: %s" % str(ex)[:100]})
            continue
        if not isinstance(face, dict):
            bad.append({"path": path, "error": "heartbeat is not an object"})
            continue
        findings = audit(face)
        if findings:
            bad.append({"path": path, "findings": findings})
    return bad


def cmd_staged(project=ROOT):
    """Gate: every staged fleet/machines/*.json carries a self-consistent GPU face.

    Exit 1 on a disagreement so pre-commit blocks; 0 when clean or when git itself
    is unavailable (fail-open on mechanism failure, never on a bad face).
    """
    try:
        names = subprocess.run(
            ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
            cwd=project, capture_output=True).stdout.decode("utf-8", "replace")
    except Exception as ex:
        print(json.dumps({"skipped": "git unavailable: %s" % str(ex)[:100]},
                         sort_keys=True))
        return 0
    targets = [n.strip() for n in names.splitlines()
               if n.strip().replace("\\", "/").startswith("fleet/machines/")
               and n.strip().endswith(".json")]
    pairs = []
    for n in targets:
        try:
            r = subprocess.run(["git", "show", ":" + n], cwd=project, capture_output=True)
            if r.returncode == 0 and r.stdout:
                pairs.append((n, r.stdout))
        except Exception:
            continue
    bad = judge_staged_faces(pairs)
    if bad:
        print(json.dumps({"blocked": bad, "staged_hearts": len(pairs)},
                         ensure_ascii=False, sort_keys=True))
        return 1
    print(json.dumps({"staged_hearts": len(pairs), "findings": []},
                     ensure_ascii=False, sort_keys=True))
    return 0


def cmd_apply(project=ROOT, smi=None):
    try:
        p = probe_live(smi)
    except Exception as ex:  # no write on a failed probe (law 4)
        print(json.dumps({"error": "probe failed: %s" % ex}, sort_keys=True))
        return 2
    stamp = _stamp()
    fields = fields_from(p, stamp)
    mid, hb_path = _paths(project)
    if os.path.exists(hb_path):
        try:
            fields.update(restate(_load(hb_path), fields))
        except Exception as ex:  # an unreadable face must not block the canonical write
            print(json.dumps({"restate_skipped": str(ex)[:120]}, sort_keys=True))
    sys.path.insert(0, ROOT)
    from Tools import heartbeat_write
    # r2465: hand the writer the same reading this call already paid for. Without it
    # heartbeat_write pays a second probe, and with a busy GPU the two samples differ
    # by tens-to-thousands of MiB -- the face then holds two "fresh" readings of one
    # GPU and the pre-commit claw (family spread > TOL_MIB) blocks every round.
    v, rc = heartbeat_write.write(project, fields, gpu_probe=p)
    v["probe"] = p
    v["face"] = fields["gpu_face"]
    print(json.dumps(v, ensure_ascii=False, sort_keys=True))
    return rc


def _stamp():
    import datetime
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


# ------------------------------------------------------------------ selftest
def selftest():
    legs = []

    def leg(name, want, got, extra=""):
        legs.append((name, want == got))
        print("%-72s %s %s" % (name, "PASS" if want == got else "FAIL", extra))

    # L1 parse: the exact shape nvidia-smi prints
    try:
        p = parse_smi("100 %, 11688 MiB, 16384 MiB\n")
        leg("L1 parse util/used/total", (100.0, 11688, 16384),
            (p["util_pct"], p["used_mib"], p["total_mib"]))
    except Exception as ex:
        leg("L1 parse util/used/total", True, False, str(ex))

    # L2 parse refuses garbage (a silent 0 is the defect this tool exists for)
    bad = 0
    for probe in ("", "garbage\n", "0 %, 900 MiB\n", "0 %, 20000 MiB, 16384 MiB"):
        try:
            parse_smi(probe)
        except ValueError:
            bad += 1
    leg("L2 parse refuses empty/short/incoherent input", 4, bad)

    # L3 one probe -> every alias agrees (activity leg: 21 keys must be present)
    f = fields_from({"util_pct": 100.0, "used_mib": 11688, "total_mib": 16384},
                    "2026-10-26T08:10:00+08:00")
    # MiB keys are exact; the GB mirrors carry a 1-dp convention, so their spread is
    # bounded by half a 0.1 GB step (~51 MiB) rather than zero. Both are pinned.
    mib = [_mb(k, f[k]) for k in FREE_KEYS if key_unit(k) == "mib"]
    gb = [_mb(k, f[k]) for k in FREE_KEYS if key_unit(k) == "gb"]
    leg("L3 exact aliases agree to the byte", 0.0, round(max(mib) - min(mib), 3),
        "n=%d MiB keys" % len(mib))
    leg("L3a 1-dp GB mirrors within half a step", True,
        round(max(gb + mib) - min(gb + mib), 1) <= 52.0,
        "spread=%.1f MiB" % (max(gb + mib) - min(gb + mib)))
    leg("L3b free+used == total", 16384.0,
        round(_mb("gpu_free_mib", f["gpu_free_mib"]) + f["gpu_used_mib"], 3))
    # L3c r1311: a key whose NAME promises GB must never be written with a MiB number.
    #     gpu_vram_free_gb sat on FREE_KEYS but not on GB_KEYS and carried 15099, so the
    #     face said "15099 GB free" to any reader that trusted the name.
    gb_named = [k for k in FREE_KEYS if key_unit(k) == "gb"]
    leg("L3c every GB-named key carries GB", [], [k for k in gb_named if f[k] >= 100],
        "%d GB keys" % len(gb_named))
    leg("L3d a MiB number under a GB name is caught, not agreed with", True,
        round(_mb("gpu_vram_free_gb", 15099) - _mb("gpu_free_mib", 15099), 1) > 64000,
        "reads %.0f MiB" % _mb("gpu_vram_free_gb", 15099))
    # L3e r1185: r1311 corrected the WRITER and left the values it had already
    #     written -- the live face carried gpu_vram_free_gb=3742 for two minutes
    #     under the new code, because a merge-only face is never revisited unless a
    #     probe runs. The residue must be visible to audit()...
    residue = dict(f, gpu_vram_free_gb=3742)
    leg("L3e a pre-fix GB-named MiB residue is caught by audit", True,
        any(x["family"] == "free" for x in audit(residue)),
        "gpu_vram_free_gb=3742 beside gpu_free_mib=%d" % f["gpu_free_mib"])
    # ...and healable by the same round's probe (fields_from covers the key, so
    # apply() rewrites it even though restate() skips anything already in fields).
    healed = dict(residue, **fields_from(
        {"util_pct": 100.0, "used_mib": 11688, "total_mib": 16384}, "2026-10-27T18:05:00+08:00"))
    leg("L3f one probe heals the residue to GB", 4.6, healed["gpu_vram_free_gb"])
    leg("L3f the healed face audits clean", [], audit(healed))
    leg("L3c audit is silent on a self-consistent face", [], audit(f))

    # L3g r2149: `gpu_free_gib` spells the same unit differently. It used to resolve to
    #     'mib' (only the literal token "gb" counted), so apply() wrote 13752 into a name
    #     promising GiB and every reader -- including Tools/heartbeat_alias_audit.py, which
    #     multiplies `*_gib` by 1024 -- was shown 13,752 GiB free on a 16 GB card.
    #     The two spellings must resolve the same, and the residue must stay visible.
    leg("L3g a *_gib spelling resolves to GB", ("free", "gb"), gpu_mem_family("gpu_free_gib"))
    gib_residue = dict(f, gpu_free_gib=13752, gpu_free_vram_gib=13752)
    leg("L3h a MiB number under a GiB name is caught", True,
        any(x["family"] == "free" for x in audit(gib_residue)),
        "gpu_free_gib=13752 beside gpu_free_mib=%d" % f["gpu_free_mib"])
    gib_restated = restate(gib_residue, fields_from(
        {"util_pct": 0.0, "used_mib": 11688, "total_mib": 16384}, "2026-11-26T22:20:00+08:00"))
    leg("L3i restate writes a GiB number under a GiB name", 4.6, gib_restated["gpu_free_gib"])
    leg("L3j the restated GiB spellings audit clean", [],
        audit(dict(gib_residue, **gib_restated)))

    # L4 audit catches the live defect: a literal 0 next to a 13.7 GB free claim
    stale = dict(f, gpu_free_vram_gb=1.31, gpu_vram_free_mb=781,
                 gpu_used_vram_mib=1717, gpu_idle_mib=14461)
    fams = {x["family"] for x in audit(stale)}
    leg("L4 audit flags free/used disagreement", True,
        "free" in fams and "used" in fams, sorted(fams))

    # L5 provenance leg: a util number with no face stamp is flagged, so a value
    # that predates this tool cannot pass as current
    prov = {"gpu_util_pct": 0, "gpu_free_mib": 14251, "gpu_used_mib": 2133,
            "gpu_mem_total_mib": 16384}
    leg("L5 audit flags unstamped gpu_util_pct", True,
        any(x["family"] == "provenance" for x in audit(prov)))

    # L5a the spelling table must cover every word order the live face actually uses:
    # a key that apply() writes but audit() ignores is a half-owned face
    for k, val in (("gpu_vram_free_mb", 781), ("gpu_vram_used_mb", 2008)):
        half = dict(f)
        half[k] = val
        leg("L5a %s is owned, not a stray round" % k, False,
            any(x["family"] == "unowned" for x in audit(half)))
    leg("L5a gpu_vram_used_mb is rewritten by the same probe", 11688,
        f["gpu_vram_used_mb"])

    # L5b r1177: an invented numeric spelling is RESTATED by the pattern rule, so
    # it cannot age just by being new (this replaces the "report it as unowned"
    # leg, which only held while ownership was an enumeration).
    stray = dict(f, gpu_memory_free_gb=1.0)
    filled = dict(stray, **restate(stray, f))
    leg("L5b an invented numeric spelling is restated", 4.6,
        filled["gpu_memory_free_gb"])
    leg("L5b an invented numeric spelling audits clean once restated", [], audit(filled))
    # L5c what still ages is a formatted value the numeric pass cannot touch
    leg("L5c a formatted GPU value outside the pair table is reported", True,
        any(x["family"] == "unowned"
            for x in audit(dict(f, gpu_memory_free="4.6 GB"))))
    # L5d the live defect of r1177: vram_used_gb (used family, GB unit) sat outside
    # every table while all of its MiB siblings were rewritten
    live = dict(f, vram_used_gb=2.0)
    fixed = dict(live, **restate(live, f))
    leg("L5d vram_used_gb is restated from the same probe", 11.4, fixed["vram_used_gb"])
    leg("L5d a heartbeat carrying vram_used_gb audits clean once restated", [],
        audit(fixed))

    # L7 r1299: an un-prefixed spelling is a GPU key too. `free_vram_mb` sat beside
    # 13 gpu_* keys with a 14-round-old value and nothing reported it.
    leg("L7 free_vram_mb is written by the probe", 4696, f["free_vram_mb"])
    leg("L7a an un-prefixed stray is restated, not left stale", 4696,
        dict(dict(f, vram_free_mb=1), **restate(dict(f, vram_free_mb=1), f))[
            "vram_free_mb"])
    leg("L7b RAM keys are not claimed as GPU keys", False, gpu_mem_key("free_ram_gb"))

    # L8 the pair key: written from one probe, parsed by the audit, and a stale pair
    # is caught (it is a string, so the numeric pass can never see it)
    leg("L8 pair key written as free, total", "4696, 16384", f["gpu_free"])
    leg("L8a pair parses", (4696.0, 16384.0), _pair(f["gpu_free"]))
    leg("L8b a stale pair is reported", True,
        any(x["family"] == "pair" for x in audit(dict(f, gpu_free="10111, 16384"))))
    leg("L8c an unparsable pair is reported, not ignored", True,
        any(x["family"] == "pair" for x in audit(dict(f, gpu_free="lots"))))

    # L10 r1334: the whole face can hide one level down. The live heartbeat carried
    #      "gpu": {"free_gb": 14.36} beside a flat family at 14.59 GB -- 236 MiB apart,
    #      and the consistency leg called the face clean because it only saw top-level keys.
    nested = dict(f, gpu={"free_gb": 14.36, "total_gb": 16.0, "util": 0})
    leg("L10 a stale NESTED gpu block is caught, not ignored", True,
        any(x["family"] == "free" for x in audit(nested)),
        "gpu.free_gb=14.36 beside gpu_free_gb=%s" % f["gpu_free_gb"])
    healed_n = dict(nested, **restate(nested, f))
    leg("L10a restate rewrites the nested block from the same probe", (4.6, 16.0),
        (healed_n["gpu"]["free_gb"], healed_n["gpu"]["total_gb"]))
    leg("L10b the restated nested face audits clean and keeps foreign sub-keys", ([],
        True), (audit(healed_n), healed_n["gpu"].get("util") == 0))
    leg("L10c a formatted value inside the nested block is reported",
        True, any("gpu.mem_free" in k for x in audit(dict(f, gpu={"mem_free": "4.6 GB"}))
                  for k in (x.get("keys") or [])))

    # L11 r1909: the live face is not English-only. bm-c carried
    #      "GPU空闲VRAM": "8.6 GB free / 16 GB" beside 33 keys from one probe saying
    #      5.6 GB free. audit() saw neither the key (localised) nor the number (prose),
    #      so `fleet: GPU face self-consistent` was green with a 3 GB lie on the face.
    live_cjk = dict(f, **{"GPU空闲VRAM": "8.6 GB free / 16 GB"})
    leg("L11 a localised GPU-memory name is owned", True, gpu_mem_key("GPU空闲VRAM"))
    leg("L11a a RAM key in the same words is still not a GPU key", False,
        gpu_mem_key("空闲RAM"))
    leg("L11b its sentence is read as the free/total pair", (8806.4, 16384.0),
        _prose_free_total("8.6 GB free / 16 GB"))
    leg("L11c a disagreeing sentence is caught, and named", True,
        any(x["family"] == "free"
            and "GPU空闲VRAM" in (x.get("high"), x.get("low"))
            for x in audit(live_cjk)),
        str(audit(live_cjk))[:140])
    healed_cjk = dict(live_cjk, **restate(live_cjk, f))
    leg("L11d restate rewrites the sentence from the same probe", "4.6 GB free / 16 GB",
        healed_cjk["GPU空闲VRAM"])
    leg("L11e the healed localised face audits clean", [], audit(healed_cjk))
    leg("L11f an unreadable sentence is still reported, not ignored", True,
        any(x["family"] == "unowned"
            for x in audit(dict(f, **{"GPU空闲VRAM": "lots"}))))
    leg("L11g a stray number in another unit is not absorbed", False,
        bool(_prose_free_total("8.6 GB free / 16 core")))

    # L6 failed probe writes nothing (rc 2, heartbeat bytes untouched)
    import tempfile
    tmp = tempfile.mkdtemp(prefix="gpuface_st_")
    os.makedirs(os.path.join(tmp, "fleet", "machines"))
    with io.open(os.path.join(tmp, "fleet", "machine.json"), "w",
                 encoding="utf-8") as fh:
        json.dump({"machine_id": "bm-z"}, fh)
    hp = os.path.join(tmp, "fleet", "machines", "bm-z.json")
    with io.open(hp, "w", encoding="utf-8") as fh:
        json.dump({"machine_id": "bm-z", "gpu_util_pct": 0,
                   "heartbeat_epoch_utc": 1792000000,
                   "clock_read": "2026-10-26T08:00:00+08:00",
                   "ts": "2026-10-26T08:00:00+08:00"}, fh)
    before = io.open(hp, "rb").read()
    shim = os.path.join(tmp, "smi_fail.cmd")
    with io.open(shim, "w", encoding="ascii", newline="\r\n") as fh:
        fh.write("@echo off\r\nexit /b 9\r\n")
    rc = cmd_apply(tmp, shim)
    after = io.open(hp, "rb").read()
    leg("L6 failed probe -> rc2 and heartbeat untouched", (2, True), (rc, before == after))

    # L9 r1169: a RAM spelling is never a GPU key (the frozen list let MB through)
    leg("L9a system RAM keys are not GPU-memory keys", (False, False, False),
        (gpu_mem_key("free_ram_mb"), gpu_mem_key("ram_free_mb"),
         gpu_mem_key("total_ram_gb")))
    leg("L9b vram keys still are GPU-memory keys", (True, True, True),
        (gpu_mem_key("vram_free_gb"), gpu_mem_key("free_vram_gb"),
         gpu_mem_key("gpu_free_vram_gb")))
    # L9c the GB spellings must be OWNED and unit-scaled, else they silently age
    _f9 = fields_from({"util_pct": 50.0, "used_mib": 4096, "total_mib": 16384},
                      "2026-10-27T07:00:00+08:00")
    leg("L9c free_vram_gb / vram_free_gb are written and scaled",
        (True, 12.0, 12.0),
        ("free_vram_gb" in FREE_KEYS and "vram_free_gb" in FREE_KEYS,
         _f9.get("free_vram_gb"), _f9.get("vram_free_gb")))
    leg("L9d a heartbeat carrying the GB spells audits clean",
        [], [x["family"] for x in audit(dict(_f9, free_ram_mb=8000,
                                             ram_free_mb=8000))])

    # L10 r1413: the commit gate must separate a shipped inconsistent face from a
    # clean one -- and it judges the bytes it is given, so a worktree clean copy
    # cannot launder a bad staged blob.
    _clean = json.dumps(dict(_f9, gpu_face_ts="2026-11-08T02:20:00+08:00")).encode("utf-8")
    _bad = json.dumps(dict(_f9, gpu_free_vram_gb=13.9,
                           gpu_face_ts="2026-11-08T02:20:00+08:00")).encode("utf-8")
    leg("L10a staged gate passes a self-consistent heartbeat",
        [], judge_staged_faces([("fleet/machines/bm-c.json", _clean)]))
    leg("L10b staged gate blocks the r1412 face (13.9 beside 14.2)",
        True, any(x.get("findings") for x in
                  judge_staged_faces([("fleet/machines/bm-c.json", _bad)])))
    leg("L10c staged gate blocks an unreadable heartbeat",
        True, any(x.get("error") for x in
                  judge_staged_faces([("fleet/machines/x.json", b"{not json")])))
    # the gate must not be satisfiable by a non-object JSON face
    leg("L10d staged gate blocks a non-object face",
        True, judge_staged_faces([("fleet/machines/x.json", b"[1,2]")])[0]["error"]
        == "heartbeat is not an object")

    # L12 r2465: apply() paid one probe and heartbeat_write paid a second, so a busy
    #      GPU shipped a face holding two "fresh" readings (free=12909 beside
    #      free=3501). The pre-commit claw then blocked every round, and the round
    #      that shipped it bypassed the claw. One write must state one reading.
    t2 = os.path.join(tmp, "L12")
    os.makedirs(t2)
    os.makedirs(os.path.join(t2, "fleet", "machines"))
    with io.open(os.path.join(t2, "fleet", "machine.json"), "w",
                 encoding="utf-8") as fh:
        json.dump({"machine_id": "bm-y"}, fh)
    hp2 = os.path.join(t2, "fleet", "machines", "bm-y.json")
    with io.open(hp2, "w", encoding="utf-8") as fh:
        json.dump({"machine_id": "bm-y", "gpu_mem_free_mib": 3501,
                   "gpu_free_mib": 3501, "gpu_used_mib": 12883,
                   "gpu_mem_total_mib": 16384,
                   "heartbeat_epoch_utc": 1792000000,
                   "clock_read": "2026-12-04T15:00:00+08:00",
                   "ts": "2026-12-04T15:00:00+08:00"}, fh)
    _calls = {"n": 0}

    def _once(smi=None):
        _calls["n"] += 1
        if _calls["n"] > 1:
            raise AssertionError("apply probed twice in one write")
        return {"util_pct": 31.0, "used_mib": 3475, "total_mib": 16384}

    _real_probe = globals()["probe_live"]
    globals()["probe_live"] = _once
    try:
        rc12 = cmd_apply(t2)
    finally:
        globals()["probe_live"] = _real_probe
    face12 = json.load(io.open(hp2, encoding="utf-8"))
    leg("L12 apply() spends ONE probe (face self-consistent, no drift)",
        True, rc12 == 0 and audit(face12) == [] and _calls["n"] == 1,
        "rc=%s probes=%s audit=%s" % (rc12, _calls["n"], audit(face12) or "none"))

    ok = sum(1 for _, p in legs if p)
    print("\nselftest %d/%d %s" % (ok, len(legs), "PASS" if ok == len(legs) else "FAIL"))
    return 0 if ok == len(legs) else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd in ("selftest", "--selftest"):
        return selftest()
    if cmd == "probe":
        try:
            return cmd_probe()
        except Exception as ex:
            print(json.dumps({"error": str(ex)}))
            return 2
    if cmd == "audit":
        return cmd_audit()
    if cmd == "apply":
        return cmd_apply()
    if cmd == "staged":
        return cmd_staged()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))