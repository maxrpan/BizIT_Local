import asyncio
import json
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
import httpx
from sqlalchemy import select

from app import config, models as m
from app.db import SessionLocal
from app.main import app
from app.schemas import AIResponse
from app.services import llm
from app.telegram import Bot
from test_core import H, create


def test_private_bot_pairing_and_shared_dialog(monkeypatch):
    outbound, turns = [], []
    bot_id = '99001'
    token = bot_id + ':' + 'a' * 40

    async def offline_worker(_settings):
        await asyncio.Event().wait()

    async def respond(kind, context, history, text):
        if text == 'Синтетическая задача' and not turns:
            turns.append(('transient', text))
            raise llm.LLMError('Временный сбой')
        turns.append((kind, text))
        return AIResponse(reply='Ответ для Telegram и сайта'), {}

    def mock_api(request):
        outbound.append((request.url.path.rsplit('/',1)[-1], json.loads(request.content)))
        return httpx.Response(200, json={'ok': True, 'result': True})

    monkeypatch.setattr(config, 'TELEGRAM_RUN_LOCAL', True)
    monkeypatch.setattr(config, 'TELEGRAM_BOT_TOKEN', token)
    monkeypatch.setattr(config, 'TELEGRAM_LOOPBACK_URL', 'http://127.0.0.1:8002')
    monkeypatch.setattr('app.telegram.run', offline_worker)
    monkeypatch.setattr(llm,'configured',lambda:True)
    monkeypatch.setattr(llm,'respond',respond)

    async def update(identifier, text, actor=101, group=False, callback=False):
        async with httpx.AsyncClient(transport=httpx.MockTransport(mock_api)) as adapter:
            message = {'chat': {'id':actor, 'type':'group' if group else 'private'}}
            sender = {'id': actor}
            if callback:
                event = {'callback_query': {'message':message, 'from':sender, 'id':'cb', 'data':text}}
            else:
                message.update(text=text, **{'from':sender})
                event = {'message':message}
            await Bot(adapter, token, bot_id, config.TELEGRAM_LOOPBACK_URL).handle({'update_id': identifier, **event})

    def receive(*args, **kwargs):
        asyncio.run(update(*args, **kwargs))

    with TestClient(app) as website, TestClient(app) as outsider:
        owner, *_ = create(website,'customer')
        create(outsider,'customer')
        receive(1, '/start', group=True)
        assert not outbound
        receive(2, '/start')
        url = outbound[-1][1]['text'].rsplit('\n',1)[-1]
        ticket = urlsplit(url).fragment.removeprefix('telegram=')
        assert website.post('/api/telegram/pair',json={'ticket':ticket}).status_code == 403
        prepared = website.post('/api/telegram/pair',headers=H,json={'ticket':ticket})
        assert prepared.status_code == 200
        code = prepared.json()['code']
        assert website.post('/api/telegram/pair',headers=H,json={'ticket':ticket}).status_code == 409
        receive(3, '/link '+code, actor=102)
        assert not website.get('/api/telegram/status').json()['linked']
        receive(4, '/link '+code)
        assert website.get('/api/telegram/status').json()['linked']
        assert not outsider.get('/api/telegram/status').json()['linked']
        assert website.post('/api/telegram/pair',headers=H,json={'ticket':ticket}).status_code == 404

        outsider_chat = outsider.post('/api/chats',headers=H).json()['id']
        receive(5,'open:'+outsider_chat,callback=True)
        assert 'найден' in outbound[-1][1]['text']
        receive(6,'/new',callback=True)
        receive(6,'/new',callback=True)
        owned = website.get('/api/chats').json()
        assert len(owned) == 1
        receive(7, '/chats')
        assert outbound[-1][1]['reply_markup']['inline_keyboard'][0][0]['callback_data'] == 'open:'+owned[0]['id']
        receive(8, 'Синтетическая задача')
        receive(8, 'Синтетическая задача')
        receive(9, '/ready')
        assert 'Черновик обновляется в обычном диалоге' in outbound[-1][1]['text']
        assert turns == [('transient','Синтетическая задача'), ('diagnostic','Синтетическая задача')]
        messages = website.get(f"/api/chats/{owned[0]['id']}/messages").json()['messages']
        receive(12, '/history')
        assert 'Синтетическая задача' in outbound[-1][1]['text']
        assert len(messages) == 2 and 'Как сейчас устроена работа' in messages[-1]['text']
        assert messages[-1]['text'] in outbound[-1][1]['text']

        assert website.delete('/api/telegram/link',headers=H).status_code == 204
        receive(10, 'Ответ после отключения')
        assert len(turns) == 2
        with SessionLocal() as db:
            assert db.scalar(select(m.TelegramLink).where(m.TelegramLink.user_id == owner['id'])) is None
