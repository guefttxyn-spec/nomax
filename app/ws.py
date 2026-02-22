from fastapi import WebSocket

class WS:
    def __init__(self):
        self.pool: dict[str, WebSocket] = {}
    async def add(self, u, ws):
        await ws.accept(); self.pool[u] = ws
    def remove(self, u):
        self.pool.pop(u, None)
    def online(self, u):
        return u in self.pool
    async def emit(self, u, d):
        ws = self.pool.get(u)
        if ws:
            try: await ws.send_json(d)
            except: self.remove(u)

mgr = WS()
