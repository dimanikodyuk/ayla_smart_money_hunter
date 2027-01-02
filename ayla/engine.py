"""Shared deterministic paper engine. No leverage, no real order execution."""
from dataclasses import dataclass, asdict
from collections import Counter

STRATEGIES={
 "direct":"Пряме копіювання", "elite":"Топ 4 гаманці",
 "consensus2":"Консенсус 2", "consensus3":"Консенсус 3",
 "reverse":"Проти збиткових", "whale":"Великі входи",
 "smart_exit":"Копіювання + SL/TP", "long_only":"Лише LONG",
}
PAPER_STRATEGIES={**STRATEGIES,
 "reverse_sl_tp":"Reverse + SL/TP",
 "short_only":"Лише SHORT",
 "adaptive_copy":"Adaptive Copy",
}
@dataclass
class Settings:
    capital:float=200
    order:float=25
    max_positions:int=4
    max_exposure:float=.65
    min_order:float=10
    fee:float=.00045
    slippage:float=.0005
    consensus_minutes:int=30

class Engine:
    def __init__(self, name, groups, settings=None):
        self.name=name;self.groups=groups;self.cfg=settings or Settings()
        self.balance=self.cfg.capital;self.positions={};self.active={};self.trades=[];self.equity=[];self.skips=Counter()
        self.started_at=None
        self.closed_count=0;self.win_count=0;self.gains=0.;self.losses=0.;self.fees=0.;self.funding_pnl=0.;self.turnover=0.;self.peak=self.cfg.capital;self.max_dd=0.;self.signals=0;self.last_prices={}
    def snapshot(self):
        d=self.__dict__.copy();d["cfg"]=asdict(self.cfg);d["skips"]=dict(self.skips);return d
    @classmethod
    def restore(cls,d):
        x=cls(d["name"],d["groups"],Settings(**d["cfg"]));x.__dict__.update(d)
        x.cfg=Settings(**d["cfg"]);x.skips=Counter(d["skips"]);return x
    def equity_now(self,prices):
        return self.balance+sum(p["side"]*p["qty"]*(prices.get(coin,self.last_prices.get(coin,p["entry"]))-p["entry"]) for coin,p in self.positions.items())
    def open(self,t,e,prices,side,ids):
        coin=e["coin"]
        if coin in self.positions:self.skips["coin_busy"]+=1;return
        if coin not in prices or prices[coin]<=0:self.skips["missing_price"]+=1;return
        equity=self.equity_now(prices)
        exposure=sum(abs(p["qty"]*prices.get(c,self.last_prices.get(c,p["entry"]))) for c,p in self.positions.items())
        value=min(self.cfg.order,max(0,equity*self.cfg.max_exposure-exposure))
        if len(self.positions)>=self.cfg.max_positions or value<self.cfg.min_order or equity<value*(1+self.cfg.fee):
            self.skips["capital_limit"]+=1;return
        px=prices[coin]*(1+side*self.cfg.slippage);qty=value/px;fee=value*self.cfg.fee
        self.balance-=fee;self.fees+=fee;self.turnover+=value
        self.positions[coin]=dict(coin=coin,side=side,qty=qty,entry=px,t=t,ids=ids,entry_fee=fee,funding=0.,wallet=e["wallet"],signal_time=e["t"],leader_price=e.get("leader_price"),regime=e.get("regime","unknown"))
    def close(self,t,coin,prices,reason):
        p=self.positions.get(coin)
        if not p:return
        if coin not in prices or prices[coin]<=0:self.skips["missing_exit_price"]+=1;return
        px=prices[coin]*(1-p["side"]*self.cfg.slippage);fee=p["qty"]*px*self.cfg.fee
        gross=p["side"]*p["qty"]*(px-p["entry"])
        self.balance+=gross-fee;self.fees+=fee;self.turnover+=p["qty"]*px
        net=gross-fee-p["entry_fee"]+p["funding"]
        self.closed_count+=1;self.win_count+=int(net>0);self.gains+=max(0,net);self.losses+=max(0,-net)
        self.trades.append(dict(coin=coin,side=p["side"],start=p["t"],end=t,entry=p["entry"],exit=px,
            pnl=gross-fee-p["entry_fee"]+p["funding"],fees=fee+p["entry_fee"],funding=p["funding"],wallet=p["wallet"],
            reason=reason,delay_seconds=(p["t"]-p["signal_time"])/1000,
            exit_delay_seconds=(t-p["leader_exit_time"])/1000 if p.get("leader_exit_time") is not None else None,
            regime=p.get("regime","unknown"),
            leader_price=p.get("leader_price"),
            entry_drift_pct=100*p["side"]*(p["entry"]/p["leader_price"]-1) if p.get("leader_price") else None))
        del self.positions[coin]
    def tick(self,t,prices,events=(),funding=None,final=False,record=True):
        if self.started_at is None:self.started_at=t
        self.last_prices.update(prices)
        # Funding applies to already-open contracts, using current available mark proxy.
        for coin,rate in (funding or {}).items():
            p=self.positions.get(coin)
            if p and coin in prices:
                amt=-p["side"]*p["qty"]*prices[coin]*rate
                self.balance+=amt;self.funding_pnl+=amt;p["funding"]+=amt
        closing={e["id"] for e in events if e["kind"]=="close"}
        # SL/TP observed only on available tick prices, not clairvoyant candle extremes.
        if self.name in ("smart_exit","reverse_sl_tp"):
            for c,p in list(self.positions.items()):
                if c in prices and p.get("leader_exit_time") is None and not any(i in closing for i in p["ids"]):
                    r=p["side"]*(prices[c]/p["entry"]-1)
                    if r<=-.02 or r>=.03:self.close(t,c,prices,"SL" if r<0 else "TP")
        # Close signals always before pending opens; same-cycle open/close inside bucket is ignored.
        for e in sorted(events,key=lambda z:(z["t"],0 if z["kind"]=="close" else 1,z["id"])):
            if e["kind"]!="close":continue
            self.active.pop(e["id"],None)
            p=self.positions.get(e["coin"])
            if p and e["id"] in p["ids"]:
                p.setdefault("leader_exit_time",e["t"])
                self.close(t,e["coin"],prices,"leader_exit")
        # If pricing missing, retry closure on the next price tick.
        for coin,p in list(self.positions.items()):
            if any(i not in self.active for i in p["ids"]): self.close(t,coin,prices,"leader_exit")
        if not final:
            for e in sorted(events,key=lambda z:(z["t"],z["id"])):
                if e["kind"]!="open" or e["id"] in closing or e["id"] in self.active:continue
                w=e["wallet"]; side=e["side"];ids=[e["id"]]
                allowed=(self.groups["bad"] if self.name in ("reverse","reverse_sl_tp") else
                         self.groups["elite"] if self.name=="elite" else
                         self.groups.get("adaptive",[]) if self.name=="adaptive_copy" else self.groups["good"])
                if w not in allowed:continue
                self.active[e["id"]]=e
                if self.name in ("reverse","reverse_sl_tp"):side=-side
                if self.name=="whale" and e["leader_notional"]<10000:continue
                if self.name=="long_only" and side<0:continue
                if self.name=="short_only" and side>0:continue
                if self.name.startswith("consensus"):
                    needed=int(self.name[-1])
                    matching={a["wallet"]:a for a in self.active.values() if a["coin"]==e["coin"] and a["side"]==side
                              and 0<=e["t"]-a["t"]<=self.cfg.consensus_minutes*60000}
                    if len(matching)<needed:continue
                    # Never count two positions from the same wallet.
                    ids=[a["id"] for a in sorted(matching.values(),key=lambda a:a["t"],reverse=True)[:needed]]
                self.signals+=1; self.open(t,e,prices,side,ids)
        if final:
            for c in list(self.positions):self.close(t,c,prices,"end")
        equity=self.equity_now(prices)
        self.peak=max(self.peak,equity);self.max_dd=max(self.max_dd,(self.peak-equity)/max(self.peak,1e-8))
        if record:self.equity.append([t,round(equity,6)])
    def position_views(self):
        """Estimate marked PnL of each open trade, consistent with equity."""
        out=[]
        for coin,p in self.positions.items():
            mark=self.last_prices.get(coin,p["entry"])
            gross=p["side"]*p["qty"]*(mark-p["entry"])
            net=gross-p.get("entry_fee",0.)+p.get("funding",0.)
            out.append({**p,"mark_price":mark,"gross_pnl":round(gross,8),
                        "net_pnl":round(net,8),"notional":abs(p["qty"]*mark)})
        return out
    def summary(self):
        e=self.equity_now(self.last_prices); wins=self.win_count; losses=self.losses
        realized=self.gains-self.losses
        marked=sum(p["net_pnl"] for p in self.position_views())
        retained_pnl=sum(t["pnl"] for t in self.trades)
        return dict(strategy=self.name,label=PAPER_STRATEGIES[self.name],started_at=self.started_at,capital=self.cfg.capital,equity=round(e,4),
          pnl=round(e-self.cfg.capital,4),realized_pnl=round(realized,8),
          open_pnl=round(marked,8),cash_balance=round(self.balance,8),
          accounting_delta=round(e-self.cfg.capital-realized-marked,8),
          retained_trades=len(self.trades),retained_pnl=round(retained_pnl,8),
          omitted_trades=max(0,self.closed_count-len(self.trades)),omitted_pnl=round(realized-retained_pnl,8),
          roi_pct=round((e/self.cfg.capital-1)*100,4),
          trades=self.closed_count,wins=wins,win_rate=round(wins/self.closed_count*100,2) if self.closed_count else None,
          profit_factor=round(self.gains/losses,3) if losses else None,
          max_dd_pct=round(self.max_dd*100,4),fees=round(self.fees,4),funding=round(self.funding_pnl,4),
          turnover=round(self.turnover,2),signals=self.signals,open_positions=len(self.positions),skips=dict(self.skips))
