# -*- coding: utf-8 -*-
"""heartbeat_write.py -- canonical heartbeat face writer (merge-only).

WHY (r1110 root cure, defect class live-fired by r1109 closeout):
  fleet/machines/<id>.json is the face of record for order receipts --
  Tools/orders_ack_scan.py reads ONLY the heartbeat orders_ack list. A closeout
  that rebuilds the heartbeat dict from scratch instead of merging silently
  deletes that list, and the next round reads a full board of already-consumed
  orders as P0 dispatch debt (r1052 family, second face: first the state/heart
  append asymmetry, now whole-file replace).

LAW this tool enforces:
  1. MERGE-ONLY: unknown existing keys are preserved; nothing is ever deleted by
     the writer. A caller can only set fields.
  2. ACK FACE INTEGRITY: if the state face holds order acks that the heartbeat
     does not, the heartbeat is repaired from the state face in the same write,
     and a write that would SHRINK the heartbeat ack set relative to the state
     face is refused (rc 3).
  3. INVARIANTS (smoke F7 family): heartbeat_epoch_utc must be int, clock_read
     and ts must be ISO-8601 with a 'T' separator, round/round_no ints.
  4. Post-write re-read assertion (r504 law): the caller's fields are present
     and the ack face is a superset of the state face after the write.

CLI:
  python Tools/heartbeat_write.py apply --fields <path-to-json-dict>
  python Tools/heartbeat_write.py heal            # ack face + mirrors from state
  python Tools/heartbeat_write.py selftest
Exit: 0 ok, 2 mechanism fault, 3 invariant/refusal.
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# every GPU spelling the fleet face has ever used (see Tools/gpu_face.py); a caller
# may not supply these -- they are replaced by one probe (r1284)
GPU_KEY_RE = re.compile(r"^gpu.*(free|used|idle|mem|vram|util)")

# mirrors kept identical on both faces (state -> heartbeat direction)
MIRROR_KEYS = (
    "orders_ack_last",
    "last_orders_sha",
    "last_decisions_sha",
    "last_orders_ts",
    "last_decisions_ts",
    "last_orders_seen",
    "last_decisions_seen",
)


# Pinned health vocabulary (D-20261028-02 item 1). A row that carries only
# cpu_cores/ram_free_pct leaves the health face's four pinned readings null, so
# `fleet: live machine-health rows carry every pinned field` reads the machine as
# UNKNOWN forever (r2418: bm-c's row was skeleton while its heartbeat held a
# perfectly good probe under other spellings).
CANON_READINGS = ("cpu_pct", "free_ram_gb", "gpu_util_pct", "gpu_free_gb")


def canonical_readings():
    """The pinned spellings, from the modules that already own each quantity.

    Two probes for the same number is how faces disagree (r2309/r2418): CPU/RAM come
    from mem_cpu_face and GPU from gpu_face, never from a third sampler here.
    """
    out = {}
    try:
        import mem_cpu_face as _mfc
        _f = _mfc.fields_from(_mfc.probe())
        for _k, _aliases in (("cpu_pct", ("cpu_pct", "cpu_util_pct", "cpu_total_pct")),
                             ("free_ram_gb", ("free_ram_gb", "ram_free_gb"))):
            for _a in _aliases:
                if _f.get(_a) is not None:
                    out[_k] = _f[_a]
                    break
    except Exception:
        pass
    try:
        gf = _gpu_face_mod()
        _g = gf.fields_from(gf.probe_live(), gf._stamp())
        for _k in ("gpu_util_pct", "gpu_free_gb"):
            if _g.get(_k) is not None:
                out[_k] = _g[_k]
    except Exception:
        pass
    return out


def _paths(project):
    with io.open(os.path.join(project, "fleet", "machine.json"),
                 encoding="utf-8-sig") as fh:
        mid = json.load(fh)["machine_id"]
    hb = os.path.join(project, "fleet", "machines", mid + ".json")
    if mid == "bm-b":
        st = os.path.join(project, "state.json")
    else:
        st = os.path.join(project, "state-%s.json" % mid)
    return mid, st, hb


def _load(path):
    with io.open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _dump_atomic(path, obj):
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)


def _iso_t(ts):
    return isinstance(ts, str) and "T" in ts and len(ts) >= 19


def _gpu_face_mod():
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    from Tools import gpu_face
    return gpu_face


def _mem_face_mod():
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    from Tools import mem_cpu_face
    return mem_cpu_face


def _nested_is_gpu(block, gf):
    """One-level dict whose sub-keys spell GPU memory or utilisation (r1381)."""
    for sk in block:
        low = str(sk).lower()
        if gf.gpu_mem_family("gpu_%s" % low)[0] or low.startswith(("util", "load")):
            return True
    return False


def _owned_nested(block, gf, probe):
    """Restate a one-level GPU block from the SAME probe (r1381).

    The flat chokepoint keys on a `gpu...` spelling, so {"gpu": {"free_gb": ...,
    "total_gb": ..., "util": ...}} walked straight through with the caller's own
    sample; merge-only then kept it forever. Live evidence: bm-c's heartbeat
    carried gpu.free_gb 14.4 beside gpu_free_vram_gb 14.3 (102.4 MiB of spread
    between two keys that both look authoritative) and smoke's
    `fleet: GPU face self-consistent on heartbeat` went red with gpu_face_ts
    freshly stamped -- the writer had run, it just never owned the block.
    Sub-keys the probe cannot state are preserved unchanged.
    """
    out = {}
    for sk, sv in block.items():
        low = str(sk).lower()
        fam, unit = gf.gpu_mem_family("gpu_%s" % low)
        if fam == "free":
            v = probe["total_mib"] - probe["used_mib"]
        elif fam == "used":
            v = probe["used_mib"]
        elif fam == "total":
            v = probe["total_mib"]
        else:
            fam = None
        if fam:
            out[sk] = round(v / 1024.0, 1) if unit == "gb" else v
        elif low.startswith(("util", "load")):
            out[sk] = probe["util_pct"]
        else:
            out[sk] = sv
    return out


def _is_gpu_scalar(k, gf):
    """Does this key spell a GPU number, with or without a `gpu` prefix?

    r1388: GPU_KEY_RE keys on a leading `gpu`, so `vram_free_gb` -- a spelling the
    fleet face already carries -- walked past the chokepoint. A closeout that wrote
    only that one alias set it to its own sample (13.74 GB) while every other alias
    stayed at the last probe's (7.1 GB) and smoke's consistency leg went red with a
    fresh gpu_face_ts. gpu_face.gpu_mem_key already answers this question (r1299);
    asking it in two places is how the copies drift (E289), so the local regex is
    kept only for the text face (gpu_face/gpu_note/gpu_util_pct).
    """
    try:
        if gf.gpu_mem_key(k):
            return True
    except Exception:
        pass
    return bool(GPU_KEY_RE.match(k))


def gpu_chokepoint(fields, verdict, force=False, probe=None):
    """Replace every caller-supplied GPU spelling with one probe's whole face.

    WHY (r1284): the heartbeat is merge-only, so a per-round closeout script that
    hand-wrote nine aliases at its own sample left two other aliases at an older
    one -- the face then read free=15065 beside free=15252 MiB and smoke went red
    on `fleet: GPU face self-consistent`. Tools/gpu_face.apply already owns the
    face, but only an S6 leg calls it, so any ad-hoc writer could half-own it
    again. This is the chokepoint: GPU numbers are not a caller's to set.
    A failed probe drops them (warning) rather than inventing a number.
    """
    gf = _gpu_face_mod()
    caller_probe = probe
    gpu_keys = [k for k in (fields or {}) if _is_gpu_scalar(k, gf)]
    nested_keys = [k for k, val in (fields or {}).items()
                   if isinstance(val, dict) and val
                   and not _is_gpu_scalar(k, gf)
                   and _nested_is_gpu(val, gf)]
    if not gpu_keys and not nested_keys and not force:
        return fields
    kept = {k: val for k, val in fields.items()
            if not _is_gpu_scalar(k, gf) and k not in nested_keys}
    try:
        gf = _gpu_face_mod()
        probe = probe if probe is not None else gf.probe_live()
    except Exception as ex:
        dropped = gpu_keys + nested_keys
        verdict["warnings"].append(
            "gpu probe failed, %d caller GPU key(s) dropped: %s"
            % (len(dropped), str(ex)[:120]))
        verdict["gpu_dropped"] = dropped
        return kept
    kept.update(gf.fields_from(probe, gf._stamp()))
    # r1909: a GPU reading written as a sentence (bm-c's "GPU空闲VRAM": "8.6 GB free /
    # 16 GB") must not be dropped -- the face is merge-only, so dropping it leaves the
    # old sentence standing beside a fresh probe (r1185's residue). Restate it from the
    # same probe when the shape is readable; keep an unreadable one as the caller sent
    # it, where audit reports it instead of the write pretending it does not exist.
    for k, val in (fields or {}).items():
        if k in kept or not _is_gpu_scalar(k, gf):
            continue
        if gf._prose_free_total(val) is not None:
            kept[k] = gf._rewrite_prose(val, probe["total_mib"] - probe["used_mib"],
                                        probe["total_mib"])
        else:
            kept[k] = val
    for k in nested_keys:
        kept[k] = _owned_nested(fields[k], gf, probe)
    verdict["gpu_probe"] = probe
    # r2465: a call that already probed (gpu_face.apply) passes its reading in, so
    # one write states one GPU reading. Two probes per write is how the same face
    # came to hold free=12909 beside free=3501 while both were "fresh".
    verdict["gpu_probe_source"] = "caller" if caller_probe is not None else "probe"
    verdict["gpu_replaced"] = gpu_keys
    if nested_keys:
        verdict["gpu_nested_restated"] = nested_keys
    return kept


def write(project, fields, state_path=None, heart_path=None, heal=True,
          gpu_probe=None):
    """Merge `fields` into the heartbeat. Returns (verdict, rc)."""
    v = {"tool": "heartbeat_write", "applied": [], "healed": [],
         "mirrors_synced": {}, "warnings": []}
    mid, st_def, hb_def = _paths(project)
    st_path = state_path or st_def
    hb_path = heart_path or hb_def
    v["machine_id"] = mid
    if not os.path.exists(hb_path):
        return dict(v, error="heartbeat face missing: %s" % hb_path), 2
    try:
        hb = _load(hb_path)
    except Exception as ex:
        return dict(v, error="heartbeat unreadable: %s" % ex), 2
    if not isinstance(hb, dict):
        return dict(v, error="heartbeat is not an object"), 3
    state = {}
    if os.path.exists(st_path):
        try:
            state = _load(st_path)
        except Exception as ex:
            return dict(v, error="state unreadable: %s" % ex), 2

    prev_ack = hb.get("orders_ack")
    prev_ack = list(prev_ack) if isinstance(prev_ack, list) else []
    st_ack = state.get("orders_ack")
    st_ack = list(st_ack) if isinstance(st_ack, list) else []
    v["ack_before"] = len(prev_ack)
    v["state_ack_count"] = len(st_ack)

    # (2) ack face integrity: repair from state, never shrink below state
    heart_ack = list(prev_ack)
    for a in st_ack:
        if a not in heart_ack:
            heart_ack.append(a)
            v["healed"].append(a)
    missing_from_heart = [a for a in heart_ack if a not in st_ack]
    if missing_from_heart:
        v["warnings"].append(
            "heartbeat carries %d ack(s) absent from state (kept, not deleted)"
            % len(missing_from_heart))
    stale = [a for a in st_ack if a not in heart_ack]
    if stale:
        return dict(v, error="refused: write would shrink ack face (%d missing)"
                    % len(stale)), 3
    hb["orders_ack"] = heart_ack
    if heart_ack:
        hb.setdefault("orders_ack_last", heart_ack[-1])
    if isinstance(state.get("orders_ack_last"), str):
        if hb.get("orders_ack_last") != state["orders_ack_last"]:
            hb["orders_ack_last"] = state["orders_ack_last"]

    # mirrors state -> heartbeat
    if heal:
        for k in MIRROR_KEYS:
            if k in state and hb.get(k) != state[k]:
                v["mirrors_synced"][k] = hb.get(k)
                hb[k] = state[k]

    # (1) merge caller fields (never delete)
    # A face that ALREADY disagrees is repaired even when this caller never mentions
    # the GPU: otherwise the only writer that can heal it is one that happens to
    # carry a GPU key, and merge-only keeps the disagreement forever (r1388).
    try:
        gpu_force = bool(_gpu_face_mod().audit(hb))
    except Exception as ex:
        gpu_force = False
        v["warnings"].append("gpu audit skipped: %s" % str(ex)[:120])
    fields = gpu_chokepoint(fields, v, force=gpu_force, probe=gpu_probe)
    for k, val in (fields or {}).items():
        if hb.get(k) != val:
            hb[k] = val
            v["applied"].append(k)

    # (1a) pinned health vocabulary (D-20261028-02 item 1, r2418): fill the
    #      canonical readings the caller did not supply. Merge-only never deletes,
    #      and a row that omits these reads as UNKNOWN on the health face -- the
    #      omission is the defect, so probing here is the birth-station fix.
    #      A caller-supplied value always wins; only None/missing gets a probe.
    if heal:
        try:
            probed = canonical_readings()
        except Exception as ex:
            probed = {}
            v["warnings"].append("probe skipped: %s" % str(ex)[:120])
        for k in ("cpu_pct", "free_ram_gb"):
            if hb.get(k) is None and isinstance(probed, dict) and probed.get(k) is not None:
                hb[k] = probed[k]
                v["applied"].append(k + " (probe)")
        # GPU: write the WHOLE alias family in one shot. Filling only the pinned two
        # leaves the face auditable-but-partial, so the next write's chokepoint pays
        # a probe to expand the family -- that asymmetry is what made two identical
        # writes differ (r2418 selftest L6).
        if hb.get("gpu_util_pct") is None or hb.get("gpu_free_gb") is None:
            try:
                gf = _gpu_face_mod()
                # r2465: reuse the write's own reading when the caller brought one.
                fam = (gf.fields_from(gpu_probe, gf._stamp())
                       if gpu_probe is not None
                       else gf.fields_from(gf.probe_live(), gf._stamp()))
            except Exception as ex:
                fam = {}
                v["warnings"].append("gpu fill skipped: %s" % str(ex)[:120])
            for k, val in fam.items():
                if hb.get(k) is None:
                    hb[k] = val
                    v["applied"].append(k + " (probe)")
            # A face that already carried an alias under another spelling keeps its
            # old number unless it is restated from the same probe -- that 606 MiB
            # spread is what the pre-commit claw caught (r2418).
            if fam:
                try:
                    for k, val in (gf.restate(hb, fam) or {}).items():
                        if hb.get(k) != val:
                            hb[k] = val
                            v["applied"].append(k + " (restated)")
                except Exception as ex:
                    v["warnings"].append("gpu restate skipped: %s" % str(ex)[:120])

    # (1b) restate every GPU-memory spelling the face ALREADY carries from the
    #      same probe (r1388). Merge-only never deletes, so an alias the caller did
    #      not mention keeps the number it was written with -- that is how bm-c's
    #      face came to hold free=13.74 GB beside free=7.1 GB with a fresh
    #      gpu_face_ts. Restating is not deleting: the keys stay, only their value
    #      moves to the probe the same write used. gpu_face.apply does this for the
    #      chain; doing it here means an ad-hoc closeout gets it too.
    if v.get("gpu_probe") and isinstance(fields, dict) \
            and "gpu_mem_total_mib" in fields:
        try:
            gf = _gpu_face_mod()
            restated = gf.restate(hb, fields)
            moved = []
            for k, val in restated.items():
                if hb.get(k) != val:
                    hb[k] = val
                    moved.append(k)
            if moved:
                v["gpu_restated"] = moved
        except Exception as ex:
            v["warnings"].append("gpu restate skipped: %s" % str(ex)[:120])

    # (1c) restate every CPU/RAM spelling the face ALREADY carries from one probe
    #      (r2309; the same reasoning as the GPU restate above, r1388). Merge-only never
    #      deletes, so on 2026-11-30 bm-c published RAM free five ways -- free_ram_mb
    #      3639 beside ram_free_mb 29252, a 25.6 GB spread: the same machine read as
    #      "RAM critical" or "RAM idle" depending on which alias the reader knew. Keys
    #      the face does not already carry are not invented. The probe is only paid for
    #      when the face already disagrees, so the steady state costs one comparison.
    try:
        import mem_cpu_face as _mf
        _mem_bad = _mf.audit(hb)
        if _mem_bad:
            _moved = []
            for _k, _val in _mf.fields_from(_mf.probe()).items():
                if _k in hb and hb[_k] != _val:
                    hb[_k] = _val
                    if isinstance(fields, dict) and _k in fields:
                        # the restate owns this key; keeping the caller's stale copy
                        # would fail the (4) assertion below on a write that succeeded
                        # (r2374: 99.0 in, 18.1 on disk, rc3 out)
                        fields[_k] = _val
                    _moved.append(_k)
            if _moved:
                v["mem_cpu_restated"] = _moved
    except Exception as ex:
        v["warnings"].append("mem/cpu restate skipped: %s" % str(ex)[:120])

    # (3) invariants
    if not isinstance(hb.get("heartbeat_epoch_utc"), int):
        return dict(v, error="heartbeat_epoch_utc must be JSON int (R170/R178)"), 3
    for k in ("clock_read", "ts"):
        if k in hb and not _iso_t(hb[k]):
            return dict(v, error="%s must be ISO-8601 with 'T'" % k), 3
    for k in ("round", "round_no"):
        if k in hb and not isinstance(hb[k], int):
            return dict(v, error="%s must be int" % k), 3
    if hb.get("machine_id") not in (None, mid):
        return dict(v, error="machine_id mismatch: %r != %r"
                    % (hb.get("machine_id"), mid)), 3
    hb.setdefault("machine_id", mid)

    _dump_atomic(hb_path, hb)

    # (4) post-write re-read assertions
    try:
        h2 = _load(hb_path)
        for k in (fields or {}):
            assert h2.get(k) == fields[k], "field not persisted: %s" % k
        ack2 = h2.get("orders_ack")
        assert isinstance(ack2, list), "ack face not a list post-write"
        assert not [a for a in st_ack if a not in ack2], "ack face shrank"
        assert isinstance(h2.get("heartbeat_epoch_utc"), int)
    except AssertionError as ex:
        return dict(v, error="post-write assertion failed: %s" % ex), 3
    v["ack_after"] = len(h2["orders_ack"])
    return v, 0


def cmd_apply(project, fields_path):
    with io.open(fields_path, encoding="utf-8-sig") as fh:
        fields = json.load(fh)
    v, rc = write(project, fields)
    print(json.dumps(v, ensure_ascii=False))
    return rc


def cmd_heal(project):
    v, rc = write(project, {})
    print(json.dumps(v, ensure_ascii=False))
    return rc


# ------------------------------------------------------------------ selftest
def _fixture(root, state_ack, heart_ack=None, extra_heart=None,
             extra_state=None, epoch=1792000000, clock="2026-10-24T06:00:00+08:00"):
    os.makedirs(os.path.join(root, "fleet", "machines"), exist_ok=True)
    with io.open(os.path.join(root, "fleet", "machine.json"), "w",
                 encoding="utf-8") as fh:
        json.dump({"machine_id": "bm-a"}, fh)
    state = {"orders_ack": list(state_ack),
             "orders_ack_last": state_ack[-1] if state_ack else None,
             "last_orders_sha": "aa11"}
    state.update(extra_state or {})
    with io.open(os.path.join(root, "state-bm-a.json"), "w",
                 encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1)
    heart = {"machine_id": "bm-a", "ts": clock, "clock_read": clock,
             "heartbeat_epoch_utc": epoch, "round": 1, "round_no": 2,
             "status": "green", "verdict": "green"}
    if heart_ack is not None:
        heart["orders_ack"] = list(heart_ack)
    heart.update(extra_heart or {})
    hp = os.path.join(root, "fleet", "machines", "bm-a.json")
    with io.open(hp, "w", encoding="utf-8") as fh:
        json.dump(heart, fh, ensure_ascii=False, indent=1)
    return hp


def selftest():
    legs = []

    def leg(name, want, got, extra=""):
        legs.append((name, want == got))
        print("%-70s %s %s" % (name, "PASS" if want == got else "FAIL", extra))

    tmp = tempfile.mkdtemp(prefix="hbw_st_")
    A = ["O-1.md", "O-2.md"]

    # L1 r1109 regression: heartbeat with NO orders_ack key is repaired from state
    t = os.path.join(tmp, "L1")
    hp = _fixture(t, A, heart_ack=None)
    v, rc = write(t, {"round": 1110})
    h = _load(hp)
    leg("L1 whole-file-replace regression heals ack from state", True,
        rc == 0 and h["orders_ack"] == A)

    # L2 merge preserves unknown caller-unrelated keys
    t = os.path.join(tmp, "L2")
    hp = _fixture(t, A, heart_ack=A, extra_heart={"custom_key": 7})
    v, rc = write(t, {"did": "x"})
    h = _load(hp)
    leg("L2 unknown keys preserved (merge-only)", True,
        rc == 0 and h.get("custom_key") == 7 and h.get("did") == "x")

    # L3 epoch str refused
    t = os.path.join(tmp, "L3")
    hp = _fixture(t, A, heart_ack=A, epoch="1792000000")
    v, rc = write(t, {"did": "y"})
    leg("L3 epoch str refused rc3", 3, rc, v.get("error", "")[:40])

    # L4 ack shrink refused (heartbeat lacks an ack while state has it: repaired
    #    first, so use a heartbeat that would be REBUILT smaller by the caller)
    t = os.path.join(tmp, "L4")
    hp = _fixture(t, A, heart_ack=A[:1])
    v, rc = write(t, {"did": "z"})
    h = _load(hp)
    leg("L4 partial heartbeat ack face repaired, not shrunk", True,
        rc == 0 and h["orders_ack"] == A)

    # L5 clock_read without T refused
    t = os.path.join(tmp, "L5")
    _fixture(t, A, heart_ack=A)
    v, rc = write(t, {"clock_read": "2026-10-24 06:00:00"})
    leg("L5 clock_read without 'T' refused rc3", 3, rc)

    # L6 idempotent: second identical write changes nothing. r2418: the write now
    #    fills the pinned readings, so the probe must be held fixed for the two
    #    calls to be comparable -- a live sample differs between calls by nature,
    #    and comparing two samples would test the machine, not the writer.
    t = os.path.join(tmp, "L6")
    hp = _fixture(t, A, heart_ack=A)
    mf6 = __import__("importlib").import_module("mem_cpu_face")
    gf6 = _gpu_face_mod()
    real_m6, real_g6, real_s6 = mf6.probe, gf6.probe_live, gf6._stamp
    mf6.probe = lambda: {"cpu_load_pct": 12.0, "ram_free_mb": 18903.0,
                         "ram_total_mb": 57344.0}
    gf6.probe_live = lambda: {"util_pct": 3.0, "used_mib": 12000, "total_mib": 16384}
    gf6._stamp = lambda: "2026-12-03T00:00:00+08:00"
    try:
        write(t, {"round": 1110, "did": "q"})
        b1 = io.open(hp, "rb").read()
        write(t, {"round": 1110, "did": "q"})
        b2 = io.open(hp, "rb").read()
    finally:
        mf6.probe, gf6.probe_live, gf6._stamp = real_m6, real_g6, real_s6
    leg("L6 idempotent repeat write (byte identical)", True, b1 == b2)

    # L7 orders_ack_last mirrored from state
    t = os.path.join(tmp, "L7")
    hp = _fixture(t, A, heart_ack=A, extra_heart={"orders_ack_last": "O-0.md"})
    write(t, {"did": "m"})
    leg("L7 orders_ack_last mirror synced from state", True,
        _load(hp)["orders_ack_last"] == A[-1])

    # L8 mirror key (last_orders_sha) synced from state
    t = os.path.join(tmp, "L8")
    hp = _fixture(t, A, heart_ack=A)
    write(t, {"did": "n"})
    leg("L8 last_orders_sha mirror synced from state", "aa11",
        _load(hp).get("last_orders_sha"))

    # L9 heartbeat-only acks are kept, never deleted
    t = os.path.join(tmp, "L9")
    hp = _fixture(t, A, heart_ack=A + ["O-9.md"])
    write(t, {"did": "k"})
    leg("L9 heartbeat-only ack kept (no silent delete)", True,
        "O-9.md" in _load(hp)["orders_ack"])

    # L10 missing heartbeat face -> rc2
    t = os.path.join(tmp, "L10")
    _fixture(t, A, heart_ack=A)
    os.remove(os.path.join(t, "fleet", "machines", "bm-a.json"))
    v, rc = write(t, {"did": "w"})
    leg("L10 missing heartbeat face rc2", 2, rc)

    # L11 r1284: a caller's partial GPU face is replaced by one probe, so the face
    #     stays self-consistent (the defect: 9 keys at one sample, 2 at another)
    t = os.path.join(tmp, "L11")
    hp = _fixture(t, A, heart_ack=A,
                  extra_heart={"gpu_free_mem_mib": 15252, "gpu_idle_mib": 15252,
                               "gpu_mem_total_mib": 16384})
    gf = _gpu_face_mod()
    real = gf.probe_live
    gf.probe_live = lambda smi=None: {"util_pct": 0.0, "used_mib": 1125,
                                      "total_mib": 16384}
    try:
        v, rc = write(t, {"did": "g", "gpu_free_mib": 15065,
                          "gpu_free_mb": 15065, "gpu_used_mib": 1319})
    finally:
        gf.probe_live = real
    h = _load(hp)
    leg("L11 caller GPU spellings replaced by one probe (face consistent)", True,
        rc == 0 and gf.audit(h) == [] and h.get("gpu_free_mib") == 15259
        and h.get("gpu_used_mib") == 1125,
        "audit=%s free=%s" % (gf.audit(h) or "none", h.get("gpu_free_mib")))

    # L12 a failed probe drops the caller's GPU keys instead of inventing a face
    t = os.path.join(tmp, "L12")
    hp = _fixture(t, A, heart_ack=A,
                  extra_heart={"gpu_free_mib": 15259, "gpu_used_mib": 1125,
                               "gpu_mem_total_mib": 16384})
    real = gf.probe_live
    gf.probe_live = lambda smi=None: (_ for _ in ()).throw(RuntimeError("no smi"))
    try:
        v, rc = write(t, {"did": "f", "gpu_free_mib": 1, "gpu_used_mib": 1})
    finally:
        gf.probe_live = real
    h = _load(hp)
    leg("L12 failed probe: GPU keys dropped, rest written", True,
        rc == 0 and h.get("did") == "f" and h.get("gpu_free_mib") == 15259
        and bool(v.get("gpu_dropped")), "dropped=%s" % (v.get("gpu_dropped"),))

    # L13 r1381: a caller-supplied NESTED GPU block is restated from the same
    #     probe. The flat regex could not see {"gpu": {"free_gb": ...}}: it went
    #     through with the caller's number, merge-only kept it, and the live
    #     face audited 102.4 MiB of spread with a fresh gpu_face_ts.
    t = os.path.join(tmp, "L13")
    hp = _fixture(t, A, heart_ack=A,
                  extra_heart={"gpu": {"free_gb": 14.4, "total_gb": 16.0,
                                       "util": 3, "vendor": "nvidia"}})
    real = gf.probe_live
    gf.probe_live = lambda smi=None: {"util_pct": 0.0, "used_mib": 1125,
                                      "total_mib": 16384}
    try:
        v, rc = write(t, {"did": "h",
                          "gpu": {"free_gb": 15.0, "total_gb": 16.0,
                                  "util": 9, "vendor": "nvidia"}})
    finally:
        gf.probe_live = real
    h = _load(hp)
    g = h.get("gpu") or {}
    leg("L13 nested GPU block restated from the probe (not the caller)", True,
        rc == 0 and gf.audit(h) == [] and g.get("free_gb") == 14.9
        and g.get("util") == 0 and g.get("vendor") == "nvidia",
        "audit=%s gpu=%s restated=%s" % (gf.audit(h) or "none", g,
                                         v.get("gpu_nested_restated")))

    # L14 a failed probe drops the caller's nested block too (old face survives)
    t = os.path.join(tmp, "L14")
    hp = _fixture(t, A, heart_ack=A,
                  extra_heart={"gpu": {"free_gb": 14.4, "total_gb": 16.0,
                                       "util": 3}})
    gf.probe_live = lambda smi=None: (_ for _ in ()).throw(RuntimeError("no smi"))
    try:
        v, rc = write(t, {"did": "i",
                          "gpu": {"free_gb": 1.0, "total_gb": 16.0, "util": 99}})
    finally:
        gf.probe_live = real
    h = _load(hp)
    leg("L14 failed probe: nested GPU block dropped, old face kept", True,
        rc == 0 and h.get("did") == "i"
        and (h.get("gpu") or {}).get("free_gb") == 14.4
        and "gpu" in (v.get("gpu_dropped") or []),
        "dropped=%s" % (v.get("gpu_dropped"),))

    # L15 r1388: a GPU spelling WITHOUT the `gpu` prefix is still a GPU number.
    #     The prefix regex let `vram_free_gb` through, so a closeout wrote its own
    #     sample into one alias while the others kept the last probe's -- live face
    #     read free=13.74 GB beside free=7.1 GB and the consistency leg went red.
    t = os.path.join(tmp, "L15")
    hp = _fixture(t, A, heart_ack=A,
                  extra_heart={"vram_free_gb": 14.4, "gpu_free_mib": 15259,
                               "gpu_used_mib": 1125, "gpu_mem_total_mib": 16384})
    real = gf.probe_live
    gf.probe_live = lambda smi=None: {"util_pct": 0.0, "used_mib": 1125,
                                      "total_mib": 16384}
    try:
        v, rc = write(t, {"did": "j", "vram_free_gb": 15.0})
    finally:
        gf.probe_live = real
    h = _load(hp)
    leg("L15 prefix-less GPU spelling is owned by the probe (face consistent)",
        True,
        rc == 0 and gf.audit(h) == [] and h.get("vram_free_gb") == 14.9
        and "vram_free_gb" in (v.get("gpu_replaced") or []),
        "audit=%s vram_free_gb=%s" % (gf.audit(h) or "none",
                                      h.get("vram_free_gb")))

    # L16 r1388: a writer that never mentions the GPU heals a disagreeing face.
    #     Merge-only means nothing else would: only a caller carrying a GPU key
    #     could repair it, and the round that broke it may be the last one to run.
    t = os.path.join(tmp, "L16")
    hp = _fixture(t, A, heart_ack=A,
                  extra_heart={"vram_free_gb": 13.74, "gpu_free_mib": 15259,
                               "gpu_used_mib": 1125, "gpu_mem_total_mib": 16384})
    gf.probe_live = lambda smi=None: {"util_pct": 0.0, "used_mib": 1125,
                                      "total_mib": 16384}
    try:
        v, rc = write(t, {"did": "k"})
    finally:
        gf.probe_live = real
    h = _load(hp)
    leg("L16 a writer with no GPU key still heals a disagreeing face", True,
        rc == 0 and h.get("did") == "k" and gf.audit(h) == []
        and h.get("vram_free_gb") == 14.9,
        "audit=%s restated=%s" % (gf.audit(h) or "none",
                                  v.get("gpu_restated")))

    # L17 r2374: when the mem/CPU restate corrects a key the caller also supplied, the
    #     write must not be reported as a failure after it has already landed.  The
    #     defect: free_ram_gb=99.0 went in, the probe wrote 18.1 to disk, and step (4)
    #     compared the caller's stale copy -> rc3 on a successful write (bm-c closeout).
    t = os.path.join(tmp, "L17")
    hp = _fixture(t, A, heart_ack=A, extra_heart={"free_ram_gb": 5.0})
    import importlib
    try:
        mf = importlib.import_module("mem_cpu_face")   # the module write() itself imports
    except Exception:
        mf = _mem_face_mod()
    real_audit, real_probe = mf.audit, mf.probe
    mf.audit = lambda face: [{"quantity": "ram_free", "verdict": "SPREAD"}]
    mf.probe = lambda: {"ram_free_mb": 12800.0}
    try:
        v, rc = write(t, {"did": "n", "free_ram_gb": 99.0})
    finally:
        mf.audit, mf.probe = real_audit, real_probe
    h = _load(hp)
    leg("L17 restated mem alias does not fail a write that succeeded", True,
        rc == 0 and h.get("free_ram_gb") == 12.5 and "free_ram_gb" in (v.get("mem_cpu_restated") or []),
        "rc=%s free=%s err=%s" % (rc, h.get("free_ram_gb"), v.get("error")))

    # L18 a field that genuinely does not persist must still fail (the assertion is not vacuous)
    t = os.path.join(tmp, "L18")
    _fixture(t, A, heart_ack=A)
    real_dump = globals()["_dump_atomic"]
    globals()["_dump_atomic"] = lambda path, obj: None
    try:
        v, rc = write(t, {"did": "z"})
    finally:
        globals()["_dump_atomic"] = real_dump
    leg("L18 a non-persisted field still fails the write (assertion alive)", 3, rc,
        "rc=%s err=%s" % (rc, (v.get("error") or "")[:40]))

    # L19 r2418: a heartbeat that only knows legacy spellings gets the pinned
    #     health vocabulary filled from the same probes the faces already trust.
    t = os.path.join(tmp, "L19")
    hp = _fixture(t, A, heart_ack=A,
                  extra_heart={"cpu_cores": 32, "ram_free_pct": 33.3,
                               "gpu_free_vram_gb": 4.67})
    fixed = {"cpu_pct": 11.6, "free_ram_gb": 18.46,
             "gpu_util_pct": 0.0, "gpu_free_gb": 4.45}
    mf19 = importlib.import_module("mem_cpu_face")   # the module write() itself imports
    gf19 = _gpu_face_mod()
    real_mprobe, real_gprobe = mf19.probe, gf19.probe_live
    mf19.probe = lambda: {"cpu_load_pct": fixed["cpu_pct"],
                          "ram_free_mb": fixed["free_ram_gb"] * 1024.0,
                          "ram_total_mb": 57344.0}
    gf19.probe_live = lambda: {"util_pct": fixed["gpu_util_pct"], "used_mib": 12000,
                               "total_mib": 16384}
    try:
        v, rc = write(t, {"did": "p"})
    finally:
        mf19.probe, gf19.probe_live = real_mprobe, real_gprobe
    h = _load(hp)
    _alias_ok = (isinstance(h.get("gpu_free_vram_mb"), (int, float))
                 and isinstance(h.get("gpu_free_mb"), (int, float))
                 and abs(h["gpu_free_vram_mb"] - h["gpu_free_mb"]) < 1)
    leg("L19 legacy-only heartbeat gains the pinned health readings", True,
        rc == 0 and all(h.get(k) is not None for k in CANON_READINGS) and _alias_ok,
        "rc=%s got=%s alias_spread=%s" % (
            rc, {k: h.get(k) for k in CANON_READINGS},
            None if isinstance(h.get("gpu_free_vram_mb"), (int, float)) is False
            else h.get("gpu_free_vram_mb")))

    # L20 a caller-supplied reading is never overwritten by the fill
    t = os.path.join(tmp, "L20")
    hp = _fixture(t, A, heart_ack=A)
    mf20 = importlib.import_module("mem_cpu_face")
    real_m20 = mf20.probe
    mf20.probe = lambda: {"cpu_load_pct": 77.0, "ram_free_mb": 1024.0,
                          "ram_total_mb": 57344.0}
    try:
        v, rc = write(t, {"did": "q", "cpu_pct": 2.5})
    finally:
        mf20.probe = real_m20
    leg("L20 caller reading wins over the probe", 2.5, _load(hp).get("cpu_pct"))

    # L21 r2465: one write = one GPU reading. gpu_face.apply already probes, and the
    #     chokepoint probed again, so a busy GPU left two samples in one face
    #     (free=12909 beside free=3501, both carrying a fresh stamp) -- the pre-commit
    #     claw then blocked every round, and the round that shipped it had to bypass
    #     the claw. A caller that brings a reading must not be re-probed.
    t = os.path.join(tmp, "L21")
    hp = _fixture(t, A, heart_ack=A,
                  extra_heart={"gpu_mem_free_mib": 3501, "gpu_free_mib": 3501,
                               "gpu_used_mib": 12883, "gpu_mem_total_mib": 16384})
    gf21 = _gpu_face_mod()
    real_p21 = gf21.probe_live

    def _no_probe(smi=None):
        raise AssertionError("second probe in one write")

    fixed21 = {"util_pct": 31.0, "used_mib": 3475, "total_mib": 16384}
    gf21.probe_live = _no_probe
    try:
        v, rc = write(t, gf21.fields_from(fixed21, "2026-12-04T15:00:00+08:00"),
                      gpu_probe=fixed21)
    finally:
        gf21.probe_live = real_p21
    h = _load(hp)
    leg("L21 caller's single probe is not re-probed (face self-consistent)", True,
        rc == 0 and gf21.audit(h) == [] and h.get("gpu_mem_free_mib") == 12909
        and (v.get("gpu_probe_source") == "caller"),
        "rc=%s audit=%s gpu_mem_free_mib=%s src=%s" % (
            rc, gf21.audit(h) or "none", h.get("gpu_mem_free_mib"),
            v.get("gpu_probe_source")))

    # L21b the same write WITHOUT a caller reading still probes (the guard did not
    #     simply stop owning the face).
    t = os.path.join(tmp, "L21b")
    hp = _fixture(t, A, heart_ack=A,
                  extra_heart={"gpu_free_mib": 999, "gpu_used_mib": 999,
                               "gpu_mem_total_mib": 16384})
    gf21.probe_live = lambda smi=None: fixed21
    try:
        v, rc = write(t, {"did": "r", "gpu_free_mib": 1})
    finally:
        gf21.probe_live = real_p21
    h = _load(hp)
    leg("L21b no caller reading -> chokepoint probes as before", True,
        rc == 0 and h.get("gpu_free_mib") == 12909
        and (v.get("gpu_probe_source") == "probe"),
        "rc=%s free=%s src=%s" % (rc, h.get("gpu_free_mib"),
                                  v.get("gpu_probe_source")))

    # L22 asking for help is not a mechanism fault (r2561). `--help` used to fall through to
    #     the catch-all and exit 2, which reads as "the writer is broken" to any caller that
    #     probes the CLI -- the r2445 smoke_test --help trap in a second face. Unknown
    #     commands must still exit 2, so the leg pins both directions. Output is swallowed so
    #     the docstring does not flood the selftest transcript.
    with contextlib.redirect_stdout(io.StringIO()) as _buf:
        rc_h = main(["heartbeat_write.py", "--help"])
        rc_h2 = main(["heartbeat_write.py", "-h"])
        rc_bad = main(["heartbeat_write.py", "bogus"])
    leg("L22 --help exits 0 and unknown commands still exit 2",
        True,
        rc_h == 0 and rc_h2 == 0 and rc_bad == 2 and "merge-only" in _buf.getvalue(),
        "help=%s -h=%s bogus=%s doc_printed=%s"
        % (rc_h, rc_h2, rc_bad, "merge-only" in _buf.getvalue()))

    ok = sum(1 for _, p in legs if p)
    print("\nselftest %d/%d %s" % (ok, len(legs),
                                   "PASS" if ok == len(legs) else "FAIL"))
    return 0 if ok == len(legs) else 1


def main(argv):
    project = ROOT
    # r2561: asking for help is not a mechanism fault. Before this, `--help` fell through to
    # the catch-all below and exited 2 ("mechanism fault"), which is exactly the reading a
    # caller (or a round) gets when it probes a tool's CLI -- the smoke_test --help trap
    # (r2445) in a second face. Unknown commands still exit 2; only the help words are 0.
    if len(argv) >= 2 and argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    if len(argv) >= 2 and argv[1] == "selftest":
        return selftest()
    if len(argv) >= 3 and argv[1] == "apply":
        if argv[2] == "--fields" and len(argv) >= 4:
            return cmd_apply(project, argv[3])
        return 2
    if len(argv) >= 2 and argv[1] == "heal":
        return cmd_heal(project)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))