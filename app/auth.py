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
