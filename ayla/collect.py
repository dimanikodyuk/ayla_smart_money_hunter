"""Collect reproducible research snapshot. Current leaderboard provides candidates only."""
import argparse, datetime as dt, gzip, json, random, time, re
from pathlib import Path
from .api import Client, LEADERBOARD

COINS = ["BTC", "ETH", "SOL", "HYPE", "XRP", "DOGE"]
DAY = 86400000
STEP = 300000
def save(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name+".tmp")
    with gzip.open(temp,"wt", encoding="utf-8") as f: json.dump(data,f,separators=(",",":"))
    temp.replace(path)
def load(path):
    with gzip.open(path,"rt",encoding="utf-8") as f: return json.load(f)
def candidates(client, count=64, seed=42):
    rows=client.get(url=LEADERBOARD)["leaderboardRows"]
    # No current PnL, ROI or volume filter. Balance filter is still selection bias.
    eligible=sorted({r["ethAddress"].lower() for r in rows
      if re.fullmatch(r"0x[0-9a-fA-F]{40}", r.get("ethAddress",""))
      and 1000 <= float(r.get("accountValue",0)) <= 1000000})
    return random.Random(seed).sample(eligible,min(count,len(eligible))), len(rows), len(eligible)
def collect(path, count=64, train_days=21, test_days=7, seed=42):
    c=Client()
    end=(int(time.time()*1000)//STEP)*STEP
    split=end-test_days*DAY; start=split-train_days*DAY
    wallets,total,eligible=candidates(c,count,seed)
    data={"source":"Hyperliquid public mainnet APIs","start":start,"split":split,"end":end,
          "seed":seed,"leaderboard_rows":total,"candidate_pool":eligible,"requested_wallets":wallets,
          "wallets":{},"candles":{},"funding":{},"errors":{},"truncated":[],"coins":COINS,"step":STEP}
    save(path,data)
    for coin in COINS:
        try:
            data["candles"][coin]=c.get({"type":"candleSnapshot","req":{"coin":coin,"interval":"5m","startTime":split,"endTime":end-1}})
            data["funding"][coin]=c.get({"type":"fundingHistory","coin":coin,"startTime":split,"endTime":end-1})
            print("market",coin,len(data["candles"][coin]),len(data["funding"][coin]),flush=True)
        except Exception as e: data["errors"]["market:"+coin]=str(e);print("market error",coin,e,flush=True)
        save(path,data)
    for i,w in enumerate(wallets):
        try:
            fills=c.get({"type":"userFillsByTime","user":w,"startTime":start,"endTime":end-1,"aggregateByTime":True})
            if not isinstance(fills,list): raise ValueError("unexpected response")
            if len(fills)>=2000:
                data["truncated"].append(w) # conservatively exclude from ranking and test
            else: data["wallets"][w]=fills
            print(i+1,len(wallets),w[:12],len(fills),flush=True)
        except Exception as e:
            data["errors"][w]=str(e);print("wallet error",i,w,e,flush=True)
        save(path,data)
    return data
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--output",default="data/research.json.gz");p.add_argument("--wallets",type=int,default=64)
    p.add_argument("--seed",type=int,default=42);p.add_argument("--train-days",type=int,default=21);p.add_argument("--test-days",type=int,default=7)
    a=p.parse_args()
    if not 1<=a.wallets<=250 or not 1<=a.test_days<=15 or not 1<=a.train_days<=90: p.error("invalid research window")
    collect(a.output,a.wallets,a.train_days,a.test_days,a.seed)
