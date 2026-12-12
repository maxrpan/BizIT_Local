import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta
from hashlib import sha256
import json
from secrets import token_urlsafe
from uuid import uuid4
from time import perf_counter
import logging
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from sqlalchemy import case, delete, select, update, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DBSession
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from app import config, models as m, schemas as s, telegram
from app.db import Base, SessionLocal, engine, get_db
from app.services import assessment, attachments, auth, avatars, chat_files, context, deals as deal_policy, interview, llm, matching, pilots, private_files, registry, tts
from app.services.auth import COOKIE, digest, get_user
from app.sandbox import router as sandbox_router
from app import evidence

speech_prefetches: dict[str, asyncio.Task] = {}

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine) # starter only; replace with Alembic before production
    with SessionLocal() as db:
        registry.import_catalog(db)
    bot_settings = telegram.settings()
    worker = asyncio.create_task(telegram.run(bot_settings)) if bot_settings else None
    try:
        yield
    finally:
        pending_speech = list(speech_prefetches.values())
        for task in pending_speech:
            task.cancel()
        await asyncio.gather(*pending_speech, return_exceptions=True)
        if worker:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
app=FastAPI(title='BizIT starter',lifespan=lifespan, docs_url='/docs' if config.APP_ENV=='development' else None, redoc_url=None, openapi_url='/openapi.json' if config.APP_ENV=='development' else None)
static=Path(__file__).parent/'static'
app.mount('/static',StaticFiles(directory=static),name='static')
app.include_router(sandbox_router)
app.include_router(telegram.router)
app.include_router(evidence.router)
ph=PasswordHasher()
DUMMY_PASSWORD_HASH = ph.hash(token_urlsafe(32))
log=logging.getLogger('uvicorn.error')
@app.middleware('http')
async def safety(request,call_next):
    if request.url.path.startswith('/api/') and request.method not in ('GET','HEAD','OPTIONS'):
        origin = request.headers.get('origin')
        if request.headers.get('x-bizit-request') != '1' or (
            origin is not None and origin != str(request.base_url).rstrip('/')
        ):
            return JSONResponse({'detail':'Запрос отклонён. Откройте BizIT в той же вкладке.'},status_code=403)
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
    r.headers['Content-Security-Policy']="default-src 'self'; style-src 'self'; script-src 'self'; media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    # Swagger uses its standard CDN assets and inline initialization; scope this exception to local development docs.
    if config.APP_ENV=='development' and request.url.path=='/docs':
        r.headers['Content-Security-Policy']="default-src 'self'; script-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; style-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; img-src 'self' data: https://fastapi.tiangolo.com; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    if request.url.path.startswith('/api/'): r.headers['Cache-Control']='no-store'
    return r
@app.get('/')
def index(): return FileResponse(static/'index.html')
@app.get('/api/health')
def health(): return {'status':'ok','ai_configured':llm.configured(),'speech_enabled':speech_enabled(),'telegram_enabled':bool(telegram.settings()),'stage':'starter','local_demo':config.BIZIT_LOCAL_DEMO}
def public_user(u, db):
    profile = {}
    if u.role == 'provider':
        profile = u.profile
    elif u.role == 'customer':
        business = db.get(m.BusinessProfile, u.id)
        if business:
            profile = {'company': business.company, 'industry': business.industry}
    result = {'id':u.id,'name':u.name,'email':u.email,'role':u.role,'profile':profile,
              'can_review_evidence':evidence.can_review(u)}
    revision = db.scalar(select(m.UserAvatar.revision).where(m.UserAvatar.user_id == u.id))
    result['avatar_url'] = '/api/me/avatar?v='+revision if revision else None
    if u.role == 'provider':
        result['profile_completeness'] = assessment.provider_completeness(profile)
    return result
def login_session(u,request,response,db):
    old=request.cookies.get(COOKIE)
    if old:
        sess=db.get(m.Session,digest(old))
        if sess: db.delete(sess)
    token=token_urlsafe(32)
    db.add(m.Session(token_hash=digest(token),user_id=u.id,expires=m.now()+timedelta(days=7)))
    db.commit(); response.set_cookie(COOKIE,token,httponly=True,secure=config.COOKIE_SECURE,samesite='lax',max_age=7*86400,path='/')
    return public_user(u, db)
@app.post('/api/auth/register',status_code=201)
def register(body:s.Register,request:Request,response:Response,db:DBSession=Depends(get_db)):
    auth.limit_attempts(request.client.host if request.client else '', 'register')
    if not body.name.strip():
        raise HTTPException(422, 'Введите имя')
    email = body.email.casefold().strip()
    if email in config.EVIDENCE_REVIEWER_EMAILS:
        raise HTTPException(409,'Этот адрес зарезервирован')
    u=m.User(name=body.name.strip(),email=email,password_hash=ph.hash(body.password),profile={})
    db.add(u)
    try: db.flush(); return login_session(u,request,response,db)
    except IntegrityError: db.rollback(); raise HTTPException(409,'Аккаунт уже существует')
@app.post('/api/auth/login')
def login(body:s.Login,request:Request,response:Response,db:DBSession=Depends(get_db)):
    auth.limit_attempts(request.client.host if request.client else '', 'login')
    u=db.scalar(select(m.User).where(m.User.email==body.email.casefold().strip()))
    try:
        if not ph.verify(u.password_hash if u else DUMMY_PASSWORD_HASH,body.password) or not u:
            raise HTTPException(401,'Неверный логин или пароль')
    except (VerificationError,InvalidHashError): raise HTTPException(401,'Неверный логин или пароль')
    return login_session(u,request,response,db)
@app.post('/api/auth/logout')
def logout(request:Request,response:Response,db:DBSession=Depends(get_db)):
    token=request.cookies.get(COOKIE,''); sess=db.get(m.Session,digest(token)) if token else None
    if sess: db.delete(sess); db.commit()
    response.delete_cookie(COOKIE,path='/'); return {'ok':True}
