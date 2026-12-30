import tempfile, unittest, time
from pathlib import Path
from ayla.collect import save, DAY
from ayla.live import Lab
from ayla.engine import Settings
from test_core import fill
class Fake:
    requests=0
    def __init__(self,now):self.now=now;self.round=0
    def get(self, payload=None, url=None):
        self.requests+=1
        if payload["type"]=="allMids":return {"BTC":"100"}
        if payload["type"]=="userFillsByTime":
            t=payload["endTime"]
            if self.round==0:return [fill(t,"B",1,100,0,100)]
            return [fill(t,"A",1,100,1,101)]
        return []
class Live(unittest.TestCase):
    def test_restart_persisted_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); now=int(time.time()*1000)
            rows=[]
            for i in range(5):
                start=now-(10-i)*DAY
                rows.extend([fill(start,"B",1,100,0,i*2),fill(start+3600000,"A",1,103,1,i*2+1)])
            save(p/"s.gz",{"end":now-1000,"wallets":{"a":rows}})
            lab=Lab(p/"data",p/"s.gz",Settings())
            self.assertEqual(lab.state["groups"]["good"],["a"])
            lab.client=Fake(now);lab.scan()
            self.assertEqual(len(lab.state["engines"]["direct"]["positions"]),1)
            lab2=Lab(p/"data",p/"s.gz",Settings());self.assertEqual(lab2.state["engines"]["direct"]["positions"],lab.state["engines"]["direct"]["positions"])
            lab2.client=Fake(now);lab2.client.round=1;lab2.scan()
            self.assertEqual(len(lab2.state["engines"]["direct"]["positions"]),0)
            self.assertEqual(lab2.state["engines"]["direct"]["closed_count"],1)
if __name__=="__main__":unittest.main()
