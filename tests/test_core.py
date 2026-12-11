from fastapi.testclient import TestClient
from app.main import app
from app.schemas import AIResponse,Passport,ProviderProfile
from app.services import llm,matching,deals
from uuid import uuid4
from asyncio import to_thread
H={'X-BizIT-Request':'1'}
def create(client,role):
    email=f'{uuid4().hex}@example.test'; password='test-password-1234'
    r=client.post('/api/auth/register',json={'name':role,'email':email,'password':password},headers=H);assert r.status_code==201,r.text
    u=r.json();assert client.put('/api/me/role',json={'role':role},headers=H).status_code==200
    return u,email,password

def test_workflow(monkeypatch):
    async def fake(kind,context,history,text):
        assert kind=='diagnostic'
        return AIResponse(reply='Черновик готов',passport=Passport(industry='trade',process='documents',pain='manual',goal='speed',kpi=['≤ 1 min'],skills=['OCR'],budget_rub=0,deadline_days=14)),{'prompt_tokens':200,'completion_tokens':100}
    monkeypatch.setattr(llm,'respond',fake)
    with TestClient(app) as a, TestClient(app) as b, TestClient(app) as outsider:
        ua,email,pw=create(a,'customer');ub,*_=create(b,'provider');create(outsider,'customer')
        assert a.post('/api/chats').status_code==403
        p=ProviderProfile(company='Talent Test',kind='talent',skills=['OCR'],industries=['trade'],price_min_rub=0,available_days=1,free_poc=True)
        assert b.put('/api/me/provider-profile',json=p.model_dump(),headers=H).status_code==200
        c=a.post('/api/chats',headers=H).json();cid=c['id']
        assert b.get(f'/api/chats/{cid}/messages').status_code==404
        assert a.post(f'/api/chats/{cid}/messages',json={'text':'test'},headers=H).status_code==200
        project=a.get('/api/projects').json()[0];pid=project['id']
        assert a.post(f'/api/projects/{pid}/confirm',headers=H).status_code==200
        assert outsider.get(f'/api/projects/{pid}/matches').status_code==404
        results=a.get(f'/api/projects/{pid}/matches').json();assert results[0]['id']==ub['id']
        d=a.post('/api/deals',json={'project_id':pid,'provider_id':ub['id']},headers=H);assert d.status_code==201,d.text
        did=d.json()['id'];assert a.post(f'/api/deals/{did}/accept',headers=H).status_code==404
        accepted=b.post(f'/api/deals/{did}/accept',headers=H);assert accepted.status_code==200,accepted.text
        joint=accepted.json()['chat_id'];assert b.post(f'/api/deals/{did}/accept',headers=H).status_code==409
        assert a.post(f'/api/chats/{joint}/messages',json={'text':'Hello'},headers=H).status_code==200
        assert b.get(f'/api/chats/{joint}/messages').json()['messages'][0]['text']=='Hello'
        assert outsider.get(f'/api/chats/{joint}/messages').status_code==404
        assert a.post('/api/auth/logout',headers=H).status_code==200
        assert a.get('/api/me').status_code==401
        assert a.post('/api/auth/login',json={'email':email,'password':pw},headers=H).status_code==200
        assert a.get(f'/api/chats/{cid}/messages').json()['messages'][0]['text']=='test'

def test_unconfigured_ai():
    with TestClient(app) as a:
        create(a,'customer'); c=a.post('/api/chats',headers=H).json()['id']
        r=a.post(f'/api/chats/{c}/messages',json={'text':'test'},headers=H)
        assert r.status_code==503
        assert a.get(f'/api/chats/{c}/messages').json()['messages']==[]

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

    monkeypatch.setattr(llm, 'respond', clarify)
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

        monkeypatch.setattr(llm, 'respond', late_answer)
        assert customer.post(f'{path}/messages', json={'text': 'Уточни цель'}, headers=H).status_code == 409
        assert customer.get(f'{path}/messages').json()['messages'] == []
        assert customer.get('/api/projects').json()[0]['passport']['goal'] == 'Ручная правка'


def test_matching():
    p={'skills':['OCR'],'budget_rub':0,'deadline_days':14,'industry':'trade'}
    base={'skills':['ocr'],'industries':['trade'],'available_days':2,'price_min_rub':0,'name':'test'}
    assert matching.rank(p,[dict(base,id='a',kind='company',free_poc=True)])==[]
    assert matching.rank(p,[dict(base,id='a',kind='talent',free_poc=False)])==[]
    assert matching.rank(p,[dict(base,id='a',kind='talent',free_poc=True)])[0]['id']=='a'
    assert matching.rank(p,[dict(base,id='a',kind='talent',free_poc=True,available_days=20)])==[]
    assert matching.rank(p,[dict(base,id='a',kind='talent',free_poc=True,price_min_rub=None)])==[]
    assert matching.rank(p,[dict(base,id='a',kind='talent',free_poc=True,price_min_rub=100)])==[]
    assert deals.allowed('invited','negotiation') and not deals.allowed('invited','accepted')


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
