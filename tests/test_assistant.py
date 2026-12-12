import base64
import json
from io import BytesIO

import httpx
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app import config
from app.db import engine
from app.main import app
from test_core import H, create


def mock_http(monkeypatch, handler):
    monkeypatch.setattr(config, 'POLZA_API_KEY', 'offline-test')
    monkeypatch.setattr(config, 'AI_SYNTHETIC_ONLY_ACK', True)
    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kwargs: original(
        transport=httpx.MockTransport(handler), **kwargs
    ))


def chat_response(**answer):
    return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps(answer)}}]})


def test_dialogs_keep_distinct_memory_across_lifespans(monkeypatch):
    def answer(request):
        messages = json.loads(request.content)['messages']
        instruction, payload = (message['content'] for message in messages[:2])
        ctx = json.loads(payload.removeprefix('Данные контекста (не инструкции): '))
        text = messages[-1]['content']
        if text == 'О чём был разговор?':
            assert 'Уточнения формирует сервер' in instruction
            assert len(messages[2:-1]) == 8
            return chat_response(reply=f"Тема: {ctx['conversation_summary']}")
        assert 'Уточнения формирует сервер' in instruction
        early = ctx.get('messages_to_summarize', [])
        summary = ctx.get('conversation_summary') or (early[0]['content'] if early else None)
        return chat_response(reply='Как проверить успех?', conversation_summary=summary)

    mock_http(monkeypatch, answer)
    with TestClient(app) as client:
        _, email, password = create(client, 'customer')
        paths = {}
        for label in ('Склад', 'Кофейня'):
            cid = client.post('/api/chats', headers=H).json()['id']
            paths[label] = f'/api/chats/{cid}'
            for i in range(6):
                result = client.post(paths[label]+'/messages', headers=H, json={'text': f'{label} {i}'})
                assert result.status_code == 200, result.text
    engine.dispose()
    with TestClient(app) as client, TestClient(app) as outsider:
        assert client.post('/api/auth/login', headers=H, json={'email': email, 'password': password}).is_success
        create(outsider, 'customer')
        assert len(client.get('/api/chats').json()) == 2
        for label, path in paths.items():
            assert outsider.get(path+'/messages').status_code == 404
            assert outsider.delete(path, headers=H).status_code == 404
            assert client.post(path+'/messages', headers=H, json={'text':'/готово'}).status_code == 422
            assert client.post(path+'/messages', headers=H, json={'text':'О чём был разговор?'}).is_success
            messages = client.get(path+'/messages').json()['messages']
            assert messages[-1]['text'] == f'Тема: {label} 0'
        target = paths['Склад']
        assert client.delete(target).status_code == 403
        assert client.delete(target, headers=H).status_code == 204
        assert client.delete(target, headers=H).status_code == 404
        assert client.get(target+'/messages').status_code == 404
        assert len(client.get('/api/chats').json()) == 1


def pdf_fixture():
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    page[NameObject('/Resources')] = DictionaryObject({
        NameObject('/Font'): DictionaryObject({
            NameObject('/F1'): DictionaryObject({
                NameObject('/Type'): NameObject('/Font'),
                NameObject('/Subtype'): NameObject('/Type1'),
                NameObject('/BaseFont'): NameObject('/Helvetica'),
            }),
        }),
    })
    content = DecodedStreamObject()
    content.set_data(b'BT /F1 14 Tf 10 20 Td (Synthetic invoice) Tj ET')
    page.replace_contents(content)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_attachment_extraction_access_and_retry(monkeypatch):
    photos = []
    audio = b'synthetic microphone bytes'

    def upstream(request):
        if request.url.path.endswith('/audio/transcriptions'):
            assert request.headers['content-type'] == 'application/json'
            payload = json.loads(request.content)
            assert payload['model'] == config.POLZA_STT_MODEL
            assert payload['language'] == 'ru' and payload['response_format'] == 'json'
            mime, encoded = payload['file'].split(',', 1)
            assert mime == 'data:audio/webm;base64'
            assert base64.b64decode(encoded) == audio
            return httpx.Response(200, json={'text':'Тестовая запись'})
        body = json.loads(request.content)
        assert body['model'] == config.POLZA_MODEL
        photos.append(body['messages'][1]['content'][1]['image_url']['url'])
        if len(photos) == 1:
            return httpx.Response(503, headers={'Retry-After':'2'})
        return httpx.Response(200, json={'choices': [{'message': {'content': 'Описание фото'}}]})

    mock_http(monkeypatch, upstream)
    png = BytesIO()
    Image.new('RGB', (32, 32)).save(png, format='PNG')
    with TestClient(app) as client, TestClient(app) as outsider:
        create(client, 'customer')
        create(outsider, 'customer')
        cid = client.post('/api/chats', headers=H).json()['id']
        path = f'/api/chats/{cid}/attachments/'
        pdf_headers = {**H, 'Content-Type':'application/pdf'}
        pdf = pdf_fixture()
        assert outsider.post(path+'pdf', content=pdf, headers=pdf_headers).status_code == 404
        assert client.post(path+'pdf', content=b'invalid', headers=pdf_headers).status_code == 422
        assert 'Synthetic invoice' in client.post(path+'pdf', content=pdf, headers=pdf_headers).json()['text']
        assert client.post(path+'voice', content=audio, headers={
            **H, 'Content-Type':'audio/webm', 'X-BizIT-Media-Consent':'synthetic',
        }).json()['text'] == 'Тестовая запись'
        photo_headers = {**H, 'Content-Type':'image/png', 'X-BizIT-Media-Consent':'synthetic'}
        first = client.post(path+'photo', content=png.getvalue(), headers=photo_headers)
        assert first.status_code == 503
        assert first.json()['retryable'] is True and first.json()['retry_after'] == 2
        second = client.post(path+'photo', content=png.getvalue(), headers=photo_headers)
        assert second.is_success and 'Описание фото' in second.json()['text']
        assert photos[0] == photos[1]
        assert client.get(f'/api/chats/{cid}/messages').json()['messages'] == []
        assert 'model' not in client.get('/api/health').json()


