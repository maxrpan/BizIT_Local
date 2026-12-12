from fastapi.testclient import TestClient
from app.main import app
from app.schemas import AIResponse,Passport,ProviderProfile
from app.services import llm,matching,deals
from uuid import uuid4
from asyncio import to_thread
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from app import config
from app.db import SessionLocal
from app.models import AIUsage, DealApproval, MatchRun
from sqlalchemy import select
H={'X-BizIT-Request':'1'}
def create(client,role):
    email=f'{uuid4().hex}@example.test'; password='test-password-1234'
    r=client.post('/api/auth/register',json={'name':role,'email':email,'password':password},headers=H);assert r.status_code==201,r.text
    u=r.json();assert client.put('/api/me/role',json={'role':role},headers=H).status_code==200
    return u,email,password

def mock_model(monkeypatch, response):
    monkeypatch.setattr(llm, 'configured', lambda: True)
    monkeypatch.setattr(llm, 'respond', response)


def test_workflow(monkeypatch):
    async def fake(kind,context,history,text):
        assert kind=='diagnostic'
        if context['status'] == 'confirmed':
            return AIResponse(reply='Откройте новую редакцию', passport=Passport(goal='Неподтверждённая цель')), {}
        return AIResponse(reply='Черновик готов',passport=Passport(industry='trade',process='documents',pain='manual',goal='speed',kpi=['≤ 1 min'],skills=['OCR'],budget_rub=0,deadline_days=14)),{'prompt_tokens':200,'completion_tokens':100}
    mock_model(monkeypatch, fake)
    with TestClient(app) as a, TestClient(app) as b, TestClient(app) as outsider:
        ua,email,pw=create(a,'customer');ub,*_=create(b,'provider');create(outsider,'customer')
        assert a.post('/api/chats').status_code==403
        p=ProviderProfile(company='Talent Test',kind='talent',skills=['OCR'],industries=['trade'],price_min_rub=0,available_days=1,delivery_days=5,free_poc=True)
        assert b.put('/api/me/provider-profile',json=p.model_dump(),headers=H).status_code==200
        c=a.post('/api/chats',headers=H).json();cid=c['id']
        assert b.get(f'/api/chats/{cid}/messages').status_code==404
        first = a.post(f'/api/chats/{cid}/messages',json={'text':'test'},headers=H)
        assert first.status_code == 200
        first_reply = first.json()['messages'][-1]
        assert first_reply['passport_report']
        project=a.get('/api/projects').json()[0];pid=project['id']
        assert a.post(f'/api/projects/{pid}/confirm',headers=H).status_code==200
        assert outsider.get(f'/api/projects/{pid}/matches').status_code==404
        results=a.get(f'/api/projects/{pid}/matches').json();assert results[0]['id']==ub['id']
        d=a.post('/api/deals',json={'project_id':pid,'provider_id':ub['id'],'share_diagnostic':True},headers=H);assert d.status_code==201,d.text
        did=d.json()['id'];assert a.post(f'/api/deals/{did}/accept',headers=H).status_code==404
        assert d.json()['status'] == 'invited'
        assert a.get('/api/deals').json()[0]['counterparty_name'] == 'Talent Test'
        assert b.get('/api/deals').json()[0]['counterparty_name'] == ua['name']
        assert outsider.get('/api/deals').json() == []
        assert 'test' not in str(b.get('/api/deals').json()[0]['terms'])
        assert a.post(f'/api/chats/{cid}/messages',json={'text':'После приглашения'},headers=H).status_code==200
        accepted=b.post(f'/api/deals/{did}/accept',headers=H);assert accepted.status_code==200,accepted.text
        joint=accepted.json()['chat_id'];assert b.post(f'/api/deals/{did}/accept',headers=H).status_code==409
        brief = f'/api/chats/{joint}/brief'
        shared = b.get(brief).json()
        assert shared['diagnostic'] == [
            {'role':'user','text':'test'}, {'role':'assistant','text':first_reply['text']},
        ]
        assert shared['passport']['kpi'] == ['≤ 1 min']
        assert a.get(brief).json()['diagnostic'] == shared['diagnostic']
        assert outsider.get(brief).status_code == 404
        assert b.post(brief+'/diagnostic',headers=H).status_code == 404
        assert b.get(f'/api/chats/{cid}/messages').status_code == 404
        assert a.post(f'/api/chats/{joint}/messages',json={'text':'Hello'},headers=H).status_code==200
        assert b.get(f'/api/chats/{joint}/messages').json()['messages'][0]['text']=='Hello'
        assert outsider.get(f'/api/chats/{joint}/messages').status_code==404
        assert a.post('/api/auth/logout',headers=H).status_code==200
        assert a.get('/api/me').status_code==401
        assert a.post('/api/auth/login',json={'email':email,'password':pw},headers=H).status_code==200
        assert a.get(f'/api/chats/{cid}/messages').json()['messages'][0]['text']=='test'
        endpoint = f'/api/projects/{pid}'
        version = project['version']
        assert a.post(f'/api/chats/{cid}/messages', json={'text':'Обсудим цель'}, headers=H).status_code == 200
        assert a.get('/api/projects').json()[0]['passport']['goal'] == 'speed'
        assert outsider.get(endpoint+'/versions').status_code == 404
        assert outsider.post(endpoint+'/revise', json={'version': version}, headers=H).status_code == 404
        for _ in range(2):
            draft = a.post(endpoint+'/revise', json={'version': version}, headers=H)
            assert draft.status_code == 200
            assert draft.json()['version'] == version + 1
        assert a.get(endpoint+'/matches').status_code == 409
        assert a.post(endpoint+'/confirm', headers=H).status_code == 409
        assert a.post(endpoint+f'/confirm?version={version}', headers=H).status_code == 409
        body = {**project['passport'], 'goal':'Новая цель'}
        assert a.put(endpoint+f'?version={version}', json=body, headers=H).status_code == 409
        edited = a.put(endpoint+f'?version={version + 1}', json=body, headers=H).json()
        confirmed = a.post(endpoint+f"/confirm?version={edited['version']}", headers=H)
        assert confirmed.json()['status'] == 'confirmed'
        versions = a.get(endpoint+'/versions').json()
        assert [(v['version'], v['passport']['goal']) for v in versions] == [
            (version + 2, 'Новая цель'), (version, 'speed')
        ]
        assert a.get(endpoint+'/matches').status_code == 200
        assert b.get('/api/deals').json()[0]['terms']['passport']['goal'] == 'speed'
        assert a.post('/api/deals', json={'project_id':pid, 'provider_id':ub['id'], 'version':version}, headers=H).status_code == 409

def test_unconfigured_ai():
    with TestClient(app) as a:
        user,*_=create(a,'customer'); c=a.post('/api/chats',headers=H).json()['id']
        r=a.post(f'/api/chats/{c}/messages',json={'text':'test'},headers=H)
        assert r.status_code==503
        assert a.get(f'/api/chats/{c}/messages').json()['messages']==[]
        with SessionLocal() as db:
            assert db.scalar(select(AIUsage).where(AIUsage.user_id == user['id'])) is None


def test_ai_requests_continue_after_previous_daily_threshold(monkeypatch):
    async def answer(kind, context, history, text):
        return AIResponse(reply='Получено'), {}

    mock_model(monkeypatch, answer)
    with TestClient(app) as client:
        user, *_ = create(client, 'customer')
        with SessionLocal() as db:
            db.add_all(AIUsage(user_id=user['id'], model=config.POLZA_MODEL, status='ok') for _ in range(120))
            db.commit()
        cid = client.post('/api/chats', headers=H).json()['id']
        assert client.post(f'/api/chats/{cid}/messages', json={'text':'Тест'}, headers=H).status_code == 200


