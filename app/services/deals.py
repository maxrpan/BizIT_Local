# An invitation starts with customer consent; an application starts with provider consent.
TRANSITIONS={'invited':{'negotiation','declined','cancelled'},'applied':{'negotiation','declined','cancelled'},'negotiation':{'agreed','cancelled'},'agreed':{'in_progress','negotiation','cancelled'},'in_progress':{'review','cancelled'},'review':{'accepted','in_progress','rejected','cancelled'},'accepted':{'commercial'},'rejected':set(),'declined':set(),'cancelled':set(),'commercial':set()}
def allowed(old,new): return new in TRANSITIONS.get(old,set())
