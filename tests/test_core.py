import unittest
from ayla.engine import Engine,Settings
from ayla.model import events,cycles,rank
from ayla.backtest import replay
def fill(t,side,qty,price,prev,tid,fee=0,coin="BTC"):
    return {"time":t,"side":side,"sz":str(qty),"px":str(price),"startPosition":str(prev),"tid":tid,"fee":str(fee),"feeToken":"USDC","coin":coin}
def signal(t,kind="open",coin="BTC",w="a",i="one",side=1):
    return dict(t=t,kind=kind,coin=coin,wallet=w,id=i,side=side,leader_price=100,leader_notional=12000)
GROUPS={"good":["a","b","c"],"elite":["a"],"bad":["z"]}
class Core(unittest.TestCase):
    def test_partial_reversal(self):
        rows=[fill(1,"B",2,100,0,1,1),fill(2,"B",1,110,2,2,.5),fill(3,"A",1,120,3,3,.5),
              fill(4,"A",3,130,2,4,1),fill(5,"B",1,120,-1,5,.2)]
        es=events("a",rows)
        self.assertEqual([e["kind"] for e in es],["open","close","open","close"])
        self.assertEqual([e["side"] for e in es],[1,1,-1,-1])
        cs=cycles(rows,6)
        self.assertEqual(len(cs),2)
        self.assertAlmostEqual(cs[0]["pnl"],70-2-2/3)
        self.assertAlmostEqual(cs[1]["pnl"],10-1/3-.2)
    def test_incomplete_and_cutoff(self):
        rows=[fill(1,"A",2,110,2,1),fill(2,"B",1,100,0,2),fill(100,"A",1,110,1,3)]
        self.assertEqual(cycles(rows,100),[])
        self.assertEqual(len(cycles(rows,101)),1)
        self.assertEqual(rank({"a":rows},100),[])
    def test_round_trip_costs(self):
        cfg=Settings(capital=200,order=25,fee=.00045,slippage=.0005)
        e=Engine("direct",GROUPS,cfg)
        e.tick(1000,{"BTC":100},[signal(0)])
        e.tick(2000,{"BTC":100},[signal(1000,"close")])
        self.assertEqual(len(e.trades),1);self.assertLess(e.balance,200)
        self.assertAlmostEqual(e.summary()["pnl"],e.trades[0]["pnl"],places=4)
        self.assertEqual(e.summary()["trades"],1)
    def test_funding(self):
        e=Engine("direct",GROUPS,Settings(fee=0,slippage=0))
        e.tick(1000,{"BTC":100},[signal(0)])
        e.tick(2000,{"BTC":100},[],{"BTC":.001})
        e.tick(3000,{"BTC":100},[signal(2000,"close")])
        self.assertAlmostEqual(e.trades[0]["pnl"],-.025)
    def test_no_same_bucket_roundtrip(self):
        e=Engine("direct",GROUPS)
        e.tick(5000,{"BTC":100},[signal(100),signal(200,"close")])
        self.assertEqual(e.positions,{})
        self.assertEqual(e.trades,[])
    def test_consensus_distinct(self):
        e=Engine("consensus2",GROUPS)
        e.tick(1000,{"BTC":100},[signal(0,i="a1"),signal(1,i="a2")])
        self.assertFalse(e.positions)
        e.tick(2000,{"BTC":100},[signal(1000,w="b",i="b1")])
        self.assertTrue(e.positions)
        e.tick(3000,{"BTC":101},[signal(2000,"close",w="b",i="b1")])
        self.assertFalse(e.positions)
    def test_limit_restore(self):
        e=Engine("direct",GROUPS,Settings(capital=200,order=25,max_positions=2))
        e.tick(1000,{"BTC":100,"ETH":100,"SOL":100},[signal(0,coin=c,i=c) for c in ("BTC","ETH","SOL")])
        self.assertEqual(len(e.positions),2)
        e2=Engine.restore(e.snapshot());self.assertEqual(e.summary(),e2.summary())
    def test_close_retry(self):
        e=Engine("direct",GROUPS)
        e.tick(1000,{"BTC":100},[signal(0)])
        e.tick(2000,{},[signal(1000,"close")])
        self.assertTrue(e.positions)
        e.tick(3000,{"BTC":100})
        self.assertFalse(e.positions)
    def test_live_transition_persist(self):
        st={};openrow=fill(1,"B",1,100,0,1)
        a=events("a",[openrow],states=st)
        b=events("a",[fill(2,"A",1,100,1,2)],states=st)
        self.assertEqual(a[0]["id"],b[0]["id"]);self.assertFalse(st)
if __name__=="__main__":unittest.main()
