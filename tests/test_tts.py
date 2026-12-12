import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Event
from uuid import uuid4
import wave

from fastapi.testclient import TestClient
import httpx
from sqlalchemy import select

from app import config
from app.db import SessionLocal
from app.main import app
from app.models import Chat, ChatMember, ChatSend, Message, MessageSpeech, Project
from app.services import tts
from test_assistant import chat_response, mock_http
from test_core import H, create


def wave_bytes():
    result = BytesIO()
    with wave.open(result, 'wb') as sound:
        sound.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        sound.writeframes(b'\x11\x00' * 800)
    return result.getvalue()


def chat(client):
    cid = client.post('/api/chats', headers=H).json()['id']
    return cid, f'/api/chats/{cid}'


def test_send_retries_and_reads_committed_reply_without_regeneration(monkeypatch):
    calls = []

    def upstream(request):
        calls.append(request.url)
        return httpx.Response(503) if len(calls) == 1 else chat_response(reply='Уточните срок.')

    mock_http(monkeypatch, upstream)
    with TestClient(app) as client:
        create(client, 'customer')
        _, path = chat(client)
        draft = {'text': 'Улучшить работу СТО', 'request_id': str(uuid4())}
        payload = {'headers': H, 'json': draft}
        first = client.post(path+'/messages', **payload)
        assert first.status_code == 503 and first.json()['retryable']
        assert client.get(path+'/messages').json()['messages'] == []
        second = client.post(path+'/messages', **payload)
        assert second.is_success
        replay = client.post(path+'/messages', **payload)
        assert replay.json()['messages'] == second.json()['messages']
        assert client.post(path+'/messages', headers=H, json={**draft, 'text':'Изменённый текст'}).status_code == 409
        assert len(client.get(path+'/messages').json()['messages']) == len(calls) == 2


def test_speech_access_inflight_cache_and_hard_deletion(monkeypatch):
    started, resume = Event(), Event()
    calls = []
    audio = wave_bytes()
    model = 'elevenlabs/eleven-v4'
    monkeypatch.setattr(config, 'POLZA_TTS_MODEL', model)
    monkeypatch.setattr(config, 'POLZA_TTS_VOICE', 'test-preset')

    def upstream(request):
        if request.url.path.endswith('/chat/completions'):
            return chat_response(reply='**Итог**. Заявка 417 в CRM. Сумма 15 900,50 ₽ от 12.12.2026.', passport={'goal':'Учёт'})
        import json
        body = json.loads(request.content)
        assert body == {'model':model, 'input':'Итог. Заявка 417 в си-ар-эм. Сумма 15 900,50 ₽ от 12.12.2026.',
                        'voice':'test-preset', 'response_format':'mp3'}
        calls.append(body)
        started.set()
        assert resume.wait(8)
        return httpx.Response(200, json={'audio':base64.b64encode(audio).decode(), 'contentType':'audio/wav',
                                         'model':model, 'usage':{'cost_rub':.3}})

    mock_http(monkeypatch, upstream)
    with TestClient(app) as client, TestClient(app) as second, TestClient(app) as outsider, ThreadPoolExecutor() as pool:
        _, email, password = create(client, 'customer')
        create(outsider, 'customer')
        assert second.post('/api/auth/login', headers=H, json={'email': email, 'password': password}).is_success
        cid, path = chat(client)
        project = client.put(path+'/passport', headers=H, json={
            'industry':'Торговля','process':'Учёт','pain':'Ручной ввод',
            'goal':'Учёт','skills':['CRM'],'kpi':['1 минута'],
        }).json()
        assert client.post(f"/api/projects/{project['id']}/confirm", headers=H).is_success
        sent = client.post(path+'/messages', headers=H, json={'text':'Опишем задачу', 'request_id':str(uuid4())})
        user_message, reply = sent.json()['messages']
        url = f"{path}/messages/{reply['id']}/speech"
        _, another = chat(client)
        assert outsider.post(url, headers=H).status_code == 404
        assert client.post(f"{another}/messages/{reply['id']}/speech", headers=H).status_code == 404
        assert client.post(f"{path}/messages/{user_message['id']}/speech", headers=H).status_code == 404
        assert client.post(url).status_code == 403
        response = pool.submit(client.post, url, headers=H)
        try:
            assert started.wait(8)
            assert second.post(url, headers=H).status_code == 425
        finally:
            resume.set()
        result = response.result(timeout=8)
        assert result.content == audio
        assert result.headers['content-type'] == 'audio/wav'
        assert result.headers['x-bizit-lip-sync'] == '1'
        assert client.post(url+'?automatic=true', headers=H).content == audio
        assert len(calls) == 1
        project_id = next(item['id'] for item in client.get('/api/projects').json() if item['chat_id'] == cid)
        assert client.delete(path, headers=H).status_code == 204
        assert client.post(url, headers=H).status_code == 404
        with SessionLocal() as db:
            assert db.get(Chat, cid) is None
            assert db.scalar(select(ChatMember).where(ChatMember.chat_id == cid)) is None
            assert db.scalar(select(ChatSend).where(ChatSend.chat_id == cid)) is None
            assert db.get(Message, reply['id']) is None
            assert db.scalar(select(MessageSpeech).where(MessageSpeech.message_id == reply['id'])) is None
            assert db.get(Project, project_id).chat_id != cid
            assert db.get(Project, project_id).passport['goal'] == 'Учёт'


