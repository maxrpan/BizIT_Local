"""Reproducible acquisition funnel for a synthetic auto service pilot."""
import csv
from io import StringIO
import json

# Counts cover the same synthetic 14-day period.
CHANNELS = (
    ('ВКонтакте', 42, 18, 12, 6),
    ('Telegram', 25, 12, 9, 4),
    ('Карты', 33, 23, 18, 3),
    ('Возврат клиентов', 30, 21, 17, 17),
)
DAYS = 14
FIELDS = ('channel', 'leads', 'booked', 'visits', 'returning')


def report():
    rows = [dict(zip(FIELDS, row)) for row in CHANNELS]
    totals = {field: sum(row[field] for row in rows) for field in FIELDS[1:]}
    return {'days': DAYS, 'channels': rows, 'totals': totals,
            'booking_rate': round(100 * totals['booked'] / totals['leads'], 1),
            'visits_per_day': round(totals['visits'] / DAYS, 1)}


def to_csv():
    output = StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows(report()['channels'])
    return output.getvalue().encode('utf-8-sig')


def run_fixture():
    data = report()
    totals = data['totals']
    cases = [
        {'name': 'Заявки ≥ записи ≥ визиты ≥ повторные визиты',
         'passed': all(row['leads'] >= row['booked'] >= row['visits'] >= row['returning'] >= 0
                       for row in data['channels'])},
        {'name': 'Сводка по четырём каналам', 'passed': totals == {
            'leads': 130, 'booked': 74, 'visits': 56, 'returning': 30}},
        {'name': 'Конверсия в запись и визиты в день',
         'passed': data['booking_rate'] == 56.9 and data['visits_per_day'] == 4.0},
    ]
    return {'passed': sum(item['passed'] for item in cases), 'total': len(cases), 'cases': cases}


if __name__ == '__main__':
    result = run_fixture()
    print(json.dumps(result, ensure_ascii=True))
    raise SystemExit(result['passed'] != result['total'])
