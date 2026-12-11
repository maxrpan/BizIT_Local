import asyncio
import httpx
import pytest
from app import config
from app.services import llm


def test_polza_contract(monkeypatch):
    monkeypatch.setattr(config, 'POLZA_API_KEY', 'synthetic-test-key')
    monkeypatch.setattr(config, 'AI_SYNTHETIC_ONLY_ACK', True)
    original = httpx.AsyncClient
    def handler(request):
        import json
        assert request.url.path.endswith('/chat/completions')
        assert request.headers['Authorization'] == 'Bearer synthetic-test-key'
        body = json.loads(request.content)
        assert body['model'] == config.POLZA_MODEL
        assert body['max_tokens'] == 2500
        return httpx.Response(200, json={'choices':[{'finish_reason':'stop','message':{'content':'{"reply":"Уточните процесс","passport":{"budget_rub":0}}'}}], 'usage':{'prompt_tokens':30,'completion_tokens':20}})
    monkeypatch.setattr(llm.httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    result, usage = asyncio.run(llm.respond('diagnostic', {}, [], 'Синтетический запрос'))
    assert result.passport.budget_rub == 0
    assert usage['completion_tokens'] == 20


@pytest.mark.parametrize('content', ['not JSON','{"reply":"x","provider":{"skills":[]}}','{"reply":"x","passport":{"budget_rub":-1}}'])
def test_polza_rejects_bad_response(monkeypatch, content):
    monkeypatch.setattr(config, 'POLZA_API_KEY', 'synthetic-test-key')
    monkeypatch.setattr(config, 'AI_SYNTHETIC_ONLY_ACK', True)
    original = httpx.AsyncClient
    def handler(request):
        return httpx.Response(200, json={'choices':[{'finish_reason':'stop','message':{'content':content}}]})
    monkeypatch.setattr(llm.httpx,'AsyncClient',lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    with pytest.raises(llm.LLMError):
        asyncio.run(llm.respond('diagnostic', {}, [], 'Синтетический запрос'))
