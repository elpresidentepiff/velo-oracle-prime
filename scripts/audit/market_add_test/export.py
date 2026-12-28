import csv, sys, time, concurrent.futures as cf
sys.path.insert(0, sys.argv[1])
from backfill_pick_prices import load_env, Reader
env = load_env(sys.argv[2])
db = Reader(env["SUPABASE_URL"], env.get("SUPABASE_SERVICE_KEY") or env["SUPABASE_SERVICE_ROLE_KEY"])
cols = "id,date,course,race_id,off,type,class_raw,dist,going,ran,draw,pos,btn,horse,age,wgt,sp,jockey,trainer,or_rating,rpr,ts"
def get(p):
    for i in range(5):
        try: return db.get("raceform", p)
        except Exception as e:
            err = e; time.sleep(2 * (i + 1))
    raise err
lo = get([("select","id"),("order","id.asc"),("limit",1)])[0]["id"]
hi = get([("select","id"),("order","id.desc"),("limit",1)])[0]["id"]
step = (hi - lo) // 40 + 1
def chunk(a):
    last, out = a - 1, []
    while True:
        r = get([("select",cols),("id",f"gt.{last}"),("id",f"lt.{a+step}"),("date","gte.2019-01-01"),("order","id.asc"),("limit",1000)])
        if not r: return out
        out += r; last = r[-1]["id"]
with cf.ThreadPoolExecutor(8) as ex, open(sys.argv[3], "w", newline="") as f:
    w = csv.DictWriter(f, cols.split(",")); w.writeheader(); n = 0
    for rows in ex.map(chunk, range(lo, hi + 1, step)):
        w.writerows(rows); n += len(rows)
print("rows", n)
