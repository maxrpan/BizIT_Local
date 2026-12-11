from app.schemas import Passport, ProviderProfile


def build_context(kind, stored, project=None):
    key, schema = ('passport', Passport) if kind == 'diagnostic' else ('provider', ProviderProfile)
    draft = project.passport if project else stored.get(key, {})
    fields = schema.model_fields
    missing = [
        name for name in fields
        if name not in draft or draft[name] is None or draft[name] in ('', [], 'unknown')
    ]
    return {
        key: draft,
        'role': 'customer' if kind == 'diagnostic' else 'provider',
        'missing_fields': missing,
        'version': project.version if project else None,
        'source': stored.get('source'),
    }


def merge_draft(previous, patch):
    values = {**previous, **patch.model_dump(exclude_unset=True)}
    return type(patch).model_validate(values).model_dump()
