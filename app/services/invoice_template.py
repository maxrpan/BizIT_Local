"""Version 1 of the allowlisted parser for labelled, synthetic text invoices."""
from datetime import datetime
import csv
from decimal import Decimal
import io
import re

LABELS = {
    'number':'Номер','date':'Дата','supplier':'Поставщик','buyer':'Покупатель',
    'total':'Сумма','currency':'Валюта',
}
ALIASES = {
    'номер':'number','номер накладной':'number','накладная №':'number','№':'number',
    'дата':'date','дата накладной':'date','поставщик':'supplier','продавец':'supplier',
    'покупатель':'buyer','получатель':'buyer','итого':'total','сумма':'total',
    'всего к оплате':'total','валюта':'currency',
}
CURRENCIES = {'RUB':'RUB','₽':'RUB','РУБ':'RUB','РУБ.':'RUB','USD':'USD','EUR':'EUR'}
SAMPLE = (
    'Номер накладной: TEST-001\nДата: 12.12.2026\nПоставщик: Демо Поставщик\n'
    'Покупатель: Демо Покупатель\nИтого: 1 250,50 ₽'
)

CASES = (
    ('standard', SAMPLE, {
        'number':'TEST-001','date':'2026-12-12','supplier':'Демо Поставщик',
        'buyer':'Демо Покупатель','total':'1250.50','currency':'RUB',
    }),
    ('aliases', '№: TEST-002\nДата накладной: 2026-01-02\nПродавец: Демо А\n'
        'Получатель: Демо Б\nИтого: 0\nВалюта: EUR', {
        'number':'TEST-002','date':'2026-01-02','supplier':'Демо А','buyer':'Демо Б','total':'0.00','currency':'EUR',
    }),
    ('invalid', 'Номер: TEST-003\nДата: 31.02.2026\nИтого: примерно 50', {
        'number':'TEST-003','date':None,'supplier':None,'buyer':None,'total':None,'currency':None,
    }),
    ('conflict', 'Номер: TEST-004\n№: TEST-005\nИтого: 12 EUR\nВалюта: USD', {
        'number':None,'date':None,'supplier':None,'buyer':None,'total':'12.00','currency':None,
    }),
)


def parse_total(value):
    match = re.fullmatch(r'(\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d{1,2})?)\s*(₽|[A-Za-zА-Яа-я.]+)?', value)
    if not match:
        raise ValueError('Некорректная сумма')
    number = Decimal(re.sub(r'\s','',match[1]).replace(',','.'))
    if number > 1_000_000_000:
        raise ValueError('Сумма превышает лимит шаблона')
    return f'{number:.2f}', match[2]


def normalize(field, value):
    if value is None:
        return None
    value = value.strip()
    if not value or len(value) > 160 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError('Некорректный текст поля')
    if field == 'date':
        for pattern in ('%Y-%m-%d','%d.%m.%Y'):
            try:
                return datetime.strptime(value,pattern).date().isoformat()
            except ValueError:
                continue
        raise ValueError('Некорректная дата')
    if field == 'total':
        amount, currency = parse_total(value)
        if currency:
            raise ValueError('Введите валюту в отдельном поле')
        return amount
    if field == 'currency':
        if value.upper() not in CURRENCIES:
            raise ValueError('Поддерживаются RUB, USD и EUR')
        return CURRENCIES[value.upper()]
    return value


def extract(text, fields):
    values = {field:set() for field in fields}
    invalid = set()

    def add(field, raw):
        if field in values:
            try:
                values[field].add(normalize(field,raw))
            except ValueError:
                invalid.add(field)

    for line in text.splitlines():
        label, delimiter, raw = line.partition(':')
        field = ALIASES.get(label.strip().casefold())
        if not delimiter or field is None:
            continue
        if field == 'total':
            try:
                amount, currency = parse_total(raw.strip())
            except ValueError:
                if field in values:
                    invalid.add(field)
                continue
            add(field,amount)
            if currency:
                add('currency',currency)
        else:
            add(field,raw)
    return {
        'values':{field:next(iter(found)) if len(found)==1 and field not in invalid else None
                  for field,found in values.items()},
        'warnings':{field:'conflict' if len(found)>1 else 'invalid' if field in invalid else 'missing'
                    for field,found in values.items() if len(found)!=1 or field in invalid},
    }


def csv_cell(value):
    value = value or ''
    if value.startswith(('\t','\r','\n','\ufeff')) or value.lstrip().startswith(('=','+','-','@','＝','＋','－','＠')):
        return "'"+value
    return value


def to_csv(fields, labels, records):
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow([csv_cell(labels.get(field,LABELS[field])) for field in fields])
    for row in records:
        writer.writerow([csv_cell(row.get(field)) for field in fields])
    return output.getvalue().encode('utf-8-sig')


def run_fixture(fields):
    cases = []
    for name,input_text,expected in CASES:
        actual = extract(input_text,fields)['values']
        wanted = {field:expected[field] for field in fields}
        cases.append({
            'name':name,'passed':actual==wanted,'expected':wanted,'actual':actual,
        })
    return {'dataset':'synthetic_invoice_v1','passed':sum(case['passed'] for case in cases),'total':len(cases),'cases':cases}


if __name__ == '__main__':
    import json
    report = run_fixture(LABELS)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    raise SystemExit(report['passed'] != report['total'])