def test_role_profiles_are_private_and_survive_switch_and_login():
    with TestClient(app) as client, TestClient(app) as other:
        _, email, password = create(client, 'customer')
        create(other, 'customer')
        business = {'company': 'Demo business', 'industry': 'Trade'}
        assert client.put('/api/me/business-profile', json=business, headers=H).json()['profile'] == business
        assert other.get('/api/me').json()['profile'] == {}
        assert client.put('/api/me/role', json={'role':'provider'}, headers=H).json()['profile'] == {}
        assert client.put('/api/me/business-profile', json=business, headers=H).status_code == 403
        provider = ProviderProfile(company='Demo team', kind='talent').model_dump()
        assert client.put('/api/me/provider-profile', json=provider, headers=H).json()['profile'] == provider
        assert client.put('/api/me/role', json={'role':'customer'}, headers=H).json()['profile'] == business
        assert client.post('/api/auth/logout', headers=H).status_code == 200
        response = client.post('/api/auth/login', json={'email': email, 'password': password}, headers=H)
        assert response.json()['profile'] == business
        assert {'httponly', 'samesite=lax'} <= {part.strip() for part in response.headers['set-cookie'].lower().split(';')}
        assert client.put('/api/me/role', json={'role':'provider'}, headers=H).json()['profile'] == provider


def test_auth_origin_and_rate_limit():
    from app.services.auth import MAX_ATTEMPTS

    with TestClient(app) as client:
        credentials = {'email':'missing@example.test','password':'incorrect-password'}
        assert client.post('/api/auth/login', json=credentials, headers={**H, 'Origin':'https://example.test'}).status_code == 403
        for _ in range(MAX_ATTEMPTS):
            assert client.post('/api/auth/login', json=credentials, headers={**H, 'Origin':'http://testserver'}).status_code == 401
        blocked = client.post('/api/auth/login', json=credentials, headers=H)
        assert blocked.status_code == 429
        assert int(blocked.headers['Retry-After']) > 0

def test_ai_clarifications_keep_existing_draft(monkeypatch):
    async def clarify(kind, context, history, text):
        if kind == 'diagnostic':
            assert context['passport']['budget_rub'] == 0
            assert 'budget_rub' not in context['missing_fields']
            assert context['version'] == 1
            return AIResponse(reply='Уточнили цель', passport=Passport(goal='1 минута')), {}
        if not history:
            return AIResponse(reply='Черновик', provider=ProviderProfile(kind='talent', skills=['CSV'])), {}
        assert context['provider']['kind'] == 'talent'
        return AIResponse(reply='Уточнили цену', provider=ProviderProfile(price_min_rub=0)), {}

    mock_model(monkeypatch, clarify)
    with TestClient(app) as customer, TestClient(app) as provider:
        create(customer, 'customer')
        create(provider, 'provider')
        diagnostic = customer.post('/api/chats', headers=H).json()['id']
        path = f'/api/chats/{diagnostic}'
        assert customer.put(f'{path}/passport', json={'budget_rub': 0, 'skills': ['CSV']}, headers=H).status_code == 200
        response = customer.post(f'{path}/messages', json={'text': 'Цель — одна минута'}, headers=H)
        assert response.status_code == 200
        project = customer.get('/api/projects').json()[0]
        assert project['version'] == 2
        assert project['passport']['budget_rub'] == 0
        assert project['passport']['skills'] == ['CSV']
        assert project['passport']['goal'] == '1 минута'

        scoring = provider.post('/api/chats', headers=H).json()['id']
        path = f'/api/chats/{scoring}/messages'
        assert provider.post(path, json={'text': 'Команда Talent, работаем с CSV'}, headers=H).status_code == 200
        response = provider.post(path, json={'text': 'Цена пилота 0 ₽'}, headers=H)
        assert response.status_code == 200
        draft = response.json()['context']['provider']
        assert draft['kind'] == 'talent'
        assert draft['skills'] == ['CSV']
        assert draft['price_min_rub'] == 0
        assert not provider.get('/api/me').json()['profile']

def test_ai_answer_does_not_overwrite_new_manual_version(monkeypatch):
    with TestClient(app) as customer:
        create(customer, 'customer')
        cid = customer.post('/api/chats', headers=H).json()['id']
        path = f'/api/chats/{cid}'

        async def late_answer(kind, context, history, text):
            response = await to_thread(customer.put, f'{path}/passport', json={'goal': 'Ручная правка'}, headers=H)
            assert response.status_code == 200
            return AIResponse(reply='Устаревший ответ', passport=Passport(goal='Старая цель')), {}

        mock_model(monkeypatch, late_answer)
        assert customer.post(f'{path}/messages', json={'text': 'Уточни цель'}, headers=H).status_code == 409
        assert customer.get(f'{path}/messages').json()['messages'] == []
        assert customer.get('/api/projects').json()[0]['passport']['goal'] == 'Ручная правка'


def test_ai_conflict_requires_manual_passport_review(monkeypatch):
    async def suggest(kind, context, history, text):
        assert context['field_sources']['budget_rub'] == 'manual'
        return AIResponse(reply='Уточните бюджет', passport=Passport(budget_rub=500, baseline='4 мин')), {}

    mock_model(monkeypatch, suggest)
    with TestClient(app) as customer:
        create(customer, 'customer')
        cid = customer.post('/api/chats', headers=H).json()['id']
        path = f'/api/chats/{cid}'
        body = Passport(industry='trade', process='documents', pain='manual', goal='speed',
                        kpi=['1 мин'], skills=['CSV'], budget_rub=0).model_dump()
        saved = customer.put(f'{path}/passport', json=body, headers=H).json()
        response = customer.post(f'{path}/messages', json={'text':'Уточни бюджет'}, headers=H)
        assert response.status_code == 200
        draft = response.json()['context']
        assert draft['passport']['budget_rub'] == 0
        assert draft['conflicts'] == {'budget_rub':500}
        assert draft['field_sources']['baseline'] == 'ai_draft'
        confirm_path = f"/api/projects/{saved['id']}/confirm"
        assert customer.post(confirm_path, headers=H).status_code == 409
        assert customer.put(f'{path}/passport', json=draft['passport'], headers=H).status_code == 200
        assert customer.post(confirm_path, headers=H).json()['status'] == 'confirmed'


def test_matching():
    p={'skills':['OCR'],'budget_rub':0,'deadline_days':14,'industry':'trade'}
    base={'skills':['ocr'],'industries':['trade'],'available_days':2,'delivery_days':5,'price_min_rub':0,'name':'test'}
    assert matching.rank(p,[dict(base,id='a',kind='company',free_poc=True)])==[]
    assert matching.rank(p,[dict(base,id='a',kind='talent',free_poc=False)])==[]
    assert matching.rank(p,[dict(base,id='a',kind='talent',free_poc=True)])[0]['id']=='a'
    assert matching.rank(p,[dict(base,id='a',kind='talent',free_poc=True,available_days=20)])==[]
    assert matching.rank(p,[dict(base,id='a',kind='talent',free_poc=True,price_min_rub=None)])==[]
    assert matching.rank(p,[dict(base,id='a',kind='talent',free_poc=True,price_min_rub=100)])==[]
    assert deals.allowed('invited','negotiation') and not deals.allowed('invited','accepted')


