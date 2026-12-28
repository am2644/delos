import pytest
from fastapi.testclient import TestClient
from app.main import app

HEADERS = {'X-Internal-Api-Key': 'test-key'}


@pytest.mark.parametrize('lang,query,summary_prefix', [
    ('en', '', 'Brands include '),
    ('fa', 'چه برندهایی دارید', 'برندها شامل '),
    ('ar', 'شنو الماركات والستايلات عندكم', 'من العلامات التجارية '),
    ('ku', 'چ براند و ستایلێکتان هەیە', 'لە براندەکان '),
])
def test_overview_and_output_scope(client, settings_env, sample_catalog, lang, query, summary_prefix):
    settings_env(VOICE_INTERNAL_API_KEY='test-key')
    response = client.get('/api/internal/catalog/search', params={'q': query, 'lang': lang}, headers=HEADERS)
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {'brands', 'styles', 'categories', 'spoken_summary'}
    assert 'LUBE' in data['brands'] and 'Classic' in data['styles']
    assert data['spoken_summary'].startswith(summary_prefix)
    assert all(term not in str(data) for term in ('Anita', '/images/', 'http', 'SKU'))


@pytest.mark.parametrize('lang,query,field,expected', [
    ('en', 'LUBE', 'brands', 'LUBE'),
    ('fa', 'آشپزخانه مدرن', 'styles', 'Modern'),
    ('ar', 'أريد أسلوب كلاسيكي', 'styles', 'Classic'),
    ('ar', 'شنو عدكم من لوبي', 'brands', 'LUBE'),
    ('ku', 'ستایلی مۆدێرن', 'styles', 'Modern'),
    ('ku', 'براندی لوبە', 'brands', 'LUBE'),
])
def test_localized_matches(client, settings_env, sample_catalog, lang, query, field, expected):
    settings_env(VOICE_INTERNAL_API_KEY='test-key')
    data = client.get('/api/internal/catalog/search', params={'q': query, 'lang': lang}, headers=HEADERS).json()
    assert expected in data[field]


@pytest.mark.parametrize('lang,expected', [
    ('en', 'No matching catalog categories were found.'),
    ('fa', 'نتیجه‌ای در دسته‌های کاتالوگ پیدا نشد.'),
    ('ar', 'لم نعثر على نتائج مطابقة في فئات الكتالوج.'),
    ('ku', 'هیچ ئەنجامێکی گونجاو لە کاتەلۆگدا نەدۆزرایەوە.'),
])
def test_unknown_terms_are_localized(client, settings_env, lang, expected):
    settings_env(VOICE_INTERNAL_API_KEY='test-key')
    data = client.get('/api/internal/catalog/search', params={'q': 'xyzunknown', 'lang': lang}, headers=HEADERS).json()
    assert data == {'brands': [], 'styles': [], 'categories': [], 'spoken_summary': expected}


def test_limit_and_language_validation(client, settings_env, sample_catalog):
    settings_env(VOICE_INTERNAL_API_KEY='test-key')
    data = client.get('/api/internal/catalog/search', params={'q': 'LUBE', 'limit': 100}, headers=HEADERS).json()
    assert all(len(data[key]) <= 5 for key in ('brands', 'styles', 'categories'))
    assert client.get('/api/internal/catalog/search', params={'limit': 0}, headers=HEADERS).status_code == 422
    assert client.get('/api/internal/catalog/search', params={'lang': 'fr'}, headers=HEADERS).status_code == 422


def test_key_enforcement(client, settings_env):
    settings_env(VOICE_INTERNAL_API_KEY='test-key')
    assert client.get('/api/internal/catalog/search').status_code == 401
    assert client.get('/api/internal/catalog/search', headers={'X-Internal-Api-Key': 'wrong'}).status_code == 401
    assert client.get('/api/internal/catalog/search', headers=HEADERS).status_code == 200
    settings_env(VOICE_INTERNAL_API_KEY='')
    assert client.get('/api/internal/catalog/search').status_code == 403
    with TestClient(app, client=('127.0.0.1', 12345)) as local_client:
        assert local_client.get('/api/internal/catalog/search').status_code == 200


@pytest.mark.asyncio
async def test_voice_helper_forwards_language_and_localizes_fallback(monkeypatch):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from voice_agent import tools
    import httpx

    captured = {}
    class FakeClient:
        def __init__(self, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            pass
        async def get(self, url, *, params, headers):
            captured.update(params)
            raise httpx.ConnectError('offline')
    monkeypatch.setattr(tools.httpx, 'AsyncClient', FakeClient)
    for lang in ('en', 'ar', 'ku', 'fa'):
        result = await tools.search_catalog_for_voice('test', lang=lang)
        assert captured['lang'] == lang
        assert result['spoken_summary'] == tools._FALLBACK[lang]
