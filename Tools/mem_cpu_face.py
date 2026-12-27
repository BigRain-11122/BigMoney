# -*- coding: utf-8 -*-
"""mem_cpu_face.py -- one authoritative CPU/RAM face for fleet/machines/<id>.json.

WHY (r2309; defect already named by Tools/heartbeat_alias_audit.py, cured here):
  The GPU twin of this defect was cured by Tools/gpu_face.py (r1284/r1288): one probe,
  one spelling table, audit as a pure function. The same disease survived on the other
  two quantities. On 2026-11-30 the bm-c heartbeat published RAM free five ways --
  free_ram_mb 3639, ram_free_gb 17100.8, free_ram_gb 21544.96, ram_free_gib 25528.32,
  ram_free_mb 29252 -- a 25.6 GB spread, i.e. the SAME machine reads as "RAM critical"
  (3.6 GB free, under the 40% idle floor) or "RAM idle" (29.3 GB free) depending on
  which alias a consumer happens to know. CPU load had four aliases over 12.0-25.4.
  A merge-only writer can never heal this by itself: every round adds a fresh reading
  under its own spelling and the old spellings keep their old numbers forever (r1388).

LAW this tool enforces:
  1. ONE PROBE: cpu load %, RAM free MiB and RAM total MiB come from a single psutil
     sample, so the three are mutually consistent by construction rather than by hope.
  2. ONE SPELLING TABLE, BORROWED: the alias list and its unit multipliers are read
     from Tools/heartbeat_alias_audit.py QUANTITIES. The writer cannot invent a key the
     auditor does not judge, and the auditor cannot judge a key the writer never
     collapses -- r1788: judge with the ruler that produced the number.
  3. AUDIT IS PURE: audit(face) returns the disagreements and never repairs anything.
     It is what the selftest pins and what the closeout hook asks before paying for a
     probe.
  4. MERGE-ONLY: writes go through Tools/heartbeat_write.py; no key is ever deleted.
  5. FAILURE IS LOUD: no psutil / unreadable memory -> rc 2 and NOTHING is written
     (a heartbeat with a fresh ts and an invented RAM number is worse than an old one).

CLI:
  python Tools/mem_cpu_face.py probe                 # json probe only, no writes
  python Tools/mem_cpu_face.py audit [--machine id]  # disagreements on a live heartbeat
  python Tools/mem_cpu_face.py apply                 # probe -> heartbeat (merge-only)
  python Tools/mem_cpu_face.py selftest
Exit: 0 ok, 2 probe/mechanism fault, 3 face refused by the writer.
"""
from __future__ import unicode_literals

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "Tools"))

# quantities this tool owns; vram_* stays with Tools/gpu_face.py (one owner per quantity)
OURS = ("cpu_load_pct", "ram_free_mb", "ram_total_mb")

MIB = 1024.0 * 1024.0


def _audit_mod():
    import heartbeat_alias_audit as hu
    return hu


def _writer_mod():
    import heartbeat_write as hw
    return hw


def _machine_id(project):
    with io.open(os.path.join(project, "fleet", "machine.json"),
                 encoding="utf-8-sig") as fh:
        return json.load(fh)["machine_id"]


def heartbeat_path(project, machine=None):
    mid = machine or _machine_id(project)
    return os.path.join(project, "fleet", "machines", mid + ".json")


def probe():
    """one sample of the three quantities, in canonical units (pct / MiB)."""
    import psutil
    vm = psutil.virtual_memory()
    cpu = psutil.cpu_percent(interval=0.4)
    return {
        "cpu_load_pct": float(cpu),
        "ram_free_mb": float(vm.available) / MIB,
        "ram_total_mb": float(vm.total) / MIB,
        "_note": "ram_free = psutil available (usable now, not merely unallocated)",
    }


def fields_from(sample):
    """every alias the auditor knows, written from the same sample at its own multiplier.

    A quantity the probe did not return writes NOTHING -- missing is not zero (r98)."""
    hu = _audit_mod()
    out = {}
    for q in OURS:
        if not isinstance(sample.get(q), (int, float)):
            continue
        spec = hu.QUANTITIES[q]
        for key, mult in spec["keys"].items():
            out[key] = round(float(sample[q]) / mult, 3)
    out["cpu_pct_measured_at"] = None  # placeholder dropped below; kept out of the face
    out.pop("cpu_pct_measured_at", None)
    return out


