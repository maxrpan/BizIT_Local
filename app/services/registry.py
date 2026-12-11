import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select

from app.models import RegistryCandidate

REGISTRY_PATH = Path(__file__).resolve().parents[2] / 'data' / 'registry.json'


def tokens(text):
    return {'1c' if value == '1с' else value for value in re.findall(r'[\w+#]+', text.casefold().replace('ё', 'е'))}


def import_catalog(db):
    cards = json.loads(REGISTRY_PATH.read_text(encoding='utf-8'))
    if len({card['id'] for card in cards}) != len(cards):
        raise ValueError('Duplicate regional registry ID')
    current = {row.id: row for row in db.scalars(select(RegistryCandidate))}
    for card in cards:
        row = current.get(card['id'])
        if row is None:
            db.add(RegistryCandidate(id=card['id'], card=card))
        elif row.card != card:
            row.card = card
    db.commit()


def public_card(record):
    card = record.card
    sources = set()
    for raw in card.get('sources', []):
        url = raw.split('](', 1)[0]
        if urlsplit(url).scheme in ('https', 'http') and urlsplit(url).hostname:
            sources.add(url)
    return {
        **{field: card.get(field) for field in ('id', 'name', 'region', 'description', 'specialization', 'services', 'inn')},
        'sources': sorted(sources),
        'source_files': sorted({entry['file'] for entry in card.get('source_cards', [])}),
        'registered': False,
        'verification': 'unverified',
        'price_min_rub': None,
        'available_days': None,
    }


def search(db, query='', passport=None):
    query_tokens = tokens(query)
    exact_id = query.strip().upper() if re.fullmatch(r'KUB-(?:SEC-)?\d+', query.strip(), re.IGNORECASE) else None
    passport = passport or {}
    topics = list(passport.get('skills', []))
    topics.extend(r['capability'] for r in passport.get('requirements', []) if r.get('capability'))
    matches = []
    for row in db.scalars(select(RegistryCandidate).order_by(RegistryCandidate.id)):
        if exact_id and row.id != exact_id:
            continue
        card = public_card(row)
        text = ' '.join(card[field] or '' for field in ('name', 'region', 'specialization', 'services', 'description', 'inn'))
        terms = tokens(text + ' ' + card['id'])
        if not query_tokens <= terms:
            continue
        overlap = [topic for topic in topics if tokens(topic) and tokens(topic) <= terms]
        if passport and not overlap:
            continue
        matches.append((len(set(overlap)), {**card, 'mentioned_topics': sorted(set(overlap))}))
    return [card for _, card in sorted(matches, key=lambda match: (-match[0], match[1]['id']))]
