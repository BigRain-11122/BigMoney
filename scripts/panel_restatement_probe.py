"""Did the price panel I published on get rewritten since?

    A published CAGR is a claim about *specific input bytes*.  The daily collector
    rewrites whole CSVs every day (append + full re-write), so "every file changed" tells
    you nothing; the question is whether any row **on or before the published cutoff**
    changed value.  This probe answers it from git: it reads each panel file out of a
    revision and compares the shared dates against what is on disk now.

    Usage:
      python scripts/panel_restatement_probe.py --sha 05761b83e2 --until 2026-11-13
      python scripts/panel_restatement_probe.py --sha 05761b83e2 --until 2026-11-13 --json out.json

    Exit 0 = probe ran (restatements or not; the count is the answer), 2 = mechanism
    failure (git batch died, no panel on disk).
"""
import argparse
import io
import json
import os
import subprocess
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DAILY = os.path.join(ROOT, "data", "daily")
FIELDS = ("open", "high", "low", "close", "volume")
REL_TOL = 1e-9


def _batch(specs):
    """Read many blobs in one git process: {spec: bytes or None}."""
    out = {}
    if not specs:
        return out
    flags = 0x08000000 if os.name == "nt" else 0        # CREATE_NO_WINDOW
    p = subprocess.Popen(["git", "-C", ROOT, "cat-file", "--batch"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         creationflags=flags)
    payload = ("\n".join(specs) + "\n").encode()
    data, _ = p.communicate(payload)
    pos = 0
    for spec in specs:
        nl = data.index(b"\n", pos)
        header = data[pos:nl].decode("ascii", "replace").split()
        pos = nl + 1
        if len(header) < 3 or header[-1] == "missing":
            out[spec] = None
            continue
        size = int(header[2])
        out[spec] = data[pos:pos + size]
        pos += size + 1          # the batch protocol appends one newline per object
    return out


def _read_csv(raw):
    if raw is None or not raw.strip():
        return None
    df = pd.read_csv(io.BytesIO(raw), parse_dates=["date"])
    return df.set_index("date").sort_index()


def probe(sha, until, names=None):
    disk = [f for f in os.listdir(DAILY) if f.endswith(".csv")]
    if names:
        disk = [f for f in disk if f[:-4] in set(names)]
    specs = ["%s:data/daily/%s" % (sha, f) for f in sorted(disk)]
    blobs = _batch(specs)
    until = pd.Timestamp(until)
    compared, changed, worst = 0, [], []
    missing = 0
    for spec in specs:
        name = spec.rsplit("/", 1)[-1][:-4]
        old = _read_csv(blobs.get(spec))
        if old is None:
            missing += 1
            continue
        try:
            new = _read_csv(open(os.path.join(DAILY, name + ".csv"), "rb").read())
        except Exception:
            missing += 1
            continue
        if new is None:
            missing += 1
            continue
        a = old.loc[old.index <= until]
        b = new.loc[(new.index <= until) & (new.index >= a.index.min() if len(a) else until)]
        common = a.index.intersection(b.index)
        if len(common) < 2:
            missing += 1
            continue
        compared += 1
        dev = 0.0
        for f in FIELDS:
            if f not in a.columns or f not in b.columns:
                continue
            x = a.loc[common, f].to_numpy(dtype=float)
            y = b.loc[common, f].to_numpy(dtype=float)
            ok = (~pd.isna(x)) & (~pd.isna(y)) & (x != 0)
            if ok.any():
                d = abs(y[ok] - x[ok]) / abs(x[ok])
                dev = max(dev, float(d.max()))
        if dev > REL_TOL:
            changed.append(name)
            worst.append((round(dev, 6), name, int(len(common))))
    worst.sort(reverse=True)
    return {"sha": sha, "until": str(until.date()), "files_on_disk": len(disk),
            "compared": compared, "unreadable_or_short": missing,
            "restated_names": len(changed), "restated": sorted(changed)[:400],
            "worst": [{"rel": r, "name": n, "shared_bars": b} for r, n, b in worst[:15]],
            "rel_tol": REL_TOL}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sha", required=True)
    ap.add_argument("--until", required=True)
    ap.add_argument("--json", default="")
    a = ap.parse_args(argv)
    try:
        res = probe(a.sha, a.until)
    except Exception as exc:                      # mechanism failure is exit 2
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 2
    if a.json:
        with open(os.path.join(ROOT, a.json) if not os.path.isabs(a.json) else a.json,
                  "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1, ensure_ascii=False)
    print(json.dumps({k: res[k] for k in ("sha", "until", "compared", "restated_names",
                                          "unreadable_or_short")}, ensure_ascii=False))
    for w in res["worst"][:8]:
        print("  %-8s %-10s shared=%d" % (w["rel"], w["name"], w["shared_bars"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
