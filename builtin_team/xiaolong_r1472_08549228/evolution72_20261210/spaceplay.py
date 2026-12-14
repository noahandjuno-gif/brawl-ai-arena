"""Select a reachable staging point and check its firing lane against current visible geometry."""
import base64,json,math,zlib
from pathlib import Path
from functools import lru_cache
from xiaolong_r1472_08549228.coach import STAT,MECH
from xiaolong_r1472_08549228.navigation import CENTRES,intersects,contains,point
from xiaolong_r1472_08549228.evolution72_20261210.playbook import hp
import sim2d as e
ROOT=Path(__file__).resolve().parent
D=math.dist
@lru_cache(maxsize=1)
def resource():return json.loads((ROOT/"spatial_atlas.json").read_text())
@lru_cache(maxsize=1)
def gpu_points():return json.loads((ROOT/"gpu_spaces.json").read_text())["maps"]
@lru_cache(maxsize=48)
def grid(mid,water):
    board=resource()[mid];z=board.get("swim",board["walk"]) if water else board["walk"]
    return z["landmarks"],zlib.decompress(base64.b64decode(z["graph"]))
def tile(q):return min(32,max(0,int(q[0])))*21+min(20,max(0,int(q[1])))
def task(ar,uid,u):
    f=ar.f;sg=ar.sign;p=u["pos"];mode=ar.mode;seat=int(uid[1])
    if mode=="gemGrab":
        g=f["gems"]
        if g["leader"]==ar.side:
            core=ar.ours[ar.core]["pos"]
            return ("refuge",ar.home) if uid==ar.core or u.get("gems",0)>=3 else ("screen",(core[0]+sg*3,core[1]))
        if g["leader"]==ar.other:
            carriers=[v for v in ar.enemies.values() if v.get("gems",0)]
            return "urgent",max(carriers,key=lambda v:v["gems"])["pos"] if carriers else (26 if sg==1 else 7,10.5)
        if g["ground"]:
            q=min(g["ground"],key=lambda a:D(p,a[:2])-.8*min(6,a[2]))[:2]
            if uid==min(ar.ours,key=lambda k:D(ar.ours[k]["pos"],q)):return "urgent",q
        return "screen",ar.geo["mine"]
    if mode=="brawlBall":
        b=f["ball"];c=b["carrier"];q=b["pos"]
        if c==uid:return "carry",(31.9 if sg==1 else 1.1,10.5)
        if c in ar.ours:return "outlet",point((q[0]+sg*7,q[1]+(seat-1)*2))
        if uid==ar.ball_chaser or c in ar.enemies:return "urgent",q
        return "screen",point((q[0]+2*sg,q[1]))
    if mode=="hotZone":
        site=ar.zone_assignment[uid]
        relief=any(k!=uid and D(v["pos"],site)<2.65 for k,v in ar.ours.items())
        return ("screen" if relief else "zone"),site
    if mode=="heist":
        q=f["safes"][ar.other]["pos"];own=f["safes"][ar.side]["pos"]
        raiders=[v for v in ar.enemies.values() if D(v["pos"],own)<STAT[v["hero"]][2]+.85]
        if raiders and uid==min(ar.ours,key=lambda k:D(ar.ours[k]["pos"],own)) and D(p,q)>STAT[u["hero"]][2]+1:
            return "urgent",min(raiders,key=lambda v:D(v["pos"],own))["pos"]
        return "siege",q
    if mode=="bounty" and ar.secure:return "refuge",ar.home
    if mode=="bounty" and f["bounty"]["blue_star"]["holder"] is None:
        q=f["bounty"]["blue_star"]["pos"]
        if uid==min(ar.ours,key=lambda k:D(ar.ours[k]["pos"],q)/STAT[ar.ours[k]["hero"]][1]):return "urgent",q
    if ar.enemies:
        r=min(ar.enemies.values(),key=lambda v:D(v["pos"],p)+2*hp(v))
        return "engage",r["pos"]
    return "screen",(16.5,10.5)