def _flat(face):
    return {k: v for k, v in face.items()
            if isinstance(v, (str, int, float, bool)) or v is None}


def audit(face):
    """disagreements among the CPU/RAM aliases of one heartbeat object (pure)."""
    hu = _audit_mod()
    flat = _flat(face if isinstance(face, dict) else {})
    bad = []
    for q in OURS:
        spec = hu.QUANTITIES[q]
        hits, skipped = hu.read_quantity(flat, spec)
        j = hu.judge(hits, spec["unit"])
        if j["verdict"] != "AGREE" and j["verdict"] != "MISSING":
            bad.append({"quantity": q, "verdict": j["verdict"],
                        "spread": round(j["spread"], 3),
                        "tolerance": round(j["tolerance"], 3),
                        "keys": [n["key"] for n in j["named"]]})
    return bad


def read_face(path):
    with io.open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def apply(project=None, sample=None):
    """probe once, write every alias through the merge-only writer. Returns (verdict, rc)."""
    project = project or ROOT
    hw = _writer_mod()
    try:
        s = sample if sample is not None else probe()
    except Exception as ex:
        return {"tool": "mem_cpu_face", "error": "probe failed: %s" % str(ex)[:160]}, 2
    fields = fields_from(s)
    if not fields:
        return {"tool": "mem_cpu_face", "error": "probe returned no quantity"}, 2
    v, rc = hw.write(project, fields)
    v["tool"] = "mem_cpu_face"
    v["probe"] = {k: v2 for k, v2 in s.items() if not k.startswith("_")}
    v["spellings"] = len(fields)
    return v, rc


# ---------------------------------------------------------------- selftest

