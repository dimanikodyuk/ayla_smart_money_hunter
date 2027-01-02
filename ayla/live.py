"""Persistent public-data monitor. Each successful scan commits state and cursors atomically."""
import json, os, sqlite3, time, threading
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
from copy import deepcopy
from collections import Counter
from math import isfinite
from .api import Client
from .collect import load, COINS
from .model import events, cohort, rank
from .engine import Engine, STRATEGIES, PAPER_STRATEGIES, Settings
from .intelligence import (wallet_groups, adaptive_wallets, market_regimes, dimensions,
                           latency, MIN_ADAPTIVE_TRADES, MIN_ADAPTIVE_PF)

VERSION="1.1.1"
DAY=86_400_000
HISTORY_LIMIT=2000


def fill_key(f):
    # Keep v1.0 boundary-key convention for migration compatibility.
    return str(f.get("tid",f.get("hash","")))+":"+f.get("coin","")+":"+str(f.get("sz",""))


def fetch_fills(client,w,start,end,max_requests=15):
    """Recover capped windows without silently advancing cursor past missing fills.
    Time intervals are inclusive and disjoint; fail closed if a single ms is capped.
    """
    requests=0
    def window(lo,hi):
        nonlocal requests
        requests+=1
        if requests>max_requests:raise RuntimeError("history recovery budget exceeded; cursor retained")
        rows=client.get({"type":"userFillsByTime","user":w,"startTime":lo,"endTime":hi,"aggregateByTime":True})
        if not isinstance(rows,list):raise RuntimeError("invalid fill response; cursor retained")
        if len(rows)>=HISTORY_LIMIT:
            if lo>=hi:raise RuntimeError("history capped at one timestamp; cursor retained")
            mid=(lo+hi)//2
            return window(lo,mid)+window(mid+1,hi)
        return [f for f in rows if lo<=int(f["time"])<=hi]
    return window(start,end)


