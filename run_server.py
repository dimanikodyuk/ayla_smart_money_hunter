import os, json
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel
from typing import Literal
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
def index():return FileResponse(ROOT/"static/index.html",headers={"Cache-Control":"no-store"})
@app.get("/api/health")
def health():
    return {"service":"ayla-smart-money-hunter","mode":"paper","version":VERSION,"state":LAB.status["state"] if LAB else "starting"}
@app.get("/api/paper")
def paper(strategy:str|None=None,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),
          coin:str="all",direction:Literal["all","LONG","SHORT"]="all",
          result:Literal["all","win","loss","flat"]="all",
          sort:Literal["latest","oldest","pnl_desc","pnl_asc"]="latest"):
    try:return LAB.view(strategy,page,page_size,coin,direction,result,sort)
    except ValueError as e:raise HTTPException(400,str(e))
class PaperReset(BaseModel):
    strategy:str
    confirmation:str
@app.post("/api/paper/reset")
def reset_paper(body:PaperReset,request:Request):
    # Same-origin browser protection; app is a trusted-LAN-only interface, not authenticated.
    origin=request.headers.get("origin")
    if origin and origin.rstrip("/")!=str(request.base_url).rstrip("/"):
        raise HTTPException(403,"Origin not allowed")
    try:return LAB.reset_paper(body.strategy,body.confirmation)
    except ValueError as e:raise HTTPException(400,str(e))
    except RuntimeError as e:raise HTTPException(409,str(e))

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