def test_registry_and_saved_matching_run():
    with TestClient(app) as customer, TestClient(app) as provider, TestClient(app) as outsider:
        assert outsider.get('/api/registry').status_code == 401
        create(customer, 'customer')
        provider_user, *_ = create(provider, 'provider')
        create(outsider, 'customer')
        catalog = customer.get('/api/registry').json()
        assert catalog['total'] == 78
        assert len(catalog['items']) == 20
        found = customer.get('/api/registry', params={'q':'KUB-001'}).json()['items']
        assert len(found) == 1
        assert found[0]['sources'] == ['https://atiss-it.ru/']
        assert found[0]['price_min_rub'] is None
        assert not found[0]['registered']
        profile = {'skills':['MES'],'industries':['trade'],'price_min_rub':1000,'available_days':0}
        assert provider.put('/api/me/provider-profile',json=profile,headers=H).status_code == 200
        cid = customer.post('/api/chats',headers=H).json()['id']
        passport = {'industry':'trade','process':'warehouse','pain':'manual','goal':'speed','kpi':['1 minute'],
                    'skills':['MES'],'budget_rub':5000,'deadline_days':14}
        project = customer.put(f'/api/chats/{cid}/passport',json=passport,headers=H).json()
        url = f"/api/projects/{project['id']}"
        assert customer.post(url+'/confirm',headers=H).status_code == 200
        settings = {'version':project['version'],'priority':'speed'}
        assert outsider.post(url+'/matches',json=settings,headers=H).status_code == 404
        run = customer.post(url+'/matches',json=settings,headers=H)
        assert run.status_code == 201
        result = run.json()
        assert result['top'] == []
        assert result['needs_clarification'][0]['id'] == provider_user['id']
        assert 'KUB-001' in {row['id'] for row in result['registry_candidates']}
        with SessionLocal() as db:
            saved = db.get(MatchRun,result['id'])
            assert saved.project_version == project['version']
            assert saved.result['priority'] == 'speed'
            assert provider_user['id'] in saved.result['profile_fingerprints']
        for target in (provider_user['id'], 'KUB-001'):
            request = {'project_id':project['id'],'provider_id':target,'version':project['version']}
            assert customer.post('/api/deals',json=request,headers=H).status_code == 409
        profile['delivery_days'] = 7
        assert provider.put('/api/me/provider-profile',json=profile,headers=H).status_code == 200
        refreshed = customer.post(url+'/matches',json=settings,headers=H).json()
        assert [row['id'] for row in refreshed['top']] == [provider_user['id']]


def test_published_task_response_requires_both_roles_and_opens_one_chat():
    with TestClient(app) as customer, TestClient(app) as provider, TestClient(app) as outsider:
        create(customer, 'customer')
        create(provider, 'provider')
        create(outsider, 'provider')
        assert provider.put('/api/me/provider-profile',json={
            'company':'Talent CSV','kind':'talent','skills':['CSV'],'free_poc':True,
            'price_min_rub':0,'available_days':0,'delivery_days':5,
        },headers=H).status_code == 200
        cid = customer.post('/api/chats',headers=H).json()['id']
        project = customer.put(f'/api/chats/{cid}/passport',json={
            'industry':'trade','process':'documents','pain':'private pain','goal':'speed',
            'data':'private attachments','constraints':'private constraints','kpi':['1 minute'],
            'skills':['CSV'],'budget_rub':0,'deadline_days':14,
        },headers=H).json()
        pid = project['id']
        endpoint = f'/api/projects/{pid}'
        apply = f'/api/opportunities/{pid}/apply'
        publication = {'version':project['version'],'title':'Synthetic CSV','summary':'Export sample records'}
        assert customer.get('/api/opportunities').status_code == 403
        assert provider.get('/api/opportunities').json() == []
        assert customer.post(endpoint+'/publish',json=publication,headers=H).status_code == 409
        assert customer.post(endpoint+'/confirm',headers=H).status_code == 200
        assert outsider.post(endpoint+'/publish',json=publication,headers=H).status_code == 404
        announced = customer.post(endpoint+'/publish',json=publication,headers=H).json()
        assert customer.post(endpoint+'/publish',json=publication,headers=H).json() == announced
        cards = provider.get('/api/opportunities').json()
        assert len(cards) == 1 and cards[0]['title'] == publication['title']
        assert 'private' not in str(cards)
        assert outsider.get('/api/opportunities').json() == []
        stamp = {'version':announced['version'],'publication_id':announced['publication_id']}
        assert outsider.post(apply,json=stamp,headers=H).status_code == 409
        response = provider.post(apply,json=stamp,headers=H)
        assert response.status_code == 201
        deal = response.json()
        assert deal['status'] == 'applied' and not deal['chat_id']
        assert provider.post(apply,json=stamp,headers=H).json()['id'] == deal['id']
        assert customer.get('/api/deals').json()[0]['id'] == deal['id']
        assert provider.get('/api/chats').json() == []
        accept = f"/api/deals/{deal['id']}/accept"
        consent = {'consent_id':deal['terms']['consent_id']}
        assert provider.post(accept,json=consent,headers=H).status_code == 404
        assert outsider.post(accept,json=consent,headers=H).status_code == 404
        assert 'private' not in str(deal['terms'])
        assert customer.post(endpoint+'/unpublish',json=stamp,headers=H).status_code == 200
        assert provider.get('/api/opportunities').json() == []
        assert customer.post(accept,json=consent,headers=H).status_code == 409
        assert provider.post(apply,json=stamp,headers=H).status_code == 404
        new_publication = customer.post(endpoint+'/publish',json={
            **publication, 'summary':'Updated public scope',
        },headers=H).json()
        assert provider.post(apply,json=stamp,headers=H).status_code == 409
        assert customer.post(endpoint+'/unpublish',json=stamp,headers=H).status_code == 409
        stamp['publication_id'] = new_publication['publication_id']
        reopened = provider.post(apply,json=stamp,headers=H).json()
        assert reopened['id'] == deal['id']
        assert customer.post(accept,json=consent,headers=H).status_code == 409
        consent = {'consent_id':reopened['terms']['consent_id']}
        barrier = Barrier(2)

        def accept_together():
            barrier.wait(timeout=5)
            return customer.post(accept,json=consent,headers=H)

        with ThreadPoolExecutor(max_workers=2) as pool:
            requests = [pool.submit(accept_together) for _ in range(2)]
            responses = [request.result(timeout=10) for request in requests]
        assert sorted(response.status_code for response in responses) == [200,409]
        chat_id = next(response.json()['chat_id'] for response in responses if response.status_code == 200)
        assert [chat['id'] for chat in provider.get('/api/chats').json()] == [chat_id]
        assert outsider.get(f'/api/chats/{chat_id}/messages').status_code == 404
        assert provider.get(f'/api/chats/{cid}/messages').status_code == 404
        assert customer.post(f'/api/chats/{chat_id}/messages',json={'text':'Hello'},headers=H).status_code == 200
        assert provider.get(f'/api/chats/{chat_id}/messages').json()['messages'][0]['text'] == 'Hello'


