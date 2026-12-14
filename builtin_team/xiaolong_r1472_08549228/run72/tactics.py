"""Local responses confined to public observations. Each feature is a separate mutation."""
from math import dist, hypot, sin, cos, pi
from xiaolong_r1472_08549228.league51.micro import STATS, MANUAL
import sim2d as e
DIRS=tuple((cos(i*pi/6),sin(i*pi/6)) for i in range(12))

def future(u,t=.2):
    p=u['pos'];vx,vy=u['vel']
    if vx*vx+vy*vy>19:return p
    return [min(32.8,max(.2,p[0]+t*vx)),min(20.8,max(.2,p[1]+t*vy))]

def kick(state,team,foes,uid,u,order,sign,tick):
    p=u['pos']
    normal=u['ammo']>=1 and u['next_fire']<=tick
    boosted=u.get('super',0)>=100
    if not normal and not boosted:return
    x=31.46 if sign>0 else 1.54
    if abs(x-p[0])>12.7 and not foes:return
    obstacles=[(k,v) for k,v in team+foes if k!=uid]
    def clear(q,receiver=None):
        if e.wall_entry(state,p,q,.279)<=1:return False
        for k,v in obstacles:
            if k==receiver:continue
            lead=.2+min(.35,dist(v['pos'],p)/14)
            if e.circle_t(p,q,future(v,lead),.96)!=None or e.circle_t(p,q,v['pos'],.87)!=None:return False
        return True
    choices=[]
    if abs(x-p[0])<=11.98:
        for y in (10.5,8.4,12.6,7.2,13.8,9.35,11.65):
            q=[x,y];d=dist(p,q)
            need_super=d>7.92 or not normal
            if d>11.94 or need_super and not boosted or not clear(q):continue
            choices.append((20-d*.1-need_super,q,need_super))
    if not choices and normal:
        threat=min((dist(v['pos'],p) for _,v in foes),default=100)
        for k,v in team:
            if k==uid or v['hp']<.34*STATS[v['hero']][0]:continue
            q=future(v,.44);gain=sign*(q[0]-p[0]);d=dist(p,q)
            if gain<2.4 or d>7.8 or (threat>3.7 and abs(x-q[0])>7.8):continue
            mark=min((dist(w['pos'],q) for _,w in foes),default=100)
            if mark>2.5 and clear(q,k):choices.append((gain+.15*min(mark,6),q,False))
    if choices:
        _,q,sp=max(choices)
        order.pop('target',None)
        order.update(move_to=p[:],aim_at=q,fire=True,super=sp,gadget=False)

def avoid(st,u,a,rays,gas,level):
    p=u['pos'];h=u['hero'];r=STATS[h][1]*.2
    dest=e.advance(p,a.get('move_to') or p,r)
    close=[]
    for x,y,dx,dy,speed,left in rays:
        along=(p[0]-x)*dx+(p[1]-y)*dy
        if along<-.75 or along>min(left,.38*speed)+1.1 or abs((p[0]-x)*dy-(p[1]-y)*dx)>1.62:continue
        close.append((x,y,dx,dy,min(left,speed*.2),min(left,speed*.36)))
    if not close:return
    def loss(q):
        cost=0.
        for x,y,dx,dy,end,later in close:
            rx=q[0]-x;ry=q[1]-y
            t=rx*dx+ry*dy
            reach=max(0,min(later,t))
            d=hypot(rx-dx*reach,ry-dy*reach)
            if d<.93:
                cost+=((d<.54)*.38+(.93-d))*(1 if t<end+.18 else .33)
        return cost
    best=loss(dest)
    if best<.035:return
    for dx,dy in DIRS+((0.,0.),):
        q=[p[0]+r*dx,p[1]+r*dy]
        risk=loss(q)+dist(q,dest)*level
        if gas and min(q[0],33-q[0])<gas+.4:risk+=2.
        if risk<best and e.can_move(st,p,q,u):
            best=risk;a["move_to"]=q

