#!/usr/bin/env python3
"""setup_all.py — NOmax v3.1"""

import os

def w(path, content):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content.strip() + "\n")
    print(f"  [+] {path}")

def main():
    print("=== NOmax v3.1 Setup ===\n")
    for d in ["app", "static", "uploads"]:
        os.makedirs(d, exist_ok=True)

    w("requirements.txt", """
fastapi==0.110.0
uvicorn[standard]==0.29.0
python-jose[cryptography]==3.3.0
passlib[bcrypt]==1.7.4
bcrypt==4.0.1
python-multipart==0.0.9
sqlalchemy==2.0.29
aiosqlite==0.20.0
aiofiles==23.2.1
""")

    w("app/__init__.py", "")

    w("app/config.py", """
import os
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "nomax.db")
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"
SECRET = os.getenv("JWT_SECRET", "NOmax_v3_KEY_CHANGE")
ALGORITHM = "HS256"
TOKEN_TTL = 60 * 24 * 30
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
STATIC_DIR = os.path.join(BASE_DIR, "static")
""")

    w("app/database.py", """
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase
from app.config import DATABASE_URL

engine = create_async_engine(DATABASE_URL, echo=False)
Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

async def init_db():
    async with engine.begin() as c:
        from app.models import User, Message
        await c.run_sync(Base.metadata.create_all)
""")

    w("app/models.py", """
import datetime as dt
from sqlalchemy import Column, Integer, String, Text, DateTime
from app.database import Base

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    display_name = Column(String(100), default="")
    bio = Column(Text, default="")
    avatar_path = Column(String(500), default="")
    theme = Column(String(10), default="dark")
    created_at = Column(DateTime, default=dt.datetime.utcnow)

class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True)
    conv_id = Column(String(200), nullable=False, index=True)
    sender = Column(String(50), nullable=False, index=True)
    receiver = Column(String(50), nullable=False, index=True)
    text = Column(Text, default="")
    image_url = Column(String(500), default="")
    msg_type = Column(String(20), default="text")
    ts = Column(DateTime, default=dt.datetime.utcnow)
""")

    w("app/auth.py", """
from datetime import datetime, timedelta, timezone
from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import SECRET, ALGORITHM, TOKEN_TTL
from app.models import User

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")

def make_token(username):
    return jwt.encode({"sub": username, "exp": datetime.now(timezone.utc) + timedelta(minutes=TOKEN_TTL)}, SECRET, algorithm=ALGORITHM)

def check_token(t):
    try:
        p = jwt.decode(t, SECRET, algorithms=[ALGORITHM])
        u = p.get("sub")
        if not u: raise HTTPException(401, "bad token")
        return u
    except JWTError:
        raise HTTPException(401, "bad token")

async def do_register(s: AsyncSession, username, password):
    r = await s.execute(select(User).where(User.username == username))
    if r.scalar_one_or_none(): raise HTTPException(400, "taken")
    u = User(username=username, password_hash=_pwd.hash(password), display_name=username)
    s.add(u); await s.commit(); await s.refresh(u)
    return u, make_token(u.username)

async def do_login(s: AsyncSession, username, password):
    r = await s.execute(select(User).where(User.username == username))
    u = r.scalar_one_or_none()
    if not u or not _pwd.verify(password, u.password_hash): raise HTTPException(401, "bad creds")
    return u, make_token(u.username)

async def get_user(s: AsyncSession, username):
    r = await s.execute(select(User).where(User.username == username))
    return r.scalar_one_or_none()
""")

    w("app/chat.py", """
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Message

def conv_id(a, b):
    p = sorted([a.lower(), b.lower()])
    return f"dm_{p[0]}_{p[1]}"

async def save_msg(s, sender, receiver, text="", image_url="", msg_type="text"):
    m = Message(conv_id=conv_id(sender, receiver), sender=sender, receiver=receiver,
                text=text, image_url=image_url, msg_type=msg_type)
    s.add(m); await s.commit(); await s.refresh(m)
    return _d(m)

async def history(s, a, b, limit=300):
    cid = conv_id(a, b)
    r = await s.execute(select(Message).where(Message.conv_id == cid).order_by(Message.ts.desc()).limit(limit))
    ms = list(r.scalars().all()); ms.reverse()
    return [_d(m) for m in ms]

async def recent(s, username):
    r = await s.execute(select(Message).where(or_(Message.sender == username, Message.receiver == username)).order_by(Message.ts.desc()))
    seen, out = {}, []
    for m in r.scalars().all():
        other = m.receiver if m.sender == username else m.sender
        if other not in seen:
            seen[other] = 1
            out.append({"username": other, "last": m.text or "[image]", "ts": m.ts.isoformat() if m.ts else "", "conv_id": m.conv_id})
    return out

def _d(m):
    return {"id": m.id, "conv_id": m.conv_id, "sender": m.sender, "receiver": m.receiver,
            "text": m.text, "image_url": m.image_url, "msg_type": m.msg_type,
            "ts": m.ts.isoformat() if m.ts else ""}
""")

    w("app/ws.py", """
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
""")

    w("app/main.py", """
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
""")

    # ═══════════════════════════════════════════════
    # FRONTEND
    # ═══════════════════════════════════════════════

    w("static/index.html", """
<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>NOmax</title>
<link rel="stylesheet" href="/static/style.css">
</head>
<body>

<!-- AUTH -->
<div id="pg-auth" class="page center">
 <div class="card acard">
  <h1 class="brand">NOmax</h1>
  <p class="sub">Private Messenger</p>
  <input id="au" placeholder="username" autocomplete="username">
  <input id="ap" type="password" placeholder="password">
  <div id="ae" class="err"></div>
  <div class="row g8">
   <button class="btn ac" id="b-login">Sign In</button>
   <button class="btn gh" id="b-reg">Register</button>
  </div>
 </div>
</div>

<!-- APP -->
<div id="pg-app" class="page" style="display:none">
<div class="shell">

 <aside id="sb" class="sb">
  <div class="sb-top">
   <span class="brand-s">NOmax</span>
   <button class="ib" id="b-set" title="Settings">&#9881;</button>
   <button class="ib sb-x" id="sb-x">&times;</button>
  </div>
  <div class="sb-search">
   <input id="si" placeholder="Search user ID..." autocomplete="off">
   <div id="sr" class="sr"></div>
  </div>
  <div class="sb-lbl">RECENT</div>
  <ul id="cl" class="cl"></ul>
  <div class="sb-me" id="sb-me-btn">
   <img id="my-av" class="av-s" src="" alt="">
   <div class="sb-me-info">
    <span id="my-un"></span>
    <span id="my-bio" class="sb-me-bio"></span>
   </div>
  </div>
 </aside>

 <main class="main">
  <div id="empty" class="center col">
   <div style="font-size:56px;opacity:.3">&#128172;</div>
   <p class="t2">Search a user ID to chat</p>
  </div>

  <div id="chat" style="display:none" class="chatwrap">
   <div class="ct">
    <button class="ib ham" id="b-ham">&#9776;</button>
    <img id="p-av" class="av-s" src="" alt="">
    <div class="ct-i">
     <span id="p-name"></span>
     <span id="p-st" class="p-st"></span>
    </div>
    <div class="ct-a">
     <button class="ib" id="b-acall">&#128222;</button>
     <button class="ib" id="b-vcall">&#128249;</button>
    </div>
   </div>
   <div id="msgs" class="msgs"></div>
   <div id="typ" class="typ"></div>
   <div class="ibar">
    <button class="ib" id="b-emo">&#128522;</button>
    <button class="ib" id="b-att">&#128206;</button>
    <input type="file" id="fi" accept="image/*" style="display:none">
    <input id="mi" placeholder="Message..." autocomplete="off">
    <button class="btn ac sendb" id="b-snd">&#10148;</button>
   </div>
   <div id="ebox" class="ebox" style="display:none"></div>
  </div>
 </main>
</div>
</div>

<!-- SETTINGS / PROFILE VIEW -->
<div id="md-set" class="overlay" style="display:none">
 <div class="card mcard">
  <h3>My Profile</h3>

  <!-- Profile preview -->
  <div class="prof-preview">
   <img id="s-av" class="av-l" src="" alt="">
   <div class="prof-info">
    <div id="s-prev-name" class="prof-name"></div>
    <div id="s-prev-user" class="prof-user"></div>
    <div id="s-prev-bio" class="prof-bio"></div>
   </div>
  </div>

  <hr class="sep">

  <label>Avatar</label>
  <div class="row g8 arow">
   <button class="btn gh" id="s-av-btn">Choose from device</button>
   <input type="file" id="s-av-fi" accept="image/*" style="display:none">
  </div>

  <label>Username (ID)</label>
  <input id="su">
  <label>Display name</label>
  <input id="sd">
  <label>Bio / Description</label>
  <textarea id="sbio" rows="3" placeholder="Tell about yourself..."></textarea>
  <label>Theme</label>
  <select id="sth">
   <option value="dark">Deep Black</option>
   <option value="light">Pure White</option>
  </select>
  <div id="se" class="err"></div>
  <div class="row g8 mt12">
   <button class="btn ac" id="s-ok">Save</button>
   <button class="btn gh" id="s-no">Cancel</button>
  </div>
 </div>
</div>

<!-- CALL -->
<div id="call-bg" class="overlay call-ov">
 <div id="call-st" class="call-st">Calling...</div>
 <div class="cvids">
  <video id="vl" autoplay muted playsinline></video>
  <video id="vr" autoplay playsinline></video>
 </div>
 <div class="row g8">
  <button class="btn gh" id="b-cam">Camera On</button>
  <button class="btn gh" id="b-scr">Share Screen</button>
  <button class="btn dn" id="b-end">End</button>
 </div>
</div>

<!-- INCOMING -->
<div id="inc" class="inc-c">
 <p id="inc-t"></p>
 <div class="row g8">
  <button class="btn gn" id="inc-y">Accept</button>
  <button class="btn dn" id="inc-n">Reject</button>
 </div>
</div>

<script src="/static/script.js"></script>
</body>
</html>
""")

    w("static/style.css", """
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}

[data-theme="dark"]{
 --bg:#000;--s1:#0a0a0a;--s2:#111;--s3:#1a1a1a;--s4:#222;
 --ac:#7c5cfc;--ah:#9b80ff;--dn:#ef4444;--gn:#22c55e;
 --t0:#f5f5f5;--t1:#aaa;--t2:#555;--bd:#1a1a1a;
 --bo:#1a1a2e;--bm:#18142e;--sh:rgba(0,0,0,.8);
}
[data-theme="light"]{
 --bg:#fff;--s1:#fafafa;--s2:#f0f0f0;--s3:#e4e4e4;--s4:#d0d0d0;
 --ac:#6c5ce7;--ah:#5a4bd1;--dn:#dc2626;--gn:#16a34a;
 --t0:#111;--t1:#555;--t2:#999;--bd:#e0e0e0;
 --bo:#eef;--bm:#ddf;--sh:rgba(0,0,0,.06);
}

body{font-family:-apple-system,'Segoe UI',sans-serif;background:var(--bg);color:var(--t0);height:100dvh;overflow:hidden}

::-webkit-scrollbar{width:4px}
::-webkit-scrollbar-thumb{background:var(--s4);border-radius:2px}

.page{height:100dvh}
.center{display:flex;align-items:center;justify-content:center}
.col{flex-direction:column}
.row{display:flex;align-items:center}
.g8{gap:8px}.mt12{margin-top:12px}
.t2{color:var(--t2)}

.card{background:var(--s1);border:1px solid var(--bd);border-radius:14px;padding:28px;box-shadow:0 8px 40px var(--sh)}
.acard{width:310px;text-align:center}
.mcard{width:380px;max-height:90vh;overflow-y:auto}
.brand{font-size:30px;font-weight:800;color:var(--ac)}
.brand-s{font-size:17px;font-weight:800;color:var(--ac);flex:1}
.sub{font-size:11px;color:var(--t2);margin:2px 0 18px}
.err{color:var(--dn);font-size:11px;min-height:14px;margin:4px 0}

input,select,textarea{width:100%;padding:10px 12px;margin-bottom:8px;background:var(--s2);border:1px solid var(--bd);border-radius:8px;color:var(--t0);font-size:13px;outline:none;font-family:inherit;resize:vertical}
input:focus,select:focus,textarea:focus{border-color:var(--ac)}
label{display:block;font-size:11px;color:var(--t2);margin:8px 0 2px;text-align:left}

.btn{padding:9px 16px;border:none;border-radius:8px;font-size:13px;cursor:pointer;font-weight:500;transition:.12s}
.ac{background:var(--ac);color:#fff}.ac:hover{background:var(--ah)}
.gh{background:var(--s3);color:var(--t1)}.gh:hover{background:var(--s4)}
.dn{background:var(--dn);color:#fff}
.gn{background:var(--gn);color:#fff}
.ib{background:none;border:none;color:var(--t1);font-size:17px;cursor:pointer;padding:5px 7px;border-radius:6px;transition:.1s}
.ib:hover{background:var(--s3)}

/* Profile preview in settings */
.prof-preview{display:flex;align-items:center;gap:14px;padding:14px 0;margin-bottom:4px}
.prof-info{flex:1}
.prof-name{font-size:16px;font-weight:600}
.prof-user{font-size:12px;color:var(--t2);margin-top:1px}
.prof-bio{font-size:12px;color:var(--t1);margin-top:4px;line-height:1.4}
.sep{border:none;border-top:1px solid var(--bd);margin:8px 0 12px}
.arow{margin-bottom:8px}

/* Avatars */
.av-s{width:32px;height:32px;border-radius:50%;object-fit:cover;background:var(--s3);flex-shrink:0}
.av-l{width:64px;height:64px;border-radius:50%;object-fit:cover;background:var(--s3);flex-shrink:0}

/* Layout */
.shell{display:flex;height:100dvh}

.sb{width:260px;min-width:260px;background:var(--s1);border-right:1px solid var(--bd);display:flex;flex-direction:column}
.sb-top{padding:12px 14px;display:flex;align-items:center;gap:6px;border-bottom:1px solid var(--bd)}
.sb-x{display:none}
.sb-search{padding:8px 10px;position:relative}
.sb-search input{margin:0}
.sr{position:absolute;left:10px;right:10px;top:44px;background:var(--s2);border:1px solid var(--bd);border-radius:8px;max-height:180px;overflow-y:auto;z-index:50;display:none}
.sr.open{display:block}
.sr-i{padding:9px 12px;cursor:pointer;font-size:13px;color:var(--t1);display:flex;align-items:center;gap:8px}
.sr-i:hover{background:var(--s3)}
.sr-i small{color:var(--t2)}
.sb-lbl{padding:8px 14px 2px;font-size:9px;text-transform:uppercase;letter-spacing:1.5px;color:var(--t2);font-weight:700}

.cl{list-style:none;flex:1;overflow-y:auto}
.cl li{padding:9px 14px;cursor:pointer;border-left:3px solid transparent;transition:.1s;display:flex;align-items:center;gap:8px}
.cl li:hover{background:var(--s2)}
.cl li.act{background:var(--s3);border-left-color:var(--ac)}
.cl .c-info{flex:1;min-width:0}
.cl .cn{font-size:13px;font-weight:500;display:flex;justify-content:space-between}
.cl .cm{font-size:11px;color:var(--t2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:1px}
.cl .ctime{font-size:9px;color:var(--t2)}

.sb-me{padding:10px 14px;border-top:1px solid var(--bd);display:flex;align-items:center;gap:8px;margin-top:auto;cursor:pointer;transition:.1s}
.sb-me:hover{background:var(--s2)}
.sb-me-info{flex:1;min-width:0}
.sb-me-info span{display:block}
.sb-me-bio{font-size:10px;color:var(--t2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}

/* Chat */
.main{flex:1;display:flex;flex-direction:column;min-width:0;position:relative}
.chatwrap{flex:1;display:flex;flex-direction:column;min-height:0}

.ct{padding:10px 14px;background:var(--s1);border-bottom:1px solid var(--bd);display:flex;align-items:center;gap:8px;flex-shrink:0}
.ct-i{flex:1;display:flex;flex-direction:column}
.ct-i span:first-child{font-size:14px;font-weight:600}
.p-st{font-size:10px;color:var(--t2)}
.ct-a{display:flex;gap:2px}
.ham{display:none}

.msgs{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:3px}
.mr{display:flex;flex-direction:column;max-width:70%}
.mr.own{align-self:flex-end}
.bbl{padding:9px 13px;border-radius:16px;font-size:13.5px;line-height:1.45;word-break:break-word}
.mr:not(.own) .bbl{background:var(--bo);border-top-left-radius:4px}
.mr.own .bbl{background:var(--bm);border-top-right-radius:4px}
.ma{font-size:9px;font-weight:600;color:var(--ac);margin-bottom:1px}
.mtime{font-size:9px;color:var(--t2);text-align:right;margin-top:2px}
.mimg{max-width:240px;border-radius:8px;margin-top:3px;cursor:pointer}
.typ{min-height:16px;padding:0 14px;font-size:11px;color:var(--t2);font-style:italic}

.ibar{padding:8px 10px;border-top:1px solid var(--bd);display:flex;align-items:center;gap:5px;background:var(--s1);flex-shrink:0}
.ibar input[type=text]{flex:1;margin:0}
.sendb{padding:9px 12px;font-size:15px}

.ebox{position:absolute;bottom:56px;left:10px;background:var(--s2);border:1px solid var(--bd);border-radius:10px;padding:8px;display:grid;grid-template-columns:repeat(8,1fr);gap:1px;max-height:180px;overflow-y:auto;z-index:100;box-shadow:0 4px 16px var(--sh)}
.ebox span{font-size:19px;cursor:pointer;padding:3px;border-radius:4px;text-align:center}
.ebox span:hover{background:var(--s4)}

.overlay{position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:200;display:flex;align-items:center;justify-content:center}
.call-ov{display:none;flex-direction:column;gap:14px;background:rgba(0,0,0,.94);z-index:300}
.call-ov.on{display:flex}
.call-st{font-size:17px;color:#fff}
.cvids{display:flex;gap:10px;flex-wrap:wrap;justify-content:center}
.cvids video{width:320px;height:240px;background:#0a0a0a;border-radius:10px;object-fit:cover;display:none}
.cvids video.show{display:block}

.inc-c{display:none;position:fixed;top:14px;right:14px;background:var(--s2);border:2px solid var(--ac);border-radius:12px;padding:16px;z-index:400;text-align:center;box-shadow:0 4px 20px var(--sh)}
.inc-c.on{display:block}
.inc-c p{margin-bottom:8px}

@media(max-width:768px){
 .sb{position:fixed;left:-280px;top:0;bottom:0;z-index:150;width:260px;transition:left .2s;box-shadow:4px 0 20px var(--sh)}
 .sb.open{left:0}
 .sb-x{display:inline-block!important}
 .ham{display:inline-block!important}
 .mr{max-width:86%}
 .cvids video{width:85vw;height:auto}
 .ebox{grid-template-columns:repeat(6,1fr)}
 .mcard{width:92vw}
}
""")

    w("static/script.js", r"""
(function(){
"use strict";

var ws,tok,me,myData={},curTarget,curConv;
var pc,localStream,screenStream,callTgt,callTp,camOn=false;
var EMO="😀😂😍🥰😎🤔😢😡👍👎❤️🔥🎉💯✅❌⭐💬👋🙏💪🤝😇🥳😏🤗😴🤯🥺😱💀👻🤖🐱🐶🦊🐼🦄🌈☀️🌙⚡💎🎵🎮📸💻📱🔒🚀🏆🍕🍔☕🌍✈️😤🫡🫠".match(/./gu)||[];
var ICE=[{urls:"stun:stun.l.google.com:19302"},{urls:"stun:stun1.l.google.com:19302"}];

var $=function(i){return document.getElementById(i)};
var sb=$("sb"),cl=$("cl"),si=$("si"),sr=$("sr");
var msgs=$("msgs"),mi=$("mi"),fi=$("fi"),ebox=$("ebox"),typ=$("typ");
var callBg=$("call-bg"),callSt=$("call-st"),vl=$("vl"),vr=$("vr");
var inc=$("inc"),incT=$("inc-t");

// emoji grid
EMO.forEach(function(e){var s=document.createElement("span");s.textContent=e;s.onclick=function(){mi.value+=e;ebox.style.display="none";mi.focus()};ebox.appendChild(s)});

function setTh(t){document.documentElement.setAttribute("data-theme",t);localStorage.setItem("ntheme",t)}
setTh(localStorage.getItem("ntheme")||"dark");

function esc(s){var d=document.createElement("div");d.textContent=s||"";return d.innerHTML}

// ── AUTH ──
function auth(ep){
 var u=$("au").value.trim(),p=$("ap").value.trim();
 if(!u||!p){$("ae").textContent="Fill both fields";return}
 $("ae").textContent="...";
 fetch("/api/"+ep,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({username:u,password:p})})
 .then(function(r){return r.json().then(function(d){return{ok:r.ok,d:d}})})
 .then(function(r){
  if(!r.ok){$("ae").textContent=r.d.detail||"Error";return}
  tok=r.d.token;me=r.d.username;myData=r.d;
  setTh(r.d.theme||"dark");
  updateMyBar();
  $("pg-auth").style.display="none";$("pg-app").style.display="block";
  wsConnect();loadConvos();
 }).catch(function(){$("ae").textContent="Network error"});
}
$("b-login").onclick=function(){auth("login")};
$("b-reg").onclick=function(){auth("register")};
$("ap").onkeydown=function(e){if(e.key==="Enter")auth("login")};

function updateMyBar(){
 $("my-un").textContent=myData.display_name||myData.username||me;
 $("my-bio").textContent=myData.bio||"";
 if(myData.avatar)$("my-av").src=myData.avatar;
 else $("my-av").src="";
}

// ── WS ──
function wsConnect(){
 var p=location.protocol==="https:"?"wss":"ws";
 ws=new WebSocket(p+"://"+location.host+"/ws?token="+tok);
 ws.onclose=function(){setTimeout(wsConnect,2500)};
 ws.onmessage=function(e){handle(JSON.parse(e.data))};
}
function tx(o){if(ws&&ws.readyState===1)ws.send(JSON.stringify(o))}

function handle(d){
 switch(d.type){
  case"msg":
   var m=d.m;
   if((m.sender===me&&m.receiver===curTarget)||(m.sender===curTarget&&m.receiver===me))addMsg(m);
   loadConvos();
   break;
  case"typing":if(d.from===curTarget)showTyp();break;
  case"pong":if(d.user===curTarget)$("p-st").textContent=d.on?"online":"offline";break;
  case"call":callTgt=d.from;callTp=d.call_type||"audio";incT.textContent=d.from+" calling...";inc.classList.add("on");break;
  case"accept":startPC(true);break;
  case"reject":case"hangup":endCall();break;
  case"offer":onOffer(d);break;
  case"answer":onAnswer(d);break;
  case"ice":onIce(d);break;
 }
}

// ── SEARCH ──
var sT;
si.oninput=function(){
 clearTimeout(sT);var q=si.value.trim();
 if(!q){sr.classList.remove("open");sr.innerHTML="";return}
 sT=setTimeout(function(){
  fetch("/api/search?token="+tok,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({q:q})})
  .then(function(r){return r.json()})
  .then(function(d){
   sr.innerHTML="";
   if(d.results&&d.results.length){
    d.results.forEach(function(u){
     var div=document.createElement("div");div.className="sr-i";
     if(u.avatar){var im=document.createElement("img");im.className="av-s";im.src=u.avatar;div.appendChild(im)}
     var sp=document.createElement("span");sp.innerHTML=esc(u.display_name||u.username)+" <small>@"+esc(u.username)+"</small>";
     div.appendChild(sp);
     div.onclick=function(){openChat(u.username);sr.classList.remove("open");si.value=""};
     sr.appendChild(div);
    });sr.classList.add("open");
   }else{sr.innerHTML='<div class="sr-i"><span style="color:var(--t2)">Not found</span></div>';sr.classList.add("open")}
  });
 },250);
};
document.addEventListener("click",function(e){if(!sr.contains(e.target)&&e.target!==si)sr.classList.remove("open")});

// ── CONVOS ──
function loadConvos(){
 fetch("/api/convos?token="+tok).then(function(r){return r.json()}).then(function(d){
  cl.innerHTML="";
  (d.convos||[]).forEach(function(c){
   var li=document.createElement("li");
   if(c.username===curTarget)li.classList.add("act");
   // fetch avatar for convo user
   var avImg=document.createElement("img");avImg.className="av-s";avImg.src="";
   fetch("/api/user/"+encodeURIComponent(c.username)).then(function(r){return r.json()}).then(function(u){
    if(u.avatar)avImg.src=u.avatar;
   }).catch(function(){});
   li.appendChild(avImg);
   var info=document.createElement("div");info.className="c-info";
   var t="";if(c.ts){var dt=new Date(c.ts);t=dt.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}
   info.innerHTML='<div class="cn"><span>'+esc(c.username)+'</span><span class="ctime">'+t+'</span></div><div class="cm">'+esc(c.last)+'</div>';
   li.appendChild(info);
   li.onclick=function(){openChat(c.username)};
   cl.appendChild(li);
  });
 });
}

// ── OPEN CHAT ──
function openChat(tgt){
 curTarget=tgt;$("empty").style.display="none";$("chat").style.display="flex";
 $("p-name").textContent=tgt;$("p-st").textContent="";$("p-av").src="";
 msgs.innerHTML="";
 // get target info
 fetch("/api/user/"+encodeURIComponent(tgt)).then(function(r){return r.json()}).then(function(u){
  if(u.avatar)$("p-av").src=u.avatar;
  if(u.display_name)$("p-name").textContent=u.display_name+" (@"+u.username+")";
 }).catch(function(){});
 tx({type:"ping",to:tgt});closeSB();

 fetch("/api/history?target="+encodeURIComponent(tgt)+"&token="+tok)
 .then(function(r){return r.json()})
 .then(function(d){curConv=d.conv_id;(d.messages||[]).forEach(function(m){addMsg(m)})});
 loadConvos();
}

// ── MESSAGES ──
function addMsg(m){
 var d=document.createElement("div");d.className="mr"+(m.sender===me?" own":"");
 var b=document.createElement("div");b.className="bbl";
 if(m.sender!==me){var a=document.createElement("div");a.className="ma";a.textContent=m.sender;b.appendChild(a)}
 if(m.msg_type==="image"&&m.image_url){var im=document.createElement("img");im.className="mimg";im.src=m.image_url;im.onclick=function(){window.open(m.image_url)};b.appendChild(im)}
 if(m.text){var tx2=document.createElement("div");tx2.textContent=m.text;b.appendChild(tx2)}
 var tm=document.createElement("div");tm.className="mtime";
 if(m.ts){var dt=new Date(m.ts);tm.textContent=dt.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}
 b.appendChild(tm);d.appendChild(b);msgs.appendChild(d);msgs.scrollTop=msgs.scrollHeight;
}

function sendMsg(){
 var t=mi.value.trim();if(!t||!curTarget)return;
 tx({type:"msg",to:curTarget,text:t});mi.value="";
}
$("b-snd").onclick=sendMsg;
mi.onkeydown=function(e){
 if(e.key==="Enter"){sendMsg();return}
 tx({type:"typing",to:curTarget});
};

var typTm;
function showTyp(){typ.textContent="typing...";clearTimeout(typTm);typTm=setTimeout(function(){typ.textContent=""},2000)}

$("b-att").onclick=function(){fi.click()};
fi.onchange=function(){
 if(!fi.files[0]||!curTarget)return;
 var fd=new FormData();fd.append("file",fi.files[0]);
 fetch("/api/upload",{method:"POST",body:fd}).then(function(r){return r.json()}).then(function(d){
  if(d.url)tx({type:"msg",to:curTarget,text:"",image_url:d.url});
 });fi.value="";
};

$("b-emo").onclick=function(e){e.stopPropagation();ebox.style.display=ebox.style.display==="none"?"grid":"none"};
document.addEventListener("click",function(e){if(!ebox.contains(e.target)&&e.target!==$("b-emo"))ebox.style.display="none"});

$("b-ham").onclick=function(){sb.classList.add("open")};
$("sb-x").onclick=closeSB;
function closeSB(){sb.classList.remove("open")}

// ── SETTINGS ──
function openSettings(){
 fetch("/api/me?token="+tok).then(function(r){return r.json()}).then(function(d){
  $("su").value=d.username||"";
  $("sd").value=d.display_name||"";
  $("sbio").value=d.bio||"";
  $("sth").value=d.theme||"dark";
  // preview
  if(d.avatar)$("s-av").src=d.avatar; else $("s-av").src="";
  $("s-prev-name").textContent=d.display_name||d.username;
  $("s-prev-user").textContent="@"+d.username;
  $("s-prev-bio").textContent=d.bio||"No description yet";
  $("se").textContent="";
  $("md-set").style.display="flex";
 });
}

$("b-set").onclick=openSettings;
$("sb-me-btn").onclick=openSettings;
$("s-no").onclick=function(){$("md-set").style.display="none"};

$("s-ok").onclick=function(){
 fetch("/api/profile?token="+tok,{method:"POST",headers:{"Content-Type":"application/json"},
  body:JSON.stringify({new_username:$("su").value.trim(),display_name:$("sd").value.trim(),bio:$("sbio").value,theme:$("sth").value})
 }).then(function(r){return r.json()}).then(function(d){
  if(d.error){$("se").textContent=d.error;return}
  tok=d.token;me=d.username;myData=d;
  setTh(d.theme||"dark");updateMyBar();
  // update preview live
  $("s-prev-name").textContent=d.display_name||d.username;
  $("s-prev-user").textContent="@"+d.username;
  $("s-prev-bio").textContent=d.bio||"No description yet";
  $("md-set").style.display="none";
 });
};

// Avatar upload from device
$("s-av-btn").onclick=function(){$("s-av-fi").click()};
$("s-av-fi").onchange=function(){
 if(!$("s-av-fi").files[0])return;
 var fd=new FormData();fd.append("file",$("s-av-fi").files[0]);
 fetch("/api/avatar?token="+tok,{method:"POST",body:fd}).then(function(r){return r.json()}).then(function(d){
  if(d.avatar){
   $("s-av").src=d.avatar;
   $("my-av").src=d.avatar;
   myData.avatar=d.avatar;
  }
 });$("s-av-fi").value="";
};

// Live preview while editing
$("sd").oninput=function(){$("s-prev-name").textContent=$("sd").value||$("su").value};
$("su").oninput=function(){$("s-prev-user").textContent="@"+$("su").value};
$("sbio").oninput=function(){$("s-prev-bio").textContent=$("sbio").value||"No description yet"};

// ── WEBRTC ──
$("b-acall").onclick=function(){initC("audio")};
$("b-vcall").onclick=function(){initC("video")};
$("b-end").onclick=function(){tx({type:"hangup",to:callTgt});endCall()};
$("inc-y").onclick=function(){inc.classList.remove("on");tx({type:"accept",to:callTgt});startPC(false)};
$("inc-n").onclick=function(){inc.classList.remove("on");tx({type:"reject",to:callTgt});callTgt=null};

function initC(tp){
 if(!curTarget)return;callTgt=curTarget;callTp=tp;
 tx({type:"call",to:callTgt,call_type:tp});
 callSt.textContent="Calling "+callTgt+"...";
 callBg.classList.add("on");camOn=false;$("b-cam").textContent="Camera On";
}

function startPC(caller){
 callBg.classList.add("on");callSt.textContent="Call: "+callTgt;
 camOn=false;$("b-cam").textContent="Camera On";
 vl.classList.remove("show");vr.classList.remove("show");

 navigator.mediaDevices.getUserMedia({audio:true,video:false})
 .then(function(stream){
  localStream=stream;
  pc=new RTCPeerConnection({iceServers:ICE});
  stream.getTracks().forEach(function(t){pc.addTrack(t,stream)});
  pc.ontrack=function(e){
   vr.srcObject=e.streams[0];
   if(e.streams[0].getVideoTracks().length>0)vr.classList.add("show");
  };
  pc.onicecandidate=function(e){if(e.candidate)tx({type:"ice",to:callTgt,candidate:e.candidate.toJSON()})};
  pc.oniceconnectionstatechange=function(){if(pc&&(pc.iceConnectionState==="disconnected"||pc.iceConnectionState==="failed"))endCall()};
  if(caller){
   pc.createOffer().then(function(o){return pc.setLocalDescription(o)}).then(function(){
    tx({type:"offer",to:callTgt,offer:pc.localDescription.toJSON()});
   });
  }
 }).catch(function(e){console.error(e);endCall()});
}

$("b-cam").onclick=function(){
 if(!pc||!localStream)return;
 if(!camOn){
  navigator.mediaDevices.getUserMedia({video:true}).then(function(vs){
   var vt=vs.getVideoTracks()[0];
   var sender=pc.getSenders().find(function(s){return s.track&&s.track.kind==="video"});
   if(sender){sender.replaceTrack(vt)}else{pc.addTrack(vt,localStream)}
   localStream.addTrack(vt);
   vl.srcObject=localStream;vl.classList.add("show");
   camOn=true;$("b-cam").textContent="Camera Off";
  }).catch(function(e){console.error(e)});
 }else{
  localStream.getVideoTracks().forEach(function(t){t.stop();localStream.removeTrack(t)});
  vl.classList.remove("show");camOn=false;$("b-cam").textContent="Camera On";
 }
};

$("b-scr").onclick=function(){
 if(!pc)return;
 navigator.mediaDevices.getDisplayMedia({video:true}).then(function(ss){
  screenStream=ss;var st=ss.getVideoTracks()[0];
  var sender=pc.getSenders().find(function(s){return s.track&&s.track.kind==="video"});
  if(sender){sender.replaceTrack(st)}else{pc.addTrack(st,ss)}
  vl.srcObject=ss;vl.classList.add("show");
  st.onended=function(){
   vl.classList.remove("show");
   if(camOn){var ct=localStream.getVideoTracks()[0];if(ct&&sender)sender.replaceTrack(ct);vl.srcObject=localStream;vl.classList.add("show")}
  };
 }).catch(function(e){console.error(e)});
};

function onOffer(d){
 if(!pc){callTgt=d.from;startPC(false)}
 var iv=setInterval(function(){
  if(!pc)return;clearInterval(iv);
  pc.setRemoteDescription(new RTCSessionDescription(d.offer))
  .then(function(){return pc.createAnswer()})
  .then(function(a){return pc.setLocalDescription(a)})
  .then(function(){tx({type:"answer",to:d.from,answer:pc.localDescription.toJSON()})});
 },80);
}
function onAnswer(d){if(pc)pc.setRemoteDescription(new RTCSessionDescription(d.answer))}
function onIce(d){if(pc&&d.candidate)pc.addIceCandidate(new RTCIceCandidate(d.candidate)).catch(function(){})}
function endCall(){
 if(pc){pc.close();pc=null}
 if(localStream){localStream.getTracks().forEach(function(t){t.stop()});localStream=null}
 if(screenStream){screenStream.getTracks().forEach(function(t){t.stop()});screenStream=null}
 vl.srcObject=null;vr.srcObject=null;vl.classList.remove("show");vr.classList.remove("show");
 callBg.classList.remove("on");inc.classList.remove("on");callTgt=null;camOn=false;
}

})();
""")

    w("run.bat", """@echo off
pip install -r requirements.txt
python -m app.main
""")

    w("run.sh", """#!/bin/bash
pip install -r requirements.txt
python -m app.main
""")

    print("\n=== Done ===\n")
    print("  pip install -r requirements.txt")
    print("  python -m app.main")
    print("  http://localhost:8000")

if __name__ == "__main__":
    main()