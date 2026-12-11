from contextlib import asynccontextmanager
from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import uuid4
from time import perf_counter
import logging
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, update, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DBSession
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from app import config, models as m, schemas as s
from app.db import Base, engine, get_db
from app.services import context, llm, matching

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine) # starter only; replace with Alembic before production
    yield
app=FastAPI(title='BizIT starter',lifespan=lifespan, docs_url='/docs' if config.APP_ENV=='development' else None, redoc_url=None, openapi_url='/openapi.json' if config.APP_ENV=='development' else None)
static=Path(__file__).parent/'static'
app.mount('/static',StaticFiles(directory=static),name='static')
ph=PasswordHasher()
COOKIE='bizit_session'
log=logging.getLogger('uvicorn.error')
def digest(t): return sha256(t.encode()).hexdigest()
@app.middleware('http')
async def safety(request,call_next):
    if request.url.path.startswith('/api/') and request.method not in ('GET','HEAD','OPTIONS') and request.headers.get('x-bizit-request')!='1':
        return JSONResponse({'detail':'Required same-origin request header'},status_code=403)
    rid=uuid4().hex; started=perf_counter()
    try:
        r=await call_next(request)
    except Exception:
        log.error('request_id=%s method=%s unexpected_failure',rid,request.method)
        raise
    r.headers['X-Request-ID']=rid
    if request.url.path.startswith('/api/') and r.status_code>=400:
        log.warning('request_id=%s method=%s status=%s duration_ms=%.0f',rid,request.method,r.status_code,(perf_counter()-started)*1000)
    r.headers['X-Content-Type-Options']='nosniff'
    r.headers['X-Frame-Options']='DENY'
    r.headers['Content-Security-Policy']="default-src 'self'; style-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    # Swagger uses its standard CDN assets and inline initialization; scope this exception to local development docs.
    if config.APP_ENV=='development' and request.url.path=='/docs':
        r.headers['Content-Security-Policy']="default-src 'self'; script-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; style-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; img-src 'self' data: https://fastapi.tiangolo.com; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    if request.url.path.startswith('/api/'): r.headers['Cache-Control']='no-store'
    return r
@app.get('/')
def index(): return FileResponse(static/'index.html')
@app.get('/api/health')
def health(): return {'status':'ok','ai_configured':bool(not config.BIZIT_LOCAL_DEMO and config.POLZA_API_KEY and config.AI_SYNTHETIC_ONLY_ACK),'model':config.POLZA_MODEL,'stage':'starter','local_demo':config.BIZIT_LOCAL_DEMO}
def get_user(request:Request,db:DBSession=Depends(get_db)):
    token=request.cookies.get(COOKIE,'')
    sess=db.get(m.Session,digest(token)) if token else None
    if not sess or sess.expires<=m.now(): raise HTTPException(401,'Войдите в аккаунт')
    u=db.get(m.User,sess.user_id)
    if not u: raise HTTPException(401,'Войдите в аккаунт')
    return u
def public_user(u): return {'id':u.id,'name':u.name,'email':u.email,'role':u.role,'profile':u.profile}
def login_session(u,request,response,db):
    old=request.cookies.get(COOKIE)
    if old:
        sess=db.get(m.Session,digest(old))
        if sess: db.delete(sess)
    token=token_urlsafe(32)
    db.add(m.Session(token_hash=digest(token),user_id=u.id,expires=m.now()+timedelta(days=7)))
    db.commit(); response.set_cookie(COOKIE,token,httponly=True,secure=config.COOKIE_SECURE,samesite='lax',max_age=7*86400,path='/')
    return public_user(u)
@app.post('/api/auth/register',status_code=201)
def register(body:s.Register,request:Request,response:Response,db:DBSession=Depends(get_db)):
    u=m.User(name=body.name.strip(),email=body.email.casefold().strip(),password_hash=ph.hash(body.password),profile={})
    db.add(u)
    try: db.flush(); return login_session(u,request,response,db)
    except IntegrityError: db.rollback(); raise HTTPException(409,'Аккаунт уже существует')
@app.post('/api/auth/login')
def login(body:s.Login,request:Request,response:Response,db:DBSession=Depends(get_db)):
    u=db.scalar(select(m.User).where(m.User.email==body.email.casefold().strip()))
    try:
        if not u or not ph.verify(u.password_hash,body.password): raise HTTPException(401,'Неверный логин или пароль')
    except (VerificationError,InvalidHashError): raise HTTPException(401,'Неверный логин или пароль')
    return login_session(u,request,response,db)
@app.post('/api/auth/logout')
def logout(request:Request,response:Response,db:DBSession=Depends(get_db)):
    token=request.cookies.get(COOKIE,''); sess=db.get(m.Session,digest(token)) if token else None
    if sess: db.delete(sess); db.commit()
    response.delete_cookie(COOKIE,path='/'); return {'ok':True}
