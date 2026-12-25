import sys, time, urllib.request, concurrent.futures as cf, datetime as dt, pathlib
out = pathlib.Path(sys.argv[1])
def one(job):
    reg, d = job
    name = f"dwbfprices{reg}win{d:%d%m%Y}.csv"
    p = out / name
    if p.exists(): return "have"
    for i in range(6):
        try:
            req = urllib.request.Request("https://promo.betfair.com/betfairsp/prices/" + name, headers={"User-Agent": "Mozilla/5.0"})
            b = urllib.request.urlopen(req, timeout=40).read()
            if not b[:8].upper() == b"EVENT_ID": return "notcsv"
            p.write_bytes(b); return "ok"
        except urllib.error.HTTPError as e:
            if e.code == 404: return "404"
            err = f"http{e.code}"
        except Exception as e:
            err = type(e).__name__
        time.sleep(15 * (i + 1))
    return err
a, b = dt.date(2023, 1, 1), dt.date(2025, 7, 5)
jobs = [(r, a + dt.timedelta(i)) for i in range((b - a).days + 1) for r in ("uk", "ire")]
if len(sys.argv) > 2: jobs = jobs[: int(sys.argv[2])]
import collections
with cf.ThreadPoolExecutor(2) as ex:
    print(collections.Counter(ex.map(one, jobs)))
