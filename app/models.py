from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import String, Text, Integer, DateTime, LargeBinary, ForeignKey, ForeignKeyConstraint, JSON, UniqueConstraint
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



class UserAvatar(Base):
    __tablename__ = 'user_avatars'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    pixels: Mapped[bytes] = mapped_column(LargeBinary)
    revision: Mapped[str] = mapped_column(String(36))


class BusinessProfile(Base):
    __tablename__ = 'business_profiles'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    company: Mapped[str] = mapped_column(String(160), default='')
    industry: Mapped[str] = mapped_column(String(120), default='')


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
class MessageFollowUp(Base):
    __tablename__ = 'message_follow_ups'
    message_id: Mapped[str] = mapped_column(ForeignKey('messages.id',ondelete='CASCADE'),primary_key=True)
    content: Mapped[dict] = mapped_column(JSON)


class ChatSend(Base):
    __tablename__ = 'chat_sends'
    chat_id: Mapped[str] = mapped_column(ForeignKey('chats.id', ondelete='CASCADE'), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    attempt_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    user_message_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reply_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class MessageSpeech(Base):
    __tablename__ = 'message_speech'
    message_id: Mapped[str] = mapped_column(ForeignKey('messages.id', ondelete='CASCADE'), primary_key=True)
    variant: Mapped[str] = mapped_column(String(64), primary_key=True)
    attempt_id: Mapped[str] = mapped_column(String(36))
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    mime: Mapped[str | None] = mapped_column(String(32), nullable=True)
    audio: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)


class Project(Base):
    __tablename__='projects'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    owner_id: Mapped[str]=mapped_column(ForeignKey('users.id'),index=True)
    chat_id: Mapped[str]=mapped_column(ForeignKey('chats.id'),unique=True)
    passport: Mapped[dict]=mapped_column(JSON,default=dict)
    version: Mapped[int]=mapped_column(Integer,default=1)
    status: Mapped[str]=mapped_column(String(24),default='draft')
class ProjectPublication(Base):
    __tablename__ = 'project_publications'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(120))
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class MatchRun(Base):
    __tablename__ = 'match_runs'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    project_version: Mapped[int] = mapped_column(Integer)
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class RegistryCandidate(Base):
    __tablename__ = 'registry_candidates'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    card: Mapped[dict] = mapped_column(JSON)


class ProjectVersion(Base):
    __tablename__ = 'project_versions'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    passport: Mapped[dict] = mapped_column(JSON)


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
class DealVersion(Base):
    __tablename__ = 'deal_versions'
    deal_id: Mapped[str] = mapped_column(ForeignKey('deals.id', ondelete='CASCADE'), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    content: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class DealApproval(Base):
    __tablename__ = 'deal_approvals'
    __table_args__ = (
        ForeignKeyConstraint(['deal_id','version'], ['deal_versions.deal_id','deal_versions.version'], ondelete='CASCADE'),
    )
    deal_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), primary_key=True)
    approved_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Pilot(Base):
    __tablename__ = 'pilots'
    __table_args__ = (
        ForeignKeyConstraint(['deal_id','terms_version'], ['deal_versions.deal_id','deal_versions.version']),
        UniqueConstraint('deal_id'),
    )
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    deal_id: Mapped[str] = mapped_column(String(36))
    terms_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24),default='in_progress')
    talent: Mapped[bool] = mapped_column(default=False)
    started_at: Mapped[datetime] = mapped_column(DateTime,default=now)
    due_at: Mapped[datetime] = mapped_column(DateTime)


class ActiveTalentPilot(Base):
    __tablename__ = 'active_talent_pilots'
    provider_id: Mapped[str] = mapped_column(ForeignKey('users.id',ondelete='CASCADE'),primary_key=True)
    pilot_id: Mapped[str] = mapped_column(ForeignKey('pilots.id',ondelete='CASCADE'),unique=True)


class PilotSubmission(Base):
    __tablename__ = 'pilot_submissions'
    __table_args__ = (UniqueConstraint('pilot_id','revision'),)
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    pilot_id: Mapped[str] = mapped_column(ForeignKey('pilots.id',ondelete='CASCADE'))
    revision: Mapped[int] = mapped_column(Integer)
    summary: Mapped[str] = mapped_column(Text)
    results: Mapped[list] = mapped_column(JSON)
    review: Mapped[dict|None] = mapped_column(JSON,nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime,default=now)


