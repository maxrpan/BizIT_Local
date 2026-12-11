"""Normalize public candidate cards; does not create user accounts or verified offers."""
import json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
records={}
for source in ['it_registry.md','industry_registry.md','additional_registry.md']:
    text=(ROOT/'docs/sources'/source).read_text(encoding='utf-8')
    chunks=re.split(r'^####? (KUB-(?:SEC-)?\d+)\s+—\s+(.+)$',text,flags=re.M)
    for i in range(1,len(chunks),3):
        ident,name,raw=chunks[i:i+3]
        raw=re.split(r'^#{1,4} ',raw,maxsplit=1,flags=re.M)[0]
        item=records.setdefault(ident,{'id':ident,'name':name.strip(),'status':'public_candidate','verification':'unverified','registered':False,'price_min_rub':None,'available_days':None,'sources':[],'source_cards':[]})
        item['source_cards'].append({'file':source,'text':raw.strip()})
        item['sources']=sorted(set(item['sources']+re.findall(r'https?://[^\s)>;]+',raw)))
        for k,pat in [('region',r'\*\*География:\*\*\s*(.+)'),('description',r'\*\*Описание(?: компании)?:\*\*\s*(.+)'),('specialization',r'\*\*Специализация:\*\*\s*(.+)'),('services',r'\*\*(?:Предоставляемые услуги и продукты|Услуги и продукты):\*\*\s*(.+)')]:
            match=re.search(pat,raw)
            if match and not item.get(k): item[k]=match.group(1).strip()
        inn=re.search(r'\*\*ИНН:\*\*\s*`?(\d{10})',raw)
        if inn: item['inn']=inn.group(1)
out=ROOT/'data/registry.json';out.write_text(json.dumps(list(records.values()),ensure_ascii=False,indent=2),encoding='utf-8')
print(f'{len(records)} unique source IDs -> {out.name}; legal entities not independently deduplicated')
