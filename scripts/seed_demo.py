"""Opt-in fixtures for a separate, local, synthetic SQLite database."""
import json
from pathlib import Path
from secrets import token_urlsafe
from argon2 import PasswordHasher
from sqlalchemy import select
from app import config, models as m
from app.db import Base, engine, SessionLocal
from app.schemas import Passport, ProviderProfile

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.local'
ACCOUNTS = [
    ('customer', 'КубаньОпт (демо)', 'customer'),
    ('documentlab', 'DocumentLab (демо)', 'provider'),
    ('autoflow', 'AutoFlow (демо)', 'provider'),
    ('neurostart', 'NeuroStart (демо)', 'provider'),
]

def seed():
    expected = 'sqlite:///' + (LOCAL / 'demo.db').as_posix()
    if config.DATABASE_URL != expected or not config.BIZIT_LOCAL_DEMO or config.POLZA_API_KEY:
        raise SystemExit('Run python -m scripts.dev --demo; seeding is forbidden in ordinary databases.')
    LOCAL.mkdir(exist_ok=True, mode=0o700)
    credentials = LOCAL / 'demo-accounts.json'
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        existing = db.scalars(select(m.User).where(m.User.email.in_([f'{x[0]}@example.test' for x in ACCOUNTS]))).all()
        if existing:
            if not credentials.exists() or len(existing) != len(ACCOUNTS):
                raise SystemExit('Existing demo data does not match credentials. Back up .local and inspect; no overwrite performed.')
            return credentials
        if credentials.exists():
            raise SystemExit('Credential file already exists but demo accounts missing. Back up .local and inspect.')
        ph = PasswordHasher()
        pw = token_urlsafe(18)
        users = {}
        for slug, name, role in ACCOUNTS:
            u = m.User(name=name, email=f'{slug}@example.test', password_hash=ph.hash(pw), role=role, profile={})
            db.add(u)
            users[slug] = u
        db.flush()
        for slug, price, kind, product, days in [
            ('documentlab',100000,'company','Document AI',7),
            ('autoflow',90000,'company','Flow Docs',3),
            ('neurostart',0,'talent','DocFlow PoC',5),
        ]:
            users[slug].profile=ProviderProfile(company=users[slug].name, kind=kind, skills=['OCR','1C'], industries=['Торговля'], products=[product+' (синтетический)'], evidence=['Учебные демонстрационные сведения, не проверены'], limitations='Тестовые данные; интеграция не проверена', price_min_rub=price, available_days=days, delivery_days=5, free_poc=kind=='talent').model_dump()
        for budget in (150000,0):
            p=Passport(industry='Торговля',process='Ручной перенос накладных в 1С',pain='300 накладных в день, по 4 минуты',baseline='20 человеко-часов в день',goal='Сократить время обработки до 1 минуты',kpi=['≤ 60 секунд на документ с проверкой','≥ 98% точности ключевых полей'],data='Синтетические тексты накладных',constraints='Только тестовые данные, без промышленной интеграции',budget_rub=budget,deadline_days=14,skills=['OCR','1C'],hypotheses=['Распознавание полей с ручной проверкой'],route='adapt').model_dump()
            c=m.Chat(owner_id=users['customer'].id,kind='diagnostic',title=f'Демо: накладные · {budget} ₽',context={'passport':p});db.add(c);db.flush()
            db.add_all([m.ChatMember(chat_id=c.id,user_id=users['customer'].id),m.Project(owner_id=users['customer'].id,chat_id=c.id,passport=p,status='draft'),m.Message(chat_id=c.id,author_id=users['customer'].id,role='user',text='Синтетический пример, загруженный разработчиком, без вызова нейросети. Проверьте паспорт и подтвердите задачу.')])
        # Never overwrite existing credentials; keep file local and excluded from Git.
        with credentials.open('x',encoding='utf-8') as f:
            credentials.chmod(0o600)
            json.dump({'password':pw,'accounts':[{'email':u.email,'name':u.name} for u in users.values()]}, f, ensure_ascii=False,indent=2)
        try: db.commit()
        except Exception:
            credentials.unlink(missing_ok=True)
            raise
    return credentials

if __name__=='__main__':
    path=seed()
    print('Synthetic demo accounts: '+str(path))
    print('Customer: customer@example.test; provider: neurostart@example.test. Password in the local JSON file.')
