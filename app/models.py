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
