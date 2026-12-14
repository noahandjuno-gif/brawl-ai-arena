"""One-step receding-horizon control using public positions, ammunition and visible projectiles."""
import math
from xiaolong_r1472_08549228.navigation import contains,intersects,point
from xiaolong_r1472_08549228.coach import STAT,MECH
import sim2d as e
D=math.dist
def intercept(ar,u,v,reach,pspeed):
    p=u["pos"];q=v["pos"];vx,vy=v["vel"]
    dx,dy=q[0]-p[0],q[1]-p[1]
    a=vx*vx+vy*vy-pspeed*pspeed
    b=2*(dx*vx+dy*vy)
    c=dx*dx+dy*dy
    disc=b*b-4*a*c
    tm=math.sqrt(c)/max(3,pspeed)
    if disc>=0 and abs(a)>.01:
        roots=[k for k in ((-b-math.sqrt(disc))/(2*a),(-b+math.sqrt(disc))/(2*a)) if k>0]
        if roots:tm=min(roots)
    wind=e.hero_windup(u["hero"],u["hp"],u["max_hp"] if "max_hp" in u else STAT[u["hero"]][0])[0]
    tm=min(1.2,tm+wind*e.DT)*ar.tune["predict"]
    ex,ey=q[0]+vx*tm,q[1]+vy*tm
    return point((ex,ey))
def goal(ar,uid,u,base,role):
    p=u["pos"];seat=int(uid[1]);sg=ar.sign
    if ar.mode=="gemGrab" and role=="mine":
        mx,my=ar.geo["mine"];g=ar.f["gems"]
        spot=(mx+(0 if not g["spawned"] else -.72 if g["spawned"]%2 else .72),my)
        runner=min(ar.ours,key=lambda k:D(ar.ours[k]["pos"],spot)/max(1,STAT[ar.ours[k]["hero"]][1])-.55*(k==ar.core))
        if uid==runner:return spot,"mine"
        return (mx+sg*2.5,my+(2.2 if seat%2 else -2.2)),"screen"
    if ar.mode=="brawlBall" and ar.f["ball"]["carrier"] in ar.enemies:
        b=ar.f["ball"];r=ar.enemies[b["carrier"]];q=r["pos"]
        if role=="ball":
            return point((q[0]+.45*r["vel"][0]-.8*sg,q[1]+.45*r["vel"][1])),role
        return point((q[0]-.42*(q[0]-ar.home[0]),q[1]+.42*(10.5-q[1])+(seat-1)*1.15)),role
    if ar.mode=="knockout" and role=="survive" and ar.ours:
        mates=[v for k,v in ar.ours.items() if k!=uid]
        if mates:
            flank=min(mates,key=lambda v:D(p,v["pos"]))
            if D(p,flank["pos"])>6 and ar.enemies:
                return flank["pos"],"screen"
    return base,role
def steer(ar,uid,u,nav,way,role,site):
    p=u["pos"];t=ar.tune;mob=STAT[u["hero"]][1];tick=ar.tick
    if u.get("airborne") or u.get("kit_attached") or u.get("chuck_rail"):return way
    vx,vy=way[0]-p[0],way[1]-p[1];dd=math.hypot(vx,vy)
    dx,dy=(vx/dd,vy/dd) if dd>.04 else (0.,0.)
    shots=[]
    for bx,by,_,ax,ay,spd,left in ar.bullets:
        ox,oy=p[0]-bx,p[1]-by
        along=ox*ax+oy*ay
        if -1<along<min(left+1,spd*.86+1) and abs(ox*ay-oy*ax)<2.9:
            shots.append((ox,oy,ax*spd,ay*spd,min(.85,(left+.35)/max(1,spd))))
    threats=[]
    for enemy in ar.enemies.values():
        if e.in_realm(enemy,tick+1)!=e.in_realm(u,tick+1):continue
        q=enemy["pos"];sep=D(p,q);h=enemy["hero"];radius=STAT[h][2]
        if sep>radius+4 or sep<.05:continue
        if "over_wall" not in MECH[h] and intersects(p,q,nav.solid):continue
        weight=(.26+min(1.,enemy["ammo"]*.5))*(1.+.3*(enemy["super"]>=100))
        threats.append((q[0],q[1],(p[0]-q[0])/sep,(p[1]-q[1])/sep,sep,radius,weight))
    if not shots and not threats:return way
    horizon=.54; travel=mob*horizon
    can_kite=role not in ("carry","ball","collect","chase") and STAT[u["hero"]][2]>4
    best=-1e20;dst=way
    phase=1 if (tick//7+int(uid[1]))%2 else -1
    dirs=[(dx,dy),(.707*(dx-dy),.707*(dy+dx)),(.707*(dx+dy),.707*(dy-dx))]
    if threats:
        _,_,awayx,awayy,*_=min(threats,key=lambda x:x[4])
        dirs.extend([(awayx,awayy),(-awayy*phase,awayx*phase),(awayy*phase,-awayx*phase),(-awayx,-awayy)])
    if shots or dd<.04:dirs.extend(((1.,0.),(-1.,0.),(0.,1.),(0.,-1.)))
    dirs.append((0.,0.))
    for n,(ax,ay) in enumerate(dirs):
        q=point((p[0]+travel*ax,p[1]+travel*ay))
        if intersects(p,q,nav.walk):continue
        gain=(dx*ax+dy*ay)*min(1.,dd/.7)
        cost=0.
        for ox,oy,sx,sy,ttl in shots:
            rx,ry=sx-ax*mob,sy-ay*mob
            close=max(0.,min(ttl,(ox*rx+oy*ry)/max(.01,rx*rx+ry*ry)))
            gap=math.hypot(ox-close*rx,oy-close*ry)
            cost+=max(0.,1.-gap)*(2.5-close)
        evade=0.
        for ex,ey,fx,fy,sep,radius,weight in threats:
            lateral=abs(ax*fy-ay*fx)
            exposure=max(0.,min(1.,radius+1.-sep))
            evade+=t["strafe"]*lateral*exposure*weight
            if can_kite:
                ideal=min(STAT[u["hero"]][2]*.87,radius+1.6)
                evade+=t["kite"]*weight*(max(0.,ideal-sep)-max(0.,ideal-D(q,(ex,ey))))
        objective=1. if role not in ("carry","collect","zone","ball","siege") else 1.55
        value=gain*objective+evade-t["evade"]*cost
        if dd<.15:value-=.38*math.hypot(ax,ay)
        if site and D(p,site)<2.8 and D(q,site)>2.72:value-=1.65
        if ar.mode=="knockout":
            gas=ar.f["knockout"]["gas"]
            if gas and min(q[0],33-q[0],q[1],21-q[1])<gas+.4:value-=3
        if n==0:value+=.16
        if value>best:best,dst=value,(way if n==0 else q)
    return dst
