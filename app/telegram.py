"""Local Telegram polling, account pairing, and BizIT chat navigation."""

import asyncio
from datetime import timedelta
import json
import logging
import re
from secrets import compare_digest, token_hex, token_urlsafe
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
import httpx
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DBSession

from app import config, models as m
from app.db import SessionLocal, get_db
from app.schemas import TextIn
from app.services.auth import digest, get_user, limit_attempts

router = APIRouter(prefix='/api/telegram')
log = logging.getLogger('uvicorn.error')
WELCOME = 'Привет! Я BizAI, ассистент BizIT. Помогу описать задачу, уточнить детали и собрать черновик ТЗ.'
COMMANDS = {
    'start': 'Начать работу', 'chats': 'Мои чаты', 'new': 'Новый чат',
    'history': 'История текущего диалога', 'ready': 'Подготовить черновик', 'help': 'Как пользоваться', 'unlink': 'Отключить Telegram',
}


def settings():
    token = config.TELEGRAM_BOT_TOKEN
    origin = config.TELEGRAM_WEB_URL or config.TELEGRAM_LOOPBACK_URL
    try:
        url = urlsplit(origin)
        valid_origin = (not (url.username or url.password or url.query or url.fragment) and
                        bool(url.hostname) and url.path in ('', '/') and
                        (url.scheme == 'https' or (url.scheme == 'http' and url.hostname in ('127.0.0.1', 'localhost'))))
    except ValueError:
        return None
    if (config.TELEGRAM_RUN_LOCAL and not config.BIZIT_LOCAL_DEMO and valid_origin
            and re.fullmatch(r'\d{1,20}:[A-Za-z0-9_-]{20,100}', token)):
        return token.split(':', 1)[0], origin.rstrip('/')
    return None


class Ticket(BaseModel):
    ticket: str = Field(pattern=r'^[A-Za-z0-9_-]{32}$')


def locks_pairing(db, where):
    # A conditional update also acquires a write lock in SQLite.
    db.execute(update(m.TelegramPairing).where(where).values(expires=m.TelegramPairing.expires))
    return db.scalar(select(m.TelegramPairing).where(where).execution_options(populate_existing=True))


