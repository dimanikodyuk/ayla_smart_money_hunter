"""Persistent read-only monitoring and live paper simulation.
SQLite single writer; API errors do not acknowledge unprocessed signals.
"""
import json, os, sqlite3, time, threading
from pathlib import Path
from copy import deepcopy
from .api import Client
from .collect import load, COINS
from .model import events, cohort, rank
from .engine import Engine, STRATEGIES, Settings

class Lab:
    def __init__(self,root,snapshot,settings=None,interval=90):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.db=self.root/"paper.sqlite3";self.snapshot=Path(snapshot);self.interval=interval;self.client=Client()
        self.lock=threading.RLock();self.stop=threading.Event();self.thread=None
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
            self.persist(self.state)
    def connect(self):
        con=sqlite3.connect(self.db,timeout=10);con.execute("PRAGMA journal_mode=WAL");con.execute("PRAGMA busy_timeout=10000");return con
    def persist(self,state,d=None):
        with self.connect() as c:
            c.execute("INSERT INTO state VALUES (1,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",(json.dumps(state,separators=(",",":")),))
            if d:
                c.execute("INSERT OR REPLACE INTO scans VALUES (?,?,?,?)",d)
                c.execute("DELETE FROM scans WHERE t<?",(d[0]-90*86400000,))
    def scan(self):
        with self.lock:
            work=deepcopy(self.state)
            self.status["state"]="scanning"
        start=int(time.time()*1000);detected=[];errors={};wallets=sorted(set().union(*map(set,work["groups"].values())))
        for w in wallets:
            if self.stop.is_set():return
            track=work["tracked"].setdefault(w,{"cursor":work["created"], "seen":[],"active":{}})
            try:
                rows=self.client.get({"type":"userFillsByTime","user":w,"startTime":track["cursor"],"endTime":start,"aggregateByTime":True})
                if not isinstance(rows,list) or len(rows)>=2000:raise RuntimeError("history capped/invalid; manual investigation required")
                unique=[];seen=set(track["seen"])
                for f in sorted(rows,key=lambda f:(int(f["time"]),int(f.get("tid",0)))):
                    key=str(f.get("tid",f.get("hash","")))+":"+f.get("coin","")+":"+str(f.get("sz",""))
                    if int(f["time"])==track["cursor"] and key in seen:continue
                    if int(f["time"])<track["cursor"]:continue
                    unique.append(f)
                new_events=events(w,unique,COINS,track["active"])
                # Never enter using a stale signal after a restart/API outage.
                detected.extend(e for e in new_events if e["kind"]=="close" or start-e["t"]<=600000)
                # Request window is inclusive. Keep only IDs at last successful boundary.
                track["cursor"]=start
                track["seen"]=[str(f.get("tid",f.get("hash","")))+":"+f.get("coin","")+":"+str(f.get("sz","")) for f in rows if int(f["time"])==start]
            except Exception as e:errors[w]=str(e)
        mids=self.client.get({"type":"allMids"})
        prices={c:float(mids[c]) for c in COINS if c in mids and float(mids[c])>0}
        if not prices:raise RuntimeError("no usable market prices")
        now=int(time.time()*1000)
        if work["last_tick"] and now//3600000>work["last_tick"]//3600000:
            # Live funding uses actual published rates, valued at current quote proxy.
            funding={}
            for coin in prices:
                try:
                    rates=self.client.get({"type":"fundingHistory","coin":coin,"startTime":work["last_tick"],"endTime":now})
                    funding[coin]=sum(float(r["fundingRate"]) for r in rates if work["last_tick"]<int(r["time"])<=now)
                except Exception as e:errors["funding:"+coin]=str(e)
        else:funding={}
        for key,s in work["engines"].items():
            en=Engine.restore(s)
            en.tick(now,prices,detected,funding)
            # Bounded retention for RPi. Lifetime balance/fees/drawdown remain.
            en.equity=en.equity[-3000:];en.trades=en.trades[-2000:]
            work["engines"][key]=en.snapshot()
        work["signals"]=(work["signals"]+[{**e,"observed_at":now} for e in detected])[-200:]
        work["last_tick"]=now
        with self.lock:
            self.persist(work,(now,len(wallets),len(detected),len(errors)));self.state=work
            self.status.update(state="ok" if not errors else "partial",last_scan=now,errors=errors,api_requests=self.client.requests,wallets=len(wallets),signals=len(detected))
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
    def view(self):
        with self.lock:
            state=deepcopy(self.state);status=deepcopy(self.status)
        engines={k:Engine.restore(s) for k,s in state["engines"].items()}
        return {"mode":"paper_only","status":status,"created":state["created"],"rank_cutoff":state["rank_cutoff"],"groups":state["groups"],"ranking":state["ranking"],
          "strategies":[en.summary() for en in engines.values()],"positions":{k:list(en.positions.values()) for k,en in engines.items()},
          "curves":{k:en.equity[-720:] for k,en in engines.items()},"trades":{k:en.trades[-100:][::-1] for k,en in engines.items()},
          "signals":state["signals"][::-1],"settings":state["settings"],"db_bytes":sum(p.stat().st_size for p in self.root.glob("paper.sqlite3*") if p.is_file())}
