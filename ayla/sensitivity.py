"""Fixed sensitivity assumptions; not a parameter optimization."""
import argparse,json
from pathlib import Path
from .collect import load
from .backtest import replay
from .engine import Settings
def run(data):
    scenarios=[("base",60,5,25),("higher_cost",60,10,25),("higher_delay",300,5,25),("stress",300,15,25),("smaller_order",60,5,15),("larger_order",60,5,40)]
    return [{"scenario":name,"delay_seconds":delay,"slippage_bps":bps,"order_usd":order,
        "results":replay(data,Settings(order=order,slippage=bps/10000),delay)["strategies"]}
        for name,delay,bps,order in scenarios]
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--snapshot",default="reports/hyperliquid_snapshot.json.gz");p.add_argument("--output",default="reports/sensitivity.json");a=p.parse_args()
    Path(a.output).write_text(json.dumps(run(load(a.snapshot)),ensure_ascii=False,indent=2),encoding="utf-8")