def waypoint(ar,uid,u,nav,way,memory,style):
    p=u["pos"];reach=STAT[u["hero"]][2];tag,goal=task(ar,uid,u)
    if tag=="urgent" or (tag=="zone" and D(p,goal)<2.75):return way
    if tag in ("engage","screen","siege") and ar.f.get("hidden_enemies",0) and u["ammo"]==0:return way
    if memory.get("heal") and tag!="refuge":return way
    if tag=="carry" and D(p,goal)<5.5:return way
    if tag=="siege" and D(p,goal)<reach*.88 and ("over_wall" in MECH[u["hero"]] or not intersects(p,goal,nav.solid)):return way
    tick=ar.tick;signature=(tag,tile(goal)//21//3,int(goal[1])//3)
    previous=memory.get("spatial")
    if previous and previous[0]==signature and tick<previous[1]:
        aim=previous[2]
        return nav.waypoint(p,aim) if aim is not None else way
    mid=ar.mid;table,graph=grid(mid,e.walks_on_water(u));src=tile(p);dst=tile(goal)
    if src not in nav.free or dst not in nav.free:
        src=nav.nearest(p);dst=nav.nearest(point(goal))
        if src is None or dst is None:return way
    sideidx=5 if ar.side=="A" else 6
    # Compare against shortest feasible lattice route through any landmark.
    direct=min((graph[i*693+src]+graph[i*693+dst] for i in range(len(table))),default=255)
    if direct>=255:return way
    gas=ar.f.get("knockout",{}).get("gas",0)
    allowance=2.5 if tag=="zone" else 7.5 if style in ("flank","gpu") else 4.75
    cutoff=direct+allowance
    candidates=[];foes=list(ar.enemies.values());mates=[a["pos"] for k,a in ar.ours.items() if k!=uid]
    gpu=gpu_points().get(mid,{}).get(ar.side,[]) if style=="gpu" else []
    for i,row in enumerate(table):
        cell,brush,space,soft,iron,*_=row;q=CENTRES[cell]
        a=graph[i*693+src];b=graph[i*693+dst]
        if a>15 or a+b>cutoff or a<1:continue
        if gas and min(q[0],33-q[0],q[1],21-q[1])<gas+1.:continue
        if tag=="refuge" and ar.sign*(q[0]-p[0])>1.2:continue
        if tag=="carry" and ar.sign*(q[0]-p[0])<1.:continue
        if tag=="zone" and D(p,goal)<6 and D(q,goal)>2.65:continue
        if contains(q,nav.walk):continue
        rare=row[sideidx]
        openbonus=min(1,space/3.)
        periphery=min(1.,abs(q[1]-10.5)/6)
        shape=(1.25*brush+.55*(min(soft,iron)<2.4) if style=="brush" else
               1.15*openbonus+.65*periphery if style=="open" else .45*brush+.4*openbonus)
        gp=max((score/255*max(0,1-D(q,CENTRES[mark])/5) for mark,score in gpu if 0<=mark<693),default=0.)
        progress=direct-b
        quick=.29*progress-.5*max(0,a+b-direct)-.13*a+1.35*rare+shape+2.5*gp
        if tag in ("screen","engage","outlet","siege") and D(q,goal)<reach+2:quick+=1
        candidates.append((quick,i))
    candidates.sort(reverse=True);best=(-1.e6,None)
    for quick,i in candidates[:13]:
        row=table[i];q=CENTRES[row[0]];s=quick;blocked=intersects(q,goal,nav.solid)
        if tag in ("siege","engage","screen","outlet"):
            s+=1.8*(not blocked and D(q,goal)<reach+1.4)
            if tag=="outlet":
                ball=ar.f["ball"]["pos"];s+=2.3*(not intersects(ball,q,nav.solid) and D(q,ball)<13.8)
            if tag=="siege" and "over_wall" in MECH[u["hero"]]:s+=1.6*blocked*(D(q,goal)<reach)
        for v in foes:
            pos=v["pos"];d=D(q,pos);cover=intersects(q,pos,nav.solid)
            danger=max(0,min(3.5,STAT[v["hero"]][2]+.8-d))
            s-=danger*(.21 if cover and "over_wall" not in MECH[v["hero"]] else .83)
            if tag=="refuge":s+=1.6*cover+.13*min(12,d)
            if not cover and d<reach and tag in ("screen","engage"):s+=1.
        if mates:
            d=min(D(q,a) for a in mates);s-=.84*max(0,2.-d)
        if row[1] and ar.f.get("hidden_enemies",0) and u["ammo"]<=1 and not contains(p,ar.brush):s-=2.5
        if tag=="zone":s+=3*(D(q,goal)<2.65)
        if s>best[0]:best=(s,q)
    aim=best[1] if best[0]>1.45 else None
    memory["spatial"]=(signature,tick+5+(int(uid[1])%3),aim)
    return nav.waypoint(p,aim) if aim is not None else way
