import pytest

from app.services.matching import WEIGHTS, evaluate


PASSPORT = {
    'skills': ['OCR'], 'industry': 'Торговля', 'budget_rub': 100000, 'deadline_days': 14,
    'requirements': [
        {'title':'Извлечение','category':'functional','priority':'must','capability':'OCR','minimum_level':2},
        {'title':'Обмен','category':'integration','priority':'must','capability':'1С'},
        {'title':'Изоляция','category':'security','priority':'must','capability':'только тестовые данные'},
    ],
}
PROFILE = {
    'id':'candidate', 'company':'Example', 'kind':'company', 'industries':['торговля'],
    'competencies':[{'name':'OCR','level':2}], 'price_min_rub':90000,
    'available_days':2, 'delivery_days':5, 'offerings':[{'name':'Doc','integrations':['1C']}],
    'declared_controls':['только тестовые данные'],
}


@pytest.mark.parametrize(('profile_change','passport_change','group'), [
    ({}, {}, 'top'),
    ({'delivery_days': None}, {}, 'needs_clarification'),
    ({'offerings': []}, {}, 'needs_clarification'),
    ({'declared_controls': []}, {}, 'needs_clarification'),
    ({'price_min_rub': None}, {}, 'needs_clarification'),
    ({'competencies': [{'name':'OCR','level':None}]}, {}, 'needs_clarification'),
    ({'competencies': [{'name':'OCR','level':1}]}, {}, 'excluded'),
    ({'price_min_rub':100001}, {}, 'excluded'),
    ({'delivery_days':13}, {}, 'excluded'),
    ({'available_days':14,'delivery_days':None}, {}, 'excluded'),
    ({'price_min_rub':0,'free_poc':True}, {'budget_rub':0}, 'excluded'),
    ({'price_min_rub':0,'free_poc':True,'kind':'talent'}, {'budget_rub':0}, 'top'),
    ({'price_min_rub':None,'free_poc':True,'kind':'talent'}, {'budget_rub':0}, 'excluded'),
    ({'price_min_rub':0,'free_poc':True,'kind':'talent','delivery_days':15}, {'budget_rub':0,'deadline_days':30}, 'excluded'),
    ({'implementation_min_rub':400000}, {}, 'top'),
])
def test_match_filters(profile_change, passport_change, group):
    outcome = evaluate(PASSPORT | passport_change,[PROFILE | profile_change])
    assert outcome[group][0]['id'] == 'candidate'


def test_rank_priorities_and_unknown_verification():
    cheap = PROFILE | {'id':'cheap','price_min_rub':20000,'available_days':3,'delivery_days':9}
    quick = PROFILE | {'id':'quick','price_min_rub':80000,'available_days':0,'delivery_days':1}
    candidates = [cheap, quick]
    for priority, candidate in [('price','cheap'),('speed','quick')]:
        result = evaluate(PASSPORT, candidates, priority)
        winner = result['top'][0]
        assert winner['id'] == candidate
        assert winner['criteria']['E'] is None and winner['criteria']['R'] is None
        assert winner['score'] < winner['score_max']
        assert evaluate(PASSPORT, candidates[::-1], priority) == result
        assert sum(WEIGHTS[priority].values()) == 100
    extra = [cheap | {'id':str(index)} for index in range(4)]
    assert len(evaluate(PASSPORT,extra)['top']) == 3
