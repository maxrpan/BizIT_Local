"""Server-owned interview plan for customer diagnostics."""

import re

from app.services.assessment import passport_gaps

LIMIT = 5
TOPICS = {
    'process': 'Как сейчас устроена работа, которую вы хотите улучшить? Опишите один пример: чем занимается бизнес, кто выполняет работу и где возникает проблема.',
    'outcome': 'Какой результат покажет, что задача решена? Если можете, назовите текущий показатель, цель и где вы их проверяете.',
    'skills': 'Что исполнитель обязательно должен уметь или с какой системой работать? Например, собирать отчёты в 1С или настраивать рекламу.',
    'budget': 'Какой бюджет вы готовы заложить на работу исполнителя по пилоту? Расходы на рекламу или сервисы укажите отдельно. Если сумма ещё не согласована, так и напишите.',
    'deadline': 'К какому сроку нужен первый проверяемый результат? Если жёсткого срока нет, так и напишите.',
}


def explain(reply):
    statements = [part.strip() for part in re.split(r'(?<=[.!?])\s+|\n+', reply.strip()) if '?' not in part]
    return ' '.join(statements) or 'Изменения можно проверить в паспорте задачи.'


def advance(passport, conflicts, previous, reply, *, user_question=False):
    asked = previous.get('asked', [])
    state = {**previous}
    gaps = passport_gaps(passport)
    if not gaps and not conflicts:
        if state.get('outcome') != 'ready':
            state['outcome'] = 'ready'
            return state, 'Черновик паспорта задачи готов. Проверьте его и нажмите «Подтвердить задачу», если всё верно.', True
    elif user_question:
        return state, explain(reply), False
    elif not state.get('outcome') and len(asked) < LIMIT:
        missing = {
            'process': any(not (passport.get(key) or '').strip() for key in ('industry', 'process', 'pain')),
            'outcome': not passport.get('goal') or any(gap.startswith('KPI') for gap in gaps),
            'skills': not passport.get('skills') or any(gap.startswith('критерий') for gap in gaps),
            'budget': passport.get('budget_rub') is None,
            'deadline': passport.get('deadline_days') is None,
        }
        for topic, question in TOPICS.items():
            if missing[topic] and topic not in asked:
                state['asked'] = [*asked, topic]
                return state, question, False
    if gaps or conflicts:
        if state.get('outcome') != 'review':
            state['outcome'] = 'review'
            missing_text = ' Для подтверждения осталось заполнить: ' + ', '.join(gaps) + '.' if gaps else ''
            conflict_text = ' Проверьте расхождения в паспорте.' if conflicts else ''
            intro = 'Черновик собран из доступных сведений.' if passport else 'Для черновика пока недостаточно сведений.'
            return state, intro + missing_text + conflict_text + ' Дополните паспорт в чате или в форме.', True
    return state, explain(reply), False
