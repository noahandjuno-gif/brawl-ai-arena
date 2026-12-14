"""Linear action-value policy over legal positions, trained by paired full-game selection."""
import math
from xiaolong_r1472_08549228.navigation import contains,intersects,point
from xiaolong_r1472_08549228.coach import STAT,MECH
from xiaolong_r1472_08549228.evolution72_20261210.playbook import hp
D=math.dist
ANGLES=[(math.cos(i*math.pi/4),math.sin(i*math.pi/4)) for i in range(8)]
def move(ar,uid,u,nav,way,weights,healing):
    p=u["pos"];h=u["hero"];reach=STAT[h][2];tick=ar.tick
    foes=[v for v in ar.enemies.values() if e_realm(v,tick+1)==e_realm(u,tick+1)
          and D(p,v["pos"])<13 and not v.get("controlled_by")]
    if not foes:return way
    friends=[v for k,v in ar.ours.items() if k!=uid]
    hp0=hp(u);stride=STAT[h][1]*.5;role=ar.mode;distway=D(p,way)
    direction=((way[0]-p[0])/max(.01,distway),(way[1]-p[1])/max(.01,distway))
    objective=ar.zone_assignment.get(uid)
    if role=="brawlBall":objective=ar.f["ball"]["pos"] if ar.ball_chaser==uid and not ar.f["ball"]["carrier"] else None
    if role=="gemGrab" and ar.f["gems"]["leader"] is None:
        objective=ar.geo["mine"] if not ar.f["gems"]["ground"] else min(ar.f["gems"]["ground"],key=lambda v:D(v[:2],p))[:2]
    if role=="heist":objective=ar.f["safes"][ar.other]["pos"]
    if role=="bounty" and not ar.f["bounty"]["blue_star"]["holder"]:objective=ar.f["bounty"]["blue_star"]["pos"]
    if ar.f.get("ball",{}).get("carrier")==uid or ar.f.get("gems",{}).get("leader")==ar.side:return way
    ready=min(1.,.2+.45*u["ammo"])*(.25 if healing else 1)
    focus=[]
    for v in foes:
        vr=STAT[v["hero"]][2]
        pals=sum(D(a["pos"],v["pos"])<STAT[a["hero"]][2]+1 for a in friends)
        threat=(.35+.55*min(2,v["ammo"]))*max(.35,min(1.5,STAT[v["hero"]][3]/1900))
        focus.append((v["pos"],vr,threat,"over_wall" in MECH[v["hero"]],.4+1.1*(1-hp(v))+.3*pals+.12*min(6,v.get("gems",0))))
    dx,dy=direction
    candidates=[(way,point((p[0]+dx*min(distway,stride),p[1]+dy*min(distway,stride)))),(p,p)]
    for x,y in ANGLES:
        q=point((p[0]+stride*x,p[1]+stride*y))
        if not intersects(p,q,nav.walk):candidates.append((q,q))
    best=-math.inf;dest=way;lob="over_wall" in MECH[h]
    for i,(cmd,q) in enumerate(candidates):
        cost=0.;pressure=0.;melee=0.
        for pos,vr,power,elob,priority in focus:
            d=D(q,pos);clear=not intersects(q,pos,nav.solid)
            incoming=max(0,min(3.5,vr+1.1-d))*power*(1 if clear or elob else .13)
            cost+=incoming
            scale=max(0,min(2.6,reach+.6-d))
            if reach<5.2 or "close_range_scale" in MECH[h]:scale+=max(0,3.4-d)
            if clear or lob:pressure=max(pressure,scale*priority)
            if vr<5.5 and reach>vr+1.:melee+=max(0,vr+2.5-d)
        separation=min((D(q,a["pos"]) for a in friends),default=3.5)
        cohesion=max(0,separation-4.5)+max(0,1.55-separation)*1.4
        ob=D(p,objective)-D(q,objective) if objective else 0
        if role=="hotZone" and objective:ob=2.*(D(q,objective)<=2.72)+max(0,D(p,objective)-2.65)-max(0,D(q,objective)-2.65)
        cover=contains(q,ar.brush)
        objective_weight=0 if healing else weights[4]
        score=(weights[0]*(distway-D(q,way))-weights[1]*cost*(1+.85*(1-hp0)+.75*healing)
               +weights[2]*ready*pressure-weights[3]*cohesion+objective_weight*ob
               +weights[5]*cover-weights[6]*melee+.14*(i==0))
        if role=="knockout":
            gas=ar.f["knockout"]["gas"]
            if gas and min(q[0],33-q[0],q[1],21-q[1])<gas+.5:score-=4.
        if score>best:best=score;dest=cmd
    return dest
from sim2d import in_realm as e_realm