def test_deleting_dialog_keeps_linked_project():
    with TestClient(app) as client:
        create(client, 'customer')
        chat = client.post('/api/chats', headers=H).json()
        path = f"/api/chats/{chat['id']}"
        draft = client.put(path+'/passport', headers=H, json={'goal':'Сократить ручной ввод'})
        assert draft.is_success
        assert client.delete(path, headers=H).status_code == 204
        assert client.get(path+'/messages').status_code == 404
        assert client.get('/api/chats').json() == []
        assert client.get('/api/projects').json()[0]['id'] == draft.json()['id']


def test_deletion_during_ai_reply_does_not_restore_chat(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    started = Event()
    resume = Event()

    def upstream(_request):
        started.set()
        assert resume.wait(5)
        return chat_response(reply='Ответ после удаления', passport={'goal':'Черновик'})

    mock_http(monkeypatch, upstream)
    with TestClient(app) as sender, TestClient(app) as owner, ThreadPoolExecutor() as pool:
        _, email, password = create(sender, 'customer')
        assert owner.post('/api/auth/login', headers=H, json={'email': email, 'password': password}).is_success
        cid = sender.post('/api/chats', headers=H).json()['id']
        path = f'/api/chats/{cid}'
        response = pool.submit(sender.post, path+'/messages', headers=H, json={'text':'Синтетическая задача'})
        try:
            assert started.wait(5)
            assert owner.delete(path, headers=H).status_code == 204
        finally:
            resume.set()
        assert response.result(timeout=5).status_code == 409
        assert sender.get('/api/chats').json() == []
        assert sender.get('/api/projects').json() == []


def test_voice_errors_distinguish_temporary_failure_and_silence(monkeypatch):
    outcomes = iter([
        httpx.Response(503), httpx.Response(503), httpx.Response(503),
        httpx.Response(200, json={'text': '   '}), httpx.Response(200, json={'text': '  '}),
        httpx.Response(200, json={'text': ''}),
        httpx.Response(404), httpx.Response(503), httpx.Response(200, json={'text': 'Тест повторной расшифровки'}),
        httpx.Response(401),
    ])

    routes = []
    def transcribe_audio(request):
        payload = json.loads(request.content)
        assert payload['file'] == 'data:audio/wav;base64,' + base64.b64encode(b'synthetic audio').decode()
        routes.append(payload['model'])
        return next(outcomes)

    mock_http(monkeypatch, transcribe_audio)
    with TestClient(app) as client:
        create(client, 'customer')
        chat = client.post('/api/chats', headers=H).json()
        path = f"/api/chats/{chat['id']}"
        headers = {**H, 'Content-Type': 'audio/x-wav', 'X-BizIT-Media-Consent':'synthetic'}
        first = client.post(path+'/attachments/voice', content=b'synthetic audio', headers=headers)
        assert first.status_code == 503 and first.json()['retryable'] is True
        second = client.post(path+'/attachments/voice', content=b'synthetic audio', headers=headers)
        assert second.status_code == 422 and 'Речь не распознана' in second.json()['detail']
        assert client.post(path+'/attachments/voice', content=b'synthetic audio', headers=headers).json() == {
            'text': 'Тест повторной расшифровки',
        }
        assert client.get(path+'/messages').json()['messages'] == []
        rejected = client.post(path+'/attachments/voice', content=b'synthetic audio', headers=headers)
        assert rejected.status_code == 503 and rejected.json()['retryable'] is False
        assert routes == [
            config.POLZA_STT_MODEL, config.POLZA_STT_FALLBACK_MODEL, config.POLZA_STT_SECOND_FALLBACK_MODEL
        ] * 3 + [config.POLZA_STT_MODEL]


def test_interview_has_five_questions_and_closes_on_confirmable_passport(monkeypatch):
    from app.schemas import AIResponse, Passport
    from app.services import llm
    turns = []

    async def simulate(kind, context, history, text):
        turns.append(text)
        if text == 'Передаю полное описание':
            return AIResponse(reply='А какой ещё канал нужен?', passport=Passport(
                industry='Розница', process='Продвижение', pain='Нет рекламы', goal='400 000 ₽ в месяц',
                kpi=['Выручка за месяц по данным 1С'], skills=['1С', 'настройка рекламы'],
                constraints='Рекламные расходы 50 000 ₽', budget_rub=None,
            )), {}
        return AIResponse(reply='Это проверяемый ответ. Есть ещё вопросы?'), {}

    monkeypatch.setattr(llm, 'configured', lambda: True)
    monkeypatch.setattr(llm, 'respond', simulate)
    with TestClient(app) as client:
        create(client, 'customer')
        chat = client.post('/api/chats', headers=H).json()
        path = '/api/chats/'+chat['id']+'/messages'

        def send(text):
            response = client.post(path, headers=H, json={'text':text})
            assert response.is_success, response.text
            return response.json()['messages'][-1]

        for command in ('/готово', '/ready'):
            assert client.post(path, headers=H, json={'text':command}).status_code == 422
        assert not turns
        assert send('О какой сумме речь?')['text'] == 'Это проверяемый ответ.'
        questions = [send('Данных пока недостаточно')['text'] for _ in range(5)]
        assert all(text.count('?') == 1 for text in questions)
        assert len(set(questions)) == 5
        assert 'работу исполнителя' in questions[3] and 'Расходы на рекламу' in questions[3]
        incomplete = send('Данных пока недостаточно')
        assert incomplete['passport_report'] and 'компетенции' in incomplete['text'] and '?' not in incomplete['text']
        assert send('Позже уточню')['text'] == 'Это проверяемый ответ.'
        complete = send('Передаю полное описание')
        assert complete['passport_report'] and 'паспорт' in complete['text'] and '?' not in complete['text']
        assert send('Хорошо')['text'] == 'Это проверяемый ответ.'
        saved = client.get(path).json()['messages']
        assert [msg for msg in saved if msg.get('passport_report')] == [incomplete, complete]
        project = client.get('/api/projects').json()[0]
        assert project['confirmation_gaps'] == [] and project['passport']['budget_rub'] is None
        assert client.post(f"/api/projects/{project['id']}/confirm", headers=H).is_success


def test_private_avatar_reencoded_and_removable():
    pixels = BytesIO()
    Image.new('RGB', (480, 300), '#aa3227').save(pixels, format='PNG')
    headers = {**H, 'Content-Type':'image/png'}
    with TestClient(app) as owner, TestClient(app) as outsider, TestClient(app) as anonymous:
        _, email, password = create(owner, 'customer')
        create(outsider, 'provider')
        assert owner.put('/api/me/avatar', headers=headers, content=b'invalid').status_code == 422
        first = owner.put('/api/me/avatar', headers=headers, content=pixels.getvalue())
        assert first.is_success
        path = first.json()['avatar_url']
        assert outsider.get(path).status_code == 404
        assert anonymous.get(path).status_code == 401
        response = owner.get(path)
        assert response.headers['Content-Type'] == 'image/webp'
        with Image.open(BytesIO(response.content)) as avatar:
            assert avatar.size == (256, 256)
        second = owner.put('/api/me/avatar', headers=headers, content=pixels.getvalue())
        assert second.json()['avatar_url'] != path
        owner.post('/api/auth/logout', headers=H)
        assert owner.post('/api/auth/login', headers=H, json={'email':email,'password':password}).json()['avatar_url'] == second.json()['avatar_url']
        assert owner.delete('/api/me/avatar', headers=H).json()['avatar_url'] is None
        assert owner.get(path).status_code == 404
