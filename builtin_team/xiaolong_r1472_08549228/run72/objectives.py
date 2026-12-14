"""Team-level alternatives tested against the incumbent movement policy."""
import math
from math import dist
import sim2d as e
from xiaolong_r1472_08549228.league51.recovery import gradient
from xiaolong_r1472_08549228.league51.micro import STATS
from xiaolong_r1472_08549228.run72.tactics import future
FREE={'carl','bea','hank','charlie','angelo','lumi','najia'}

def move(st,mid,u,dest,foes=(),risk=0):
    p=u['pos']
    if dist(p,dest)<.4:return list(dest)
    if e.can_move(st,p,dest,u) and (not risk or not foes):return list(dest)
    field=gradient(mid,*dest)
    opts=[]
    for i in range(int(p[0])-3,int(p[0])+4):
        for j in range(int(p[1])-3,int(p[1])+4):
            if (i,j) not in field:continue
            q=[i+.5,j+.5];d=dist(q,p)
            if d<.12 or d>3.7:continue
            cost=.10*field[i,j]+.33*d
            if risk:
                cost+=risk*sum(max(0,3.7-dist(v['pos'],q)) for k,v in foes)
            opts.append((cost,q))
    for _,q in sorted(opts)[:13]:
        if e.can_move(st,p,q,u):return q
    return None

def protect(o,a,st,team,foes,mask):
    f=o['field'];side=o['you'];s=f['score'];star=f['bounty']['blue_star']
    margin=s[side]-s[e.other(side)]
    ahead=margin>0 or margin==0 and star.get('holder')==side
    if not ahead:return
    sign=1 if side=='A' else -1
    for k,u in team:
        p=u['pos'];h=u['hero'];hp=u['hp']/STATS[h][0]
        if a[k].get('super') or u.get('controlled_by'):continue
        value=u.get('bounty',2)
        d=min((dist(p,v['pos']) for _,v in foes),default=50)
        if d<2.7 and STATS[h][2]<5.4 and hp>.5:continue
        if mask&1 and value>=4 and (hp<.59 or u['ammo']<1):
            escorts=[w for j,w in team if j!=k and w['hp']>.42*STATS[w['hero']][0]
                      and -.5<(p[0]-w['pos'][0])*sign<7 and dist(p,w['pos'])<8]
            if escorts:
                ally=min(escorts,key=lambda w:dist(p,w['pos']))
                q=[min(32.5,max(.5,ally['pos'][0]-1.25*sign)),ally['pos'][1]]
                if e.can_move(st,p,q,u):a[k]['move_to']=q
        if mask&2 and f['t']>=109 and (margin<=value or value>=4):
            q=[2.5 if side=='A' else 30.5,(7.5,10.5,13.5)[int(k[1])%3]]
            dest=move(st,o['map'],u,q)
            if dest:a[k]['move_to']=dest

def strike(st,team,foes,carrier,a,sign,tick):
    u=dict(team)[carrier];p=u['pos'];h=u['hero']
    free=h in FREE or h=='bonnie' and u.get('bonnie_form')!='human'
    ready=(free or u['ammo']>=1) and u['next_fire']<=tick
    power=u['super']>=100
    reach=12 if power else 8
    goal=31.45 if sign>0 else 1.55
    if not (ready or power) or abs(goal-p[0])>reach+.65:return False
    blockers=[v for k,v in team+foes if k!=carrier]
    stop=p[:]
    step=e.advance(p,a.get('move_to') or p,STATS[h][1]*.2)
    origins=[stop]
    if step!=stop and e.can_move(st,p,step,u):origins.append(step)
    for start in origins:
        for y in (min(13.78,max(7.22,p[1])),10.5,7.18,13.82,8.0,13.,9.2,11.8):
            q=[goal,y];d=dist(start,q)
            if d>reach-.05 or d<.07 or e.wall_entry(st,start,q,.28)<=1:continue
            use=d>7.92 or not ready
            if use and not power:continue
            if any(e.circle_t(start,q,future(v,.2+min(.45,dist(start,v['pos'])/14)),.90)!=None for v in blockers):continue
            a.pop('target',None)
            a.update(aim_at=q,move_to=start,fire=True,super=use,gadget=False)
            return True
    return False

def football(o,a,st,team,foes,mask):
    f=o['field'];b=f['ball'];side=o['you'];sign=1 if side=='A' else -1
    carrier=b.get('carrier');pos=b['pos'];kicking=carrier and carrier[0]==side
    if kicking:
        if carrier not in dict(team) or not mask&1:return
        player=dict(team)[carrier];order=a[carrier]
        if strike(st,team,foes,carrier,order,sign,round(f['t']*5)+1):return
        if order.get('fire') or order.get('super'):return
        target=[31.5 if sign==1 else 1.5,10.5]
        dest=move(st,o['map'],player,target,foes,.66)
        if dest:order['move_to']=dest
        return
    if not mask&2 or not team:return
    # Move one player toward the earliest catch, another onto the direct shooting line.
    own=1.6 if side=='A' else 31.4
    attack=abs(pos[0]-own)
    if attack>15:return
    danger=carrier is not None
    if danger:
        goal=[own,min(13.55,max(7.45,pos[1]))]
        aim=e.advance(pos,goal,min(1.75,attack*.5))
    else:
        vx,vy=b['vec']
        aim=[max(.5,min(32.5,pos[0]+.18*vx)),max(.5,min(20.5,pos[1]+.18*vy))]
    candidates=sorted((dist(t['pos'],aim)/STATS[t['hero']][1],k,t) for k,t in team if not a[k].get('super'))
    if not candidates:return
    d,k,u=candidates[0]
    if d<3.35 and e.can_move(st,u['pos'],aim,u):a[k]['move_to']=aim
    if danger and len(candidates)>1 and attack<11.5:
        line=e.advance(goal,pos,min(3,attack*.5))
        _,k,u=min(candidates[1:],key=lambda r:dist(r[2]['pos'],line))
        if dist(u['pos'],line)<6 and e.can_move(st,u['pos'],line,u):a[k]['move_to']=line