@router.get('/status')
def status(user: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    active = settings()
    linked = active and db.scalar(select(m.TelegramLink.telegram_id).where(
        m.TelegramLink.bot_id == active[0], m.TelegramLink.user_id == user.id
    ))
    return {'enabled': bool(active), 'linked': bool(linked)}


@router.post('/pair')
def prepare_pairing(body: Ticket, user: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    active = settings()
    if not active:
        raise HTTPException(503, 'Подключение Telegram выключено.')
    if user.role not in ('customer', 'provider'):
        raise HTTPException(409, 'Сначала выберите роль на сайте.')
    where = (m.TelegramPairing.bot_id == active[0]) & (m.TelegramPairing.ticket_hash == digest(body.ticket))
    item = locks_pairing(db, where)
    if not item or item.expires <= m.now():
        raise HTTPException(404, 'Ссылка истекла. Запросите новую через /start.')
    if item.user_id is not None:
        raise HTTPException(409, 'Код уже выдан. Если вы его потеряли, запросите новую ссылку.')
    code = token_hex(6).upper()
    item.user_id = user.id
    item.code_hash = digest(code)
    db.commit()
    return {'code': code}


@router.delete('/link', status_code=204)
def unlink_account(user: m.User = Depends(get_user), db: DBSession = Depends(get_db)):
    active = settings()
    if active:
        db.execute(delete(m.TelegramLink).where(m.TelegramLink.bot_id == active[0], m.TelegramLink.user_id == user.id))
        db.execute(delete(m.TelegramPairing).where(m.TelegramPairing.bot_id == active[0], m.TelegramPairing.user_id == user.id))
        db.commit()


def new_ticket(db, bot_id, telegram_id):
    ticket = token_urlsafe(24)
    db.execute(delete(m.TelegramPairing).where(m.TelegramPairing.expires <= m.now()))
    db.merge(m.TelegramPairing(bot_id=bot_id, telegram_id=telegram_id, ticket_hash=digest(ticket),
                              user_id=None, code_hash=None, expires=m.now() + timedelta(minutes=10)))
    db.commit()
    return ticket


def complete_pairing(db, bot_id, telegram_id, code):
    limit_attempts(telegram_id, 'telegram_pair')
    where = (m.TelegramPairing.bot_id == bot_id) & (m.TelegramPairing.telegram_id == telegram_id)
    item = locks_pairing(db, where)
    if (not item or not item.user_id or not item.code_hash or item.expires <= m.now()
            or not compare_digest(item.code_hash, digest(code.upper()))):
        raise HTTPException(400, 'Код неверен или истёк. Запросите новую ссылку через /start.')
    db.add(m.TelegramLink(bot_id=bot_id, telegram_id=telegram_id, user_id=item.user_id))
    db.delete(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Этот аккаунт уже связан. Сначала отключите прежнюю привязку в профиле BizIT.') from None


class TelegramError(Exception):
    def __init__(self, status=0):
        self.status = status


class Bot:
    def __init__(self, client, token, bot_id, web_url):
        self.client = client
        self.base = f'https://api.telegram.org/bot{token}/'
        self.bot_id = bot_id
        self.web_url = web_url

    async def api(self, method, **payload):
        try:
            response = await self.client.post(self.base + method, json=payload)
            if not response.is_success:
                raise TelegramError(response.status_code)
            data = response.json()
            if data.get('ok') is not True:
                raise TelegramError()
            return data['result']
        except (httpx.HTTPError, ValueError, KeyError, AttributeError):
            raise TelegramError() from None

    async def say(self, to, text, buttons=None):
        # Even supplementary Unicode characters stay under Telegram's size limit.
        while text:
            edge = len(text) if len(text) <= 1950 else max(
                text.rfind('\n', 850, 1950), text.rfind(' ', 850, 1950), 850
            )
            part, text = text[:edge], text[edge:].lstrip()
            markup = {'reply_markup': {'inline_keyboard': buttons}} if buttons and not text else {}
            await self.api('sendMessage', chat_id=to, text=part, link_preview_options={'is_disabled': True}, **markup)

    async def handle(self, update_data):
        from app.main import chats, create_owned_chat, member, send

        callback = update_data.get('callback_query')
        msg = callback.get('message') if callback else update_data.get('message')
        actor = callback.get('from', {}) if callback else (msg or {}).get('from', {})
        destination = (msg or {}).get('chat', {})
        if destination.get('type') != 'private' or destination.get('id') != actor.get('id') or actor.get('is_bot'):
            return
        to = destination['id']
        sender = str(to)
        update_id = update_data['update_id']
        value = (callback.get('data', '') if callback else msg.get('text', '')).strip()
        head, _, arg = value.partition(' ')
        command = head.split('@', 1)[0]
        if callback:
            try:
                await self.api('answerCallbackQuery', callback_query_id=callback['id'])
            except TelegramError:
                pass

        menu = [
            [{'text':'Мои чаты','callback_data':'/chats'}, {'text':'Новый чат','callback_data':'/new'}],
            [{'text':'История','callback_data':'/history'}],
        ]
        message_id = UUID(hex=digest(f'telegram:{self.bot_id}:{update_id}')[:32], version=4)
        with SessionLocal() as db:
            link = db.get(m.TelegramLink, (self.bot_id, sender))
            try:
                if command in ('/start', '/connect') and not link:
                    ticket = new_ticket(db, self.bot_id, sender)
                    url = f'{self.web_url}/#telegram={ticket}'
                    login_tip = 'Войдите на сайте, затем отправьте выданную команду /link в этот чат.'
                    if self.web_url.startswith('https://'):
                        await self.say(to, WELCOME + '\n\n' + login_tip, [[{'text':'Войти в BizIT', 'url':url}]])
                    else:
                        await self.say(to, WELCOME + '\n\nОткройте ссылку в браузере. '
                                       'Если Telegram не открывает локальный адрес, скопируйте его в браузер. '
                                       + login_tip + '\n' + url)
                    return
                if command == '/link' and not link:
                    complete_pairing(db, self.bot_id, sender, arg.strip())
                    await self.say(to, 'Telegram подключён. Выберите диалог или создайте новый.', menu)
                    return
                if not link:
                    await self.say(to, 'Чтобы связать аккаунты, нажмите /start.')
                    return
                user = db.get(m.User, link.user_id)
                if command == '/unlink':
                    db.delete(link)
                    db.commit()
                    await self.say(to, 'Telegram отключён. Переписка осталась в BizIT.')
                    return
                if command in ('/start', '/help'):
                    await self.say(to, WELCOME + '\n\nВыберите диалог или создайте новый, затем напишите сообщение. /ready — подготовить черновик. /unlink — отключить Telegram.', menu)
                    return
                if command == '/chats' or command.startswith('list:'):
                    page = min(999, int(command[5:])) if re.fullmatch(r'list:[0-9]{1,3}', command) else 0
                    items = [chat for chat in chats(user, db) if chat['kind'] != 'project']
                    rows = [[{'text':item['title'][:45], 'callback_data':'open:'+item['id']}] for item in items[page*8:page*8+8]]
                    nav = []
                    if page:
                        nav.append({'text':'← Назад', 'callback_data':f'list:{page-1}'})
                    if len(items) > (page+1)*8:
                        nav.append({'text':'Дальше →', 'callback_data':f'list:{page+1}'})
                    if nav:
                        rows.append(nav)
                    await self.say(to, 'Выберите диалог.' if items else 'У вас пока нет AI-диалогов.', rows + menu)
                    return
                if command == '/new':
                    chat = create_owned_chat(user, db, chat_id=str(message_id))
                    link.active_chat_id = chat.id
                    db.commit()
                    await self.say(to, 'Новый диалог открыт. Напишите о задаче или команде.', menu)
                    return
                if callback and command.startswith('open:'):
                    chat = member(db, user, command[5:])
                    if chat.kind == 'project':
                        raise HTTPException(404, 'Диалог недоступен.')
                    link.active_chat_id = chat.id
                    db.commit()
                    await self.say(to, f'Открыт «{chat.title}». Напишите сообщение.', [
                        [{'text':'Подготовить черновик','callback_data':'/ready'}], *menu])
                    return
                if command == '/history' or (callback and re.fullmatch(r'hist:[0-9]{1,6}', command)):
                    if not link.active_chat_id:
                        await self.say(to, 'Сначала выберите диалог.', menu)
                        return
                    chat = member(db, user, link.active_chat_id)
                    if chat.kind == 'project':
                        raise HTTPException(404, 'Диалог недоступен.')
                    page = int(command[5:]) if command.startswith('hist:') else 0
                    rows = db.scalars(select(m.Message).where(m.Message.chat_id == chat.id)
                        .order_by(m.Message.created_at.desc(), m.Message.id.desc()).offset(page * 6).limit(7)).all()
                    nav = []
                    if page:
                        nav.append({'text':'Новее →', 'callback_data':f'hist:{page-1}'})
                    if len(rows) > 6 and page < 999999:
                        nav.insert(0, {'text':'← Раньше', 'callback_data':f'hist:{page+1}'})
                    excerpts = []
                    for row in reversed(rows[:6]):
                        label = 'BizAI' if row.role == 'assistant' else 'Вы'
                        excerpts.append(f'{label}: {row.text}')
                    await self.say(to, 'История · '+chat.title+'\n\n'+('\n\n'.join(excerpts) or 'Здесь пока нет сообщений.'),
                                   ([nav] if nav else []) + menu)
                    return
                if not value:
                    await self.say(to, 'В Telegram пока доступен текст. PDF, фото и голос можно отправить через сайт.')
                    return
                if (callback or command.startswith('/')) and command not in ('/ready', '/готово'):
                    await self.say(to, 'Команды доступны через /help.', menu)
                    return
                if not link.active_chat_id:
                    await self.say(to, 'Сначала выберите диалог или создайте новый.', menu)
                    return
                chat = member(db, user, link.active_chat_id)
                if chat.kind == 'project':
                    raise HTTPException(404, 'Диалог недоступен.')
                payload = TextIn(text='/готово' if command == '/ready' else value, request_id=message_id)
                chat_id, user_id = chat.id, user.id
                for attempt, delay in enumerate((1, 2, 0)):
                    binding = db.get(m.TelegramLink, (self.bot_id, sender), populate_existing=True)
                    if not binding or binding.user_id != user_id:
                        return
                    result = await send(chat_id, payload, user, db)
                    if not isinstance(result, Response):
                        break
                    failure = json.loads(result.body)
                    db.rollback()
                    if not failure.get('retryable') or attempt == 2:
                        await self.say(to, failure.get('detail') or 'Ассистент временно недоступен.', menu)
                        return
                    await asyncio.sleep(max(delay, min(5, failure.get('retry_after', 0))))
                # A web user can revoke access while an answer is being generated.
                if db.get(m.TelegramLink, (self.bot_id, sender), populate_existing=True):
                    for message in result['messages']:
                        if message['role'] == 'assistant':
                            await self.say(to, message['text'])
            except HTTPException as error:
                await self.say(to, error.detail if isinstance(error.detail, str) else 'Не удалось выполнить действие.', menu)

    async def poll(self):
        actual = await self.api('getMe')
        if str(actual['id']) != self.bot_id:
            raise TelegramError()
        log.info('telegram_polling_ready')
        try:
            await self.api('setMyCommands', commands=[{'command':key, 'description':value} for key, value in COMMANDS.items()])
        except TelegramError as error:
            log.warning('telegram_command_setup_status=%s', error.status)
        with SessionLocal() as db:
            cursor = db.get(m.TelegramCursor, self.bot_id)
            offset = cursor.offset if cursor and cursor.updated_at > m.now() - timedelta(days=6) else 0
        while True:
            batch = await self.api('getUpdates', offset=offset, timeout=25,
                                   allowed_updates=['message', 'callback_query'])
            for item in batch:
                try:
                    await self.handle(item)
                except TelegramError:
                    raise
                except Exception as error:
                    log.error('telegram_update_failed type=%s', type(error).__name__)
                offset = item['update_id'] + 1
                with SessionLocal() as db:
                    db.merge(m.TelegramCursor(bot_id=self.bot_id, offset=offset, updated_at=m.now()))
                    db.commit()


async def run(active):
    # INFO requests contain the Telegram token in their URL.
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('httpcore').setLevel(logging.WARNING)
    async with httpx.AsyncClient(timeout=35) as client:
        bot = Bot(client, config.TELEGRAM_BOT_TOKEN, *active)
        while True:
            try:
                await bot.poll()
            except TelegramError as error:
                log.warning('telegram_polling_status=%s', error.status)
                await asyncio.sleep(10 if error.status == 409 else 4)
            except Exception as error:
                log.error('telegram_worker_failed type=%s', type(error).__name__)
                await asyncio.sleep(5)