class Lab:
    def __init__(self,root,snapshot,settings=None,interval=90,max_entry_age_seconds=180):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.db=self.root/"paper.sqlite3";self.snapshot=Path(snapshot);self.interval=interval;self.client=Client()
        self.max_entry_age_seconds=max(1,int(max_entry_age_seconds))
        self.lock=threading.RLock();self.scan_mutex=threading.Lock();self.stop=threading.Event();self.thread=None
        self.status={"state":"starting","last_scan":None,"errors":{},"api_requests":0}
        self.settings=settings or Settings()
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS scans(t INTEGER PRIMARY KEY, wallets INTEGER, events INTEGER, errors INTEGER)")
            row=db.execute("SELECT payload FROM state WHERE id=1").fetchone()
        if row:
            self.state=json.loads(row[0])
            if self.state["settings"]!=vars(self.settings):raise ValueError("paper settings changed: use a new AYLA_DATA_DIR")
        else:
            data=load(self.snapshot);cutoff=data["end"]
            ranking=rank(data["wallets"],cutoff);groups=cohort(ranking)
            self.state=dict(settings=vars(self.settings),created=int(time.time()*1000),rank_cutoff=cutoff,ranking=ranking,groups=groups,
                tracked={},engines={s:Engine(s,groups,self.settings).snapshot() for s in STRATEGIES},last_tick=0,signals=[])
        self.migrate()
        self.persist(self.state)
        self.status["last_scan"]=self.state["last_tick"] or None
        self.status["wallets"]=len(self.wallets(self.state))
        self.status["signals"]=0

    @staticmethod
    def wallets(work):
        # Original groups remain fixed for experimental continuity; adaptive cohort
        # is a subset of these wallets and never expands market API requests.
        return sorted(set().union(*(set(work["groups"][k]) for k in ("good","elite","bad"))))

    def migrate(self):
        st=self.state;now=int(time.time()*1000);wallets=self.wallets(st)
        # Never overwrite an old strategy, its positions, balance, or accumulated statistics.
        st.setdefault("upgraded_at",now)
        for name in PAPER_STRATEGIES:
            if name not in st["engines"]:
                engine=Engine(name,st["groups"],self.settings)
                engine.started_at=now
                st["engines"][name]=engine.snapshot()
            else:
                st["engines"][name].setdefault("started_at",st["created"])
        st.setdefault("shadows",{})
        for wallet in wallets:
            if wallet not in st["shadows"]:
                st["shadows"][wallet]={}
            for name,mode in (("copy","direct"),("reverse","reverse")):
                if name not in st["shadows"][wallet]:
                    en=Engine(mode,wallet_groups(wallet),self.settings);en.started_at=now
                    st["shadows"][wallet][name]=en.snapshot()
        st.setdefault("adaptive",[])
        st.setdefault("history",{})
        st.setdefault("regimes",{})
        st.setdefault("monitor",{"scans":0,"events":0,"stale_opens":0,"roundtrips":0,"backlog_opens":0,
                                 "funding_errors":0,"partial_scans":0})
        st.setdefault("last_cycle",{})

    @contextmanager
    def connect(self):
        con=sqlite3.connect(self.db,timeout=10)
        try:
            con.execute("PRAGMA journal_mode=WAL");con.execute("PRAGMA busy_timeout=10000")
            with con:yield con
        finally:con.close()

    def persist(self,state,d=None):
        with self.connect() as c:
            c.execute("INSERT INTO state VALUES (1,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",(json.dumps(state,separators=(",",":"),allow_nan=False),))
            if d:
                c.execute("INSERT OR REPLACE INTO scans VALUES (?,?,?,?)",d)
                c.execute("DELETE FROM scans WHERE t<?",(d[0]-90*DAY,))

    def scan(self):
        with self.scan_mutex:
            self._scan()
    def _scan(self):
        with self.lock:
            work=deepcopy(self.state);self.status["state"]="scanning"
        start=int(time.time()*1000);detected=[];errors={};wallets=self.wallets(work);backlog=[]
        if work["last_tick"]>start:raise RuntimeError("clock moved backwards; waiting for clock synchronization")
        for w in wallets:
            if self.stop.is_set():return
            # Work on an independent copy; failed wallets do not acknowledge any fills.
            track=deepcopy(work["tracked"].get(w,{"cursor":work["created"],"seen":[],"active":{}}))
            try:
                if track["cursor"]>start:raise RuntimeError("wallet cursor is ahead of clock")
                end=min(start,track["cursor"]+DAY)
                rows=fetch_fills(self.client,w,track["cursor"],end)
                unique=[];seen=set(track["seen"])
                for f in sorted(rows,key=lambda f:(int(f["time"]),int(f.get("tid",0)))):
                    if int(f["time"])==track["cursor"] and fill_key(f) in seen:continue
                    unique.append(f)
                new_events=events(w,unique,COINS,track["active"])
                if end<start:backlog.append(w)
                detected.extend({**e,"backlog":end<start} for e in new_events)
                track["cursor"]=end
                track["seen"]=[fill_key(f) for f in rows if int(f["time"])==end]
                work["tracked"][w]=track
            except Exception as e:errors[w]=str(e)
        if self.stop.is_set():return
        mids=self.client.get({"type":"allMids"})
        prices={}
        for c in COINS:
            try:
                val=float(mids[c])
                if isfinite(val) and val>0:prices[c]=val
            except (ValueError,TypeError,KeyError):pass
        if not prices:raise RuntimeError("no usable market prices")
        now=int(time.time()*1000)
        quote_time=now
        # Funding as in v1.0: published rates at current quote proxy. Failed queries are
        # explicitly counted; exact retroactive allocation is not claimed.
        funding={}
        if work["last_tick"] and now//3600000>work["last_tick"]//3600000:
            for coin in prices:
                if self.stop.is_set():return
                try:
                    rates=self.client.get({"type":"fundingHistory","coin":coin,"startTime":work["last_tick"],"endTime":now})
                    funding[coin]=sum(float(r["fundingRate"]) for r in rates if work["last_tick"]<int(r["time"])<=now)
                    if not isfinite(funding[coin]):raise ValueError("invalid funding")
                except Exception as e:
                    funding.pop(coin,None);errors["funding:"+coin]=str(e)
        now=int(time.time()*1000)
        if self.stop.is_set():return
        if now-quote_time>15_000:
            fresh=self.client.get({"type":"allMids"})
            prices={}
            for c in COINS:
                try:
                    v=float(fresh[c])
                    if isfinite(v) and v>0:prices[c]=v
                except (TypeError,ValueError,KeyError):pass
            if not prices:raise RuntimeError("no usable refreshed market prices")
            quote_time=now=int(time.time()*1000)
        # Don't introduce new positions using a quote that became stale during a slow scan.
        stale_quote=now-quote_time>self.max_entry_age_seconds*1000
        regimes=market_regimes(work["history"],quote_time,prices)
        work["regimes"]=regimes
        closing={e["id"] for e in detected if e["kind"]=="close"}
        accepted=[];logged=[];counts=Counter()
        for e in sorted(detected,key=lambda e:(e["t"],0 if e["kind"]=="close" else 1,e["id"])):
            age=max(0,now-e["t"])
            status="exit" if e["kind"]=="close" else (
                "same_scan_roundtrip" if e["id"] in closing else
                "backlog" if e["backlog"] else
                "stale" if age>self.max_entry_age_seconds*1000 or stale_quote else "eligible")
            counts[status]+=1
            event={**e,"regime":regimes.get(e["coin"],{}).get("regime","unknown"),
                   "observed_at":now,"delay_seconds":age/1000,"disposition":status}
            logged.append(event)
            if status in ("exit","eligible"):accepted.append(event)
        # Dynamic list calculated from PRIOR committed shadow outcomes (no same-scan leakage).
        selected=adaptive_wallets(work["shadows"])
        work["adaptive"]=selected
        for key,s in work["engines"].items():
            en=Engine.restore(s)
            if key=="adaptive_copy":en.groups={**work["groups"],"adaptive":selected}
            own=[e for e in accepted if e["kind"]=="close" or e["t"]>=(en.started_at or 0)]
            en.tick(now,prices,own,funding)
            en.equity=en.equity[-3000:];en.trades=en.trades[-2000:]
            work["engines"][key]=en.snapshot()
        by_wallet={w:[] for w in wallets}
        for e in accepted:by_wallet[e["wallet"]].append(e)
        for w,models in work["shadows"].items():
            for name,s in models.items():
                en=Engine.restore(s)
                en.tick(now,prices,by_wallet.get(w,[]),funding,record=False)
                en.equity=[];en.trades=en.trades[-20:]
                models[name]=en.snapshot()
        work["signals"]=(work["signals"]+logged)[-500:]
        monitor=work["monitor"]
        monitor["scans"]+=1;monitor["events"]+=len(logged)
        monitor["stale_opens"]+=counts["stale"];monitor["roundtrips"]+=counts["same_scan_roundtrip"]
        monitor["backlog_opens"]+=counts["backlog"];monitor["funding_errors"]+=sum(k.startswith("funding:") for k in errors)
        monitor["partial_scans"]+=int(bool(errors or backlog))
        work["last_cycle"]={"started":start,"duration_seconds":round((now-start)/1000,2),
            "quote_age_seconds":round((now-quote_time)/1000,2),"backlog_wallets":backlog,
            "successful_wallets":len(wallets)-sum(w in errors for w in wallets),"counts":dict(counts)}
        work["last_tick"]=now
        with self.lock:
            self.persist(work,(now,len(wallets),len(logged),len(errors)));self.state=work
            self.status.update(state="partial" if errors or backlog else "ok",last_scan=now,errors=errors,
                               api_requests=self.client.requests,wallets=len(wallets),signals=len(logged))

    def run(self):
        while not self.stop.is_set():
            began=time.monotonic()
            try:self.scan()
            except Exception as e:
                with self.lock:self.status.update(state="error",errors={"scan":str(e)},api_requests=self.client.requests)
            self.stop.wait(max(5,self.interval-(time.monotonic()-began)))

    def start(self):
        if self.thread and self.thread.is_alive():return
        self.thread=threading.Thread(target=self.run,daemon=True,name="ayla-reader");self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread:self.thread.join(timeout=5)

    def scan_history(self,now):
        with self.connect() as c:
            rows=c.execute("SELECT t,wallets,events,errors FROM scans WHERE t>=? ORDER BY t",(now-7*DAY,)).fetchall()
        # Gaps are between persisted scans, not independent measurements of power outages.
        threshold=max(300,self.interval*3)*1000
        gaps=[{"from":a[0],"to":b[0],"seconds":round((b[0]-a[0])/1000,2)}
              for a,b in zip(rows,rows[1:]) if b[0]-a[0]>threshold]
        return {"window_days":7,"scans":len(rows),"error_scans":sum(r[3]>0 for r in rows),
                "gaps":gaps[-30:][::-1],"gap_count":len(gaps),"gap_seconds":round(sum(x["seconds"] for x in gaps),2),
                "last_scan_age_seconds":round(max(0,now-rows[-1][0])/1000,2) if rows else None}

    def reset_paper(self, strategy, confirmation):
        """Reset explicitly requested visible portfolios only; preserve shadow data and cursors.
        Refuse while scanning to prevent a pre-reset state from being written afterwards.
        """
        if confirmation!="RESET":raise ValueError("confirmation must be RESET")
        if strategy!="all" and strategy not in PAPER_STRATEGIES:raise ValueError("unknown strategy")
        if not self.scan_mutex.acquire(blocking=False):raise RuntimeError("scan in progress; retry after completion")
        try:
            with self.lock:
                work=deepcopy(self.state)
                names=list(work["engines"]) if strategy=="all" else [strategy]
                if not all(n in work["engines"] for n in names):raise ValueError("unknown engine")
                now=int(time.time()*1000)
                # Atomic SQLite backup before changing any positions or stats.
                directory=self.root/"reset_backups";directory.mkdir(exist_ok=True)
                backup=directory/f"paper-before-reset-{now}-{uuid4().hex[:8]}.sqlite3"
                try:
                    with self.connect() as src:
                        dst=sqlite3.connect(backup)
                        try:src.backup(dst)
                        finally:dst.close()
                    for n in names:
                        en=Engine(n,work["groups"],self.settings);en.started_at=now
                        if n=="adaptive_copy":en.groups={**work["groups"],"adaptive":work["adaptive"]}
                        en.equity=[[now,self.settings.capital]]
                        work["engines"][n]=en.snapshot()
                    work.setdefault("reset_log",[]).append({"at":now,"scope":strategy,"backup":backup.name})
                    work["reset_log"]=work["reset_log"][-20:]
                    self.persist(work);self.state=work
                except Exception:
                    # Existing committed state remains untouched if backup/reset fails.
                    raise
                return {"ok":True,"reset":names,"backup":backup.name,"started_at":now}
        finally:self.scan_mutex.release()

    @staticmethod
    def trade_page(engine,page=1,page_size=20,coin="all",direction="all",result="all",sort="latest"):
        rows=list(engine.trades)
        rows=[t for t in rows if (coin=="all" or t["coin"]==coin)
              and (direction=="all" or ("LONG" if t["side"]==1 else "SHORT")==direction)
              and (result=="all" or result=="win" and t["pnl"]>0 or result=="loss" and t["pnl"]<0
                   or result=="flat" and t["pnl"]==0)]
        if sort=="pnl_desc":rows.sort(key=lambda t:(t["pnl"],t["end"]),reverse=True)
        elif sort=="pnl_asc":rows.sort(key=lambda t:(t["pnl"],t["end"]))
        elif sort=="oldest":rows.sort(key=lambda t:t["end"])
        else:rows.sort(key=lambda t:t["end"],reverse=True)
        pages=max(1,(len(rows)+page_size-1)//page_size);page=min(max(1,page),pages)
        return {"strategy":engine.name,"items":rows[(page-1)*page_size:page*page_size],
                "page":page,"page_size":page_size,"pages":pages,"filtered_count":len(rows),
                "filtered_pnl":round(sum(t["pnl"] for t in rows),8),
                "total_retained":len(engine.trades),"lifetime_trades":engine.closed_count,
                "coins":sorted({t["coin"] for t in engine.trades}),
                "filters":{"coin":coin,"direction":direction,"result":result,"sort":sort}}

    def view(self,strategy=None,page=1,page_size=20,coin="all",direction="all",result="all",sort="latest"):
        with self.lock:
            state=deepcopy(self.state);status=deepcopy(self.status)
        engines={k:Engine.restore(s) for k,s in state["engines"].items()}
        summaries=[en.summary() for en in engines.values()]
        active=[s for s in summaries if s["trades"] or s["open_positions"]]
        best=max(active,key=lambda s:s["pnl"]) if active else None
        if strategy is not None and strategy not in engines:raise ValueError("unknown strategy")
        selected=strategy or (best["strategy"] if best else next(iter(engines)))
        return {"mode":"paper_only","version":VERSION,"best_strategy":best["strategy"] if best else None,
          "selected_strategy":selected,"trade_page":self.trade_page(engines[selected],page,page_size,coin,direction,result,sort),
          "reset_log":state.get("reset_log",[]),"status":status,"created":state["created"],"rank_cutoff":state["rank_cutoff"],"groups":state["groups"],"ranking":state["ranking"],
          "strategies":summaries,"positions":{k:en.position_views() for k,en in engines.items()},
          "curves":{k:en.equity[-720:] for k,en in engines.items()},"trades":{k:en.trades[-100:][::-1] for k,en in engines.items()},
          "signals":state["signals"][::-1],"settings":state["settings"],"db_bytes":sum(p.stat().st_size for p in self.root.glob("paper.sqlite3*") if p.is_file())}

    def intelligence(self):
        with self.lock:
            st=deepcopy(self.state)
        ranks=[]
        for wallet,ss in st["shadows"].items():
            row={"wallet":wallet,"selected":wallet in st["adaptive"]}
            for name,s in ss.items():
                en=Engine.restore(s);summary=en.summary()
                row[name]={**summary,"realized_pnl":round(en.gains-en.losses,6),
                           "avg_realized_pnl":round((en.gains-en.losses)/en.closed_count,6) if en.closed_count else None}
            ranks.append(row)
        ranks.sort(key=lambda r:(not r["selected"],-r["copy"]["realized_pnl"],r["wallet"]))
        signals=st["signals"];now=int(time.time()*1000)
        return {"version":VERSION,"upgraded_at":st["upgraded_at"],"max_entry_age_seconds":self.max_entry_age_seconds,
                "monitor":st["monitor"],"last_cycle":st["last_cycle"],"scan_history":self.scan_history(now),
                "wallets":ranks,"adaptive":{"selected":st["adaptive"],"minimum_trades":MIN_ADAPTIVE_TRADES,
                "minimum_pf":MIN_ADAPTIVE_PF,"max_wallets":4},
                "regimes":st["regimes"],"regime_window_minutes":30,"regime_threshold_pct":0.5,
                "latency":{k:latency([(e["observed_at"]-e["t"])/1000 for e in signals if e["kind"]==k])
                           for k in ("open","close")},
                "latency_sample":len(signals),
                "breakdowns":{k:{"retained_trades":len(s["trades"]),"lifetime_trades":s["closed_count"],
                                  **dimensions(s["trades"])} for k,s in st["engines"].items()},
                "notes":["Shadow models start at v1.1; no retroactive positions copied.",
                         "Latency and breakdowns are descriptive, not a causal backtest.",
                         "Gaps show intervals between committed scans, not proven electrical downtime.",
                         "Funding uses observed price proxy; funding errors are counted. SL/TP observes quotes, not intragap extremes."]}
