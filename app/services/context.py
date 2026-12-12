from app.schemas import Passport, ProviderProfile


def known(value):
    return value is not None and value not in ('', [], 'unknown')


def build_context(kind, stored, project=None):
    key, schema = ('passport', Passport) if kind == 'diagnostic' else ('provider', ProviderProfile)
    draft = project.passport if project else stored.get(key, {})
    fields = schema.model_fields
    missing = [
        name for name in fields
        if not known(draft.get(name))
    ]
    sources = stored.get('field_sources')
    if sources is None:
        legacy_source = stored.get('source') or 'legacy'
        sources = {name: legacy_source for name in fields if name not in missing}
    return {
        key: draft,
        'role': 'customer' if kind == 'diagnostic' else 'provider',
        'missing_fields': missing,
        'version': project.version if project else None,
        'status': project.status if project else None,
        'source': stored.get('source'),
        'field_sources': sources,
        'conflicts': stored.get('conflicts', {}),
    }


def manual_passport(passport, stored=None):
    data = {
        'passport': passport,
        'source': 'manual',
        'field_sources': {field: 'manual' for field, value in passport.items() if known(value)},
    }
    for key in ('conversation', 'interview'):
        if stored and key in stored:
            data[key] = stored[key]
    return data


def merge_draft(snapshot, key, patch):
    values = dict(snapshot[key])
    sources = dict(snapshot['field_sources'])
    conflicts = dict(snapshot['conflicts'])
    for field, proposed in patch.model_dump(exclude_unset=True).items():
        if proposed == values.get(field):
            continue
        if sources.get(field) == 'manual':
            conflicts[field] = proposed
            continue
        values[field] = proposed
        if known(proposed):
            sources[field] = 'ai_draft'
        else:
            sources.pop(field, None)
    return {
        key: type(patch).model_validate(values).model_dump(),
        'source': 'manual' if snapshot['source'] == 'manual' else 'ai_draft',
        'field_sources': sources,
        'conflicts': conflicts,
    }
