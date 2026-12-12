"""Explicit, potentially paid TTS comparison with synthetic Russian inputs."""

import argparse
import asyncio
import os
from pathlib import Path
from time import perf_counter

from app import config
from app.services import tts

VOICES = {'elevenlabs/eleven-v4': 's3TPKV1kjDlVtZbl4Ksh', 'google/gemini-3.8-flash-tts': 'Kore'}
SAMPLES = (
    'Для тестовой СТО в CRM создана заявка номер 417. Начало 12 декабря 2026 года, сумма 15 900 рублей.',
    'Вторая заявка номер 208 открыта в CRM для тестовой СТО. На 7 января согласовано 3 450 рублей 50 копеек.',
)


async def compare(output, voices):
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    successes = 0
    for model, voice in voices.items():
        for number, line in enumerate(SAMPLES, 1):
            started = perf_counter()
            label = f'{model}/{voice} · {number}'
            try:
                result = await tts.synthesize(line, model=model, voice=voice)
            except tts.SpeechError as error:
                print(f'{label} · {perf_counter() - started:.2f} с · {error}', flush=True)
                break
            filename = output / f"{model.split('/')[-1]}-{number}.{tts.AUDIO_TYPES[result.mime]}"
            filename.write_bytes(result.audio)
            cost = f'{result.cost_rub:g} ₽' if result.cost_rub is not None else 'стоимость не возвращена'
            print(f'{label} · {result.seconds:.2f} с · {cost} · {result.mime} · {filename}', flush=True)
            successes += 1
    return 0 if successes == len(voices) * len(SAMPLES) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='разрешить до 4 платных вызовов')
    parser.add_argument('--model', choices=VOICES, help='проверить только выбранную модель')
    parser.add_argument('--output', type=Path, default=Path('.local/tts-samples'))
    parser.add_argument('--eleven-voice', default=VOICES['elevenlabs/eleven-v4'])
    parser.add_argument('--gemini-voice', default=VOICES['google/gemini-3.8-flash-tts'])
    args = parser.parse_args()
    if not args.live or not config.POLZA_API_KEY or not config.AI_SYNTHETIC_ONLY_ACK:
        parser.error('Нужны --live, настроенный ключ и AI_SYNTHETIC_ONLY_ACK=true')
    if config.BIZIT_LOCAL_DEMO or config.POLZA_BASE_URL != 'https://polza.ai/api/v1':
        parser.error('Живая проверка предназначена для официального endpoint Polza вне демо')
    os.umask(0o077)
    voices = dict(zip(VOICES, (args.eleven_voice, args.gemini_voice)))
    if args.model:
        voices = {args.model: voices[args.model]}
    return asyncio.run(compare(args.output, voices))


if __name__ == '__main__':
    raise SystemExit(main())
