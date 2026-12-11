# Policy for target implementation. Only invitation/acceptance wired in starter.
TRANSITIONS={'invited':{'negotiation','declined','cancelled'},'negotiation':{'agreed','cancelled'},'agreed':{'in_progress','negotiation','cancelled'},'in_progress':{'review','cancelled'},'review':{'accepted','in_progress'},'accepted':{'commercial'},'declined':set(),'cancelled':set(),'commercial':set()}
def allowed(old,new): return new in TRANSITIONS.get(old,set())
