import json,sqlite3,tempfile,time,unittest
from pathlib import Path
from copy import deepcopy
from ayla.collect import save, DAY
from ayla.engine import Engine, Settings
from ayla.live import Lab
from test_core import signal,fill,GROUPS


class PaperDashboard(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name)
        now=int(time.time()*1000);rows=[]
        for i in range(5):
            t=now-(10-i)*DAY
            rows.extend([fill(t,"B",1,100,0,i*2),fill(t+3600000,"A",1,103,1,i*2+1)])
        save(root/"s.gz",{"end":now-1000,"wallets":{"a":rows}})
        self.lab=Lab(root/"data",root/"s.gz",Settings())
    def tearDown(self):self.tmp.cleanup()

    def test_accounting_open_closed_funding_fees(self):
        e=Engine("direct",GROUPS,Settings(fee=.001,slippage=.001))
        e.tick(1000,{"BTC":100},[signal(100,coin="BTC",i="one")])
        e.tick(2000,{"BTC":120},[signal(1500,"close",coin="BTC",i="one")],{"BTC":.002})
        e.tick(3000,{"ETH":100},[signal(2500,coin="ETH",i="two",side=-1)])
        e.tick(4000,{"ETH":105},[],{"ETH":.003})
        s=e.summary();p=e.position_views()[0]
        self.assertAlmostEqual(s["realized_pnl"],e.trades[0]["pnl"],places=7)
        self.assertAlmostEqual(s["open_pnl"],p["net_pnl"],places=7)
        self.assertAlmostEqual(s["pnl"],s["realized_pnl"]+s["open_pnl"],places=4)
        self.assertAlmostEqual(s["accounting_delta"],0,places=7)
        self.assertAlmostEqual(p["net_pnl"],p["gross_pnl"]-p["entry_fee"]+p["funding"],places=7)
        self.assertEqual(p["mark_price"],105)

    def test_trade_pagination_filter_and_retention(self):
        en=Engine("direct",GROUPS)
        for i in range(130):
            e=dict(coin="BTC" if i%2==0 else "ETH",side=1 if i%2==0 else -1,
                   pnl=1 if i%2==0 else -0.4,end=i,start=i-1)
            en.trades.append(e)
        en.gains=65;en.losses=26;en.closed_count=140
        v=self.lab.trade_page(en,page=7,page_size=20)
        self.assertEqual(v["pages"],7);self.assertEqual(len(v["items"]),10)
        self.assertEqual(v["total_retained"],130);self.assertEqual(v["lifetime_trades"],140)
        self.assertEqual(v["items"][0]["end"],9)
        f=self.lab.trade_page(en,page=1,page_size=100,coin="BTC",direction="LONG",result="win",sort="pnl_desc")
        self.assertEqual(f["filtered_count"],65);self.assertEqual(f["filtered_pnl"],65)
        self.assertTrue(all(t["coin"]=="BTC" for t in f["items"]))
        self.assertEqual(en.summary()["omitted_trades"],10)
        self.lab.state["engines"]["direct"]=en.snapshot()
        d=self.lab.view("direct",page=7,page_size=20)
        self.assertEqual(d["trade_page"]["total_retained"],130)
        self.assertEqual(len(d["trades"]["direct"]),100) # legacy endpoint field

    def test_best_initial_selection_and_explicit_selection(self):
        en=Engine("reverse",GROUPS)
        en.closed_count=2;en.gains=1.4;en.losses=.3;en.balance=201.1
        self.lab.state["engines"]["reverse"]=en.snapshot()
        self.assertEqual(self.lab.view()["selected_strategy"],"reverse")
        self.assertEqual(self.lab.view("direct")["selected_strategy"],"direct")
        self.assertEqual(self.lab.view("direct")["trade_page"]["strategy"],"direct")

    def test_reset_backup_isolated_and_conflict(self):
        en=Engine("direct",GROUPS)
        en.tick(1000,{"BTC":100},[signal(100,coin="BTC",i="one")])
        en.tick(2000,{"BTC":102},[signal(1500,"close",coin="BTC",i="one")])
        self.lab.state["engines"]["direct"]=en.snapshot()
        self.lab.persist(self.lab.state)
        before=json.loads(json.dumps(self.lab.state))
        with self.assertRaises(ValueError):self.lab.reset_paper("direct","WRONG")
        self.assertEqual(json.loads(json.dumps(self.lab.state)),before)
        self.lab.scan_mutex.acquire()
        try:
            with self.assertRaises(RuntimeError):self.lab.reset_paper("all","RESET")
        finally:self.lab.scan_mutex.release()
        result=self.lab.reset_paper("direct","RESET")
        self.assertEqual(result["reset"],["direct"])
        with sqlite3.connect(self.lab.root/"reset_backups"/result["backup"]) as db:
            old=json.loads(db.execute("select payload from state where id=1").fetchone()[0])
        self.assertEqual(old,before)
        self.assertEqual(self.lab.state["engines"]["direct"]["closed_count"],0)
        self.assertEqual(self.lab.state["engines"]["direct"]["balance"],200)
        self.assertEqual(self.lab.state["engines"]["reverse"],before["engines"]["reverse"])
        self.assertEqual(self.lab.state["shadows"],before["shadows"])
        self.assertEqual(self.lab.state["tracked"],before["tracked"])
        self.assertEqual(self.lab.state["groups"],before["groups"])
        self.assertEqual(len(self.lab.reset_paper("all","RESET")["reset"]),11)

if __name__=="__main__":unittest.main()
