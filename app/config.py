import os
from dotenv import load_dotenv
load_dotenv()
DATABASE_URL = os.getenv('DATABASE_URL', 'sqlite:///./bizit.db')
COOKIE_SECURE = os.getenv('COOKIE_SECURE', 'false').lower() == 'true'
POLZA_BASE_URL = os.getenv('POLZA_BASE_URL', 'https://polza.ai/api/v1').rstrip('/')
POLZA_MODEL = os.getenv('POLZA_MODEL', 'deepseek/deepseek-v4.1-flash')
POLZA_OCR_MODEL = os.getenv('POLZA_OCR_MODEL', 'openai/gpt-4o')
POLZA_TRANSCRIPTION_MODEL = os.getenv('POLZA_TRANSCRIPTION_MODEL', 'openai/whisper-large-v3-turbo')
POLZA_API_KEY = os.getenv('POLZA_API_KEY', '')
AI_SYNTHETIC_ONLY_ACK = os.getenv('AI_SYNTHETIC_ONLY_ACK', 'false').lower() == 'true'
POLZA_PROVIDER_ORDER = [x.strip() for x in os.getenv('POLZA_PROVIDER_ORDER', '').split(',') if x.strip()]
EVIDENCE_REVIEWER_EMAILS = frozenset(
    email.strip().casefold() for email in os.getenv('EVIDENCE_REVIEWER_EMAILS', '').split(',') if email.strip()
)
BIZIT_LOCAL_DEMO = os.getenv('BIZIT_LOCAL_DEMO', 'false').lower() == 'true'
APP_ENV = os.getenv('APP_ENV','development').lower()

POLZA_TTS_MODEL = os.getenv('POLZA_TTS_MODEL', 'elevenlabs/eleven-v4').strip()
POLZA_TTS_VOICE = os.getenv('POLZA_TTS_VOICE', 's3TPKV1kjDlVtZbl4Ksh').strip()

POLZA_STT_MODEL = os.getenv('POLZA_STT_MODEL', 'openai/whisper-1').strip()
POLZA_STT_FALLBACK_MODEL = os.getenv('POLZA_STT_FALLBACK_MODEL', 'openai/whisper-large-v3-turbo').strip()
POLZA_STT_SECOND_FALLBACK_MODEL = os.getenv('POLZA_STT_SECOND_FALLBACK_MODEL', 'mistralai/voxtral-mini-transcribe').strip()

TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
TELEGRAM_RUN_LOCAL = os.getenv('BIZIT_TELEGRAM_RUN_LOCAL', '').lower() == 'true'
TELEGRAM_WEB_URL = os.getenv('TELEGRAM_WEB_URL', '').rstrip('/')
TELEGRAM_LOOPBACK_URL = os.getenv('BIZIT_TELEGRAM_LOOPBACK_URL', '')
