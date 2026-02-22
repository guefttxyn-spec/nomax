import json, os, uuid, shutil
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import select
from app.database import init_db, Session
from app.auth import do_register, do_login, check_token, get_user, make_token
from app.models import User
from app.chat import save_msg, history, recent, conv_id
from app.ws import mgr
from app.config import STATIC_DIR, UPLOAD_DIR

@asynccontextmanager
async def lifespan(a):
    await init_db(); yield

app = FastAPI(lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

class Auth(BaseModel):
    username: str
    password: str

class Search(BaseModel):
    q: str

class ProfileUp(BaseModel):
    display_name: str = ""
    bio: str = ""
    theme: str = ""
    new_username: str = ""

def _u(u):
    return {"username": u.username, "display_name": u.display_name, "bio": u.bio or "",
            "avatar": u.avatar_path or "", "theme": u.theme or "dark"}

@app.post("/api/register")
async def reg(r: Auth):
    async with Session() as s:
        u, t = await do_register(s, r.username.strip().lower(), r.password)
        return {"token": t, **_u(u)}

@app.post("/api/login")
async def log(r: Auth):
    async with Session() as s:
        u, t = await do_login(s, r.username.strip().lower(), r.password)
        return {"token": t, **_u(u)}

@app.post("/api/search")
async def search(r: Search, token: str = Query(...)):
    me = check_token(token)
    q = r.q.strip().lower()
    if not q: return {"results": []}
    async with Session() as s:
        res = await s.execute(select(User).where(User.username.contains(q)))
        return {"results": [_u(u) for u in res.scalars().all() if u.username != me]}

@app.get("/api/me")
async def me_ep(token: str = Query(...)):
    me = check_token(token)
    async with Session() as s:
        u = await get_user(s, me)
        return _u(u) if u else {"error": "not found"}

@app.get("/api/user/{username}")
async def user_info(username: str):
    async with Session() as s:
        u = await get_user(s, username)
        return _u(u) if u else {"error": "not found"}

@app.post("/api/profile")
async def profile(r: ProfileUp, token: str = Query(...)):
    me = check_token(token)
    async with Session() as s:
        u = await get_user(s, me)
        if not u: return {"error": "not found"}
        if r.display_name: u.display_name = r.display_name
        if r.bio is not None: u.bio = r.bio
        if r.theme in ("dark", "light"): u.theme = r.theme
        if r.new_username:
            nu = r.new_username.strip().lower()
            if nu != me:
                c = await s.execute(select(User).where(User.username == nu))
                if c.scalar_one_or_none(): return {"error": "taken"}
                u.username = nu
        await s.commit(); await s.refresh(u)
        return {"token": make_token(u.username), **_u(u)}

@app.post("/api/avatar")
async def avatar(token: str = Query(...), file: UploadFile = File(...)):
    me = check_token(token)
    ext = os.path.splitext(file.filename)[1] or ".png"
    name = f"av_{me}_{uuid.uuid4().hex[:8]}{ext}"
    path = os.path.join(UPLOAD_DIR, name)
    with open(path, "wb") as f: shutil.copyfileobj(file.file, f)
    url = f"/uploads/{name}"
    async with Session() as s:
        u = await get_user(s, me)
        if u: u.avatar_path = url; await s.commit()
    return {"avatar": url}

@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    ext = os.path.splitext(file.filename)[1]
    name = f"{uuid.uuid4().hex}{ext}"
    with open(os.path.join(UPLOAD_DIR, name), "wb") as f: shutil.copyfileobj(file.file, f)
    return {"url": f"/uploads/{name}"}

@app.get("/api/convos")
async def convos(token: str = Query(...)):
    me = check_token(token)
    async with Session() as s: return {"convos": await recent(s, me)}

@app.get("/api/history")
async def hist(target: str = Query(...), token: str = Query(...)):
    me = check_token(token)
    async with Session() as s:
        return {"messages": await history(s, me, target), "conv_id": conv_id(me, target)}

@app.websocket("/ws")
async def ws_ep(ws: WebSocket, token: str = Query(...)):
    try: me = check_token(token)
    except: await ws.close(4001); return
    await mgr.add(me, ws)
    try:
        while True:
            raw = await ws.receive_text()
            d = json.loads(raw)
            t = d.get("type")
            if t == "msg":
                tgt = d.get("to", "")
                async with Session() as s:
                    m = await save_msg(s, me, tgt, d.get("text", ""), d.get("image_url", ""), "image" if d.get("image_url") else "text")
                p = {"type": "msg", "m": m}
                await mgr.emit(me, p); await mgr.emit(tgt, p)
            elif t == "typing":
                await mgr.emit(d.get("to", ""), {"type": "typing", "from": me})
            elif t == "ping":
                tgt = d.get("to", "")
                await mgr.emit(me, {"type": "pong", "user": tgt, "on": mgr.online(tgt)})
            elif t in ("offer", "answer", "ice", "call", "accept", "reject", "hangup"):
                tgt = d.get("to")
                if tgt:
                    fwd = dict(d); fwd["from"] = me
                    await mgr.emit(tgt, fwd)
    except WebSocketDisconnect: pass
    except Exception as e: print(f"[WS] {me}: {e}")
    finally: mgr.remove(me)

app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get("/")
async def idx(): return FileResponse(os.path.join(STATIC_DIR, "index.html"))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
