import importlib.util
from pathlib import Path

from app.models import FAQ, Showroom
from app.knowledge import COMPANY_OVERVIEW
from sqlalchemy import select


def test_faq_seed_and_shared_knowledge(client, db, settings_env):
    path = Path(__file__).resolve().parents[1] / 'scripts' / 'seed_faqs.py'
    spec = importlib.util.spec_from_file_location('seed_faqs', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.seed_faqs(db)
    module.seed_faqs(db)
    faq = db.get(FAQ, 'factory_location')
    assert faq.is_active and 'Italy' in faq.answer_en
    assert faq.answer_ar_msa == 'المصنع يقع في إيطاليا.'
    assert faq.answer_ar_iraqi == 'المصنع موجود في إيطاليا.'
    assert db.get(FAQ, 'showroom_address').is_active
    assert db.get(FAQ, 'working_hours').is_active
    settings_env(VOICE_INTERNAL_API_KEY='test-key')
    headers = {'X-Internal-Api-Key': 'test-key'}
    assert any(f['key'] == 'factory_location' for f in client.get('/api/internal/faqs', headers=headers).json())
    data = client.get('/api/internal/knowledge', headers=headers).json()
    assert data['company'] == COMPANY_OVERVIEW
    assert any('Treia' in fact for fact in data['heritage'])
    branches = db.scalars(select(Showroom)).all()
    assert {(b.city, b.address, b.working_hours) for b in branches} == {(b['city'], b['address'], b['hours']) for b in data['showrooms']}
    from voice_agent.bridge import setup_message
    prompt = setup_message('test', knowledge=data)['setup']['systemInstruction']['parts'][0]['text']
    assert 'اللهجة العراقية' in prompt and 'explicitly requests formal Arabic' in prompt
    assert COMPANY_OVERVIEW in prompt and branches[0].address in prompt