def test_structured_passport_acceptance_and_provider_completeness():
    with TestClient(app) as customer, TestClient(app) as provider:
        create(customer, 'customer')
        create(provider, 'provider')
        cid = customer.post('/api/chats', headers=H).json()['id']
        path = f'/api/chats/{cid}/passport'
        body = {
            'industry':'trade', 'process':'documents', 'pain':'manual', 'goal':'speed', 'skills':['CSV'],
            'metrics':[{'name':'Ошибки','unit':'шт.','target':0,'operator':'eq'}],
            'requirements':[{'title':'Экспорт','category':'functional','priority':'must'}]
        }
        project = customer.put(path, json=body, headers=H).json()
        endpoint = f"/api/projects/{project['id']}"
        blocked = customer.post(endpoint+'/confirm', headers=H)
        assert blocked.status_code == 422
        assert all(text in blocked.json()['detail'] for text in ('метод измерения','источник данных','критерий приёмки'))
        assert customer.get('/api/projects').json()[0]['confirmation_gaps'] == project['confirmation_gaps']
        assert all(text in ' '.join(project['confirmation_gaps'])
                   for text in ('метод измерения','источник данных','критерий приёмки'))
        body['metrics'][0].update(method='Сверка с оригиналом',source='10 тестовых файлов')
        body['requirements'][0].update(capability=None, minimum_level=None)
        body['requirements'][0]['acceptance'] = 'CSV содержит все 10 строк'
        project = customer.put(path, json=body, headers=H).json()
        confirmed = customer.post(endpoint+f"/confirm?version={project['version']}", headers=H)
        assert confirmed.status_code == 200
        assert confirmed.json()['confirmation_gaps'] == []
        assert confirmed.json()['passport']['metrics'][0]['target'] == 0
        assert customer.get(endpoint+'/versions').json()[0]['passport']['requirements'] == body['requirements']

        claimed = {
            'company':'CSV Team','industries':['trade'],'price_min_rub':0,'available_days':0,'delivery_days':5,
            'competencies':[{'name':'CSV','level':2}],
            'evidence_claims':[{'title':'Учебный проект','kind':'training','reference':'Пример импорта CSV'}],
        }
        response = provider.put('/api/me/provider-profile', json=claimed, headers=H)
        assert response.status_code == 200
        assert response.json()['profile_completeness']['filled'] == 4
        assert response.json()['profile']['competencies'][0]['level'] == 2


def test_shared_terms_require_two_current_approvals_and_keep_history():
    with TestClient(app) as customer, TestClient(app) as provider, TestClient(app) as outsider:
        create(customer, 'customer')
        team, *_ = create(provider, 'provider')
        create(outsider, 'customer')
        profile = {'skills':['CSV'],'kind':'talent','free_poc':True,'price_min_rub':0,
                   'available_days':0,'delivery_days':5}
        assert provider.put('/api/me/provider-profile',json=profile,headers=H).status_code == 200
        cid = customer.post('/api/chats',headers=H).json()['id']
        draft = customer.put(f'/api/chats/{cid}/passport',json={
            'industry':'trade','process':'documents','pain':'manual','goal':'speed',
            'kpi':['1 minute'],'skills':['CSV'],'budget_rub':0,'deadline_days':14,
        },headers=H).json()
        assert customer.post(f"/api/projects/{draft['id']}/confirm",headers=H).status_code == 200
        invitation = customer.post('/api/deals',json={
            'project_id':draft['id'],'provider_id':team['id']
        },headers=H).json()
        accepted = provider.post(f"/api/deals/{invitation['id']}/accept",headers=H).json()
        url = f"/api/chats/{accepted['chat_id']}/terms"
        assert customer.get(url).json()['current_version'] == 0
        assert outsider.get(url).status_code == 404
        assert customer.get(f'/api/chats/{cid}/terms').status_code == 404
        terms = {
            'scope':'Экспорт 10 синтетических накладных','price_rub':0,'duration_days':5,
            'data_policy':'Только синтетические данные','usage_rights':'Внутреннее тестирование',
            'acceptance':'CSV содержит 10 строк',
            'metrics':[{'name':'Ошибки','unit':'шт.','target':0,'operator':'eq',
                        'method':'Сравнить с эталоном','source':'10 тестовых файлов'}],
        }
        assert outsider.post(url,json={'base_version':0,'terms':terms},headers=H).status_code == 404
        invalid = {**terms,'metrics':[{'name':'Без цели'}]}
        assert customer.post(url,json={'base_version':0,'terms':invalid},headers=H).status_code == 422
        created = customer.post(url,json={'base_version':0,'terms':terms},headers=H)
        assert created.status_code == 201
        assert created.json()['versions'][0]['approvals'] == {'customer':False,'provider':False}
        assert outsider.post(url+'/1/approve',headers=H).status_code == 404
        for _ in range(2):
            approval = customer.post(url+'/1/approve',headers=H).json()
            assert approval['status'] == 'negotiation'
            assert approval['versions'][0]['approvals'] == {'customer':True,'provider':False}
        agreed = provider.post(url+'/1/approve',headers=H).json()
        assert agreed['status'] == 'agreed'
        updated = {**terms,'duration_days':6}
        revision = provider.post(url,json={'base_version':1,'terms':updated},headers=H).json()
        assert revision['status'] == 'negotiation'
        assert revision['versions'][0]['approvals'] == {'customer':False,'provider':False}
        assert revision['versions'][1]['approvals'] == {'customer':True,'provider':True}
        assert revision['versions'][1]['terms']['duration_days'] == 5
        assert customer.post(url+'/1/approve',headers=H).status_code == 409
        assert customer.post(url,json={'base_version':1,'terms':terms},headers=H).status_code == 409
        gate = Barrier(2)

        def approve_current(client):
            gate.wait(timeout=5)
            return client.post(url+'/2/approve',headers=H)

        with ThreadPoolExecutor(max_workers=2) as pool:
            requests = [pool.submit(approve_current, client) for client in (customer,provider)]
            assert all(request.result(timeout=10).status_code == 200 for request in requests)
        result = customer.get(url).json()
        assert result['status'] == 'agreed'
        assert result['versions'][0]['approvals'] == {'customer':True,'provider':True}
        assert result['versions'][0]['terms']['price_rub'] == 0
        with SessionLocal() as db:
            approvals = db.scalars(select(DealApproval).where(DealApproval.deal_id == accepted['id'])).all()
            assert len(approvals) == 4


def test_manual_passport_without_ai():
    with TestClient(app) as a, TestClient(app) as b:
        create(a,'customer'); create(b,'provider')
        cid=a.post('/api/chats',headers=H).json()['id']
        body=Passport(industry='trade',process='documents',pain='manual',goal='speed',kpi=['≤ 1 min'],skills=['OCR'],budget_rub=0,deadline_days=14).model_dump()
        assert b.put(f'/api/chats/{cid}/passport',json=body,headers=H).status_code==404
        r=a.put(f'/api/chats/{cid}/passport',json=body,headers=H)
        assert r.status_code==200,r.text
        p=r.json(); assert p['passport']['budget_rub']==0
        assert a.get(f'/api/chats/{cid}/messages').json()['chat']['context']['source']=='manual'
        assert a.post(f"/api/projects/{p['id']}/confirm",headers=H).status_code==200
        assert a.put(f'/api/chats/{cid}/passport',json=body,headers=H).status_code==409
        assert a.get('/api/health').headers['X-Request-ID']

        assert a.put('/api/me/role', json={'role': 'provider'}, headers=H).status_code == 200
        assert a.get('/api/chats').json() == []
        assert a.get('/api/projects').json() == []
        assert a.get(f'/api/chats/{cid}/messages').status_code == 404
        assert a.get(f"/api/projects/{p['id']}/matches").status_code == 404
        scoring = a.post('/api/chats', headers=H).json()
        assert scoring['kind'] == 'scoring'
        assert a.put('/api/me/role', json={'role': 'customer'}, headers=H).status_code == 200
        assert [chat['id'] for chat in a.get('/api/chats').json()] == [cid]
        assert a.get('/api/projects').json()[0]['passport']['budget_rub'] == 0


