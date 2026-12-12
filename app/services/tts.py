"""Server adapter for speech synthesis and bounded speech input."""

import asyncio
import base64
import binascii
from dataclasses import dataclass
import json
import re
from time import perf_counter

import httpx

from app import config

MAX_AUDIO = 2 * 1024 * 1024
MAX_SPEECH = 2400
AUTO_LIMIT = 500
LIP_SYNC_MODEL = 'elevenlabs/eleven-v4'
AUDIO_TYPES = {'audio/mpeg': 'mp3', 'audio/wav': 'wav', 'audio/ogg': 'ogg', 'audio/flac': 'flac'}
TIMEOUT = 40


class SpeechError(Exception):
    pass


@dataclass(frozen=True)
class Speech:
    audio: bytes
    mime: str
    seconds: float
    cost_rub: int | float | None = None


def prepare(text, automatic=False):
    text = re.sub(r'```[\s\S]*?```', ' ', text)
    text = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'<https?://[^>]+>|https?://[^\s<>]+', ' ', text)
    text = re.sub(r'</?[a-zA-Z][^<>]*>|(?m:^[ \t]*(?:#{1,6}|>|[-+*])\s+)', ' ', text)
    for marker in ('**', '__', '~~', '`', '*', '_'):
        token = re.escape(marker)
        text = re.sub(rf'(?<!\w){token}(?=\S)([^\n]+?)(?<=\S){token}(?!\w)', r'\1', text)
    for source, spoken in {'СТО': 'эс-тэ-о', 'CRM': 'си-ар-эм',
                           'СРМ': 'си-ар-эм', 'ТЗ': 'техническое задание', 'ИИ': 'искусственный интеллект'}.items():
        text = re.sub(rf'(?<!\w){source}(?!\w)', spoken, text)
    full = ' '.join(text.split())
    limit = AUTO_LIMIT if automatic else MAX_SPEECH
    if len(full) <= limit:
        return full
    if automatic:
        outcome = re.search(
            r'(?im)^[ \t]*(?:\d+[.)]\s*)?(?:желаемый результат|ожидаемый результат|результат|цель)'
            r'[ \t]*:?\s*([^\n]+(?:\n[^\n:#]+(?=\n|$))*)', text
        )
        if outcome:
            full = 'Итог. ' + ' '.join(outcome[1].split())
    suffix = ' Подробнее — в тексте ответа.'
    if len(full) <= limit - len(suffix):
        return full + suffix
    cutoff = limit - len(suffix) - 1
    sentences = list(re.finditer(r'[.!?](?=\s+[^\d])', full[:cutoff]))
    if sentences and sentences[-1].end() >= cutoff // 4:
        body = full[:sentences[-1].end()]
    else:
        body = full[:cutoff].rsplit(' ', 1)[0].rstrip(' ,;:')
        # Keep a quoted number, amount or date intact at the boundary.
        body = re.sub(r'[ \t]\d[\d\s.,/–:-]*$', '', body) + '…'
    return body + suffix


def decode(content_type, body, model):
    mime = content_type.partition(';')[0].strip().lower()
    cost = None
    if mime == 'application/json' or mime.endswith('+json'):
        result = json.loads(body)
        if result.get('model') and result['model'] != model:
            raise SpeechError('Сервис вернул другой маршрут озвучки.')
        mime = result['contentType'].partition(';')[0].strip().lower()
        body = base64.b64decode(result['audio'], validate=True)
        usage = result.get('usage') or {}
        cost = usage.get('cost_rub', usage.get('cost'))
    mime = {'audio/x-wav': 'audio/wav', 'audio/mp3': 'audio/mpeg', 'audio/x-flac': 'audio/flac'}.get(mime, mime)
    if mime == 'audio/mpeg':
        valid = body.startswith(b'ID3') or (len(body) >= 2 and body[0] == 255 and body[1] & 224 == 224)
    elif mime == 'audio/wav':
        valid = body.startswith(b'RIFF') and body[8:12] == b'WAVE'
    elif mime == 'audio/ogg':
        valid = body.startswith(b'OggS')
    elif mime == 'audio/flac':
        valid = body.startswith(b'fLaC')
    else:
        valid = False
    if not valid or not 16 <= len(body) <= MAX_AUDIO:
        raise SpeechError('Сервис вернул неподдерживаемый звуковой файл.')
    return body, mime, cost if type(cost) in (float, int) else None


async def synthesize(text, *, model, voice):
    if not 0 < len(text) <= 5000 or not voice:
        raise SpeechError('Озвучка недоступна для этого ответа.')
    started = perf_counter()
    try:
        # A total deadline also bounds responses that slowly deliver bytes.
        async with asyncio.timeout(TIMEOUT), httpx.AsyncClient(timeout=TIMEOUT) as client:
            async with client.stream(
                'POST', config.POLZA_BASE_URL + '/audio/speech',
                headers={'Authorization': 'Bearer ' + config.POLZA_API_KEY},
                json={'model': model, 'input': text, 'voice': voice, 'response_format': 'mp3'},
            ) as response:
                if response.is_error or response.is_redirect:
                    raise SpeechError(f'Ответ сервиса HTTP {response.status_code}.')
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(content) + len(chunk) > MAX_AUDIO * 4 // 3 + 8192:
                        raise SpeechError('Звуковой файл слишком большой.')
                    content.extend(chunk)
                audio, mime, cost = decode(response.headers.get('Content-Type', ''), bytes(content), model)
    except (httpx.HTTPError, TimeoutError, ValueError, UnicodeError, binascii.Error,
            KeyError, TypeError, AttributeError) as error:
        raise SpeechError('Сервис речи не вернул звуковой файл.') from error
    return Speech(audio, mime, perf_counter() - started, cost)