@app.get('/api/me')
def me(u:m.User=Depends(get_user)): return public_user(u)
@app.put('/api/me/role')
def role(body:s.Role,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    u.role=body.role; db.commit(); return public_user(u)
def visible_chat_kinds(role):
    private_kind = {'customer': 'diagnostic', 'provider': 'scoring'}.get(role)
    return ('project', private_kind) if private_kind else ('project',)

def member(db,u,cid):
    c=db.get(m.Chat,cid)
    if not c or c.kind not in visible_chat_kinds(u.role) or not db.get(m.ChatMember,(cid,u.id)): raise HTTPException(404,'Чат не найден')
    return c
def chat_out(c): return {'id':c.id,'title':c.title,'kind':c.kind,'context':c.context}
def project_out(p): return {'id':p.id,'chat_id':p.chat_id,'passport':p.passport,'version':p.version,'status':p.status}
def own_project(db,u,pid):
    p=db.get(m.Project,pid)
    if not p or p.owner_id!=u.id or u.role!='customer': raise HTTPException(404,'Задача не найдена')
    return p
@app.get('/api/chats')
def chats(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    query = select(m.Chat).join(m.ChatMember).where(
        m.ChatMember.user_id == u.id, m.Chat.kind.in_(visible_chat_kinds(u.role))
    ).order_by(m.Chat.created_at.desc())
    return [chat_out(c) for c in db.scalars(query)]
@app.post('/api/chats',status_code=201)
def create_chat(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role not in ('customer','provider'): raise HTTPException(409,'Выберите роль')
    kind='diagnostic' if u.role=='customer' else 'scoring'
    c=m.Chat(owner_id=u.id,kind=kind,title='Новая задача' if kind=='diagnostic' else 'Профиль исполнителя',context={})
    db.add(c); db.flush(); db.add(m.ChatMember(chat_id=c.id,user_id=u.id)); db.commit(); return chat_out(c)
@app.get('/api/chats/{cid}/messages')
def messages(cid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    c=member(db,u,cid)
    msgs=db.scalars(select(m.Message).where(m.Message.chat_id==cid).order_by(m.Message.created_at,m.Message.id)).all()
    return {'chat':chat_out(c),'messages':[{'id':x.id,'role':x.role,'text':x.text,'mine':x.author_id==u.id,'created_at':x.created_at.isoformat()+'Z'} for x in msgs]}
@app.post('/api/chats/{cid}/messages')
async def send(cid:str,body:s.TextIn,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    c=member(db,u,cid)
    if not body.text.strip(): raise HTTPException(422,'Пустое сообщение')
    if c.kind=='project':
        db.add(m.Message(chat_id=cid,author_id=u.id,role='user',text=body.text)); db.commit(); return {'ok':True}
    # Do not silently overwrite an approved project; start a new chat for changes in starter.
    project=db.scalar(select(m.Project).where(m.Project.chat_id==cid))
    if project and project.status=='confirmed': raise HTTPException(409,'Задача подтверждена. Изменения — через новый чат в этой версии.')
    if c.owner_id!=u.id: raise HTTPException(403,'Недоступно')
    count=db.scalar(select(func.count()).select_from(m.AIUsage).where(m.AIUsage.user_id==u.id,m.AIUsage.created_at>=m.now()-timedelta(days=1)))
    if count>=config.AI_DAILY_CALL_LIMIT: raise HTTPException(429,'Лимит AI-запросов')
    recent = select(m.Message).where(m.Message.chat_id == cid).order_by(
        m.Message.created_at.desc(), m.Message.id.desc()
    )
    old=db.scalars(recent.limit(8)).all()
    history=[{'role':x.role,'content':x.text} for x in reversed(old)]
    usage=m.AIUsage(user_id=u.id,model=config.POLZA_MODEL,status='pending'); db.add(usage); db.commit()
    prompt_context = context.build_context(c.kind, c.context, project)
    last_message_id = old[0].id if old else None
    try: answer,stats=await llm.respond(c.kind,prompt_context,history,body.text)
    except llm.LLMError as e:
        usage.status='error'; db.commit(); raise HTTPException(503,str(e))
    usage.status='ok'
    for key in ('prompt_tokens','completion_tokens'):
        v=stats.get(key); setattr(usage,key,v if isinstance(v,int) and 0<=v<=2147483647 else None)
    # Serialize AI commits for this chat and re-read state after the external call.
    db.execute(update(m.Chat).where(m.Chat.id == cid).values(title=m.Chat.title))
    db.refresh(c)
    db.refresh(u)
    project = db.scalar(
        select(m.Project).where(m.Project.chat_id == cid).execution_options(populate_existing=True)
    )
    latest = db.scalar(recent.limit(1))
    if (
        c.kind not in visible_chat_kinds(u.role)
        or (project and project.status != 'draft')
        or context.build_context(c.kind, c.context, project) != prompt_context
        or (latest.id if latest else None) != last_message_id
    ):
        usage.status = 'stale'
        db.commit()
        raise HTTPException(409, 'Чат изменился во время ответа AI. Повторите сообщение.')
    received_at = m.now()
    db.add_all([
        m.Message(chat_id=cid,author_id=u.id,role='user',text=body.text,created_at=received_at),
        m.Message(chat_id=cid,role='assistant',text=answer.reply,created_at=received_at+timedelta(microseconds=1)),
    ])
    if answer.passport is not None:
        passport=context.merge_draft(prompt_context['passport'], answer.passport)
        c.context={'passport':passport,'source':'ai_draft'}
        if project: project.passport=passport; project.version+=1
        else: db.add(m.Project(owner_id=u.id,chat_id=cid,passport=passport))
    if answer.provider is not None:
        c.context={'provider':context.merge_draft(prompt_context['provider'], answer.provider),'source':'ai_draft'}
    db.commit(); return {'ok':True,'context':c.context}
@app.put('/api/me/provider-profile')
def provider_profile(body:s.ProviderProfile,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role!='provider': raise HTTPException(403,'Выберите роль исполнителя')
    u.profile=body.model_dump(); db.commit(); return public_user(u)
@app.put('/api/chats/{cid}/passport')
def save_manual_passport(cid:str,body:s.Passport,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    c=member(db,u,cid)
    if u.role!='customer' or c.kind!='diagnostic' or c.owner_id!=u.id:
        raise HTTPException(403,'Недоступно')
    p=db.scalar(select(m.Project).where(m.Project.chat_id==cid))
    if p and p.status!='draft': raise HTTPException(409,'Подтверждённая задача неизменяема в каркасе')
    passport=body.model_dump()
    if p:
        p.passport=passport; p.version+=1
    else:
        p=m.Project(owner_id=u.id,chat_id=cid,passport=passport); db.add(p)
    c.context={'passport':passport,'source':'manual'}
    db.commit(); return project_out(p)
@app.get('/api/projects')
def projects(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role != 'customer':
        return []
    return [project_out(p) for p in db.scalars(select(m.Project).where(m.Project.owner_id==u.id))]
@app.put('/api/projects/{pid}')
def edit_project(pid:str,body:s.Passport,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p=own_project(db,u,pid)
    if p.status!='draft': raise HTTPException(409,'Подтверждённая задача неизменяема в каркасе')
    p.passport=body.model_dump(); p.version+=1; db.get(m.Chat,p.chat_id).context={'passport':p.passport}; db.commit(); return project_out(p)
@app.post('/api/projects/{pid}/confirm')
def confirm(pid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p=own_project(db,u,pid)
    missing=[k for k in ('industry','process','pain','goal','kpi','skills') if not p.passport.get(k)]
    if missing: raise HTTPException(422,'Не заполнены: '+', '.join(missing))
    p.status='confirmed'; db.commit(); return project_out(p)
@app.get('/api/projects/{pid}/matches')
def matches(pid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p=own_project(db,u,pid)
    if p.status!='confirmed': raise HTTPException(409,'Подтвердите задачу')
    ps=[dict(x.profile,id=x.id,name=x.name) for x in db.scalars(select(m.User).where(m.User.role=='provider',m.User.id!=u.id)) if x.profile]
    return matching.rank(p.passport,ps)
def deal_out(d): return {k:getattr(d,k) for k in ('id','project_id','customer_id','provider_id','chat_id','status','terms')}
@app.get('/api/deals')
def deals(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    return [deal_out(d) for d in db.scalars(select(m.Deal).where(or_(m.Deal.customer_id==u.id,m.Deal.provider_id==u.id)))]
@app.post('/api/deals',status_code=201)
def invite(body:s.Invite,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p=own_project(db,u,body.project_id); target=db.get(m.User,body.provider_id)
    if p.status!='confirmed' or not target or target.role!='provider' or target.id==u.id: raise HTTPException(409,'Приглашение недоступно')
    if not matching.rank(p.passport,[dict(target.profile,id=target.id,name=target.name)]): raise HTTPException(409,'Исполнитель не соответствует базовым фильтрам')
    d=m.Deal(project_id=p.id,customer_id=u.id,provider_id=target.id,terms={'passport':p.passport,'version':p.version}); db.add(d)
    try: db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409,'Приглашение уже существует')
    return deal_out(d)
@app.post('/api/deals/{did}/accept')
def accept(did:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    d=db.scalar(select(m.Deal).where(m.Deal.id==did).with_for_update())
    if not d or d.provider_id!=u.id: raise HTTPException(404,'Приглашение не найдено')
    if d.status!='invited': raise HTTPException(409,'Приглашение уже обработано')
    c=m.Chat(owner_id=d.customer_id,kind='project',title='Проектный чат',context={}); db.add(c); db.flush()
    db.add_all([m.ChatMember(chat_id=c.id,user_id=x) for x in (d.customer_id,d.provider_id)])
    d.chat_id=c.id; d.status='negotiation'; db.commit(); return deal_out(d)