def test_talent_pilot_submission_review_and_idempotent_xp():
    import base64
    from io import BytesIO
    from pypdf import PdfWriter

    with TestClient(app) as customer, TestClient(app) as provider, TestClient(app) as outsider:
        create(customer, 'customer')
        team, *_ = create(provider, 'provider')
        create(outsider, 'provider')
        profile = {'skills':['CSV'],'kind':'talent','free_poc':True,'price_min_rub':0,
                   'available_days':0,'delivery_days':5}
        assert provider.put('/api/me/provider-profile',json=profile,headers=H).status_code == 200
        terms = {
            'scope':'Экспорт 10 синтетических накладных','price_rub':0,'duration_days':5,
            'data_policy':'Только синтетические данные','data_mode':'synthetic','usage_rights':'Внутреннее тестирование',
            'acceptance':'CSV содержит 10 строк',
            'metrics':[{'name':'Ошибки','unit':'шт.','target':0,'operator':'eq',
                        'method':'Сравнить с эталоном','source':'10 тестовых файлов'},
                       {'name':'Строки','unit':'шт.','target':10,'operator':'gte',
                        'method':'Подсчёт строк','source':'CSV'}],
        }

        def make_chat():
            cid = customer.post('/api/chats',headers=H).json()['id']
            project = customer.put(f'/api/chats/{cid}/passport',json={
                'industry':'trade','process':'documents','pain':'manual','goal':'speed',
                'kpi':['1 minute'],'skills':['CSV'],'budget_rub':0,'deadline_days':14,
            },headers=H).json()
            assert customer.post(f"/api/projects/{project['id']}/confirm",headers=H).status_code == 200
            invitation = customer.post('/api/deals',json={
                'project_id':project['id'],'provider_id':team['id']
            },headers=H).json()
            accepted = provider.post(f"/api/deals/{invitation['id']}/accept",headers=H).json()
            return f"/api/chats/{accepted['chat_id']}"

        def agree(chat, base_version, content):
            response = customer.post(chat+'/terms',json={'base_version':base_version,'terms':content},headers=H)
            assert response.status_code == 201
            number = response.json()['current_version']
            for client in (customer,provider):
                assert client.post(chat+f'/terms/{number}/approve',headers=H).status_code == 200
            return number

        def start(chat, version, client=customer):
            return client.post(chat+'/pilot/start',json={'terms_version':version},headers=H)

        first, second = make_chat(), make_chat()
        assert start(first,1).status_code == 409
        invalid = agree(first,0,terms | {'duration_days':15})
        assert start(first,invalid).status_code == 409
        invalid = agree(first,invalid,terms | {'data_mode':None})
        assert start(first,invalid).status_code == 409
        first_version = agree(first,invalid,terms)
        second_version = agree(second,0,terms)
        assert start(first,invalid).status_code == 409
        assert provider.put('/api/me/provider-profile',json=profile | {'free_poc':False},headers=H).status_code == 200
        assert start(first,first_version).status_code == 409
        assert provider.put('/api/me/provider-profile',json=profile,headers=H).status_code == 200
        assert start(first,first_version,provider).status_code == 403
        assert outsider.get(first+'/pilot').status_code == 404
        barrier = Barrier(2)

        def start_concurrently(chat, version):
            barrier.wait(timeout=5)
            return start(chat,version)

        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(start_concurrently,chat,version)
                     for chat,version in [(first,first_version),(second,second_version)]]
            responses = [call.result(timeout=10) for call in calls]
        assert sorted(response.status_code for response in responses) == [200,409]
        if responses[0].status_code == 200:
            chat, version, waiting, waiting_version = first,first_version,second,second_version
        else:
            chat, version, waiting, waiting_version = second,second_version,first,first_version
        pilot = start(chat,version).json()['pilot']
        assert pilot['talent'] and pilot['terms_version'] == version
        assert customer.post(chat+'/terms',json={'base_version':version,'terms':terms | {'duration_days':6}},headers=H).status_code == 409
        url = chat+'/pilot'
        submission = {'base_revision':0,'summary':'Экспорт готов','measurements':[
            {'metric_index':0,'measured_value':0,'basis':'simulated','evidence':'Симуляция проверки'},
            {'metric_index':1,'measured_value':9,'basis':'measured','evidence':'Подсчитано 9 строк'},
        ]}
        earlier_bytes = 'Первая проверка синтетических данных'.encode()
        earlier_file = {'name':'сверка.txt','media_type':'text/plain','synthetic_ack':True,
                        'file_base64':base64.b64encode(earlier_bytes).decode()}
        submission['measurements'][0]['attachment'] = earlier_file
        assert outsider.post(url+'/submit',json=submission,headers=H).status_code == 404
        assert customer.post(url+'/submit',json=submission,headers=H).status_code == 403
        assert provider.post(url+'/submit',json=submission | {'measurements':submission['measurements'][:1]},
                             headers=H).status_code == 422
        bad_file = {**earlier_file,'name':'../сверка.txt'}
        bad_results = [{**submission['measurements'][0],'attachment':bad_file},submission['measurements'][1]]
        assert provider.post(url+'/submit',json={**submission,'measurements':bad_results},headers=H).status_code == 422
        first_submission = provider.post(url+'/submit',json=submission,headers=H).json()['pilot']['submissions'][0]
        assert provider.post(url+'/submit',json=submission,headers=H).json()['pilot']['submissions'][0]['id'] == first_submission['id']
        earlier = first_submission['attachments'][0]
        assert earlier['name'] == 'сверка.txt' and earlier['metric_index'] == 0
        assert earlier_file['file_base64'] not in str(first_submission)
        assert outsider.get(earlier['url']).status_code == 404
        download = customer.get(earlier['url'])
        assert download.content == earlier_bytes and 'attachment' in download.headers['content-disposition']
        assert provider.get(earlier['url']).content == earlier_bytes
        changed_file = {**earlier_file,'file_base64':base64.b64encode(b'changed').decode()}
        mismatched = [{**submission['measurements'][0],'attachment':changed_file},submission['measurements'][1]]
        assert provider.post(url+'/submit',json={**submission,'measurements':mismatched},headers=H).status_code == 409
        review = {'submission_id':first_submission['id'],'decision':'accept','comment':'Проверка','evidence_reviewed':True}
        assert customer.post(url+'/review',json=review,headers=H).status_code == 409
        assert provider.get('/api/me/xp').json()['total'] == 0
        changes = customer.post(url+'/review',json=review | {'decision':'changes'},headers=H)
        assert changes.json()['pilot']['status'] == 'in_progress'
        assert start(waiting,waiting_version).status_code == 409
        submission['base_revision'] = 1
        writer = PdfWriter()
        writer.add_blank_page(150,150)
        pdf = BytesIO()
        writer.write(pdf)
        later_file = {'name':'сверка.pdf','media_type':'application/pdf','synthetic_ack':True,
                      'file_base64':base64.b64encode(pdf.getvalue()).decode()}
        submission['measurements'][0].update(basis='measured',evidence='Сверка с 10 эталонными файлами',attachment=later_file)
        submission['measurements'][1].update(measured_value=10,evidence='CSV содержит 10 строк')
        newest = provider.post(url+'/submit',json=submission,headers=H).json()['pilot']['submissions'][0]
        latest_attachment = newest['attachments'][0]
        assert latest_attachment['url'] != earlier['url']
        assert customer.get(latest_attachment['url']).content == pdf.getvalue()
        assert customer.get(earlier['url']).content == earlier_bytes
        assert customer.post(url+'/review',json=review,headers=H).status_code == 409
        review['submission_id'] = newest['id']
        assert provider.post(url+'/review',json=review,headers=H).status_code == 403
        assert customer.post(url+'/review',json=review | {'evidence_reviewed':False},headers=H).status_code == 409
        gate = Barrier(2)

        def accept_concurrently():
            gate.wait(timeout=5)
            return customer.post(url+'/review',json=review,headers=H)

        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(accept_concurrently) for _ in range(2)]
            assert all(call.result(timeout=10).json()['pilot']['status'] == 'accepted' for call in calls)
        xp = provider.get('/api/me/xp').json()
        assert xp['total'] == 50
        assert sorted((event['kind'],event['points']) for event in xp['events']) == [
            ('kpi_confirmed',20),('pilot_accepted',30)
        ]
        deal = customer.get('/api/deals').json()
        completed = next(item for item in deal if item['status'] == 'accepted')
        ranked = customer.get(f"/api/projects/{completed['project_id']}/matches").json()[0]
        assert ranked['pilot_outcomes'] == {'accepted':1,'rejected':0}
        assert round(ranked['criteria']['R'],2) == 66.67
        assert outsider.get('/api/me/xp').json()['total'] == 0
        assert start(waiting,waiting_version).status_code == 200
        assert customer.get(latest_attachment['url'].replace(url,waiting+'/pilot')).status_code == 404
        assert provider.post(waiting+'/pilot/cancel',headers=H).json()['pilot']['status'] == 'cancelled'
        assert provider.get('/api/me/xp').json()['total'] == 50


