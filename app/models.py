from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import String, Text, Integer, DateTime, ForeignKey, JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base

def uid(): return str(uuid4())
def now(): return datetime.now(timezone.utc).replace(tzinfo=None)
class User(Base):
    __tablename__='users'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    email: Mapped[str]=mapped_column(String(254),unique=True,index=True)
    name: Mapped[str]=mapped_column(String(100))
    password_hash: Mapped[str]=mapped_column(String(255))
    role: Mapped[str]=mapped_column(String(20),default='unselected')
    profile: Mapped[dict]=mapped_column(JSON,default=dict)
    created_at: Mapped[datetime]=mapped_column(DateTime,default=now)
class Session(Base):
    __tablename__='sessions'
    token_hash: Mapped[str]=mapped_column(String(64),primary_key=True)
    user_id: Mapped[str]=mapped_column(ForeignKey('users.id',ondelete='CASCADE'),index=True)
    expires: Mapped[datetime]=mapped_column(DateTime)
class Chat(Base):
    __tablename__='chats'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    owner_id: Mapped[str]=mapped_column(ForeignKey('users.id'),index=True)
    kind: Mapped[str]=mapped_column(String(20))
    title: Mapped[str]=mapped_column(String(160))
    context: Mapped[dict]=mapped_column(JSON,default=dict)
    created_at: Mapped[datetime]=mapped_column(DateTime,default=now)
class ChatMember(Base):
    __tablename__='chat_members'
    chat_id: Mapped[str]=mapped_column(ForeignKey('chats.id'),primary_key=True)
    user_id: Mapped[str]=mapped_column(ForeignKey('users.id'),primary_key=True)
class Message(Base):
    __tablename__='messages'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    chat_id: Mapped[str]=mapped_column(ForeignKey('chats.id'),index=True)
    author_id: Mapped[str|None]=mapped_column(ForeignKey('users.id'),nullable=True)
    role: Mapped[str]=mapped_column(String(16))
    text: Mapped[str]=mapped_column(Text)
    created_at: Mapped[datetime]=mapped_column(DateTime,default=now)
class Project(Base):
    __tablename__='projects'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    owner_id: Mapped[str]=mapped_column(ForeignKey('users.id'),index=True)
    chat_id: Mapped[str]=mapped_column(ForeignKey('chats.id'),unique=True)
    passport: Mapped[dict]=mapped_column(JSON,default=dict)
    version: Mapped[int]=mapped_column(Integer,default=1)
    status: Mapped[str]=mapped_column(String(24),default='draft')
class Deal(Base):
    __tablename__='deals'
    __table_args__=(UniqueConstraint('project_id','provider_id'),)
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    project_id: Mapped[str]=mapped_column(ForeignKey('projects.id'))
    customer_id: Mapped[str]=mapped_column(ForeignKey('users.id'),index=True)
    provider_id: Mapped[str]=mapped_column(ForeignKey('users.id'),index=True)
    chat_id: Mapped[str|None]=mapped_column(ForeignKey('chats.id'),nullable=True)
    status: Mapped[str]=mapped_column(String(24),default='invited')
    terms: Mapped[dict]=mapped_column(JSON,default=dict)
class AIUsage(Base):
    __tablename__='llm_usage'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    user_id: Mapped[str]=mapped_column(ForeignKey('users.id'),index=True)
    model: Mapped[str]=mapped_column(String(160))
    prompt_tokens: Mapped[int|None]=mapped_column(Integer,nullable=True)
    completion_tokens: Mapped[int|None]=mapped_column(Integer,nullable=True)
    status: Mapped[str]=mapped_column(String(20),default='pending')
    created_at: Mapped[datetime]=mapped_column(DateTime,default=now)
