import operator

COMPARE = {'lte':operator.le,'gte':operator.ge,'eq':operator.eq}
XP_AWARDS = {'pilot_accepted':30,'kpi_confirmed':20}


def evaluate_measurements(metrics, measurements):
    by_index = {item.metric_index:item for item in measurements}
    if len(by_index) != len(measurements) or set(by_index) != set(range(len(metrics))):
        raise ValueError('Укажите ровно один результат для каждого согласованного KPI')
    return [{
        **by_index[index].model_dump(exclude={'attachment'}),
        'passed': COMPARE[metric['operator']](by_index[index].measured_value,metric['target']),
    } for index,metric in enumerate(metrics)]


def can_accept(results):
    return bool(results) and all(result['passed'] and result['basis'] == 'measured' for result in results)
