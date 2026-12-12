import os,tempfile,atexit
from pathlib import Path
import pytest
folder=tempfile.TemporaryDirectory();atexit.register(folder.cleanup)
os.environ['DATABASE_URL']='sqlite:///'+str(Path(folder.name)/'test.db')
os.environ['COOKIE_SECURE']='false'
os.environ['POLZA_API_KEY']=''
os.environ['AI_SYNTHETIC_ONLY_ACK']='false'
os.environ['BIZIT_LOCAL_DEMO']='false'
os.environ['AI_DAILY_CALL_LIMIT']='30'
os.environ['POLZA_PROVIDER_ORDER']=''
os.environ['APP_ENV']='development'

@pytest.fixture(autouse=True)
def isolate_auth_limits(monkeypatch):
    from app.services import auth

    monkeypatch.setattr(auth, '_attempts', {})

def pytest_sessionfinish():
    from app.db import engine

    engine.dispose()
    folder.cleanup()

os.environ['BIZIT_TELEGRAM_RUN_LOCAL'] = 'false'
