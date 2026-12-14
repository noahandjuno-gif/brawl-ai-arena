"""Second generation. Test movement decisions against the first release."""
from math import dist,hypot
from xiaolong_r1472_08549228.league51 import policy
from xiaolong_r1472_08549228.league51.micro import STATS,MANUAL,DIRS,clamp
from xiaolong_r1472_08549228.league51.space import routed
import sim2d as e

def adjust(o,variant):
    if not variant:return policy.act(o)
    f=o['field'];side=o["you"];en=e.other(side);mode=o['mode']
    if variant<0:return routed(o,policy.deployment["masks"][mode],-variant)
    out=policy.act(o); tick=round(f['t']*5)+1
    st={'geometry':dict(o['geometry'],walls=f["walls"],indestructible_walls=f["indestructible_walls"])}
    team=[(k,u) for k,u in f["units"].items() if u['hp']>0 and k[0]==side]
    foes=[(k,u) for k,u in f["units"].items() if u['hp']>0 and k[0]==en and not u.get("cocoon_hp") and u.get("fly_until",0)<=tick and u.get("realm_until",0)<=tick and u.get("spawn_protection_until",0)<=tick]
    sign=1 if side=='A' else -1
    ball=f.get("ball",{})
    for k,u in team:
        if k not in out or k==ball.get("carrier") or u.get('realm_until',0)>tick or u.get('cocoon_hp'):continue
        a=out[k];p=u["pos"];h=u["hero"];hp,speed,reach,dmg,ps,cd=STATS[h]
        health=u["hp"]/hp
        d,j,v=min(((dist(p,v["pos"]),j,v) for j,v in foes),default=(50,None,None))
        if variant&1 and 3<d<11 and health>.45:
            # Strafe perpendicular to the predicted incoming attack, stepping
            # back when caught below our preferred shooting range.
            if reach>=6.5 and h not in ('bull','darryl','shelly') and d<reach+.9 and e.line_of_fire(st,p,v["pos"],h):
                q=v['pos'];dx=(p[0]-q[0])/d;dy=(p[1]-q[1])/d
                away=max(-1,min(1,reach*.84-d))
                phase=1 if (tick//4+int(k[-1]))%2 else -1
                for turn in (phase,-phase):
                    z=[p[0]+.8*(away*dx+turn*dy),p[1]+.8*(away*dy-turn*dx)]
                    if e.can_move(st,p,z,h):
                        a["move_to"]=z;break
        if variant&2 and d<10.5 and not a.get("super") and not a.get("gadget") and h not in MANUAL and u["ammo"]>=1 and u['next_fire']<=tick:
            choices=[]
            for tid,t in foes:
                q=t['pos'];gap=dist(p,q)
                if gap>reach+.55:continue
                vx,vy=t['vel']
                lead=min(.58,.9*gap/max(2,ps)) if hypot(vx,vy)<4 else 0
                z=clamp(q[0]+vx*lead,q[1]+vy*lead)
                if dist(p,z)>reach+.18 or not e.line_of_fire(st,p,z,h):continue
                focus=sum(dist(m['pos'],z)<STATS[m['hero']][2]+1 for _,m in team)
                value=1.2*focus+2*int(t['hp']<=dmg)-gap*.15-t['hp']/5400
                choices.append((value,z))
            if choices:
                a.pop("target",None)
                a.update(fire=True,aim_at=max(choices)[1])
        if variant&4 and d<12 and (health<.5 or (u['ammo']<1 and reach>=6)) and not a.get("super"):
            # Recover on the safe side of a wall with a route back to a teammate.
            gas=f.get("knockout",{}).get("gas",0.)
            best=-100.
            for dx,dy in DIRS:
                q=[p[0]+dx*.8,p[1]+dy*.8]
                if not gas+.5<q[0]<32.5-gas or not e.can_move(st,p,q,h):continue
                value=min(dist(q,t["pos"])+2.5*(e.wall_entry(st,q,t["pos"])<=1 and not e.primary_reaches_over_wall(t['hero'])) for _,t in foes)
                value-=.15*min((dist(q,w["pos"]) for n,w in team if n!=k),default=0)
                if value>best:best=value;a["move_to"]=q
            if health<.47 and d>=4 and v["hp"]>dmg and h not in MANUAL:a["fire"]=False
        if variant&8 and d>3.5 and len(team)>1:
            # Pair up with the nearest advancing teammate before taking contact.
            others=[t for name,t in team if name!=k]
            q=min(others,key=lambda t:dist(p,t['pos']))['pos']
            if dist(p,q)>3.3 and (q[0]-p[0])*sign>-1 and e.can_move(st,p,q,h):a["move_to"]=q[:]
        if variant&16 and d<11 and health>.48 and u['ammo'] and v and not u.get("gems"):
            q=v["pos"]
            if reach<=6.2 or h in ("griff","shelly","leon","darryl"):
                if d>1.3 and e.can_move(st,p,q,h):a["move_to"]=q[:]
        if variant&32 and d>2:
            # Choose a legal one-tick escape minimizing the swept collision
            # count; rays are limited by their actual remaining travel.
            lines=[]
            for x,y,owner,dx,dy,sp,left in f["bullets"]:
                if owner==side or sp<=0:continue
                ahead=(p[0]-x)*dx+(p[1]-y)*dy
                if -.25<ahead<min(sp*.47,left)+.8 and abs((p[0]-x)*dy-(p[1]-y)*dx)<1.5:
                    lines.append((x,y,dx,dy,min(sp*.35,left)))
            if lines:
                desired=e.advance(p,a.get("move_to",p),speed*.2)
                def risk(q):
                    value=dist(q,desired)*.2
                    for x,y,dx,dy,length in lines:
                        along=min(length,max(0,(q[0]-x)*dx+(q[1]-y)*dy))
                        value+=max(0,.86-hypot(q[0]-x-dx*along,q[1]-y-dy*along))*2
                    return value
                best=risk(desired)
                if best>.12:
                    for dx,dy in DIRS:
                        q=[p[0]+dx*speed*.2,p[1]+dy*speed*.2]
                        cost=risk(q)
                        if cost<best and e.can_move(st,p,q,h):
                            best=cost;a["move_to"]=q
    return out
