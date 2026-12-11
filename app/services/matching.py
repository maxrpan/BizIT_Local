"""Starter matching: only self-reported fit; not verified reputation."""
def norm(values): return {x.casefold().strip() for x in values if x.strip()}
def rank(passport, providers):
    required=norm(passport.get('skills',[])); budget=passport.get('budget_rub'); deadline=passport.get('deadline_days')
    if not required: return []
    results=[]
    for p in providers:
        skills=norm(p.get('skills',[])); price=p.get('price_min_rub'); days=p.get('available_days')
        if not required.issubset(skills): continue
        if budget==0 and not (p.get('kind')=='talent' and p.get('free_poc') and price==0): continue
        if budget is not None and budget>0 and price is not None and price>budget: continue
        if deadline is not None and days is not None and days>deadline: continue
        unknown=[]
        if budget is None or price is None: unknown.append('бюджет/цена')
        if days is None: unknown.append('доступность')
        if deadline is None: unknown.append('срок')
        industry=passport.get('industry') or ''
        fit=int(industry.casefold().strip() in norm(p.get('industries',[])))
        # provisional formula deliberately does not pretend to be verified scoring
        score=60+20*fit+10*(not ('бюджет/цена' in unknown))+10*(not ('доступность' in unknown))
        results.append({'id':p['id'],'name':p.get('company') or p.get('name'),'score':score,'price_min_rub':price,'kind':p.get('kind'),'free_poc':p.get('free_poc',False),'unknown':unknown,'verification':'self_reported'})
    return sorted(results,key=lambda r:(bool(r['unknown']),-r['score'],r['id']))[:3]