def test_invoice_sandbox_review_export_and_temporary_handoff(monkeypatch, tmp_path):
    import csv
    import io
    import json
    import subprocess
    import sys
    from datetime import timedelta
    from zipfile import ZipFile
    from app import models
    from app.schemas import InvoiceConfig
    from app.services.invoice_template import SAMPLE

    async def suggest(kind, context, history, text):
        return AIResponse(reply='Прототип',prototype_config=InvoiceConfig(title='Демо накладные')), {}

    mock_model(monkeypatch,suggest)
    with TestClient(app) as customer, TestClient(app) as provider, TestClient(app) as outsider:
        create(customer, 'customer')
        team, *_ = create(provider, 'provider')
        unknown, *_ = create(outsider, 'provider')
        assert provider.put('/api/me/provider-profile',json={
            'skills':['CSV'],'kind':'talent','free_poc':True,'price_min_rub':0,'available_days':0,'delivery_days':5,
        },headers=H).status_code == 200
        cid = customer.post('/api/chats',headers=H).json()['id']
        project = customer.put(f'/api/chats/{cid}/passport',json={
            'industry':'trade','process':'documents','pain':'manual','goal':'speed',
            'kpi':['1 minute'],'skills':['CSV'],'budget_rub':0,'deadline_days':14,
            'requirements':[{'title':'Экспорт','category':'functional','priority':'must','capability':'CSV','acceptance':'CSV открыт'}],
        },headers=H).json()
        uri = f"/api/projects/{project['id']}"
        version = {'project_version':project['version']}
        assert customer.post(uri+'/sandbox',json=version,headers=H).status_code == 409
        assert customer.post(uri+'/confirm',headers=H).status_code == 200
        response = customer.post(f'/api/chats/{cid}/messages',json={'text':'Прототип накладных'},headers=H)
        suggestion = response.json()['context']['prototype_suggestion']
        assert suggestion['config']['title'] == 'Демо накладные'
        assert customer.post(uri+'/sandbox',json={**version,'config':{'code':'print(1)'}},headers=H).status_code == 422
        assert customer.post(uri+'/sandbox',json={**version,'config':{'template':'external'}},headers=H).status_code == 422
        assert outsider.post(uri+'/sandbox',json=version,headers=H).status_code == 404
        created = customer.post(uri+'/sandbox',json={**version,'config':suggestion['config']},headers=H).json()
        assert customer.post(uri+'/sandbox',json=version,headers=H).json()['id'] == created['id']
        endpoint = '/api/sandboxes/'+created['id']
        page = created['url']
        assert customer.get(page).status_code == 200
        assert provider.get(page).status_code == 404
        assert outsider.get(endpoint+'/handoff').status_code == 404
        assert customer.get('/static/sandbox.html').status_code == 404
        payload = {'version':1,'request_id':str(uuid4()),'text':SAMPLE+'\nСкрытая строка для теста',
                   'synthetic_ack':True}
        extracted = customer.post(endpoint+'/extract',json=payload,headers=H)
        assert extracted.status_code == 201
        row = extracted.json()
        assert row['extraction']['values']['total'] == '1250.50'
        assert row['reviewed'] is None
        assert customer.post(endpoint+'/extract',json=payload,headers=H).json()['id'] == row['id']
        assert customer.post(endpoint+'/extract',json=payload | {'text':'changed'},headers=H).status_code == 409
        assert customer.post(endpoint+'/extract',json=payload | {'synthetic_ack':False},headers=H).status_code == 422
        assert len(list(csv.reader(io.StringIO(customer.get(endpoint+'/csv').content.decode('utf-8-sig'))))) == 1
        review = endpoint+'/documents/'+row['id']+'/review'
        values = row['extraction']['values'] | {'supplier':'=1+1','total':'1200,00'}
        assert customer.post(review,json={'values':{'total':'1200'}},headers=H).status_code == 422
        assert customer.post(review,json={'values':values | {'date':'31.02.2026'}},headers=H).status_code == 422
        verified = customer.post(review,json={'values':values},headers=H).json()
        assert verified['reviewed']['total'] == '1200.00'
        assert customer.post(review,json={'values':values},headers=H).json() == verified
        assert customer.post(review,json={'values':values | {'total':'99'}},headers=H).status_code == 409
        checks = customer.get(endpoint+'/checks').json()
        assert checks['passed'] == checks['total'] == 4
        revised = customer.post(endpoint+'/versions',json={
            'base_version':1,'config':{'fields':['number','total'],'labels':{'number':'Номер документа'}}
        },headers=H)
        assert revised.json()['version'] == 2
        assert customer.post(endpoint+'/versions',json={'base_version':1,'config':{}},headers=H).status_code == 409
        assert customer.get(endpoint).json()['documents'] == []
        assert customer.get(endpoint,params={'version':1}).json()['documents'][0]['reviewed'] == verified['reviewed']
        package = customer.get(endpoint+'/handoff',params={'version':1})
        assert package.status_code == 200
        with ZipFile(io.BytesIO(package.content)) as archive:
            rows = archive.read('reviewed-invoices.csv').decode('utf-8-sig')
            assert "'=1+1" in rows and '1200.00' in rows
            assert json.loads(archive.read('passport.json'))['version'] == project['version']
            assert json.loads(archive.read('requirements.json'))['requirements'][0]['title'] == 'Экспорт'
            assert json.loads(archive.read('test-results.json')) == checks
            assert all('Скрытая строка' not in archive.read(name).decode('utf-8-sig') for name in archive.namelist())
            script = tmp_path / 'invoice_template.py'
            script.write_bytes(archive.read('invoice_template.py'))
        run = subprocess.run([sys.executable,'-X','utf8',str(script)],capture_output=True,check=True)
        assert json.loads(run.stdout)['passed'] == 4
        grants = endpoint+'/grants'
        assert customer.post(grants,json={'provider_id':unknown['id'],'hours':24},headers=H).status_code == 404
        invite = customer.post('/api/deals',json={
            'project_id':project['id'],'provider_id':team['id']
        },headers=H).json()
        accepted = provider.post(f"/api/deals/{invite['id']}/accept",headers=H)
        assert accepted.status_code == 200
        brief = f"/api/chats/{accepted.json()['chat_id']}/brief"
        assert provider.get(brief).json()['diagnostic'] is None
        assert provider.get(brief).json()['sandbox_url'] is None
        assert customer.get(brief).json()['sandbox_grant']['provider_id'] == team['id']
        assert customer.post(brief+'/diagnostic',headers=H).is_success
        assert provider.get(brief).json()['diagnostic'] is not None
        assert customer.post(grants,json={'provider_id':team['id'],'hours':24},headers=H).status_code == 200
        assert provider.get(brief).json()['sandbox_url'] == page
        assert provider.get(page).status_code == 200
        assert provider.get(endpoint+'/handoff').status_code == 200
        assert 'extraction' not in provider.get(endpoint,params={'version':1}).json()['documents'][0]
        assert provider.post(endpoint+'/extract',json=payload,headers=H).status_code == 404
        assert provider.post(endpoint+'/feedback',json={'text':'Уточнить формат даты'},headers=H).status_code == 201
        assert customer.get(endpoint).json()['feedback'][0]['text'] == 'Уточнить формат даты'
        assert customer.delete(grants+'/'+team['id'],headers=H).status_code == 200
        assert provider.get(brief).json()['sandbox_url'] is None
        assert provider.get(endpoint+'/csv').status_code == 404
        assert customer.post(grants,json={'provider_id':team['id'],'hours':1},headers=H).status_code == 200
        acquisition_selection = {**version, 'config':{'template':'acquisition_v1'}}
        acquisition = customer.post(uri+'/sandbox',json=acquisition_selection,headers=H).json()
        assert acquisition['id'] == created['id']
        assert customer.post(uri+'/sandbox',json=acquisition_selection,headers=H).json() == acquisition
        version_query = acquisition['url'].split('?',1)[1]
        query = '?'+version_query
        assert outsider.get(endpoint+query).status_code == 404
        dashboard = provider.get(endpoint+query).json()
        assert dashboard['acquisition']['totals'] == {'leads':130,'booked':74,'visits':56,'returning':30}
        assert 'documents' not in dashboard
        assert customer.post(endpoint+'/extract',json={**payload,'version':dashboard['version']},headers=H).status_code == 422
        assert provider.get(endpoint+'/checks'+query).json()['passed'] == 3
        with ZipFile(io.BytesIO(provider.get(endpoint+'/handoff'+query).content)) as archive:
            assert json.loads(archive.read('summary.json')) == dashboard['acquisition']
            assert archive.read('synthetic-acquisition.csv') == provider.get(endpoint+'/csv'+query).content
            assert 'acquisition_template.py' in archive.namelist()
        assert customer.get(endpoint+'?version=1').json()['documents']
        now = models.now()
        monkeypatch.setattr(models,'now',lambda:now+timedelta(hours=2))
        assert provider.get(page).status_code == 404


