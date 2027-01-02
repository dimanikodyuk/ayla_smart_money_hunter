import json
import sqlite3
import tempfile
import time
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from ayla.collect import save, DAY
from ayla.engine import Engine, Settings, STRATEGIES, PAPER_STRATEGIES
from ayla.live import Lab, fetch_fills
from ayla.intelligence import adaptive_wallets, market_regimes, dimensions
from test_core import fill, signal, GROUPS


class Fake:
    requests=0
    def __init__(self, rows=(), fail_mids=False):
        self.rows=list(rows);self.fail_mids=fail_mids
    def get(self,payload):
        self.requests+=1
        if payload["type"]=="allMids":
            if self.fail_mids:raise RuntimeError("offline")
            return {"BTC":"100"}
        if payload["type"]=="userFillsByTime":
            return [f for f in self.rows if payload["startTime"]<=f["time"]<=payload["endTime"]]
        return []


class Intelligence(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.now=int(time.time()*1000)
        self.settings=Settings()
        rows=[]
        for i in range(10):
            t=self.now-(20-i)*DAY
            rows.extend([fill(t,"B",1,100,0,i*2),fill(t+3600000,"A",1,103,1,i*2+1)])
        save(self.root/"s.gz",{"end":self.now-1000,"wallets":{"a":rows}})
    def tearDown(self):self.tmp.cleanup()
    def lab(self):
        return Lab(self.root/"data",self.root/"s.gz",self.settings)

    def test_migrate_v1_and_preserve_open_and_pnl(self):
        groups=dict(good=["a"],elite=["a"],bad=[])
        old={}
        for name in STRATEGIES:
            en=Engine(name,groups,self.settings)
            en.tick(self.now-2000,{"BTC":100},[signal(self.now-3000,i="cycle")])
            old[name]=en.snapshot();old[name].pop("started_at",None)
        state=dict(settings=vars(self.settings),created=self.now-10000,rank_cutoff=self.now-5000,
                   ranking=[],groups=groups,tracked={"a":{"cursor":self.now-1000,"seen":[],"active":{"BTC":"cycle"}}},
                   engines=old,last_tick=self.now-1000,signals=[])
        (self.root/"data").mkdir()
        with sqlite3.connect(self.root/"data/paper.sqlite3") as db:
            db.execute("CREATE TABLE state(id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT NOT NULL)")
            db.execute("INSERT INTO state VALUES(1,?)",(json.dumps(state),))
        lab=self.lab()
        self.assertEqual(set(lab.state["engines"]),set(PAPER_STRATEGIES))
        for name in STRATEGIES:
            for field,value in old[name].items():self.assertEqual(lab.state["engines"][name][field],value)
        self.assertEqual(lab.state["tracked"],state["tracked"])
        self.assertEqual(lab.state["engines"]["adaptive_copy"]["balance"],200)
        self.assertEqual(lab.state["shadows"]["a"]["copy"]["closed_count"],0)
        lab2=self.lab()
        self.assertEqual(lab2.state,lab.state)

    def test_stale_entry_skipped_but_delayed_exit_processed(self):
        lab=self.lab()
        base=self.now+1000
        with patch("ayla.live.time.time",return_value=base/1000):
            lab.client=Fake([fill(base,"B",1,100,0,10)])
            lab.scan()
        self.assertIn("BTC",lab.state["engines"]["direct"]["positions"])
        # Recover a leader exit and an ancient new opening. The exit remains actionable.
        later=base+3_600_000
        with patch("ayla.live.time.time",return_value=later/1000):
            lab.client=Fake([fill(base+1000,"A",1,101,1,11),
                             fill(base+2000,"B",1,102,0,12)])
            lab.scan()
        self.assertFalse(lab.state["engines"]["direct"]["positions"])
        self.assertEqual(lab.state["engines"]["direct"]["closed_count"],1)
        self.assertEqual(lab.state["monitor"]["stale_opens"],1)
        self.assertGreater(lab.state["engines"]["direct"]["trades"][-1]["exit_delay_seconds"],3500)
        self.assertEqual(lab.state["shadows"]["a"]["copy"]["closed_count"],1)
        self.assertEqual(lab.state["tracked"]["a"]["cursor"],later)
        self.assertEqual(self.lab().state["tracked"],lab.state["tracked"])

    def test_roundtrip_and_failed_market_commit(self):
        lab=self.lab();base=self.now+10000
        rows=[fill(base-2000,"B",1,100,0,1),fill(base-1000,"A",1,100,1,2)]
        original=deepcopy(lab.state)
        with patch("ayla.live.time.time",return_value=base/1000):
            lab.client=Fake(rows,True)
            with self.assertRaises(RuntimeError):lab.scan()
            self.assertEqual(lab.state,original)
            lab.client=Fake(rows);lab.scan()
        self.assertFalse(lab.state["engines"]["direct"]["positions"])
        self.assertEqual(lab.state["monitor"]["roundtrips"],1)
        self.assertEqual(lab.state["engines"]["direct"]["closed_count"],0)
        self.assertEqual(len(lab.state["signals"]),2)

    def test_history_window_split_no_duplicate(self):
        rows=[fill(i,"B",1,100,0,i) for i in range(3000)]
        class Capped(Fake):
            def get(self,payload):return super().get(payload)[:2000]
        result=fetch_fills(Capped(rows),"a",0,2999)
        self.assertEqual([r["tid"] for r in result],list(range(3000)))
        with self.assertRaises(RuntimeError):
            fetch_fills(Capped([fill(1,"B",1,100,0,i) for i in range(2000)]),"a",1,1)

    def test_adaptive_gates_and_reverse_sl(self):
        def copy(n,g,l):return {"copy":{"closed_count":n,"gains":g,"losses":l}}
        shadows={"a":copy(9,9,1),"b":copy(10,1,2),"c":copy(10,10,1),"d":copy(10,10,9),"e":copy(10,2,0)}
        self.assertEqual(adaptive_wallets(shadows),["c","e"])
        e=Engine("reverse_sl_tp",GROUPS)
        e.tick(1000,{"BTC":100},[signal(1,w="z")])
        self.assertEqual(e.positions["BTC"]["side"],-1)
        e.tick(2000,{"BTC":103},[])
        self.assertEqual(e.trades[-1]["reason"],"SL")
        e=Engine("short_only",GROUPS)
        e.tick(1000,{"BTC":100},[signal(1,side=1)])
        self.assertFalse(e.positions)
        e.tick(2000,{"BTC":100},[signal(1100,side=-1,i="two")])
        self.assertEqual(e.positions["BTC"]["side"],-1)

    def test_regime_requires_continuity(self):
        h={}
        for i in range(21):
            r=market_regimes(h,i*90000,{"BTC":100+i*.05})
        self.assertEqual(r["BTC"]["regime"],"up")
        r=market_regimes(h,4_000_000,{"BTC":105})
        self.assertEqual(r["BTC"]["regime"],"unknown")

    def test_breakdowns_do_not_fake_old_fields(self):
        rows=[{"coin":"BTC","side":1,"wallet":"a","pnl":1.0,"delay_seconds":40},
              {"coin":"BTC","side":-1,"wallet":"b","pnl":-0.5,"delay_seconds":190}]
        out=dimensions(rows)
        self.assertEqual(out["coin"][0]["pnl"],.5)
        self.assertEqual(out["exit_delay"][0]["key"],"unknown")
        self.assertEqual(out["regime"][0]["key"],"unknown")

if __name__=="__main__":unittest.main()