def adjust(obs,orders,flags,level):
    if not flags:return orders
    side=obs['you']; f=obs['field'];tick=round(f['t']*5)+1;mode=obs['mode']
    st={'geometry':dict(obs['geometry'],walls=f['walls'],indestructible_walls=f['indestructible_walls'],rope_fences=f.get('rope_fences',[]))}
    team=[];foes=[]
    for k,u in f['units'].items():
        if u['hp']<=0 or u.get('cocoon_hp') or max(u.get('realm_until',0),u.get('fly_until',0))>tick:continue
        if k[0]==side:team.append((k,u))
        elif u.get('spawn_protection_until',0)<=tick:foes.append((k,u))
    rays=[]
    if flags&1:
        for x,y,owner,dx,dy,speed,left in f['bullets']:
            if owner!=side and speed>0 and left>0 and dx*dx+dy*dy>.85:rays.append((x,y,dx,dy,speed,left))
    gas=f.get('knockout',{}).get('gas',0)
    ball=f.get('ball',{});carrier=ball.get('carrier');sign=1 if side=='A' else -1
    for k,u in team:
        if k not in orders or u.get('controlled_by'):continue
        a=orders[k];p=u['pos'];h=u['hero'];hp,spd,reach,dmg,ps,_=STATS[h]
        ratio=u['hp']/max(hp,1)
        if k==carrier:
            if flags&8:kick(st,team,foes,k,u,a,sign,tick)
            continue
        gap,j,v=min(((dist(p,w['pos']),i,w) for i,w in foes),default=(100,None,None))
        ready=u['ammo']>=1 and u['next_fire']<=tick and not u.get('pending_shot')
        special=a.get('super') or a.get('gadget') or h in MANUAL
        urgent=mode=='gemGrab' and u.get('gems',0) and (f['gems'].get('leader')==side or ratio<.45)
        if flags&8 and mode=='heist':
            safe=f['safes'][e.other(side)]; q=safe['pos'];d=dist(p,q)
            if safe['shield_until']<=tick and d<reach-.12 and e.line_of_fire(st,p,q,h):
                if ready and not special:
                    a.pop('target',None);a.update(aim_at=q[:],fire=True)
                if d>2 and h in ('bull','darryl','griff','leon','shelly') and e.can_move(st,p,q,u):a['move_to']=q[:]
                continue
        if flags&8 and mode=='hotZone':
            z=min(st['geometry']['sites'],key=lambda x:dist(p,x))
            if dist(p,z)<3.65 and ratio>.24 and e.can_move(st,p,z,u):
                dest=e.advance(p,a.get('move_to') or p,spd*.2)
                if dist(dest,z)>2.64:a['move_to']=list(z)
        if v and .6<gap<11 and flags&2 and not urgent and not special:
            # A reload step behind cover should still permit re-engagement.
            threat=STATS[v['hero']][2]
            if reach>6.35 and gap<reach+1.0 and h not in ('shelly','darryl','leon','griff'):
                goal=a.get('move_to') or p
                if mode!='hotZone' or min(dist(p,z) for z in st['geometry']['sites'])>3.7:
                    if mode!='brawlBall' or gap>2.6 and dist(ball['pos'],p)>3:
                        shot=ready and ratio>.38
                        pull=gap<min(reach-.65,threat+1.05) or not shot
                        if pull and e.line_of_fire(st,v['pos'],p,v['hero']):
                            q=future(v);r=spd*.2
                            best=-1e6
                            for dx,dy in DIRS[::2]:
                                b=[p[0]+dx*r,p[1]+dy*r]
                                d=dist(b,q)
                                score=min(d,reach-.24 if shot else reach+1.5)-.28*dist(b,goal)
                                if gas and min(b[0],33-b[0])<gas+.5:continue
                                if not e.can_move(st,p,b,u):continue
                                if not e.line_of_fire(st,q,b,v['hero']):score+=1.6 if not shot else -.65
                                if score>best:best=score;a['move_to']=b
        if flags&4 and v and ready and not special and not urgent and gap<reach+.85:
            # Target tracks after the simultaneous movement step. Lead only on long flights.
            choices=[]
            for tid,t in foes:
                q=t['pos'];d=dist(p,q)
                if d>reach+.8:continue
                vt=future(t,.2)
                if dist(p,vt)>reach+.23 or not e.line_of_fire(st,p,vt,h):continue
                finish=1.8*(t['hp']<=dmg)+.7*(t['hp']<=2*dmg)
                score=finish+2*(tid==carrier)+.48*t.get('gems',0)-.15*d-.00013*t['hp']
                choices.append((score,tid,d,t))
            if choices:
                _,tid,d,t=max(choices)
                a.pop('aim_at',None);a.update(target=tid,fire=True)
                if d>4.2 and ps>0:
                    q=future(t,min(.71,.18+d/ps*(1-level)))
                    if dist(p,q)<reach and e.line_of_fire(st,p,q,h) and e.can_move(st,t['pos'],q,t):
                        a.pop('target',None);a['aim_at']=q
        if rays and gap>1.8 and not a.get('super'):avoid(st,u,a,rays,gas,level)
    return orders
