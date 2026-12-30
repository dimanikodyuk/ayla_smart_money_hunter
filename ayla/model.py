"""Reconstruct single-wallet directional cycles from signed position changes.
Opening from flat / reversal is an entry; flatten / reversal is an exit.
Partial closes and scale-ins update leader stats, not follower allocation.
"""
from collections import defaultdict
from statistics import median
from math import sqrt, isfinite
from .collect import COINS

def sign(x): return 1 if x>1e-10 else -1 if x< -1e-10 else 0
def fills_sorted(rows):
    seen=set()
    for f in sorted(rows,key=lambda x:(int(x["time"]),int(x.get("tid",0)))):
        key=(f.get("coin"),f.get("tid"),f.get("hash"),f["time"],f.get("side"),f.get("sz"),f.get("px"),f.get("startPosition"))
        if key not in seen: seen.add(key);yield f

def events(wallet, rows, coins=COINS, states=None):
    """Transitions only, with stable cycle identity. Does not assume initial flat."""
    out=[]; states={} if states is None else states
    for f in fills_sorted(rows):
        coin=f.get("coin")
        if coin not in coins or f.get("side") not in ("B","A"):continue
        try:
            prev=float(f["startPosition"]); qty=float(f["sz"]); px=float(f["px"]); tm=int(f["time"])
            if not all(map(isfinite,[prev,qty,px])) or qty<=0 or px<=0: continue
        except (ValueError,TypeError,KeyError): continue
        post=prev+(qty if f["side"]=="B" else -qty)
        a,b=sign(prev),sign(post)
        active=states.get(coin)
        if a!=b and a and active:
            out.append(dict(t=tm,wallet=wallet,coin=coin,side=a,kind="close",id=active,leader_price=px,leader_notional=abs(prev)*px))
            states.pop(coin,None)
        if a!=b and b:
            ident=f'{wallet}:{coin}:{tm}:{f.get("tid",0)}:{b}'
            states[coin]=ident
            out.append(dict(t=tm,wallet=wallet,coin=coin,side=b,kind="open",id=ident,leader_price=px,leader_notional=abs(post)*px))
    return out

def cycles(rows, cutoff, coins=COINS):
    """Complete cycles only. Compute dollar PnL from executions and fee fields.
    No wallet-level equity histories/funding, so values are unlevered cycle returns.
    """
    active={}; result=[]
    for f in fills_sorted(rows):
        if int(f["time"])>=cutoff: break
        coin=f.get("coin")
        if coin not in coins or f.get("side") not in ("B","A"):continue
        try:
            prev=float(f["startPosition"]); size=float(f["sz"]); px=float(f["px"]); fee=float(f.get("fee",0))
            if not all(map(isfinite,[prev,size,px,fee])) or size<=0 or px<=0:continue
        except (ValueError,TypeError,KeyError):continue
        if f.get("feeToken","USDC")!="USDC": fee=size*px*.00045
        delta=size if f["side"]=="B" else -size; post=prev+delta; a,b=sign(prev),sign(post); t=int(f["time"])
        x=active.get(coin)
        # If history has gaps, discard that incomplete cycle rather than invent entry.
        if x and abs(x["position"]-prev)>max(1e-8,abs(prev)*1e-6):
            active.pop(coin,None);x=None
        close=min(abs(prev),size) if a and sign(delta)!=a else 0.
        if x and close:
            x["pnl"]+=(px-x["avg"])*close*a-fee*close/size
            x["position"]=prev+sign(delta)*close
            if sign(x["position"])==0:
                result.append({"coin":coin,"start":x["start"],"end":t,"pnl":x["pnl"],"return":x["pnl"]/x["notional"],"notional":x["notional"]})
                active.pop(coin,None);x=None
        opened=size-close
        if opened>1e-10 and b:
            if not a or a!=b:
                active[coin]={"start":t,"position":post,"avg":px,"notional":opened*px,"pnl":-fee*opened/size}
            elif x:
                x["avg"]=(x["avg"]*abs(prev)+px*opened)/(abs(prev)+opened)
                x["position"]=post;x["notional"]+=opened*px;x["pnl"]-=fee*opened/size
        elif x: x["position"]=post
    return result

def rank(wallets, cutoff, min_cycles=4):
    result=[]
    for w,rows in wallets.items():
        ts=cycles(rows,cutoff)
        if not ts:continue
        pnls=[t["return"] for t in ts]
        wins=sum(p>0 for p in pnls); pos=sum(max(p,0) for p in pnls);neg=-sum(min(p,0) for p in pnls)
        pf=pos/max(neg,1e-8)
        cum=peak=dd=0
        for p in pnls:
            cum+=p;peak=max(peak,cum);dd=max(dd,peak-cum)
        hold=median((t["end"]-t["start"])/60000 for t in ts)
        avg=sum(pnls)/len(pnls)
        # Shrink small samples; bounded score uses only pre-cutoff closed cycles.
        confidence=min(1,sqrt(len(ts)/20))
        score=max(0,min(100,50+confidence*(25*(wins/len(ts)-.5)*2+15*max(-1,min(1,avg/.02))+10*max(-1,min(1,(pf-1)/2)))-min(15,dd*40)))
        eligible=len(ts)>=min_cycles and hold>=10
        result.append(dict(wallet=w,cycles=len(ts),win_rate=round(wins/len(ts)*100,2),pf=round(min(pf,999),3),avg_return_pct=round(avg*100,4),score=round(score,2),hold_minutes=round(hold,2),pnl=round(sum(t["pnl"] for t in ts),2),eligible=eligible,positive=avg>0,negative=avg<0))
    return sorted(result,key=lambda r:(-r["score"],r["wallet"]))

def cohort(ranking):
    positive=[x for x in ranking if x["eligible"] and x["positive"]]
    negative=[x for x in reversed(ranking) if x["eligible"] and x["negative"]]
    return { "good":[x["wallet"] for x in positive[:12]], "elite":[x["wallet"] for x in positive[:4]],
             "bad":[x["wallet"] for x in negative[:8]] }
