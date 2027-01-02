import os, json
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from ayla.live import Lab, VERSION
from ayla.engine import Settings

ROOT=Path(__file__).resolve().parent
SNAP=Path(os.getenv("AYLA_SNAPSHOT",str(ROOT/"reports/hyperliquid_snapshot.json.gz")))
REPORT=Path(os.getenv("AYLA_REPORT",str(ROOT/"reports/backtest.json")))
LAB=None
@asynccontextmanager
async def lifespan(app):
    global LAB
    LAB=Lab(os.getenv("AYLA_DATA_DIR",str(ROOT/"data")),SNAP,
        Settings(capital=float(os.getenv("AYLA_CAPITAL","200")),order=float(os.getenv("AYLA_ORDER","25"))),
        interval=max(60,int(os.getenv("AYLA_SCAN_INTERVAL","90"))),
        max_entry_age_seconds=max(1,int(os.getenv("AYLA_MAX_ENTRY_AGE_SECONDS","180"))))
    if os.getenv("AYLA_DISABLE_SCAN")!="1":LAB.start()
    yield
    LAB.close()
app=FastAPI(title="Ayla Smart Money Hunter",version=VERSION,lifespan=lifespan)
app.mount("/static",StaticFiles(directory=ROOT/"static"),name="static")
@app.get("/",include_in_schema=False)
def index():return FileResponse(ROOT/"static/index.html")
@app.get("/api/health")
def health():
    return {"service":"ayla-smart-money-hunter","mode":"paper","version":VERSION,"state":LAB.status["state"] if LAB else "starting"}
@app.get("/api/paper")
def paper():return LAB.view()
@app.get("/api/intelligence")
def intelligence():return LAB.intelligence()
@app.get("/api/backtest")
def report():
    if not REPORT.exists():raise HTTPException(404,"Backtest report missing")
    return json.loads(REPORT.read_text(encoding="utf-8"))
@app.get("/api/diagnostics")
def diagnostics():
    d=LAB.view()
    d.update(intelligence=LAB.intelligence(),version=VERSION,snapshot=SNAP.name,report=REPORT.name,interval_seconds=LAB.interval,real_trading=False)
    return d
@app.get("/api/diagnostics/download")
def diag_download():
    from fastapi.responses import JSONResponse
    return JSONResponse(diagnostics(),headers={"Content-Disposition":'attachment; filename="ayla-smart-money-diagnostics.json"'})
if __name__=="__main__":
    import uvicorn
    uvicorn.run(app,host=os.getenv("AYLA_HOST","0.0.0.0"),port=int(os.getenv("AYLA_PORT","8104")),log_level="info")