class PilotEvidenceAttachment(Base):
    __tablename__ = 'pilot_evidence_attachments'
    submission_id: Mapped[str] = mapped_column(ForeignKey('pilot_submissions.id',ondelete='CASCADE'),primary_key=True)
    metric_index: Mapped[int] = mapped_column(Integer,primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    media_type: Mapped[str] = mapped_column(String(35))
    size: Mapped[int] = mapped_column(Integer)
    checksum: Mapped[str] = mapped_column(String(64))
    contents: Mapped[bytes] = mapped_column(LargeBinary,deferred=True)


class XPEvent(Base):
    __tablename__ = 'xp_events'
    pilot_id: Mapped[str] = mapped_column(ForeignKey('pilots.id',ondelete='CASCADE'),primary_key=True)
    kind: Mapped[str] = mapped_column(String(30),primary_key=True)
    provider_id: Mapped[str] = mapped_column(ForeignKey('users.id'),index=True)
    points: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime,default=now)


class Sandbox(Base):
    __tablename__ = 'sandboxes'
    __table_args__ = (
        ForeignKeyConstraint(['project_id','project_version'], ['project_versions.project_id','project_versions.version']),
        UniqueConstraint('project_id','project_version'),
    )
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    project_id: Mapped[str] = mapped_column(String(36))
    project_version: Mapped[int] = mapped_column(Integer)


class SandboxVersion(Base):
    __tablename__ = 'sandbox_versions'
    sandbox_id: Mapped[str] = mapped_column(ForeignKey('sandboxes.id',ondelete='CASCADE'),primary_key=True)
    version: Mapped[int] = mapped_column(Integer,primary_key=True)
    config: Mapped[dict] = mapped_column(JSON)


class SandboxDocument(Base):
    __tablename__ = 'sandbox_documents'
    __table_args__ = (
        ForeignKeyConstraint(['sandbox_id','version'], ['sandbox_versions.sandbox_id','sandbox_versions.version']),
    )
    id: Mapped[str] = mapped_column(String(36),primary_key=True)
    sandbox_id: Mapped[str] = mapped_column(String(36),index=True)
    version: Mapped[int] = mapped_column(Integer)
    input_hash: Mapped[str] = mapped_column(String(64))
    extraction: Mapped[dict] = mapped_column(JSON)
    reviewed: Mapped[dict|None] = mapped_column(JSON(none_as_null=True),nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime,default=now)


class SandboxGrant(Base):
    __tablename__ = 'sandbox_grants'
    sandbox_id: Mapped[str] = mapped_column(ForeignKey('sandboxes.id',ondelete='CASCADE'),primary_key=True)
    provider_id: Mapped[str] = mapped_column(ForeignKey('users.id',ondelete='CASCADE'),primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class SandboxFeedback(Base):
    __tablename__ = 'sandbox_feedback'
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    sandbox_id: Mapped[str] = mapped_column(ForeignKey('sandboxes.id',ondelete='CASCADE'),index=True)
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime,default=now)


class ProviderEvidence(Base):
    __tablename__ = 'provider_evidence'
    id: Mapped[str] = mapped_column(String(36),primary_key=True)
    provider_id: Mapped[str] = mapped_column(ForeignKey('users.id',ondelete='CASCADE'),index=True)
    title: Mapped[str] = mapped_column(String(160))
    skill: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text)
    media_type: Mapped[str] = mapped_column(String(35))
    file_data: Mapped[bytes] = mapped_column(LargeBinary,deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime,default=now)


class EvidenceReview(Base):
    __tablename__ = 'evidence_reviews'
    evidence_id: Mapped[str] = mapped_column(ForeignKey('provider_evidence.id',ondelete='CASCADE'),primary_key=True)
    reviewer_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    outcome: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(Text)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime,default=now)


class AIUsage(Base):
    __tablename__='llm_usage'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    user_id: Mapped[str]=mapped_column(ForeignKey('users.id'),index=True)
    model: Mapped[str]=mapped_column(String(160))
    prompt_tokens: Mapped[int|None]=mapped_column(Integer,nullable=True)
    completion_tokens: Mapped[int|None]=mapped_column(Integer,nullable=True)
    status: Mapped[str]=mapped_column(String(20),default='pending')
    created_at: Mapped[datetime]=mapped_column(DateTime,default=now)


class TelegramLink(Base):
    __tablename__ = 'telegram_links'
    __table_args__ = (UniqueConstraint('bot_id', 'user_id'),)
    bot_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    telegram_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    active_chat_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class TelegramPairing(Base):
    __tablename__ = 'telegram_pairings'
    bot_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    telegram_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    ticket_hash: Mapped[str] = mapped_column(String(64), unique=True)
    code_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), nullable=True)
    expires: Mapped[datetime] = mapped_column(DateTime)


class TelegramCursor(Base):
    __tablename__ = 'telegram_cursors'
    bot_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    offset: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
