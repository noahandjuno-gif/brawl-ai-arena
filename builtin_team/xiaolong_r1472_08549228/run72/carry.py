"""Brawl Ball carry actions. Only evaluate a shot when the carrier can actually kick."""
from math import dist,sqrt
import sim2d as e
from xiaolong_r1472_08549228.run72.objectives import move,FREE
from xiaolong_r1472_08549228.run72.tactics import future
from xiaolong_r1472_08549228.league51.micro import STATS

def margin(p,q,speed,reach,players):
    # Travel to each opponent's projected interception point, using rolling friction.
    d=dist(p,q)
    if d<.05:return -1.
    dx=(q[0]-p[0])/d;dy=(q[1]-p[1])/d;err=5.
    for u in players:
        x,y=u['pos'];along=(x-p[0])*dx+(y-p[1])*dy
        if along<-.95 or along>d+2:continue
        s=min(d,max(0.,along))
        t=2*reach/speed*(1-sqrt(max(0,1-s/reach)))
        z=future(u,min(.56,.16+t*.78))
        for loc,weight in ((z,1.),(u['pos'],.91)):
            a=min(d,max(0,(loc[0]-p[0])*dx+(loc[1]-p[1])*dy))
            err=min(err,dist(loc,(p[0]+a*dx,p[1]+a*dy))/weight)
    return err

def control(o,orders,flags):
    if not flags or o['mode']!='brawlBall':return orders
    side=o['you'];f=o['field'];b=f['ball'];k=b.get('carrier')
    if not k or k[0]!=side or k not in orders:return orders
    tick=round(f['t']*5)+1
    u=f['units'][k];a=orders[k];p=u['pos'];h=u['hero']
    if u.get('controlled_by') or u.get('cocoon_hp') or u.get('realm_until',0)>tick:return orders
    locked=u.get('carl_spin_until',0)>tick or u.get('carl_hook_active')
    if not (locked and flags&1 or flags&6):return orders
    sign=1 if side=='A' else -1
    gx=31.46 if sign>0 else 1.54
    gap=sign*(gx-p[0]); aiming=a.get('aim_at') or p
    shot=(a.get('fire') or a.get('super')) and abs(gx-aiming[0])<1.3
    power=e.multi_super_uses(u)>0 if h in e.MULTI_SUPER_STOCK else u['super']>=100
    ready=(u['ammo']>=1 or h in FREE or h=='bonnie' and u.get('bonnie_form')!='human') and tick>=u['next_fire']
    st={'geometry':dict(o['geometry'],walls=f['walls'],indestructible_walls=f['indestructible_walls'],rope_fences=f.get('rope_fences',[]))}
    allies=[];foes=[]
    for j,v in f['units'].items():
        if j==k or v['hp']<=0 or v.get('cocoon_hp') or max(v.get('fly_until',0),v.get('realm_until',0))>tick:continue
        (allies if j[0]==side else foes).append(v)
    def dribble():
        goal=[gx,min(13.1,max(7.9,p[1]))]
        for y in (goal[1],10.5,8.1,12.9):
            q=[gx,y]
            if e.can_move(st,p,q,u):
                dest=q;break
        else:
            dest=move(st,o['map'],u,[gx,10.5])
        if dest:
            a.pop('target',None)
            a.update(move_to=dest,aim_at=goal,fire=False,super=False,gadget=False)
    if locked:
        if flags&1:dribble()
        return orders
    if flags&4 and (ready or power) and 0<gap<12.1:
        best=None
        for y in (min(13.86,max(7.14,p[1])),10.5,7.14,13.86,8.15,12.85,9.2,11.8):
            q=[gx,y];d=dist(p,q)
            boosted=d>7.97 or not ready
            if d>11.97 or d<.08 or boosted and not power or e.wall_entry(st,p,q,.28)<=1:continue
            comfort=margin(p,q,16 if boosted else 12.5,12 if boosted else 8,allies+foes)
            if comfort<.89:continue
            merit=min(comfort,2.7)-.14*d-.32*boosted
            if best is None or merit>best[0]:best=merit,q,boosted
        if best:
            a.pop('target',None)
            a.update(move_to=p[:],aim_at=best[1],fire=True,super=best[2],gadget=False)
            return orders
    if flags&2 and shot:
        # Keep intentional passes or emergency clears, but avoid donating midfield possession.
        cost=dist(p,aiming)
        max_roll=12 if power and a.get('super') else 8
        if cost>max_roll+.77 and gap<20.5:
            close=min((dist(p,v['pos']) for v in foes),default=99)
            if close>2.4 and u['hp']>=.35*STATS[h][0] and not any(
                sign*(v['pos'][0]-p[0])>2 and e.circle_t(p,e.advance(p,aiming,max_roll),future(v,.48),1.15)!=None for v in allies):
                dribble()
    return orders