def test_pdf_extraction_is_local_and_does_not_send_message(monkeypatch):
    from io import BytesIO
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    from app.services import chat_files

    def fake_network(*args, **kwargs):
        raise AssertionError('PDF extraction must not call Polza')

    monkeypatch.setattr(chat_files,'recognize',fake_network)
    writer = PdfWriter()
    page = writer.add_blank_page(300,300)
    name = NameObject
    page[name('/Resources')] = DictionaryObject({name('/Font'):DictionaryObject({
        name('/F1'):DictionaryObject({name('/Type'):name('/Font'),name('/Subtype'):name('/Type1'),
                                      name('/BaseFont'):name('/Helvetica')}),
    })})
    contents = DecodedStreamObject()
    contents.set_data(b'BT /F1 14 Tf 10 250 Td (Synthetic invoice PDF-001) Tj ET')
    page[name('/Contents')] = contents
    output = BytesIO()
    writer.write(output)
    blank = PdfWriter()
    blank.add_blank_page(300,300)
    scan = BytesIO()
    blank.write(scan)
    with TestClient(app) as owner, TestClient(app) as outsider:
        user, *_ = create(owner,'customer')
        create(outsider,'customer')
        cid = owner.post('/api/chats',headers=H).json()['id']
        endpoint = f'/api/chats/{cid}/extract-text'
        headers = {**H,'Content-Type':'application/pdf'}
        assert outsider.post(endpoint,content=output.getvalue(),headers=headers).status_code == 404
        assert owner.post(endpoint,content=output.getvalue(),headers={**headers,'Content-Type':'image/gif'}).status_code == 415
        result = owner.post(endpoint,content=output.getvalue(),headers=headers)
        assert result.status_code == 200,result.text
        assert result.json() == {'text':'Synthetic invoice PDF-001','truncated':False,'pages_without_text':False}
        assert owner.post(endpoint,content=scan.getvalue(),headers=headers).status_code == 422
        assert owner.post(endpoint,content=b'a'*(5*1024*1024+1),headers=headers).status_code == 413
        assert owner.get(f'/api/chats/{cid}/messages').json()['messages'] == []
        with SessionLocal() as db:
            assert db.scalar(select(AIUsage).where(AIUsage.user_id == user['id'])) is None


