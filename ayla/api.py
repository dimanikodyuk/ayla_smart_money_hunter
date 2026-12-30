"""Read-only Hyperliquid API: no keys, signing or order endpoints."""
import json, time, urllib.request, urllib.error
from threading import Lock

INFO = "https://api.hyperliquid.xyz/info"
LEADERBOARD = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"

class Client:
    def __init__(self):
        self.lock = Lock()
        self.next_at = 0.
        self.requests = 0
    def get(self, payload=None, url=INFO):
        # Serialize requests and use conservative estimated REST weight.
        with self.lock:
            for attempt in range(3):
                time.sleep(max(0, self.next_at - time.monotonic()))
                try:
                    data = json.dumps(payload).encode() if payload is not None else None
                    req = urllib.request.Request(url, data=data, headers={
                        "Content-Type": "application/json", "User-Agent": "AylaSmartMoney/1.0"})
                    with urllib.request.urlopen(req, timeout=25) as r:
                        result = json.load(r)
                    self.requests += 1
                    kind = (payload or {}).get("type")
                    weight = 20
                    if kind in ("allMids","clearinghouseState"): weight=2
                    if isinstance(result,list):
                        if kind in ("userFillsByTime","userFills","fundingHistory"): weight += len(result)/20
                        if kind=="candleSnapshot": weight += len(result)/60
                    self.next_at = time.monotonic() + max(.23, weight/13)
                    return result
                except (OSError, ValueError) as e:
                    self.next_at = time.monotonic()+min(30, 3*2**attempt)
                    if attempt==2: raise RuntimeError(str(e)) from e
