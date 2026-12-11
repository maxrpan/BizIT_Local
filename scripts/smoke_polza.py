"""Explicit, paid, synthetic live request. Run only after setting env and checking route."""
import asyncio, json, sys
from app import config
from app.services.llm import respond,LLMError
async def main():
    if not config.POLZA_API_KEY or not config.AI_SYNTHETIC_ONLY_ACK:
        print('Set POLZA_API_KEY and AI_SYNTHETIC_ONLY_ACK=true in .env');return 2
    try:
        result, usage=await respond('diagnostic',{},[],'Синтетический пример: тестовая оптовая компания, вручную вводим 50 накладных в день, по 4 минуты. Помоги определить следующий вопрос.')
    except LLMError as e:
        print(str(e));return 1
    print(json.dumps({'model':config.POLZA_MODEL,'result':result.model_dump(),'usage':usage},ensure_ascii=False,indent=2));return 0
if __name__=='__main__':sys.exit(asyncio.run(main()))