def test_automatic_speech_starts_before_playback_request(monkeypatch):
    started, resume = Event(), Event()
    calls = []
    audio = wave_bytes()
    monkeypatch.setattr(config, 'POLZA_TTS_MODEL', 'test-model')
    monkeypatch.setattr(config, 'POLZA_TTS_VOICE', 'test-voice')
    mock_http(monkeypatch, lambda request: chat_response(reply='Уточните срок.'))

    async def synthesize(text, *, model, voice):
        calls.append(text)
        started.set()
        assert await asyncio.to_thread(resume.wait, 8)
        return tts.Speech(audio, 'audio/wav', 1)

    monkeypatch.setattr(tts, 'synthesize', synthesize)
    with TestClient(app) as client, ThreadPoolExecutor() as pool:
        create(client, 'customer')
        _, path = chat(client)
        assert client.post(path+'/messages', headers=H, json={'text':'Опишем задачу'}).is_success
        assert not calls
        draft = {'text':'Опишем срок', 'request_id':str(uuid4()), 'automatic_speech':True}
        try:
            sent = client.post(path+'/messages', headers=H, json=draft)
            assert sent.is_success
            reply = sent.json()['messages'][1]
            assert started.wait(8)
            assert client.get(path+'/messages').json()['messages'][-1]['id'] == reply['id']
            replay = client.post(path+'/messages', headers=H, json=draft)
            assert replay.json()['messages'][1]['id'] == reply['id']
            url = f"{path}/messages/{reply['id']}/speech?automatic=true"
            playback = pool.submit(client.post, url, headers=H)
        finally:
            resume.set()
        assert playback.result(timeout=8).content == audio
        assert client.post(url, headers=H).content == audio
        assert calls == [reply['text']]


def test_speech_binary_and_brief_outcome(monkeypatch):
    import asyncio
    import json
    from pytest import raises

    def upstream(request):
        body = json.loads(request.content)
        assert body['input'] == 'Русская реплика.'
        return httpx.Response(200, headers={'Content-Type':'audio/wav; charset=binary'}, content=wave_bytes())

    mock_http(monkeypatch, upstream)
    result = asyncio.run(tts.synthesize('Русская реплика.', model='google/gemini-3.8-flash-tts', voice='Kore'))
    assert result.mime == 'audio/wav' and result.cost_rub is None and result.audio.startswith(b'RIFF')
    with raises(tts.SpeechError):
        tts.decode('audio/mpeg', b'<html>provider error</html>', 'test')
    text = '**ТЗ**\n\n## Желаемый результат\nЗаявка 417 на 15 900,50 ₽ от 12.12.2026 в CRM.\n\n## Шаги\n' + 'Описание шага. ' * 100
    brief = tts.prepare(text, automatic=True)
    assert '417' in brief and '15 900,50 ₽' in brief and '12.12.2026' in brief and 'си-ар-эм' in brief
    assert 'Описание шага' not in brief
    assert tts.prepare('В [заявке](https://example.test/123) — СТО, 2*3*4.') == 'В заявке — эс-тэ-о, 2*3*4.'
