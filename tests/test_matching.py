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


@pytest.mark.parametrize('skill', [
    'CSV','OCR','EDI','WMS','ERP','BI','1С','ECM','RPA','SQL',
])
def test_rank_against_synthetic_relevance_labels(skill):
    from math import log2

    from app.services.matching import tag

    passport = {'skills':[skill],'industry':'trade','budget_rub':100000,'deadline_days':14}
    base = PROFILE | {'competencies':[],'skills':[skill],'industries':['trade']}
    unrelated = 'etl' if tag(skill) != 'etl' else 'crm'
    profiles = [
        base | {'id':'01-claim','verified_skill_evidence':{unrelated:4}},
        base | {'id':'02-verified-demo','verified_skill_evidence':{tag(skill):3}},
        base | {'id':'03-verified-case','verified_skill_evidence':{tag(skill):4},
                'reviewed_pilot_outcomes':{'accepted':2}},
        base | {'id':'04-budget-fail','price_min_rub':100001},
    ]
    labels = {'03-verified-case':3,'02-verified-demo':2,'01-claim':1,'04-budget-fail':0}
    top = evaluate(passport,profiles,'experience')['top']
    grades = [labels[item['id']] for item in top]

    def dcg(values):
        return sum((2**grade-1)/log2(index+2) for index,grade in enumerate(values))

    assert sum(grade>0 for grade in grades)/3 == 1
    assert dcg(grades)/dcg(sorted(labels.values(),reverse=True)[:3]) == 1
    assert top[-1]['criteria']['E'] is None