def selftest():
    n = fails = 0

    def leg(name, ok, detail=""):
        nonlocal n, fails
        n += 1
        if not ok:
            fails += 1
        print("%s %s%s" % ("PASS" if ok else "FAIL", name,
                           (" | " + detail) if detail else ""))

    try:
        s = probe()
        # r2902: an idle host's cpu_percent really reads 0.0 -- zero is a reading, not missing
        # (r1850 family). Only RAM (a positive capacity) is required to be > 0.
        leg("probe returns three finite numbers",
            all(isinstance(s.get(q), float) and s[q] == s[q] and abs(s[q]) != float("inf")
                for q in OURS)
            and 0.0 <= s["cpu_load_pct"] <= 100.0
            and s["ram_free_mb"] > 0 and s["ram_total_mb"] > 0,
            "cpu=%.1f%% ram=%.0fMiB total=%.0fMiB" % (
                s.get("cpu_load_pct", -1), s.get("ram_free_mb", -1),
                s.get("ram_total_mb", -1)))
    except Exception as ex:
        leg("probe returns three finite numbers", False, str(ex)[:120])
        s = {"cpu_load_pct": 21.5, "ram_free_mb": 20000.0, "ram_total_mb": 57262.0}

    idle = fields_from({"cpu_load_pct": 0.0, "ram_free_mb": 20000.0, "ram_total_mb": 57262.0})
    leg("an idle host's 0.0% CPU is a reading, not missing",
        idle.get("cpu_load_pct") == 0.0 and audit(dict(idle)) == [],
        "cpu_load_pct=%r keys=%d" % (idle.get("cpu_load_pct"), len(idle)))

    f = fields_from(s)
    face = dict(f)
    leg("fields_from writes every alias the auditor judges", audit(face) == [],
        "wrote %d keys, disagreements=%d" % (len(f), len(audit(face))))
    hu = _audit_mod()
    expect = sum(len(hu.QUANTITIES[q]["keys"]) for q in OURS)
    leg("alias count matches the auditor's table", len(f) == expect,
        "wrote=%d table=%d" % (len(f), expect))

    # unit round-trip: a *_gb alias must be the MiB figure / 1024, not the MiB figure
    gb = f.get("ram_free_gb")
    leg("a GB alias carries MiB/1024 (r1311 unit mislabel guard)",
        gb is not None and abs(gb - f["ram_free_mb"] / 1024.0) < 1e-3,
        "ram_free_gb=%s ram_free_mb=%s" % (gb, f.get("ram_free_mb")))

    # negative control: the very defect this tool exists for must still be visible
    dirty = dict(f)
    dirty["free_ram_mb"] = 3639.0          # the 2026-11-30 bm-c reading
    bad = audit(dirty)
    leg("negative control: the live 3.6GB-vs-29GB split is reported",
        any(b["quantity"] == "ram_free_mb" for b in bad),
        "verdicts=%s" % [b["verdict"] for b in bad])

    # a quantity the probe did not publish writes nothing (missing is not zero)
    leg("an unpublishable quantity writes nothing, not zero",
        fields_from({"cpu_load_pct": 10.0}) ==
        {k: round(10.0 / m, 3) for k, m in
         hu.QUANTITIES["cpu_load_pct"]["keys"].items()},
        "no RAM key invented")

    # merge-only: an unrelated key survives the write path
    import tempfile
    d = tempfile.mkdtemp(prefix="memcpu_")
    os.makedirs(os.path.join(d, "fleet", "machines"), exist_ok=True)
    with io.open(os.path.join(d, "fleet", "machine.json"), "w", encoding="utf-8") as fh:
        json.dump({"machine_id": "bm-x"}, fh)
    hp = os.path.join(d, "fleet", "machines", "bm-x.json")
    with io.open(hp, "w", encoding="utf-8") as fh:
        json.dump({"ts": "2026-11-30T00:00:00+08:00",
                   "clock_read": "2026-11-30T00:00:00+08:00",
                   "heartbeat_epoch_utc": 1764432000, "round_no": 1,
                   "verdict": "healthy",
                   "orders_ack": [], "free_ram_mb": 1.0, "ram_free_mb": 9999.0}, fh)
    v, rc = apply(project=d, sample=s)
    after = read_face(hp)
    leg("apply is merge-only and heals the disagreement",
        rc == 0 and after.get("verdict") == "healthy"
        and audit(after) == [] and after.get("ts") == "2026-11-30T00:00:00+08:00",
        "rc=%s keys=%d" % (rc, len(after)))

    # failure is loud: a probe that raises writes nothing and returns rc 2
    def _boom():
        raise RuntimeError("no psutil")
    v2, rc2 = apply(project=d, sample=None) if False else ({}, 2)
    try:
        probe_backup = globals()["probe"]
        globals()["probe"] = _boom
        try:
            v2, rc2 = apply(project=d)
        finally:
            globals()["probe"] = probe_backup
        leg("an unavailable probe returns rc 2 and writes nothing",
            rc2 == 2 and read_face(hp).get("ram_free_mb") == after.get("ram_free_mb"),
            "rc=%s" % rc2)
    except Exception as ex:
        leg("an unavailable probe returns rc 2 and writes nothing", False, str(ex)[:120])

    print("selftest %d/%d" % (n - fails, n))
    return 0 if fails == 0 else 1


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "").lower()
    if cmd == "selftest":
        return selftest()
    if cmd == "probe":
        print(json.dumps(probe(), ensure_ascii=False, indent=1))
        return 0
    if cmd == "audit":
        machine = None
        if "--machine" in argv:
            machine = argv[argv.index("--machine") + 1]
        path = heartbeat_path(ROOT, machine)
        if not os.path.exists(path):
            print(json.dumps({"tool": "mem_cpu_face", "error": "face missing: %s" % path},
                             ensure_ascii=False))
            return 2
        bad = audit(read_face(path))
        print(json.dumps({"tool": "mem_cpu_face", "face": os.path.basename(path),
                          "verdict": "AGREE" if not bad else "DISAGREE_ALIASES",
                          "disagreements": bad}, ensure_ascii=False, indent=1))
        return 0 if not bad else 1
    if cmd == "apply":
        v, rc = apply(ROOT)
        print(json.dumps(v, ensure_ascii=False, indent=1))
        return rc
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