@app.get('/api/me')
def me(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)): return public_user(u, db)
@app.get('/api/me/avatar')
def get_avatar(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    avatar = db.get(m.UserAvatar, u.id)
    if not avatar:
        raise HTTPException(404, 'Фото профиля не задано')
    return Response(content=avatar.pixels, media_type='image/webp')


@app.put('/api/me/avatar')
async def put_avatar(request:Request,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    mime = request.headers.get('content-type', '').partition(';')[0].strip().lower()
    if mime not in avatars.FORMATS:
        raise HTTPException(415, 'Выберите JPG, PNG или WebP.')
    data = await read_attachment(request, avatars.MAX_BYTES)
    try:
        pixels = await run_in_threadpool(avatars.normalize, data, mime)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    db.execute(update(m.User).where(m.User.id == u.id).values(name=m.User.name))
    db.merge(m.UserAvatar(user_id=u.id, pixels=pixels, revision=str(uuid4())))
    db.commit()
    return public_user(u, db)


@app.delete('/api/me/avatar')
def delete_avatar(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    db.execute(delete(m.UserAvatar).where(m.UserAvatar.user_id == u.id))
    db.commit()
    return public_user(u, db)


@app.put('/api/me/role')
def role(body:s.Role,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    u.role=body.role; db.commit(); return public_user(u, db)

@app.put('/api/me/business-profile')
def business_profile(body:s.BusinessProfile,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role != 'customer':
        raise HTTPException(403, 'Выберите роль заказчика')
    db.merge(m.BusinessProfile(user_id=u.id, **body.model_dump()))
    db.commit()
    return public_user(u, db)
def visible_chat_kinds(role):
    private_kind = {'customer': 'diagnostic', 'provider': 'scoring'}.get(role)
    return ('project', private_kind) if private_kind else ('project',)

def member(db,u,cid):
    c=db.get(m.Chat,cid)
    if (not c or c.kind not in visible_chat_kinds(u.role)
        or (c.kind != 'project' and c.owner_id != u.id)
        or not db.get(m.ChatMember, (cid, u.id))):
        raise HTTPException(404, 'Чат не найден')
    return c
def chat_out(c):
    data = {'id':c.id,'title':c.title,'kind':c.kind,
            'context':{key: value for key, value in c.context.items() if key not in ('conversation','shared_diagnostic')}}
    if c.kind == 'scoring':
        data['profile_completeness'] = assessment.provider_completeness(c.context.get('provider', {}))
    return data
def project_out(p):
    return {'id':p.id,'chat_id':p.chat_id,'passport':p.passport,'version':p.version,'status':p.status,
            'confirmation_gaps':assessment.passport_gaps(p.passport) if p.status == 'draft' else []}

def publication_out(publication, project):
    preview = {key: project.passport.get(key) for key in ('industry','skills','budget_rub','deadline_days')}
    publication_id = digest(json.dumps(
        [project.id, publication.version, publication.created_at.isoformat(), publication.title, publication.summary],
        ensure_ascii=False,
    ))
    return {
        'project_id':project.id, 'version':publication.version, 'publication_id':publication_id, 'title':publication.title,
        'summary':publication.summary, **preview,
    }

def withdraw_publication(db, project):
    published = db.get(m.ProjectPublication, project.id)
    if published:
        db.delete(published)
        db.execute(update(m.Deal).where(
            m.Deal.project_id == project.id, m.Deal.status == 'applied'
        ).values(status='cancelled'))
def own_project(db,u,pid):
    p=db.get(m.Project,pid)
    if not p or p.owner_id!=u.id or u.role!='customer': raise HTTPException(404,'Задача не найдена')
    return p

def lock_chat(db, cid):
    db.execute(update(m.Chat).where(m.Chat.id == cid).values(title=m.Chat.title))

def lock_project(db, project):
    lock_chat(db, project.chat_id)
    db.refresh(project)

def snapshot_project(db, project):
    key = (project.id, project.version)
    if not db.get(m.ProjectVersion, key):
        db.add(m.ProjectVersion(project_id=project.id, version=project.version, passport=project.passport))
@app.get('/api/chats')
def chats(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    query = select(m.Chat).join(m.ChatMember).where(
        m.ChatMember.user_id == u.id, m.Chat.kind.in_(visible_chat_kinds(u.role)),
        or_(m.Chat.kind == 'project', m.Chat.owner_id == u.id)
    ).order_by(m.Chat.created_at.desc())
    return [chat_out(c) for c in db.scalars(query)]
def create_owned_chat(user, db, chat_id=None):
    if user.role not in ('customer', 'provider'):
        raise HTTPException(409, 'Выберите роль на сайте')
    kind = 'diagnostic' if user.role == 'customer' else 'scoring'
    if chat_id:
        existing = db.get(m.Chat, chat_id)
        if existing:
            return member(db, user, chat_id)
    chat = m.Chat(id=chat_id or str(uuid4()), owner_id=user.id, kind=kind,
                  title='Новая задача' if kind == 'diagnostic' else 'Профиль исполнителя', context={})
    db.add(chat)
    db.flush()
    db.add(m.ChatMember(chat_id=chat.id, user_id=user.id))
    return chat


@app.post('/api/chats', status_code=201)
def create_chat(u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    chat = create_owned_chat(u, db)
    db.commit()
    return chat_out(chat)
@app.delete('/api/chats/{cid}', status_code=204)
def delete_chat(cid: str, u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    chat = member(db, u, cid)
    if chat.kind == 'project':
        raise HTTPException(409, 'Общий проектный чат нельзя удалить из AI-истории.')
    lock_chat(db, cid)
    chat = db.get(m.Chat, cid, populate_existing=True)
    if not chat or chat.kind not in visible_chat_kinds(u.role):
        raise HTTPException(404, 'Чат не найден')
    project = db.scalar(select(m.Project).where(m.Project.chat_id == cid))
    db.execute(delete(m.Message).where(m.Message.chat_id == cid))
    db.execute(delete(m.ChatMember).where(m.ChatMember.chat_id == cid))
    if project:
        # Older databases require a chat FK on a project. Move business state off the deleted ID.
        anchor = m.Chat(owner_id=u.id, kind='deleted', title='Связанная задача',
                        context={key: value for key, value in chat.context.items() if key != 'conversation'})
        db.add(anchor)
        db.flush()
        project.chat_id = anchor.id
        db.flush()
    db.delete(chat)
    db.commit()


@app.get('/api/chats/{cid}/messages')
def messages(cid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    c=member(db,u,cid)
    rows = db.execute(select(m.Message,m.MessageFollowUp).outerjoin(m.MessageFollowUp)
                      .where(m.Message.chat_id==cid).order_by(m.Message.created_at,m.Message.id))
    report_ids = c.context.get('interview', {}).get('report_ids', ())
    return {'chat':chat_out(c),'messages':[message_out(message,u.id,follow_up,report_ids) for message,follow_up in rows]}


def message_out(message, user_id, follow_up=None, report_ids=()):
    return {'id': message.id, 'role': message.role, 'text': message.text,
            **({'follow_up':follow_up.content} if follow_up else {}),
            **({'passport_report':True} if message.id in report_ids else {}),
            'mine': message.author_id == user_id, 'created_at': message.created_at.isoformat() + 'Z'}


def lock_member(db, user, cid):
    # Take the account lock before the chat lock everywhere that reserves an external call.
    db.execute(update(m.User).where(m.User.id == user.id).values(name=m.User.name))
    db.refresh(user)
    lock_chat(db, cid)
    db.get(m.Chat, cid, populate_existing=True)
    return member(db, user, cid)


def charge_ai_call(db, user, model):
    if not llm.configured():
        raise HTTPException(503, 'AI не подключён. Проверьте локальные настройки.')
    usage = m.AIUsage(user_id=user.id, model=model, status='pending')
    db.add(usage)
    return usage


def record_ai_usage(usage, stats):
    usage.status = 'ok'
    for key in ('prompt_tokens', 'completion_tokens'):
        value = stats.get(key)
        setattr(usage, key, value if type(value) is int and 0 <= value <= 2147483647 else None)


async def read_attachment(request,limit):
    data = bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk) > limit:
            raise HTTPException(413,'Размер файла превышает лимит')
        data.extend(chunk)
    if not data:
        raise HTTPException(422,'Выберите непустой файл')
    return bytes(data)

@app.post('/api/chats/{cid}/extract-text')
async def extract_chat_text(cid:str,request:Request,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    chat = member(db,u,cid)
    if chat.owner_id != u.id or chat.kind not in ('diagnostic','scoring'):
        raise HTTPException(404,'AI-чат не найден')
    mime = request.headers.get('content-type','').split(';',1)[0].strip().lower()
    if mime not in chat_files.FORMATS:
        raise HTTPException(415,'Поддерживаются PDF, JPEG, PNG и WAV')
    kind,limit = chat_files.FORMATS[mime]
    if kind != 'pdf':
        if request.headers.get('x-bizit-media-consent') != 'synthetic':
            raise HTTPException(403,'Подтвердите отправку синтетических данных в Polza')
        if not llm.configured():
            raise HTTPException(503, 'AI не подключён. Проверьте локальные настройки.')
    data = await read_attachment(request,limit)
    try:
        if kind == 'pdf':
            return await run_in_threadpool(chat_files.read_pdf,data)
        prepared = await (
            run_in_threadpool(chat_files.prepare_photo,data,mime) if kind == 'photo'
            else run_in_threadpool(chat_files.prepare_audio,data)
        )
    except chat_files.AttachmentError as error:
        raise HTTPException(422,str(error)) from error
    lock_member(db, u, cid)
    model = chat_files.upstream_model(kind)
    usage = charge_ai_call(db,u,model)
    db.commit()
    try:
        result,stats = await chat_files.recognize(kind,prepared,model)
    except chat_files.AttachmentError as error:
        usage.status = 'error'
        db.commit()
        raise HTTPException(503,str(error)) from error
    record_ai_usage(usage,stats)
    db.commit()
    if not result['text'] or result['text'] == '[НЕТ ТЕКСТА]':
        raise HTTPException(422,'Распознаваемый текст не найден')
    return result

async def transcribe_voice(db, user, cid, data, mime):
    primary = config.POLZA_STT_MODEL
    if not primary:
        raise HTTPException(503, 'Расшифровка отключена в локальных настройках.')
    first_backup = config.POLZA_STT_FALLBACK_MODEL
    backups = (first_backup, config.POLZA_STT_SECOND_FALLBACK_MODEL) if first_backup else ()
    routes = tuple(dict.fromkeys(filter(None, (primary, *backups))))
    for index, model in enumerate(routes):
        lock_member(db, user, cid)
        usage = charge_ai_call(db, user, model)
        db.commit()
        try:
            result = await attachments.transcribe(data, mime, model=model)
        except attachments.VoiceError as error:
            usage.status = 'error'
            db.commit()
            if error.allow_fallback and index + 1 < len(routes):
                continue
            return JSONResponse({'detail': str(error), 'retryable': error.retryable}, status_code=error.status)
        usage.status = 'ok'
        db.commit()
        return result


@app.post('/api/chats/{cid}/attachments/{kind}')
async def extract_attachment(
    cid: str, kind: Literal['pdf', 'voice', 'photo'], request: Request,
    u: m.User = Depends(get_user), db: DBSession = Depends(get_db),
):
    chat = member(db, u, cid)
    if chat.kind == 'project' or chat.owner_id != u.id:
        raise HTTPException(404, 'Чат не найден')
    mime = request.headers.get('content-type', '').partition(';')[0].strip().lower()
    allowed_mimes = {
        'pdf': {'application/pdf'},
        'voice': attachments.AUDIO_TYPES,
        'photo': {'image/jpeg', 'image/png', 'image/webp'},
    }
    if mime not in allowed_mimes[kind]:
        raise HTTPException(415, 'Формат файла не поддерживается.')
    if kind != 'pdf' and request.headers.get('x-bizit-media-consent') != 'synthetic':
        raise HTTPException(403, 'Подтвердите отправку синтетических данных в Polza.')
    db.rollback()
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > attachments.LIMITS[kind]:
            raise HTTPException(413, 'Файл слишком большой.')
        data.extend(chunk)
    if not data:
        raise HTTPException(400, 'Файл пуст.')
    if kind == 'voice':
        return await transcribe_voice(db, u, cid, bytes(data), mime)
    try:
        if kind == 'pdf':
            return await run_in_threadpool(attachments.read_pdf, data)
        if not llm.configured():
            raise HTTPException(503, 'AI не подключён. Проверьте локальные настройки.')
        image = await run_in_threadpool(attachments.normalize_photo, data)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    lock_member(db, u, cid)
    usage = charge_ai_call(db, u, config.POLZA_MODEL)
    db.commit()
    try:
        result = await attachments.recognize_photo(*image)
    except llm.LLMError as error:
        usage.status = 'error'
        db.commit()
        if isinstance(error, attachments.PhotoUnavailable):
            return JSONResponse(
                {'detail': str(error), 'retryable': True, 'retry_after': error.delay},
                status_code=503,
            )
        raise HTTPException(502, str(error)) from error
    usage.status = 'ok'
    db.commit()
    return result


def speech_enabled():
    return llm.configured() and bool(config.POLZA_TTS_MODEL and config.POLZA_TTS_VOICE)


def busy_request():
    return JSONResponse({'detail': 'Запрос уже обрабатывается.', 'retryable': True, 'retry_after': 2},
                        status_code=425, headers={'Retry-After': '2'})


def audio_response(audio, mime, model):
    return Response(content=audio, media_type=mime, headers={
        'X-BizIT-Lip-Sync': '1' if model == tts.LIP_SYNC_MODEL else '0',
    })


@app.post('/api/chats/{cid}/messages/{mid}/speech', response_class=Response)
async def speak_message(cid: str, mid: str, automatic: bool = False,
                        u: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    return await message_speech(cid, mid, automatic, u, db, join_prefetch=True)


async def prefetch_speech(cid: str, mid: str, user_id: str):
    try:
        with SessionLocal() as db:
            user = db.get(m.User, user_id)
            if not user:
                raise HTTPException(404, 'Ответ не найден')
            return await message_speech(cid, mid, True, user, db)
    except HTTPException as error:
        return JSONResponse({'detail': error.detail}, status_code=error.status_code, headers=error.headers)
    except Exception:
        logging.getLogger(__name__).exception('Automatic speech generation failed')
        return JSONResponse({'detail': 'Озвучка временно недоступна.'}, status_code=502)
    finally:
        speech_prefetches.pop(mid, None)


async def message_speech(cid, mid, automatic, u, db, *, join_prefetch=False):
    chat = member(db, u, cid)
    if chat.kind == 'project':
        raise HTTPException(404, 'Ответ не найден')
    message = db.get(m.Message, mid)
    if not message or message.chat_id != cid or message.role != 'assistant':
        raise HTTPException(404, 'Ответ не найден')
    if not speech_enabled():
        raise HTTPException(503, 'Озвучка недоступна.')
    pending = speech_prefetches.get(mid) if automatic and join_prefetch else None
    if pending:
        db.rollback()
        return await asyncio.shield(pending)
    lock_member(db, u, cid)
    message = db.get(m.Message, mid, populate_existing=True)
    if not message or message.chat_id != cid or message.role != 'assistant':
        raise HTTPException(404, 'Ответ не найден')
    model, voice = config.POLZA_TTS_MODEL, config.POLZA_TTS_VOICE
    text = tts.prepare(message.text, automatic)
    if not text:
        raise HTTPException(422, 'В ответе нет текста для озвучки.')
    variant = digest(json.dumps([model, voice, text], ensure_ascii=False))
    key = mid, variant
    cached = db.get(m.MessageSpeech, key)
    if cached and cached.audio:
        return audio_response(cached.audio, cached.mime, model)
    if cached and cached.started_at > m.now() - timedelta(seconds=tts.TIMEOUT + 15):
        return busy_request()
    usage = charge_ai_call(db, u, model)
    attempt = str(uuid4())
    db.merge(m.MessageSpeech(message_id=mid, variant=variant, attempt_id=attempt, started_at=m.now()))
    db.commit()
    try:
        speech = await tts.synthesize(text, model=model, voice=voice)
    except tts.SpeechError:
        usage.status = 'error'
        # Back off on paid generation failures, including queued double clicks.
        db.commit()
        raise HTTPException(502, 'Озвучка временно недоступна.')
    lock_chat(db, cid)
    cached = db.get(m.MessageSpeech, key, populate_existing=True)
    if not cached or cached.attempt_id != attempt:
        usage.status = 'stale'
        db.commit()
        raise HTTPException(404, 'Ответ не найден')
    cached.audio, cached.mime = speech.audio, speech.mime
    usage.status = 'ok'
    db.commit()
    return audio_response(speech.audio, speech.mime, model)


@app.post('/api/chats/{cid}/messages')
async def send(cid:str,body:s.TextIn,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    c=member(db,u,cid)
    if not body.text.strip(): raise HTTPException(422,'Пустое сообщение')
    if c.kind != 'project' and body.text.strip().casefold() in ('/готово','/ready'):
        raise HTTPException(422,'Черновик обновляется в обычном диалоге. Напишите о задаче или дополните паспорт в форме.')
    key = (cid, str(body.request_id)) if body.request_id else None
    if key or c.kind != 'project':
        c = lock_member(db, u, cid)
    record = db.get(m.ChatSend, key) if key else None
    report_ids = c.context.get('interview', {}).get('report_ids', ())
    fingerprint = digest(body.text)
    if record:
        if record.fingerprint != fingerprint:
            raise HTTPException(409, 'Сообщение изменилось. Отправьте его заново.')
        if record.user_message_id:
            identifiers = [record.user_message_id, record.reply_id]
            return {'ok': True, 'messages': [
                message_out(db.get(m.Message, mid), u.id, db.get(m.MessageFollowUp, mid), report_ids)
                for mid in identifiers if mid
            ]}
        if record.attempt_id and record.updated_at > m.now() - timedelta(seconds=llm.TIMEOUT + 15):
            return busy_request()
    elif key:
        record = m.ChatSend(chat_id=cid, request_id=key[1], fingerprint=fingerprint)
        db.add(record)
    user_message = m.Message(id=str(uuid4()), chat_id=cid, author_id=u.id, role='user', text=body.text)
    if c.kind == 'project':
        if record:
            record.user_message_id = user_message.id
        db.add(user_message)
        db.commit()
        return {'ok': True, 'messages': [message_out(user_message, u.id)]}
    usage = charge_ai_call(db, u, config.POLZA_MODEL)
    attempt = str(uuid4())
    if record:
        record.attempt_id = attempt
        record.updated_at = m.now()
    project = db.scalar(select(m.Project).where(m.Project.chat_id == cid))
    recent = select(m.Message).where(m.Message.chat_id == cid).order_by(
        m.Message.created_at.desc(), m.Message.id.desc()
    )
    old=db.scalars(recent.limit(8)).all()
    history=[{'role':x.role,'content':x.text} for x in reversed(old)]
    prompt_context = context.build_context(c.kind, c.context, project)
    memory = c.context.get('conversation', {})
    model_context = dict(prompt_context)
    reply_count = db.scalar(select(func.count()).select_from(m.Message).where(
        m.Message.chat_id == cid,m.Message.role == 'assistant',
    ))
    diagnostic_draft = c.kind == 'diagnostic' and prompt_context['status'] != 'confirmed'
    interview_state = c.context.get('interview', {})
    model_context['offer_choices'] = c.kind == 'scoring' and llm.offer_choices(prompt_context,reply_count,body.text)
    if diagnostic_draft:
        model_context['interview'] = {key:value for key,value in interview_state.items() if key != 'report_ids'}
    if memory.get('summary'):
        model_context['conversation_summary'] = memory['summary']
    pending = []
    if len(old) == 8:
        # Only summarize turns that have left the recent window, oldest first.
        oldest_recent = old[-1]
        earlier = select(m.Message).where(
            m.Message.chat_id == cid,
            or_(m.Message.created_at < oldest_recent.created_at,
                (m.Message.created_at == oldest_recent.created_at) & (m.Message.id < oldest_recent.id)),
        ).order_by(m.Message.created_at, m.Message.id)
        pending = db.scalars(earlier.offset(memory.get('covered', 0)).limit(8)).all()
        if pending:
            model_context['messages_to_summarize'] = [
                {'role': msg.role, 'content': msg.text} for msg in pending
            ]
    last_message_id = old[0].id if old else None
    db.commit()
    try: answer,stats=await llm.respond(c.kind,model_context,history,body.text)
    except llm.LLMError as error:
        lock_chat(db, cid)
        if key:
            record = db.get(m.ChatSend, key, populate_existing=True)
            if record and record.attempt_id == attempt:
                record.attempt_id = None
        usage.status = 'error'
        db.commit()
        return JSONResponse({'detail': str(error), 'retryable': error.retryable}, status_code=503)
    record_ai_usage(usage, stats)
    # Serialize AI commits for this chat and re-read state after the external call.
    lock_chat(db, cid)
    c = db.get(m.Chat, cid, populate_existing=True)
    db.refresh(u)
    project = db.scalar(
        select(m.Project).where(m.Project.chat_id == cid).execution_options(populate_existing=True)
    )
    latest = db.scalar(recent.limit(1))
    record = db.get(m.ChatSend, key, populate_existing=True) if key else None
    if (
        not c or c.kind not in visible_chat_kinds(u.role)
        or (key and (not record or record.attempt_id != attempt))
        or c.context.get('conversation', {}) != memory
        or c.context.get('interview', {}) != interview_state
        or context.build_context(c.kind, c.context, project) != prompt_context
        or (latest.id if latest else None) != last_message_id
    ):
        usage.status = 'stale'
        retryable = bool(c and record and record.attempt_id == attempt and c.kind in visible_chat_kinds(u.role))
        if retryable:
            record.attempt_id = None
        db.commit()
        return JSONResponse({'detail': 'Чат изменился во время ответа AI.', 'retryable': retryable},
                            status_code=409)
    if not last_message_id and not project:
        c.title = ' '.join(body.text.split())[:64]
    user_message.created_at = m.now()
    reply = m.Message(id=str(uuid4()), chat_id=cid, role='assistant', text=answer.reply,
                      created_at=user_message.created_at + timedelta(microseconds=1))
    if record:
        record.user_message_id, record.reply_id = user_message.id, reply.id
        record.attempt_id = None
    db.add_all([user_message, reply])
    follow_up = None
    if answer.follow_up and model_context['offer_choices']:
        db.flush()
        follow_up = m.MessageFollowUp(message_id=reply.id,content=answer.follow_up.model_dump())
        db.add(follow_up)
    if answer.passport is not None and prompt_context['status'] != 'confirmed':
        c.context = context.merge_draft(prompt_context, 'passport', answer.passport)
        passport = c.context['passport']
        if not project:
            db.add(m.Project(owner_id=u.id,chat_id=cid,passport=passport))
        elif project.passport != passport:
            project.passport = passport
            project.version += 1
    if diagnostic_draft:
        state, reply.text, show_report = interview.advance(
            c.context['passport'] if answer.passport is not None else prompt_context['passport'],
            c.context.get('conflicts', {}),
            interview_state, answer.reply, user_question=body.text.rstrip().endswith('?'),
        )
        if show_report:
            state['report_ids'] = [*state.get('report_ids', []), reply.id]
        c.context = {**c.context, 'interview':state}
    if answer.provider is not None:
        c.context = context.merge_draft(prompt_context, 'provider', answer.provider)
    if answer.prototype_config is not None and prompt_context['status'] == 'confirmed':
        c.context = {**c.context,'prototype_suggestion':{
            'project_version':prompt_context['version'],'config':answer.prototype_config.model_dump(),
        }}
    if pending and answer.conversation_summary and answer.conversation_summary.strip():
        memory = {
            'summary': answer.conversation_summary.strip(),
            'covered': memory.get('covered', 0) + len(pending),
        }
    if interview_state and not diagnostic_draft:
        c.context = {**c.context, 'interview':interview_state}
    if memory:
        c.context = {**c.context, 'conversation': memory}
    db.commit()
    if body.automatic_speech and speech_enabled():
        speech_prefetches[reply.id] = asyncio.create_task(prefetch_speech(cid, reply.id, u.id))
    return {'ok': True, 'context': chat_out(c)['context'],
            'messages': [message_out(user_message, u.id), message_out(reply, u.id, follow_up, c.context.get('interview', {}).get('report_ids', ()))]}
@app.put('/api/me/provider-profile')
def provider_profile(body:s.ProviderProfile,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role!='provider': raise HTTPException(403,'Выберите роль исполнителя')
    u.profile=body.model_dump(); db.commit(); return public_user(u, db)
@app.put('/api/chats/{cid}/passport')
def save_manual_passport(cid:str,body:s.Passport,version:int|None=None,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    c=member(db,u,cid)
    if u.role!='customer' or c.kind!='diagnostic' or c.owner_id!=u.id:
        raise HTTPException(403,'Недоступно')
    lock_chat(db, cid)
    c = db.get(m.Chat, cid, populate_existing=True)
    if not c or c.kind != 'diagnostic':
        raise HTTPException(404, 'Чат не найден')
    p=db.scalar(select(m.Project).where(m.Project.chat_id==cid))
    if version is not None and version != (p.version if p else 0):
        raise HTTPException(409, 'Версия паспорта изменилась. Обновите чат.')
    if p and p.status!='draft': raise HTTPException(409,'Откройте новую редакцию подтверждённой задачи')
    passport=body.model_dump()
    if p:
        p.passport=passport; p.version+=1
    else:
        p=m.Project(owner_id=u.id,chat_id=cid,passport=passport); db.add(p)
    c.context=context.manual_passport(passport, c.context)
    db.commit(); return project_out(p)
@app.get('/api/projects')
def projects(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role != 'customer':
        return []
    results = db.execute(select(m.Project,m.ProjectPublication).outerjoin(m.ProjectPublication).where(m.Project.owner_id==u.id))
    return [{**project_out(p), 'publication':publication_out(publication,p) if publication else None}
            for p, publication in results]
@app.put('/api/projects/{pid}')
def edit_project(pid:str,body:s.Passport,version:int|None=None,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p=own_project(db,u,pid)
    lock_project(db, p)
    if version is not None and version != p.version:
        raise HTTPException(409, 'Версия паспорта изменилась. Обновите чат.')
    if p.status!='draft': raise HTTPException(409,'Откройте новую редакцию подтверждённой задачи')
    p.passport=body.model_dump(); p.version+=1
    chat = db.get(m.Chat, p.chat_id)
    chat.context = context.manual_passport(p.passport, chat.context)
    db.commit(); return project_out(p)
@app.post('/api/projects/{pid}/confirm')
def confirm(pid:str,version:int|None=None,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p=own_project(db,u,pid)
    lock_project(db, p)
    if version != p.version and (version is not None or (p.status == 'draft' and db.scalar(
        select(m.ProjectVersion.project_id).where(m.ProjectVersion.project_id == p.id).limit(1)
    ))):
        raise HTTPException(409, 'Версия паспорта изменилась. Обновите чат.')
    if db.get(m.Chat, p.chat_id).context.get('conflicts'):
        raise HTTPException(409, 'Проверьте расхождения и сохраните паспорт вручную')
    missing = assessment.passport_gaps(p.passport)
    if missing: raise HTTPException(422,'Не заполнены: '+', '.join(missing))
    snapshot_project(db, p)
    p.status='confirmed'; db.commit(); return project_out(p)

@app.post('/api/projects/{pid}/revise')
def revise(pid:str,body:s.ProjectRevision,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,pid)
    lock_project(db, p)
    if p.status == 'draft' and p.version == body.version + 1 and db.get(m.ProjectVersion, (pid, body.version)):
        return project_out(p)
    if p.status != 'confirmed' or p.version != body.version:
        raise HTTPException(409, 'Версия паспорта изменилась. Обновите чат.')
    snapshot_project(db, p)
    withdraw_publication(db, p)
    p.version += 1
    p.status = 'draft'
    db.commit()
    return project_out(p)

@app.get('/api/projects/{pid}/versions')
def project_versions(pid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,pid)
    versions = db.scalars(select(m.ProjectVersion).where(
        m.ProjectVersion.project_id == p.id
    ).order_by(m.ProjectVersion.version.desc())).all()
    return [{'version':v.version,'passport':v.passport} for v in versions]

@app.post('/api/projects/{pid}/publish')
def publish_project(pid:str,body:s.ProjectPublication,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,pid)
    lock_project(db,p)
    if p.status != 'confirmed' or p.version != body.version:
        raise HTTPException(409,'Подтвердите текущую версию задачи')
    publication = db.get(m.ProjectPublication,pid)
    if publication:
        if (publication.title,publication.summary) != (body.title,body.summary):
            raise HTTPException(409,'Снимите задачу с публикации, чтобы изменить объявление')
        return publication_out(publication,p)
    publication = m.ProjectPublication(project_id=pid,**body.model_dump())
    db.add(publication)
    db.commit()
    return publication_out(publication,p)

@app.post('/api/projects/{pid}/unpublish')
def unpublish_project(pid:str,body:s.PublicationConsent,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,pid)
    lock_project(db,p)
    if p.version != body.version:
        raise HTTPException(409,'Версия задачи изменилась. Обновите чат.')
    publication = db.get(m.ProjectPublication,pid)
    if publication and publication_out(publication,p)['publication_id'] != body.publication_id:
        raise HTTPException(409,'Публикация изменилась. Обновите чат.')
    withdraw_publication(db,p)
    db.commit()
    return {'ok':True}

@app.get('/api/opportunities')
def opportunities(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role != 'provider':
        raise HTTPException(403,'Выберите роль исполнителя')
    profile = dict(u.profile,id=u.id,name=u.name)
    evidence.scoring_inputs(db,[profile])
    active = {deal.project_id: deal.status for deal in db.scalars(
        select(m.Deal).where(m.Deal.provider_id == u.id, m.Deal.status.not_in(('cancelled','declined')))
    )}
    results = db.execute(select(m.ProjectPublication,m.Project).join(m.Project).where(
        m.Project.owner_id != u.id, m.Project.status == 'confirmed',
        m.ProjectPublication.version == m.Project.version,
    ).order_by(m.ProjectPublication.created_at.desc(),m.Project.id))
    cards = []
    for publication, project in results:
        match = matching.assess(project.passport,profile,'balanced')
        if not match['failed']:
            cards.append({
                **publication_out(publication,project), 'unknown':list(dict.fromkeys(
                    'Условия выполнения' if label.startswith('Требование ') else label for label in match['unknown']
                )),
                'score':match['score'], 'score_max':match['score_max'],
                'engagement':active.get(project.id),
            })
    return sorted(cards,key=lambda item:(bool(item['unknown']),-item['score'],-item['score_max']))

def evaluate_matches(db, p, priority):
    if p.status!='confirmed': raise HTTPException(409,'Подтвердите задачу')
    profiles = [
        dict(user.profile,id=user.id,name=user.name) for user in
        db.scalars(select(m.User).where(m.User.role=='provider',m.User.id!=p.owner_id).order_by(m.User.id))
        if user.profile
    ]
    evidence.scoring_inputs(db,profiles)
    return matching.evaluate(p.passport, profiles, priority), profiles

def match_view(db, p, outcome):
    return {
        **outcome, 'project_version':p.version,
        'excluded':len(outcome['excluded']),
        'registry_candidates':registry.search(db, passport=p.passport)[:5],
    }

@app.get('/api/projects/{pid}/matches')
def matches(pid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,pid)
    outcome, _ = evaluate_matches(db,p,'balanced')
    return outcome['top']

@app.post('/api/projects/{pid}/matches',status_code=201)
def run_matching(pid:str,body:s.MatchRequest,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,pid)
    lock_project(db,p)
    if p.version != body.version:
        raise HTTPException(409,'Версия паспорта изменилась. Обновите чат.')
    outcome, profiles = evaluate_matches(db,p,body.priority)
    view = match_view(db,p,outcome)
    fingerprints = {p['id']: digest(json.dumps(p,ensure_ascii=False,sort_keys=True)) for p in profiles}
    run = m.MatchRun(project_id=p.id,project_version=p.version,result={
        **outcome,'profile_fingerprints':fingerprints,
        'registry_ids':[card['id'] for card in view['registry_candidates']],
    })
    db.add(run)
    db.commit()
    return {**view,'id':run.id}

@app.get('/api/registry')
def regional_registry(q:str=Query(default='',max_length=120),offset:int=Query(default=0,ge=0),
                      u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    cards = registry.search(db, q)
    return {'total':len(cards), 'items':cards[offset:offset+20]}
def deal_out(deal):
    return {key:getattr(deal,key) for key in ('id','project_id','customer_id','provider_id','chat_id','status','terms')}


@app.get('/api/deals')
def deals(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    counterparty_id = case((m.Deal.customer_id == u.id,m.Deal.provider_id),else_=m.Deal.customer_id)
    query = select(m.Deal,m.User.name).outerjoin(m.User,m.User.id == counterparty_id).where(
        or_(m.Deal.customer_id == u.id,m.Deal.provider_id == u.id)
    )
    return [{**deal_out(deal),'counterparty_name':(
        deal.terms.get('provider_name') if deal.customer_id == u.id else None
    ) or name} for deal,name in db.execute(query)]


def start_deal(db, project, provider, status, terms):
    deal = db.scalar(select(m.Deal).where(m.Deal.project_id == project.id,m.Deal.provider_id == provider.id))
    if deal and deal.status == status and deal.terms.get('version') == project.version:
        return deal_out(deal)
    if deal and deal.status not in ('declined','cancelled'):
        raise HTTPException(409,'По этой задаче уже есть отклик, приглашение или общий чат. Откройте профиль.')
    terms = {**terms, 'version':project.version, 'consent_id':uuid4().hex}
    if deal:
        deal.status = status
        deal.terms = {**terms,'reopened':True}
    else:
        deal = m.Deal(project_id=project.id,customer_id=project.owner_id,provider_id=provider.id,
                      status=status,terms=terms)
        db.add(deal)
    db.commit()
    return deal_out(deal)


def ensure_provider_fit(project, provider, priority='balanced'):
    if not matching.rank(project.passport,[dict(provider.profile,id=provider.id,name=provider.name)],priority):
        raise HTTPException(409,'Исполнитель не прошёл обязательные условия подбора')


@app.post('/api/deals',status_code=201)
def invite(body:s.Invite,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    p = own_project(db,u,body.project_id)
    lock_project(db,p)
    if body.version is not None and body.version != p.version:
        raise HTTPException(409,'Версия паспорта изменилась. Повторите подбор.')
    target = db.get(m.User,body.provider_id)
    if p.status != 'confirmed' or not target or target.role != 'provider' or target.id == u.id:
        raise HTTPException(409,'Приглашение недоступно')
    ensure_provider_fit(p,target,body.priority)
    summary = {key:p.passport.get(key) for key in ('industry','goal','skills','budget_rub','deadline_days')}
    return start_deal(db,p,target,'invited',{
        'passport':summary,'provider_name':target.profile.get('company') or target.name,
        'diagnostic_cutoff':m.now().isoformat() if body.share_diagnostic else None,
    })


@app.post('/api/opportunities/{pid}/apply',status_code=201)
def apply_to_project(pid:str,body:s.PublicationConsent,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role != 'provider':
        raise HTTPException(403,'Выберите роль исполнителя')
    p = db.get(m.Project,pid)
    if not p or p.owner_id == u.id:
        raise HTTPException(404,'Задача не найдена')
    lock_project(db,p)
    publication = db.get(m.ProjectPublication,pid)
    if not publication or p.status != 'confirmed' or publication.version != p.version:
        raise HTTPException(404,'Задача не найдена')
    published = publication_out(publication,p)
    if body.version != publication.version or body.publication_id != published['publication_id']:
        raise HTTPException(409,'Версия задачи изменилась. Обновите ленту.')
    ensure_provider_fit(p,u)
    return start_deal(db,p,u,'applied',{
        'publication':published,'provider_name':u.profile.get('company') or u.name,
    })


def locked_deal(db, user, deal_id):
    deal = db.get(m.Deal,deal_id)
    if not deal or user.id not in (deal.customer_id,deal.provider_id):
        raise HTTPException(404,'Приглашение или отклик не найден')
    project = db.get(m.Project,deal.project_id)
    lock_project(db,project)
    db.refresh(deal)
    return deal


def check_consent(deal, body):
    if (body or deal.terms.get('reopened')) and (
        body is None or body.consent_id != deal.terms.get('consent_id')
    ):
        raise HTTPException(409,'Приглашение или отклик обновились. Обновите профиль.')


def diagnostic_snapshot(db, project, cutoff=None):
    source = db.get(m.Chat, project.chat_id)
    if not source or source.kind != 'diagnostic' or source.owner_id != project.owner_id:
        return []
    query = select(m.Message).where(
        m.Message.chat_id == source.id, m.Message.role.in_(('user','assistant')),
    )
    if cutoff is not None:
        query = query.where(m.Message.created_at <= cutoff)
    messages = db.scalars(query.order_by(m.Message.created_at,m.Message.id))
    return [{'role':message.role,'text':message.text} for message in messages]


@app.post('/api/deals/{did}/accept')
def accept(did:str,body:s.DealConsent|None=None,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = locked_deal(db,u,did)
    if deal.status not in ('invited','applied'):
        raise HTTPException(409,'Приглашение или отклик уже обработаны')
    receiver = (deal.provider_id,'provider') if deal.status == 'invited' else (deal.customer_id,'customer')
    if receiver != (u.id,u.role):
        raise HTTPException(404,'Приглашение или отклик не найден')
    check_consent(deal,body)
    title = deal.terms.get('publication', {}).get('title') or 'Проектный чат'
    project = db.get(m.Project,deal.project_id)
    shared = {}
    cutoff = deal.terms.get('diagnostic_cutoff')
    if deal.status == 'invited' and cutoff:
        shared['shared_diagnostic'] = diagnostic_snapshot(db,project,datetime.fromisoformat(cutoff))
    chat = m.Chat(owner_id=deal.customer_id,kind='project',title=title,context=shared)
    db.add(chat)
    db.flush()
    db.add_all([m.ChatMember(chat_id=chat.id,user_id=user_id) for user_id in (deal.customer_id,deal.provider_id)])
    deal.chat_id = chat.id
    deal.status = 'negotiation'
    db.commit()
    return deal_out(deal)


@app.post('/api/deals/{did}/decline')
@app.post('/api/deals/{did}/cancel')
def close_pending_deal(did:str,request:Request,body:s.DealConsent|None=None,
                       u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = locked_deal(db,u,did)
    action = request.url.path.rsplit('/',1)[1]
    result = 'declined' if action == 'decline' else 'cancelled'
    if deal.status not in ('invited','applied') or not deal_policy.allowed(deal.status,result):
        raise HTTPException(409,'Приглашение или отклик уже обработаны')
    sender = deal.customer_id if deal.status == 'invited' else deal.provider_id
    receiver = deal.provider_id if deal.status == 'invited' else deal.customer_id
    if u.id != (receiver if action == 'decline' else sender):
        raise HTTPException(404,'Приглашение или отклик не найден')
    check_consent(deal,body)
    deal.status = result
    db.commit()
    return deal_out(deal)

def chat_deal(db, user, cid, *, write=False):
    chat = member(db,user,cid)
    if chat.kind != 'project':
        raise HTTPException(404,'Условия сделки не найдены')
    if write:
        lock_chat(db,cid)
    deal = db.scalar(select(m.Deal).where(m.Deal.chat_id == cid))
    if not deal or user.id not in (deal.customer_id,deal.provider_id):
        raise HTTPException(404,'Условия сделки не найдены')
    return deal


@app.get('/api/chats/{cid}/brief')
def project_brief(cid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid)
    version = deal.terms['version']
    snapshot = db.get(m.ProjectVersion,(deal.project_id,version))
    chat = db.get(m.Chat,cid)
    sandbox = db.scalar(select(m.Sandbox).where(
        m.Sandbox.project_id == deal.project_id, m.Sandbox.project_version == version,
    ))
    owner = u.id == deal.customer_id
    grant = db.get(m.SandboxGrant,(sandbox.id,deal.provider_id)) if sandbox else None
    has_grant = bool(grant and grant.expires_at > m.now())
    return {
        'project_id':deal.project_id,'version':version,
        'passport':snapshot.passport if snapshot else deal.terms.get('passport') or deal.terms.get('publication', {}),
        'diagnostic':chat.context.get('shared_diagnostic'),
        'sandbox_url':'/sandbox/'+sandbox.id if sandbox and (owner or has_grant) else None,
        'sandbox_grant':{'id':sandbox.id,'provider_id':deal.provider_id} if sandbox and owner and not has_grant else None,
        'can_create_sandbox':owner and not sandbox,
    }


@app.post('/api/chats/{cid}/brief/diagnostic')
def share_diagnostic(cid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid,write=True)
    if u.id != deal.customer_id or u.role != 'customer':
        raise HTTPException(404,'Чат не найден')
    chat = db.get(m.Chat,cid,populate_existing=True)
    if 'shared_diagnostic' not in chat.context:
        project = db.get(m.Project,deal.project_id)
        chat.context = {**chat.context,'shared_diagnostic':diagnostic_snapshot(db,project)}
        db.commit()
    return {'ok':True}


def deal_versions(db, deal):
    return db.scalars(select(m.DealVersion).where(m.DealVersion.deal_id == deal.id)
                      .order_by(m.DealVersion.version.desc())).all()


def terms_view(db, deal, versions=None):
    if versions is None:
        versions = deal_versions(db,deal)
    current = versions[0] if versions else None
    approvals = db.scalars(select(m.DealApproval).where(m.DealApproval.deal_id == deal.id)).all() if current else []
    by_version = {}
    for approval in approvals:
        by_version.setdefault(approval.version,set()).add(approval.user_id)
    return {
        'status':deal.status,
        'current_version':current.version if current else 0,
        'versions':[{
            'version':version.version, 'terms':version.content,
            'author':'customer' if version.author_id == deal.customer_id else 'provider',
            'approvals':{
                'customer':deal.customer_id in by_version.get(version.version, ()),
                'provider':deal.provider_id in by_version.get(version.version, ()),
            },
        } for version in versions],
    }


@app.get('/api/chats/{cid}/terms')
def read_terms(cid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid)
    return {**terms_view(db,deal),'viewer':'customer' if u.id == deal.customer_id else 'provider'}


@app.post('/api/chats/{cid}/terms',status_code=201)
def propose_terms(cid:str,body:s.DealTermsUpdate,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid,write=True)
    if deal.status != 'negotiation' and not deal_policy.allowed(deal.status,'negotiation'):
        raise HTTPException(409,'На текущем этапе условия нельзя изменить')
    versions = deal_versions(db,deal)
    current = versions[0] if versions else None
    version = current.version if current else 0
    if version != body.base_version:
        raise HTTPException(409,'Появилась новая версия условий. Обновите карточку.')
    content = body.terms.model_dump()
    if current and content == current.content:
        return terms_view(db,deal,versions)
    offered = m.DealVersion(deal_id=deal.id,version=version+1,author_id=u.id,content=content)
    db.add(offered)
    deal.status = 'negotiation'
    db.commit()
    return terms_view(db,deal,[offered,*versions])


@app.post('/api/chats/{cid}/terms/{version}/approve')
def approve_terms(cid:str,version:int,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid,write=True)
    versions = deal_versions(db,deal)
    if not versions or versions[0].version != version:
        raise HTTPException(409,'Подтвердите текущую версию условий')
    if deal.status not in ('negotiation','agreed'):
        raise HTTPException(409,'На текущем этапе условия нельзя подтвердить')
    key = (deal.id,version,u.id)
    if not db.get(m.DealApproval,key):
        db.add(m.DealApproval(deal_id=deal.id,version=version,user_id=u.id))
        other = deal.provider_id if u.id == deal.customer_id else deal.customer_id
        if db.get(m.DealApproval,(deal.id,version,other)):
            deal.status = 'agreed'
        db.commit()
    return terms_view(db,deal,versions)


def active_pilot(db,deal):
    return db.scalar(select(m.Pilot).where(m.Pilot.deal_id == deal.id))


def pilot_submissions(db,pilot):
    return db.scalars(select(m.PilotSubmission).where(m.PilotSubmission.pilot_id == pilot.id)
                      .order_by(m.PilotSubmission.revision.desc())).all()


def pilot_out(db,deal,pilot,user):
    viewer = 'customer' if deal.customer_id == user.id else 'provider'
    state = {'viewer':viewer,'deal_status':deal.status,'pilot':None}
    if not pilot:
        if deal.status == 'agreed':
            state['terms_version'] = db.scalar(select(func.max(m.DealVersion.version)).where(
                m.DealVersion.deal_id == deal.id
            ))
        return state
    version = db.get(m.DealVersion,(deal.id,pilot.terms_version))
    attachments = {}
    rows = db.scalars(select(m.PilotEvidenceAttachment).join(m.PilotSubmission)
                      .where(m.PilotSubmission.pilot_id == pilot.id).order_by(m.PilotEvidenceAttachment.metric_index))
    for row in rows:
        attachments.setdefault(row.submission_id,[]).append({
            'metric_index':row.metric_index,'name':row.name,'media_type':row.media_type,'size':row.size,
            'url':f'/api/chats/{deal.chat_id}/pilot/submissions/{row.submission_id}/evidence/{row.metric_index}',
        })
    state['pilot'] = {
        'id':pilot.id,'status':pilot.status,'talent':pilot.talent,'terms_version':pilot.terms_version,
        'terms':version.content,
        'started_at':pilot.started_at.isoformat()+'Z','due_at':pilot.due_at.isoformat()+'Z',
        'overdue':pilot.due_at < m.now(),
        'submissions':[{
            'id':submission.id,'revision':submission.revision,'summary':submission.summary,
            'results':submission.results,'review':submission.review,
            'eligible_for_acceptance':pilots.can_accept(submission.results),
            'attachments':attachments.get(submission.id,[]),
        } for submission in pilot_submissions(db,pilot)],
    }
    return state


@app.get('/api/chats/{cid}/pilot')
def read_pilot(cid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid)
    return pilot_out(db,deal,active_pilot(db,deal),u)


@app.post('/api/chats/{cid}/pilot/start')
def start_pilot(cid:str,body:s.PilotStart,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid,write=True)
    if deal.customer_id != u.id:
        raise HTTPException(403,'Пилот запускает заказчик')
    previous = active_pilot(db,deal)
    if previous:
        if previous.terms_version != body.terms_version:
            raise HTTPException(409,'Пилот привязан к другой версии условий')
        return pilot_out(db,deal,previous,u)
    versions = deal_versions(db,deal)
    if not deal_policy.allowed(deal.status,'in_progress') or not versions or versions[0].version != body.terms_version:
        raise HTTPException(409,'Согласуйте текущую версию условий перед запуском')
    approved = set(db.scalars(select(m.DealApproval.user_id).where(
        m.DealApproval.deal_id == deal.id,m.DealApproval.version == body.terms_version,
    )))
    if approved != {deal.customer_id,deal.provider_id}:
        raise HTTPException(409,'Нужны согласия двух участников')
    terms = versions[0].content
    talent = terms['price_rub'] == 0
    if talent:
        db.execute(update(m.User).where(m.User.id == deal.provider_id).values(name=m.User.name))
        provider = db.get(m.User,deal.provider_id,populate_existing=True)
        if provider.profile.get('kind') != 'talent' or not provider.profile.get('free_poc'):
            raise HTTPException(409,'Бесплатный PoC доступен команде Talent с действующим согласием на бесплатный пилот')
        if terms['duration_days'] > 14 or terms.get('data_mode') not in ('synthetic','deidentified'):
            raise HTTPException(409,'Для Talent согласуйте срок до 14 дней и режим синтетических или обезличенных данных')
        if db.get(m.ActiveTalentPilot,deal.provider_id):
            raise HTTPException(409,'У команды уже есть активный бесплатный пилот')
    started = m.now()
    pilot = m.Pilot(deal_id=deal.id,terms_version=body.terms_version,talent=talent,
                    started_at=started,due_at=started+timedelta(days=terms['duration_days']))
    db.add(pilot)
    db.flush()
    if talent:
        db.add(m.ActiveTalentPilot(provider_id=deal.provider_id,pilot_id=pilot.id))
    deal.status = 'in_progress'
    db.commit()
    return pilot_out(db,deal,pilot,u)


def require_pilot(db,deal):
    pilot = active_pilot(db,deal)
    if not pilot:
        raise HTTPException(404,'Пилот не запущен')
    return pilot


PILOT_ATTACHMENT_LIMIT = 5 * 1024 * 1024
PILOT_BODY_LIMIT = 4 * ((PILOT_ATTACHMENT_LIMIT+2)//3) + 32 * 1024

def decode_pilot_attachments(measurements):
    files = []
    total = 0
    for measurement in measurements:
        attachment = measurement.attachment
        if attachment is None:
            continue
        if any(ord(char)<32 or char in '/\\' for char in attachment.name):
            raise HTTPException(422,'Недопустимое имя файла доказательства')
        contents = private_files.decode_file(attachment.file_base64,attachment.media_type)
        total += len(contents)
        if total > PILOT_ATTACHMENT_LIMIT:
            raise HTTPException(413,'На одну сдачу можно приложить до 5 МиБ')
        files.append(m.PilotEvidenceAttachment(
            metric_index=measurement.metric_index,name=attachment.name,media_type=attachment.media_type,
            size=len(contents),checksum=sha256(contents).hexdigest(),contents=contents,
        ))
    return files

def attachment_signature(files):
    return sorted((file.metric_index,file.name,file.media_type,file.checksum) for file in files)

@app.post('/api/chats/{cid}/pilot/submit')
async def submit_pilot(cid:str,request:Request,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid)
    if deal.provider_id != u.id:
        raise HTTPException(403,'Результат сдаёт исполнитель')
    raw = await private_files.bounded_json_body(request,PILOT_BODY_LIMIT)
    try:
        body = s.PilotSubmission.model_validate_json(raw)
    except ValidationError as error:
        raise HTTPException(422,'Проверьте значения KPI и параметры вложений') from error
    files = decode_pilot_attachments(body.measurements)
    deal = chat_deal(db,u,cid,write=True)
    pilot = require_pilot(db,deal)
    terms = db.get(m.DealVersion,(deal.id,pilot.terms_version)).content
    try:
        results = pilots.evaluate_measurements(terms['metrics'],body.measurements)
    except ValueError as error:
        raise HTTPException(422,str(error)) from error
    submissions = pilot_submissions(db,pilot)
    current = submissions[0] if submissions else None
    revision = current.revision if current else 0
    if (pilot.status == 'review' and current and revision == body.base_revision+1
            and current.summary == body.summary and current.results == results):
        previous = db.scalars(select(m.PilotEvidenceAttachment).where(
            m.PilotEvidenceAttachment.submission_id == current.id
        ))
        if attachment_signature(previous) == attachment_signature(files):
            return pilot_out(db,deal,pilot,u)
    if pilot.status != 'in_progress' or revision != body.base_revision:
        raise HTTPException(409,'Результат уже обновился. Откройте актуальный пилот')
    if m.now() > pilot.due_at:
        raise HTTPException(409,'Срок сдачи пилота истёк')
    submission = m.PilotSubmission(pilot_id=pilot.id,revision=revision+1,summary=body.summary,results=results)
    db.add(submission)
    db.flush()
    for file in files:
        file.submission_id = submission.id
    db.add_all(files)
    deal.status = pilot.status = 'review'
    db.commit()
    return pilot_out(db,deal,pilot,u)

@app.get('/api/chats/{cid}/pilot/submissions/{submission_id}/evidence/{metric_index}')
def pilot_attachment(cid:str,submission_id:str,metric_index:int,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid)
    pilot = require_pilot(db,deal)
    submission = db.get(m.PilotSubmission,submission_id)
    if not submission or submission.pilot_id != pilot.id:
        raise HTTPException(404,'Файл доказательства не найден')
    evidence_file = db.get(m.PilotEvidenceAttachment,(submission_id,metric_index))
    if not evidence_file:
        raise HTTPException(404,'Файл доказательства не найден')
    return private_files.download_file(evidence_file.contents,evidence_file.media_type,f'pilot-kpi-{metric_index+1}')


def release_talent_slot(db,deal,pilot):
    if pilot.talent:
        slot = db.get(m.ActiveTalentPilot,deal.provider_id)
        if slot and slot.pilot_id == pilot.id:
            db.delete(slot)


@app.post('/api/chats/{cid}/pilot/review')
def review_pilot(cid:str,body:s.PilotReview,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid,write=True)
    if deal.customer_id != u.id:
        raise HTTPException(403,'Результат проверяет заказчик')
    pilot = require_pilot(db,deal)
    submissions = pilot_submissions(db,pilot)
    latest = submissions[0] if submissions else None
    if not latest or latest.id != body.submission_id:
        raise HTTPException(409,'Проверьте последнюю сдачу результата')
    review = body.model_dump(exclude={'submission_id'})
    if latest.review == review:
        return pilot_out(db,deal,pilot,u)
    if pilot.status != 'review' or latest.review:
        raise HTTPException(409,'Результат уже обработан')
    if body.decision == 'accept' and (not body.evidence_reviewed or not pilots.can_accept(latest.results)):
        raise HTTPException(409,'Для приёмки нужны фактические измерения, выполнение всех KPI и проверка доказательств')
    latest.review = review
    next_status = {'changes':'in_progress','reject':'rejected','accept':'accepted'}[body.decision]
    deal.status = pilot.status = next_status
    if next_status in ('accepted','rejected'):
        release_talent_slot(db,deal,pilot)
    if next_status == 'accepted':
        db.add_all(m.XPEvent(pilot_id=pilot.id,kind=kind,provider_id=deal.provider_id,points=points)
                   for kind, points in pilots.XP_AWARDS.items())
    db.commit()
    return pilot_out(db,deal,pilot,u)


@app.post('/api/chats/{cid}/pilot/cancel')
def cancel_pilot(cid:str,u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    deal = chat_deal(db,u,cid,write=True)
    pilot = require_pilot(db,deal)
    if pilot.status == 'cancelled':
        return pilot_out(db,deal,pilot,u)
    if not deal_policy.allowed(deal.status,'cancelled'):
        raise HTTPException(409,'Завершённый пилот нельзя отменить')
    deal.status = pilot.status = 'cancelled'
    release_talent_slot(db,deal,pilot)
    db.commit()
    return pilot_out(db,deal,pilot,u)


@app.get('/api/me/xp')
def xp_history(u:m.User=Depends(get_user),db:DBSession=Depends(get_db)):
    if u.role != 'provider':
        raise HTTPException(403,'Выберите роль исполнителя')
    events = db.scalars(select(m.XPEvent).where(m.XPEvent.provider_id == u.id)
                        .order_by(m.XPEvent.created_at.desc(),m.XPEvent.kind)).all()
    return {'total':sum(event.points for event in events), 'events':[{
        'pilot_id':event.pilot_id,'kind':event.kind,'points':event.points,'created_at':event.created_at.isoformat()+'Z',
    } for event in events]}
