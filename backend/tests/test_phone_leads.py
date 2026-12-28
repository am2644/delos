import sys
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from app.main import app

HEADERS = {'X-Internal-Api-Key': 'test-key'}
PAYLOAD = {'customer_name': 'Nadia Test', 'phone': '+964 750 123 4567',
           'interest': 'LUBE kitchens', 'preferred_style': 'Modern', 'city': 'Erbil'}
CONFIRMATIONS = {
    'fa': 'اطلاعات شما برای پیگیری ثبت شد.',
    'en': 'Your details have been saved for follow-up.',
    'ar': 'تم حفظ بياناتك للمتابعة.',
    'ku': 'زانیارییەکانت بۆ پەیوەندی داهاتوو تۆمار کرا.',
}


def test_phone_lead_auth_and_loopback(client, settings_env):
    settings_env(VOICE_INTERNAL_API_KEY='test-key')
    assert client.post('/api/internal/leads', json=PAYLOAD).status_code == 401
    assert client.post('/api/internal/leads', json=PAYLOAD, headers={'X-Internal-Api-Key': 'bad'}).status_code == 401
    settings_env(VOICE_INTERNAL_API_KEY='')
    assert client.post('/api/internal/leads', json=PAYLOAD).status_code == 403
    with TestClient(app, client=('127.0.0.1', 12345)) as local_client:
        assert local_client.post('/api/internal/leads', json=PAYLOAD).status_code == 200


@pytest.mark.parametrize('payload', [
    {}, {'customer_name': ' ', 'phone': '123456789'},
    {'customer_name': 'Test', 'phone': ' '}, {'customer_name': 'Test', 'phone': 'not a number'},
    {**PAYLOAD, 'lang': 'fr'}, {**PAYLOAD, 'call_id': 'invalid'},
])
def test_phone_lead_validation(client, settings_env, payload):
    settings_env(VOICE_INTERNAL_API_KEY='test-key')
    assert client.post('/api/internal/leads', json=payload, headers=HEADERS).status_code == 422


@pytest.mark.parametrize('lang', ['en', 'ar', 'ku', 'fa'])
def test_phone_lead_in_admin_listing(client, settings_env, lang):
    settings_env(VOICE_INTERNAL_API_KEY='test-key')
    call_id = str(uuid4())
    payload = {**PAYLOAD, 'lang': lang, 'call_id': call_id}
    response = client.post('/api/internal/leads', json=payload, headers=HEADERS)
    assert response.status_code == 200
    result = response.json()
    assert result['spoken_confirmation'] == CONFIRMATIONS[lang]
    retry = client.post('/api/internal/leads', json=payload, headers=HEADERS).json()
    assert retry['lead_id'] == result['lead_id']
    assert client.post('/api/admin/login', json={'username': 'admin', 'password': 'delos2026'}).status_code == 200
    listing = client.get('/api/leads').json()
    matches = [lead for lead in listing if lead['id'] == result['lead_id']]
    assert len(matches) == 1
    lead = matches[0]
    assert lead['channel'] == 'phone'
    assert lead['customer_name'] == PAYLOAD['customer_name'] and lead['phone'] == PAYLOAD['phone']
    assert lead['interests'] == [PAYLOAD['interest']]
    assert lead['preferred_style'] == 'Modern' and lead['city'] == 'Erbil'


@pytest.mark.asyncio
async def test_phone_tool_forwarding_and_fallbacks(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from voice_agent import tools
    calls = []
    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs['timeout'] == 3.0
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            pass
        async def post(self, url, *, json, headers):
            calls.append((url, json, headers))
            raise httpx.ConnectError('offline')
    monkeypatch.setattr(tools.httpx, 'AsyncClient', FakeClient)
    monkeypatch.setenv('VOICE_INTERNAL_API_KEY', 'test-key')
    for lang in ('en', 'ar', 'ku', 'fa'):
        result = await tools.save_customer_lead_for_voice('Nadia', '+9647501234567', lang=lang, call_id='7beabcb2-a6f6-4603-8c28-a1cd394db443')
        assert result == {'saved': False, 'spoken_confirmation': tools._LEAD_FALLBACK[lang]}
        assert calls[-1][1]['lang'] == lang and calls[-1][1]['call_id']
        assert calls[-1][2]['X-Internal-Api-Key'] == 'test-key'
