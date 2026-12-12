def passport_gaps(passport):
    required = {'industry':'отрасль','process':'текущий процесс','pain':'проблема','goal':'цель','skills':'компетенции'}
    missing = [label for field,label in required.items()
               if not passport.get(field) or (isinstance(passport[field],str) and not passport[field].strip())]
    if not (passport.get('kpi') or passport.get('metrics')):
        missing.append('KPI')
    for metric in passport.get('metrics', []):
        incomplete = [
            label for field, label in (
                ('unit', 'единица'), ('target', 'цель'), ('operator', 'сравнение'),
                ('method', 'метод измерения'), ('source', 'источник данных'),
            ) if metric.get(field) is None
        ]
        if incomplete:
            missing.append(f"KPI «{metric['name']}» ({', '.join(incomplete)})")
    for requirement in passport.get('requirements', []):
        if requirement.get('priority') == 'must' and not requirement.get('acceptance'):
            missing.append(f"критерий приёмки «{requirement['title']}»")
    return missing


def provider_completeness(profile):
    criteria = {
        'identity': bool(profile.get('company') and profile.get('industries')),
        'competencies': bool(profile.get('skills') or profile.get('competencies')),
        'evidence': bool(profile.get('evidence') or any(
            claim.get('reference') or claim.get('outcome') for claim in profile.get('evidence_claims', [])
        )),
        'delivery': all(profile.get(field) is not None for field in ('price_min_rub', 'available_days', 'delivery_days')),
    }
    return {'filled': sum(criteria.values()), 'total': len(criteria), 'sections': criteria}