def test_photo_and_voice_preview_without_sending(monkeypatch):
    import base64
    import io
    import json
    import wave
    import httpx
    from PIL import Image
    from app.services import chat_files

    monkeypatch.setattr(config,'POLZA_API_KEY','synthetic-test-key')
    monkeypatch.setattr(config,'AI_SYNTHETIC_ONLY_ACK',True)
    picture = io.BytesIO()
    Image.new('RGB',(16,16),'white').save(picture,format='PNG')
    audio = io.BytesIO()
    with wave.open(audio,'wb') as writer:
        writer.setparams((1,2,16000,0,'NONE','not compressed'))
        writer.writeframes(b'\x00\x00'*8000)
    calls = []

    def handler(request):
        calls.append(request.url.path)
        assert request.headers['Authorization'] == 'Bearer synthetic-test-key'
        if request.url.path.endswith('/chat/completions'):
            body = json.loads(request.content)
            assert body['model'] == config.POLZA_OCR_MODEL
            image_url = body['messages'][1]['content'][0]['image_url']['url']
            assert image_url.startswith('data:image/jpeg;base64,')
            assert base64.b64decode(image_url.split(',',1)[1]).startswith(b'\xff\xd8')
            return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':'Synthetic OCR'}}]})
        assert request.url.path.endswith('/audio/transcriptions')
        assert b'recording.wav' in request.content and config.POLZA_TRANSCRIPTION_MODEL.encode() in request.content
        assert b'WAVE' in request.content
        return httpx.Response(200,json={'text':'Synthetic voice transcription'})

    original = httpx.AsyncClient
    monkeypatch.setattr(chat_files.httpx,'AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    with TestClient(app) as client:
        user, *_ = create(client,'customer')
        cid = client.post('/api/chats',headers=H).json()['id']
        endpoint = f'/api/chats/{cid}/extract-text'
        photo_headers = {**H,'Content-Type':'image/png'}
        voice_headers = {**H,'Content-Type':'audio/wav','X-BizIT-Media-Consent':'synthetic'}
        assert client.post(endpoint,content=picture.getvalue(),headers=photo_headers).status_code == 403
        assert client.post(endpoint,content=b'fake WAV',headers=voice_headers).status_code == 422
        monkeypatch.setattr(config,'BIZIT_LOCAL_DEMO',True)
        assert client.post(endpoint,content=audio.getvalue(),headers=voice_headers).status_code == 503
        monkeypatch.setattr(config,'BIZIT_LOCAL_DEMO',False)
        assert calls == []
        photo = client.post(endpoint,content=picture.getvalue(),headers={**photo_headers,'X-BizIT-Media-Consent':'synthetic'})
        assert photo.json()['text'] == 'Synthetic OCR'
        voice = client.post(endpoint,content=audio.getvalue(),headers=voice_headers)
        assert voice.json()['text'] == 'Synthetic voice transcription'
        assert client.get(f'/api/chats/{cid}/messages').json()['messages'] == []

        async def answer(kind,context,history,text):
            assert text == 'Edited synthetic transcription'
            return AIResponse(reply='Получено'),{}

        monkeypatch.setattr(llm,'respond',answer)
        assert client.post(f'/api/chats/{cid}/messages',json={'text':'Edited synthetic transcription'},headers=H).status_code == 200
        assert client.post(endpoint,content=audio.getvalue(),headers=voice_headers).status_code == 200
        assert len(calls) == 3
        assert client.get(f'/api/chats/{cid}/messages').json()['messages'][0]['text'] == 'Edited synthetic transcription'
        with SessionLocal() as db:
            assert {item.model for item in db.scalars(select(AIUsage).where(AIUsage.user_id == user['id']))} == {
                config.POLZA_OCR_MODEL,config.POLZA_TRANSCRIPTION_MODEL,config.POLZA_MODEL,
            }


def test_private_evidence_review_changes_only_relevant_matching(monkeypatch):
    import base64

    with (TestClient(app) as provider, TestClient(app) as customer,
          TestClient(app) as reviewer, TestClient(app) as other):
        team,team_email,_ = create(provider,'provider')
        create(customer,'customer')
        _,reviewer_email,_ = create(reviewer,'customer')
        create(other,'provider')
        reserved = 'reserved-reviewer@example.test'
        monkeypatch.setattr(config,'EVIDENCE_REVIEWER_EMAILS',frozenset({team_email,reviewer_email,reserved}))
        registration = other.post('/api/auth/register',json={
            'email':reserved,'name':'Attempt','password':'synthetic-password',
        },headers=H)
        assert registration.status_code == 409
        profile = {'company':'Demo CSV','skills':['CSV','OCR'],'industries':['trade'],
                   'price_min_rub':1000,'available_days':0,'delivery_days':5}
        assert provider.put('/api/me/provider-profile',json=profile,headers=H).status_code == 200
        assert provider.put('/api/me/provider-profile',json={**profile,'verified_skill_evidence':{'csv':4}},headers=H).status_code == 422
        assert reviewer.get('/api/me').json()['can_review_evidence'] is True
        assert other.get('/api/review/evidence').status_code == 403
        assert customer.get('/api/me/evidence').status_code == 403

        def match_url(skill):
            cid = customer.post('/api/chats',headers=H).json()['id']
            project = customer.put(f'/api/chats/{cid}/passport',json={
                'industry':'trade','process':'documents','pain':'manual','goal':'speed',
                'kpi':['1 minute'],'skills':[skill],'budget_rub':5000,'deadline_days':14,
            },headers=H).json()
            url = f"/api/projects/{project['id']}"
            assert customer.post(url+'/confirm',headers=H).status_code == 200
            return url+'/matches'

        csv_matches, ocr_matches = match_url('CSV'), match_url('OCR')
        content = 'Синтетический протокол: сравнили 10 строк CSV, ошибок 0.'.encode()
        body = {'request_id':str(uuid4()),'title':'Проверка экспорта','skill':'csv','kind':'case',
                'description':'Результаты сверки','media_type':'text/plain','synthetic_ack':True,
                'file_base64':base64.b64encode(content).decode('ascii')}
        assert provider.post('/api/me/evidence',json={**body,'synthetic_ack':False},headers=H).status_code == 422
        assert provider.post('/api/me/evidence',json={**body,'media_type':'application/pdf'},headers=H).status_code == 422
        response = provider.post('/api/me/evidence',json=body,headers=H)
        assert response.status_code == 201,response.text
        item = response.json()
        assert provider.post('/api/me/evidence',json=body,headers=H).json() == item
        assert provider.post('/api/me/evidence',json={**body,'title':'Подмена'},headers=H).status_code == 409
        assert item['status'] == 'pending' and item['level'] is None
        file_url = f"/api/evidence/{item['id']}/file"
        review_url = f"/api/review/evidence/{item['id']}"
        assert customer.get(file_url).status_code == 404
        assert other.get(file_url).status_code == 404
        download = reviewer.get(file_url)
        assert download.content == content
        assert 'attachment' in download.headers['content-disposition']
        assert reviewer.get('/api/review/evidence').json()['items'][0]['id'] == item['id']
        assert provider.get('/api/review/evidence').json()['items'] == []
        assert provider.post(review_url,json={'outcome':'verified','note':'Own material'},headers=H).status_code == 403
        initial_result = customer.get(csv_matches).json()[0]
        assert initial_result['criteria']['E'] is None
        decision = {'outcome':'verified','note':'Сопоставлены 10 эталонных строк'}
        assert reviewer.post(review_url,json=decision,headers=H).json()['level'] == 4
        assert reviewer.post(review_url,json=decision,headers=H).status_code == 200
        assert reviewer.post(review_url,json={**decision,'outcome':'rejected'},headers=H).status_code == 409
        assert provider.get('/api/me/evidence').json()[0]['level'] == 4
        assert reviewer.get('/api/review/evidence').json()['items'] == []
        scored = customer.get(csv_matches).json()[0]
        assert scored['id'] == team['id']
        assert scored['criteria']['E'] == 100
        assert scored['score'] > initial_result['score']
        assert scored['evidence_levels'] == {'csv':4}
        assert item['title'] not in str(scored)
        assert customer.get(ocr_matches).json()[0]['criteria']['E'] is None


def test_follow_up_saved_in_history_and_idempotent_reply(monkeypatch):
    from app.schemas import FollowUpQuestion

    question = {'question':'Когда доступен старт?','options':['Сразу','Через неделю','Через месяц']}

    async def clarify(kind,context,history,text):
        if text == 'После согласования графика':
            return AIResponse(reply='Принято'), {}
        return AIResponse(reply='Уточните срок старта',follow_up=FollowUpQuestion(**question)), {}

    mock_model(monkeypatch,clarify)
    with TestClient(app) as client, TestClient(app) as outsider:
        create(outsider,'customer')
        create(client,'provider')
        cid = client.post('/api/chats',headers=H).json()['id']
        endpoint = f'/api/chats/{cid}/messages'
        body = {'text':'Расскажу о команде','request_id':str(uuid4())}
        reply = client.post(endpoint,json=body,headers=H).json()['messages'][-1]
        assert reply['follow_up'] == question
        assert client.post(endpoint,json=body,headers=H).json()['messages'][-1] == reply
        assert client.get(endpoint).json()['messages'][-1] == reply
        assert outsider.get(endpoint).status_code == 404
        normal = client.post(endpoint,json={'text':'Расскажите подробнее'},headers=H).json()
        assert 'follow_up' not in normal['messages'][-1]
        requested = client.post(endpoint,json={'text':'Нужен вопрос с вариантами'},headers=H).json()
        assert requested['messages'][-1]['follow_up'] == question
        custom = client.post(endpoint,json={'text':'После согласования графика'},headers=H).json()
        assert custom['messages'][0]['text'] == 'После согласования графика'
        assert 'follow_up' not in custom['messages'][-1]
