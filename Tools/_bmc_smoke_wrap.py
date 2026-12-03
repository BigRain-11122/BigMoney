import subprocess, sys, time, json, os
log = open("logs/_bmc_smoke_r2440.log", "w", encoding="utf-8")
p = subprocess.Popen([sys.executable, "-m", "smoke_test"], stdout=log, stderr=subprocess.STDOUT, cwd=os.getcwd())
t0 = time.time()
while p.poll() is None:
    time.sleep(20)
    try:
        d = json.load(open("logs/smoke_progress.json", encoding="utf-8"))
        print("PROGRESS %s/%s pass=%s fail=%s state=%s %.0fs" % (d.get("legs"), d.get("total","?"), d.get("pass"), d.get("fail"), d.get("state"), time.time()-t0), flush=True)
    except Exception:
        print("PROGRESS unreadable %.0fs" % (time.time()-t0), flush=True)
    if time.time() - t0 > 2400:
        print("TIMEOUT-KILL", flush=True); p.kill(); break
print("SMOKE-EXIT", p.returncode)
