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
AI_DAILY_CALL_LIMIT = int(os.getenv('AI_DAILY_CALL_LIMIT', '30'))
EVIDENCE_REVIEWER_EMAILS = frozenset(
    email.strip().casefold() for email in os.getenv('EVIDENCE_REVIEWER_EMAILS', '').split(',') if email.strip()
)
BIZIT_LOCAL_DEMO = os.getenv('BIZIT_LOCAL_DEMO', 'false').lower() == 'true'
APP_ENV = os.getenv('APP_ENV','development').lower()
