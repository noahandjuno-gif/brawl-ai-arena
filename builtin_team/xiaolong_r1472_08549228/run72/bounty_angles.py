"""Local sight-line changes, focus fire and short evasion. No memory across matches."""
from math import dist
import sim2d as e
from xiaolong_r1472_08549228.run72.tactics import avoid,DIRS,future
from xiaolong_r1472_08549228.league51.micro import STATS,MANUAL

def retreat(st,u,a,enemies,tick,margin):
    h=u['hero'];p=u['pos']
    hp,spd,reach,dmg,_,_=STATS[h]
    health=u['hp']/hp
    delay=tick-u.get('last_combat_tick',tick)
    limit=.41+.11*(u.get('bounty',2)>=4)+.10*(margin>=1)
    if health>limit and not (delay>=9 and health<.76):return
    if any(dist(p,v['pos'])<reach and v['hp']<=.9*dmg and e.line_of_fire(st,p,v['pos'],h)
           for _,v in enemies) and u['ammo']>=1 and u['next_fire']<=tick:return
    close=[(v['hero'],future(v),STATS[v['hero']][2]) for _,v in enemies if dist(p,v['pos'])<=12.]
    gap=min((dist(p,q) for _,q,_ in close),default=99)
    if gap<2.25 and reach<=4.5:return
    if gap>4.25 and h not in MANUAL:a['fire']=False
    if not close:return
    r=.2*spd
    original=e.advance(p,a.get('move_to') or p,r)
    def score(q):
        value=-.24*dist(q,original)
        for foe,z,range_ in close:
            d=dist(q,z)
            value+=min(d,range_+2.2)*.38-max(0,3.1-d)
            if d<range_+1.15 and e.line_of_fire(st,z,q,foe):value-=1.55
        return value+.36*e.inside_cover(st,q)
    best=score(original) if e.can_move(st,p,original,u) else -100
    for dx,dy in DIRS[::2]+((0.,0.),):
        q=[p[0]+dx*r,p[1]+dy*r]
        if not e.can_move(st,p,q,u):continue
        cost=score(q)
        if cost>best+.025:best=cost;a['move_to']=q

def focus(st,k,u,a,foes,mates,tick,needed):
    h=u['hero']
    if h in MANUAL or u['ammo']<1 or u['next_fire']>tick or u.get('pending_shot'):return
    hp,spd,reach,dmg,ps,_=STATS[h]
    p=e.advance(u['pos'],a.get('move_to') or u['pos'],spd*.2)
    targets=[]
    for tid,v in foes:
        if v.get('spawn_protection_until',0)>tick:continue
        z=future(v)
        d=dist(p,z)
        if d>reach+.08 or not e.line_of_fire(st,p,z,h):continue
        stars=v.get('bounty',2)
        support=sum(1 for j,w in mates if j!=k and w['ammo']>=1 and
                    dist(w['pos'],z)<STATS[w['hero']][2]+.25 and e.line_of_fire(st,w['pos'],z,w['hero']))
        value=2.1*support+.66*stars+1.8*(stars>=needed)-.16*d
        value+=3.3*(v['hp']<=dmg)+1.2*(v['hp']<=dmg*2)-v['hp']/3700
        targets.append((value,tid,v,d))
    if not targets:return
    _,tid,v,d=max(targets)
    a.pop('aim_at',None)
    a.update(fire=True,target=tid)
    if d>4.25 and ps>0 and v['hp']>dmg:
        q=future(v,min(.65,.14+.75*d/ps))
        if e.can_move(st,v['pos'],q,v) and dist(p,q)<reach and e.line_of_fire(st,p,q,h):
            a.pop('target',None);a['aim_at']=q

def adjust(o,orders,flags):
    if o['mode']!='bounty' or not flags:return orders
    side=o['you'];f=o['field'];tick=round(f['t']*5)+1
    st={'geometry':dict(o['geometry'],walls=f['walls'],indestructible_walls=f['indestructible_walls'],rope_fences=f.get('rope_fences',[]))}
    mates=[];foes=[]
    for k,u in f['units'].items():
        if u['hp']<=0 or u.get('cocoon_hp') or max(u.get('fly_until',0),u.get('realm_until',0))>tick:continue
        if k[0]!=side:foes.append((k,u))
        elif k in orders and not u.get('controlled_by') and not u.get('kit_latched'):mates.append((k,u))
    if flags&2:
        rays=[(x,y,dx,dy,v,left) for x,y,s,dx,dy,v,left in f['bullets']
              if s!=side and v>0 and left>0 and dx*dx+dy*dy>.85]
    for k,u in mates:
        a=orders[k]
        if a.get('super') or a.get('gadget'):continue
        if flags&4:focus(st,k,u,a,foes,mates,tick,20-f['score'][side])
        if flags&1:retreat(st,u,a,foes,tick,f['score'][side]-f['score'][e.other(side)])
        if flags&2 and rays:avoid(st,u,a,rays,0,.065)
    return orders

class Angle:
    def __init__(self,base,flags):
        self.base=base;self.flags=flags
    def act(self,o):
        return adjust(o,self.base.act(o),self.flags)
