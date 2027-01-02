"""Live-only research helpers; no exchange trading endpoints or orders."""
from collections import defaultdict
from statistics import median
from math import isfinite

MIN_ADAPTIVE_TRADES = 10
MIN_ADAPTIVE_PF = 1.2
REGIME_WINDOW_MS = 30*60_000
REGIME_BAND = 0.005


def wallet_groups(wallet):
    return {"good":[wallet],"elite":[wallet],"bad":[wallet]}


def adaptive_wallets(shadows):
    """Select using only completed isolated COPY trades in prior persisted scan."""
    rows = []
    for wallet, engines in shadows.items():
        e = engines["copy"]
        n, loss, gain = e["closed_count"], e["losses"], e["gains"]
        pf = gain/loss if loss else None
        net = gain-loss
        if n >= MIN_ADAPTIVE_TRADES and net > 0 and (pf is None or pf >= MIN_ADAPTIVE_PF):
            rows.append((net/n, n, wallet))
    return [w for _,_,w in sorted(rows, reverse=True)[:4]]


def market_regimes(history, now, prices):
    """30m return from fresh observations, UNKNOWN when history is incomplete."""
    result={}
    for coin,price in prices.items():
        points=history.setdefault(coin,[])
        points[:]=[p for p in points if now-2*REGIME_WINDOW_MS <= p[0] < now]
        if points:
            base=min(points,key=lambda p:abs(p[0]-(now-REGIME_WINDOW_MS)))
            lag=now-base[0]
            # Require a quote within +/- 5m of the desired reference.
            continuity=[p[0] for p in points if p[0]>=base[0]]+[now]
            if abs(lag-REGIME_WINDOW_MS)<=300_000 and all(b-a<=300_000 for a,b in zip(continuity,continuity[1:])):
                change=price/base[1]-1
                result[coin]={"regime":"up" if change>REGIME_BAND else "down" if change<-REGIME_BAND else "flat",
                              "change_pct":round(change*100,4)}
        result.setdefault(coin,{"regime":"unknown","change_pct":None})
        points.append([now,price])
        points[:]=points[-150:]
    for coin in list(history):
        if coin not in prices:
            history[coin]=[p for p in history[coin] if now-2*REGIME_WINDOW_MS<=p[0]<now][-150:]
    return result


def metric(rows):
    n=len(rows)
    net=sum(t["pnl"] for t in rows)
    gains=sum(max(0,t["pnl"]) for t in rows)
    losses=sum(max(0,-t["pnl"]) for t in rows)
    return {"trades":n,"wins":sum(t["pnl"]>0 for t in rows),"pnl":round(net,6),
            "avg_pnl":round(net/n,6) if n else None,
            "win_rate":round(100*sum(t["pnl"]>0 for t in rows)/n,2) if n else None,
            "profit_factor":round(gains/losses,3) if losses else None}

def delay_bucket(value):
    if not isinstance(value,(int,float)) or not isfinite(value) or value<0:return "unknown"
    return "0–60" if value<=60 else "61–120" if value<=120 else "121–180" if value<=180 else ">180"

def dimensions(trades):
    result={}
    for name, key in (("coin",lambda t:t["coin"]),("wallet",lambda t:t.get("wallet","unknown")),
                      ("direction",lambda t:"LONG" if t["side"]==1 else "SHORT"),
                      ("regime",lambda t:t.get("regime","unknown")),
                      ("entry_delay",lambda t:delay_bucket(t.get("delay_seconds"))),
                      ("exit_delay",lambda t:delay_bucket(t.get("exit_delay_seconds")))):
        buckets=defaultdict(list)
        for trade in trades:buckets[key(trade)].append(trade)
        result[name]=[{"key":k,**metric(v)} for k,v in sorted(buckets.items())]
    return result

def latency(values):
    values=sorted(v for v in values if isinstance(v,(int,float)) and isfinite(v) and v>=0)
    if not values:return {"count":0,"median":None,"p95":None,"max":None}
    # nearest rank P95
    return {"count":len(values),"median":round(median(values),2),
            "p95":round(values[max(0,(95*len(values)+99)//100-1)],2),"max":round(values[-1],2)}
