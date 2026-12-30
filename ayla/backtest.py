"""Historical out-of-sample replay of publicly observed fills.
Selection of current leaderboard candidates has survivorship/availability bias.
"""
import argparse, json, csv, math
from collections import defaultdict
from pathlib import Path
from datetime import datetime, timezone
from .collect import load, collect
from .engine import Engine, Settings, STRATEGIES
from .model import rank, cohort, events

def iso(ms):return datetime.fromtimestamp(ms/1000,timezone.utc).isoformat()
def replay(data,settings=None, delay=60):
    step=data["step"];start=data["split"];end=data["end"];cfg=settings or Settings()
    ranking=rank(data["wallets"],start); groups=cohort(ranking)
    watched=set().union(*map(set,groups.values()))
    # Market data and funding must cover complete validation interval.
    prices=defaultdict(dict);funding=defaultdict(dict);coverage={}
    for c in data["coins"]:
        rows=data["candles"].get(c,[])
        valid={int(r["t"]):float(r["o"]) for r in rows if start<=int(r["t"])<end and float(r["o"])>0}
        expected=(end-start)//step
        complete=(len(valid)==expected and all(t in valid for t in range(start,end,step)))
        fr=data["funding"].get(c,[])
        funding_hours={int(r["time"])//3600000 for r in fr}
        expected_hours=set(range((start+3599999)//3600000, (end+3599999)//3600000))
        funding_ok=expected_hours.issubset(funding_hours)
        coverage[c]={"candles":len(valid),"expected":expected,"funding_records":len(fr),"usable":complete and funding_ok}
        if not coverage[c]["usable"]:continue
        for t,px in valid.items():prices[t][c]=px
        for f in fr:
            tm=int(f["time"])
            # Funding ticks arrive a few milliseconds after the hour.
            bucket=(tm//3600000)*3600000
            if start<=bucket<end:funding[bucket][c]=float(f["fundingRate"])
    tradable={c for c,v in coverage.items() if v["usable"]}
    if not tradable:raise ValueError("no complete market data; cannot backtest")
    buckets=defaultdict(list);count=0
    for w in sorted(watched):
        for e in events(w,data["wallets"][w],tradable):
            if not start<=e["t"]<end:continue
            execute=((e["t"]+delay*1000+step-1)//step)*step
            if execute>=end:continue
            # Ignore delayed closes for pre-test opens; portfolios start flat.
            buckets[execute].append(e);count+=1
    engines=[Engine(name,groups,cfg) for name in STRATEGIES]
    for t in range(start,end,step):
        for en in engines:en.tick(t,prices[t],buckets.get(t,[]),funding.get(t),final=t==end-step)
    rejected=len(data["truncated"]); errors=len([k for k in data["errors"] if k.startswith("0x")])
    return {"kind":"historical_real_public_api","start":iso(data["start"]),"split":iso(start),"end":iso(end),
      "requested_wallets":len(data["requested_wallets"]),"received_wallets":len(data["wallets"]),
      "unprocessed_wallets":len(data["requested_wallets"])-len(data["wallets"])-rejected-errors,
      "wallets_with_rank":len(ranking),"truncated_wallets":rejected,"wallet_errors":errors,
      "leaderboard_rows":data["leaderboard_rows"],"candidate_pool":data["candidate_pool"],"candidate_seed":data["seed"],
      "groups":groups,"market_coverage":coverage,"events":count,"bar_minutes":step/60000,"delay_min_seconds":delay,
      "config":vars(cfg),"strategies":[en.summary() for en in engines],"ranking":ranking,
      "curves":{en.name:en.equity[::12]+[en.equity[-1]] for en in engines},
      "trades":{en.name:en.trades for en in engines},
      "limitations":["Current leaderboard membership/balance selection bias; not a historical address universe.",
       "Training cycle returns computed from fills and fees, excluding leader funding and other wallets/venues. Current leaderboard ROI/PnL never used.",
       "API returns at most 2000 fills/request; capped wallets excluded, possible older retention gaps.",
       "Copy only full flat-to-position and close/reversal; ignores scale-ins/partial exits. No pre-existing positions copied.",
       "Execution next 5m open after delay; fixed slippage, not tick/order-book replay. End liquidation at last bar open.",
       "Funding history applied using bar open. No real margin/liquidation, size/price precision or order-book depth simulation. Gross exposure constrained at entry, no leverage.",
       "No automatic inference of actual profitability from limited sample; eight variants are separate hypotheses."]}

def output(report,path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    keys=["strategy","label","capital","equity","pnl","roi_pct","trades","wins","win_rate","profit_factor","max_dd_pct","fees","funding","signals","turnover"]
    with path.with_suffix(".csv").open("w",newline="",encoding="utf-8-sig") as f:
        wr=csv.DictWriter(f,fieldnames=keys,extrasaction="ignore");wr.writeheader();wr.writerows(report["strategies"])

if __name__=="__main__":
    p=argparse.ArgumentParser(description="Ayla real-data research replay")
    p.add_argument("--snapshot",default="reports/hyperliquid_snapshot.json.gz");p.add_argument("--output",default="reports/backtest.json")
    p.add_argument("--collect",action="store_true");p.add_argument("--wallets",type=int,default=72)
    p.add_argument("--capital",type=float,default=200);p.add_argument("--order",type=float,default=25)
    p.add_argument("--delay",type=int,default=60);p.add_argument("--slippage-bps",type=float,default=5)
    a=p.parse_args()
    if a.capital<10 or a.order<10 or a.delay<0 or not 0<=a.slippage_bps<=100 or not 1<=a.wallets<=250:p.error("invalid parameters")
    d=collect(a.snapshot,a.wallets) if a.collect else load(a.snapshot)
    report=replay(d,Settings(capital=a.capital,order=a.order,slippage=a.slippage_bps/10000),a.delay)
    output(report,a.output)
    for x in report["strategies"]: print(f"{x['strategy']:12} {x['trades']:4} trades  {x['pnl']:+8.4f} USD  {x['roi_pct']:+7.4f}% DD {x['max_dd_pct']:.3f}%")