def adjust(o,a,mask=3):
    if not mask:return a
    f=o['field'];side=o['you'];tick=round(f['t']*5)+1
    st={'geometry':dict(o['geometry'],walls=f['walls'],indestructible_walls=f['indestructible_walls'],rope_fences=f.get('rope_fences',[]))}
    team=[];foes=[]
    for k,u in f['units'].items():
        if u['hp']<=0 or u.get('cocoon_hp') or max(u.get('fly_until',0),u.get('realm_until',0))>tick:continue
        if k[0]!=side:foes.append((k,u))
        elif k in a:team.append((k,u))
    if o['mode']=='bounty':protect(o,a,st,team,foes,mask)
    elif o['mode']=='brawlBall':football(o,a,st,team,foes,mask)
    else:rotations(o,a,st,team,foes,mask)
    return a

def rotations(o,a,st,team,foes,mask):
    f=o['field'];side=o['you'];mode=o['mode'];tick=round(f['t']*5)+1
    if not team:return
    if mode=='hotZone':
        # Additional bodies do not increase capture rate. Assign distinct anchors
        # to unfinished circles. Release a captain immediately upon completion.
        sites=st['geometry']['sites'];pool=dict(team)
        open_sites=[(i,z) for i,z in enumerate(sites) if f['hotzone'][side][i]<100]
        open_sites.sort(key=lambda pair:f['hotzone'][side][pair[0]])
        for i,z in open_sites:
            if not pool:break
            k=min(pool,key=lambda k:dist(pool[k]['pos'],z)/STATS[pool[k]['hero']][1]+.6*(pool[k]['hp']<.33*STATS[pool[k]['hero']][0]))
            u=pool.pop(k);p=u['pos'];d=dist(p,z)
            if a[k].get('super') or u.get('controlled_by'):continue
            if u['hp']<.25*STATS[u['hero']][0] and f['hotzone'][side][i]<93:continue
            if d<=e.HOTZONE_RADIUS:
                if dist(e.advance(p,a[k].get('move_to') or p,STATS[u['hero']][1]*.2),z)>e.HOTZONE_RADIUS-.03:
                    a[k]['move_to']=list(z)
            elif d<=6.5 or mask&2:
                dest=move(st,o['map'],u,z)
                if dest:a[k]['move_to']=dest
    if mode=='gemGrab':
        g=f['gems']
        if g['leader']==side:
            carrier=max(team,key=lambda kv:kv[1].get('gems',0))
            for k,u in team:
                if not u.get('gems') or not mask&2 and k!=carrier[0]:continue
                q=[2.5 if side=='A' else 30.5,(8.5,10.5,12.5)[int(k[1])]]
                dest=move(st,o['map'],u,q,foes,1.1)
                if dest:a[k]['move_to']=dest
        elif not g['leader'] and g['ground']:
            for x,y,count in sorted(g['ground'],key=lambda v:-v[2])[:2]:
                candidates=[(dist(u['pos'],(x,y)),k,u) for k,u in team if u['hp']>.45*STATS[u['hero']][0]]
                if not candidates:break
                d,k,u=min(candidates)
                if d<3.2 and e.can_move(st,u['pos'],[x,y],u):a[k]['move_to']=[x,y]
    if mode=='knockout':
        gas=f['knockout']['gas']
        for k,u in team:
            p=u['pos'];near=min(p[0],33-p[0])
            if not gas or near>gas+(1.35 if mask&2 else .64):continue
            q=[16.5,min(18.5,max(2.5,int(p[1]/4)*4+2.5))]
            dest=move(st,o['map'],u,q)
            if dest and min(dest[0],33-dest[0])>=near-.07:a[k]['move_to']=dest
    if mode=='heist':
        own=f['safes'][side]['pos'];att=f['safes'][e.other(side)]
        if mask&2 and att['shield_until']>tick:
            for k,u in team:
                if not a[k].get('fire') or a[k].get('super') or a[k].get('target'):continue
                q=a[k].get('aim_at')
                if q and dist(q,att['pos'])<.6:
                    flight=dist(u['pos'],q)/max(1,STATS[u['hero']][4])
                    if tick+int(flight*5)<att['shield_until']:a[k]['fire']=False
        if mask&1 and foes:
            d,j,v=min((dist(t['pos'],own),k,t) for k,t in foes)
            if d>7.8:return
            k,u=min(team,key=lambda pair:dist(pair[1]['pos'],v['pos']))
            if dist(u['pos'],own)>11 or u['hp']<.32*STATS[u['hero']][0]:return
            if dist(u['pos'],v['pos'])>STATS[u['hero']][2]*.7 and e.can_move(st,u['pos'],v['pos'],u):
                a[k]['move_to']=v['pos'][:]
