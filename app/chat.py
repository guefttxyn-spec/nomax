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
