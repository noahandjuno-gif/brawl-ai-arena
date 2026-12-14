"""Short-horizon movement and team coordination from public battle frames."""
import math
from xiaolong_r1472_08549228.coach import STAT,MECH
from xiaolong_r1472_08549228.navigation import point,contains,intersects,terrain
import sim2d as e
D=math.dist
DIR=[(math.cos(i*math.pi/8),math.sin(i*math.pi/8)) for i in range(16)]
def hp(u):return u["hp"]/max(1,e.hm.unit_max_hp(e,u))
def towards(p,q,d):return e.advance(p,q,min(d,D(p,q)))
def gap(x,y,a,b):
    dx=b[0]-a[0];dy=b[1]-a[1]
    t=max(0,min(1,((x-a[0])*dx+(y-a[1])*dy)/max(.00001,dx*dx+dy*dy)))
    return math.hypot(a[0]+t*dx-x,a[1]+t*dy-y)
def bullets(ar,u,nav,dst):
    p=u["pos"];step=STAT[u["hero"]][1]*e.DT
    if u.get("slow_until",0)>ar.tick+1:step*=.72
    if "speed" in u.get("gears",()) and contains(p,ar.brush):step*=1.15
    tracks=[]
    for x,y,_,vx,vy,s,left in ar.bullets:
        dx=x-p[0];dy=y-p[1]
        if abs(dx*vy-dy*vx)>2.0+step or dx*vx+dy*vy>1.:continue
        if dx*dx+dy*dy>(min(left,s*.6)+2*step+1.)**2:continue
        a=(x,y);segments=[]
        for j in range(3):
            length=min(s*.2,left);b=(a[0]+vx*length,a[1]+vy*length)
            segments.append((a,b));a=b;left-=length
            if left<=.01:break
        tracks.append(segments)
    danger=[z for z in ar.threat_zones if D(p,z["pos"])<z["r"]+2*step]
    if not tracks and not danger:return dst
    def evaluate(q):
        near=towards(p,q,step);future=towards(near,q,step)
        cost=0.
        for segments in tracks:
            for j,(a,b) in enumerate(segments):
                pos=near if j==0 else future
                miss=gap(pos[0],pos[1],a,b)
                cost+=max(0,.85-miss)*((9.,3.2,.8)[j])
        for z in danger:
            cost+=max(0,z["r"]+.55-D(near,z["pos"]))*1.5
        return cost
    cost=evaluate(dst)
    if cost<.07:return dst
    best=(cost,dst)
    normal=towards(p,dst,step)
    for dx,dy in DIR+[(0.,0.)]:
        q=point((p[0]+2*step*dx,p[1]+2*step*dy))
        if intersects(p,q,nav.walk):continue
        score=evaluate(q)+.46*D(normal,towards(p,q,step))
        if score<best[0]:best=(score,q)
    return best[1]
def group_goal(ar,uid,u,nav,way):
    p=u["pos"]; reach=STAT[u["hero"]][2];sg=ar.sign; mode=ar.mode
    friends=[v for k,v in ar.ours.items() if k!=uid]
    enemies=list(ar.enemies.values())
    if mode=="hotZone":
        site=ar.zone_assignment[uid]
        others=sum(D(a["pos"],site)<2.68 for a in friends)
        if not others and D(p,site)>2.55:
            return nav.waypoint(p,site)
        if D(p,site)<2.78 and (not others or hp(u)>.65):
            return p if D(way,site)>2.8 else way
        return way
    if mode=="gemGrab" and ar.f["gems"]["leader"] is None:
        mine=ar.geo["mine"];g=ar.f["gems"]
        spot=(mine[0]+(0 if not g["spawned"] else (-.72 if g["spawned"]%2 else .72)),mine[1])
        if g["ground"]:spot=min(g["ground"],key=lambda v:D(p,v[:2])-.8*min(v[2],6))[:2]
        runner=min(ar.ours,key=lambda k:D(ar.ours[k]["pos"],spot)/STAT[ar.ours[k]["hero"]][1]+max(0,.65-hp(ar.ours[k]))*3)
        if uid==runner and (hp(u)>.34 or not enemies):return nav.waypoint(p,spot)
        return way
    if mode not in ("knockout","bounty"):return way
    if mode=="bounty":
        star=ar.f["bounty"]["blue_star"]
        if star["holder"] is None:
            runner=min(ar.ours,key=lambda k:D(ar.ours[k]["pos"],star["pos"])/STAT[ar.ours[k]["hero"]][1])
            if uid==runner and hp(u)>.38:return nav.waypoint(p,star["pos"])
        if ar.secure and not enemies:return way
    gas=ar.f.get("knockout",{}).get("gas",0.)
    advantage=len(ar.ours)>ar.enemy_count or mode=="bounty" and ar.secure
    danger=[v for v in enemies if D(v["pos"],p)<STAT[v["hero"]][2]+1.6 and not intersects(v["pos"],p,nav.solid)]
    if hp(u)<.42 and danger:return way
    cx=16.5-sg*(max(0,6-gas*.45) if advantage else 1.9);cy=10.5
    target=min(enemies,key=lambda v:(D(p,v["pos"])-2.5*(1-hp(v))-.85*sum(D(a["pos"],v["pos"])<STAT[a["hero"]][2]+1. for a in friends)),default=None)
    if target is None:
        anchor=(cx,cy+(int(uid[1])-1)*1.15)
    else:
        t=target["pos"];close=D(p,t)
        if close<.02:return way
        if advantage or hp(u)<.65:
            sep=reach*.95
        elif reach<5.5 or "close_range_scale" in MECH[u["hero"]]:sep=1.1
        else:sep=max(3.3,min(reach*.86,STAT[target["hero"]][2]+1.2))
        if not advantage and not danger and ar.mode=="bounty" and not ar.secure:sep*=.9
        anchor=(t[0]+(p[0]-t[0])*sep/close,t[1]+(p[1]-t[1])*sep/close)
        if intersects(p,t,nav.solid) and "over_wall" not in MECH[u["hero"]] and D(p,way)>.25:
            anchor=way
    if friends:
        near=min(friends,key=lambda a:D(a["pos"],p))
        if D(near["pos"],p)>5.5 and not (target and D(target["pos"],p)<reach):
            anchor=towards(near["pos"],anchor,2.4)
    pad=max(.65,gas+1.0)
    return nav.waypoint(p,(max(pad,min(33-pad,anchor[0])),max(pad,min(21-pad,anchor[1]))))
def revise(ar,uid,u,action,memory,history):
    cfg=ar.tune;p=u["pos"];h=u["hero"];reach=STAT[h][2];tick=ar.tick
    if any(u.get(k) for k in ("controlled_by","airborne","kit_attached","chuck_rail")):return action
    nav=terrain(*ar.shape,e.walks_on_water(u));way=action["move_to"]
    regroup=bool(memory.get("regroup"))
    if cfg.get("formation") and not regroup and not memory.get("heal"):
        way=group_goal(ar,uid,u,nav,way)
    if cfg.get("shelter") and not regroup and ar.mode in ("knockout","bounty"):
        lead=len(ar.ours)>ar.enemy_count if ar.mode=="knockout" else ar.secure
        stop=lead or (ar.mode=="knockout" and hp(u)<.86 and len(ar.ours)>=ar.enemy_count)
        enemies=list(ar.enemies.values())
        if stop and enemies:
            gas=ar.f.get("knockout",{}).get("gas",0.)
            opponents=[a["pos"] for a in enemies]
            near=min(D(p,q) for q in opponents)
            if near<12 or u["ammo"]<2:
                pad=max(.65,gas+1.6)
                def value(q):
                    loss=sum(max(0,STAT[v["hero"]][2]+2.-D(q,v["pos"]))*
                             (.12 if intersects(q,v["pos"],nav.solid) and "over_wall" not in MECH[v["hero"]] else 1.)
                             for v in enemies)
                    return -loss-.2*D(q,p)+1.9*contains(q,ar.brush)-.3*max(0,6-min(D(q,v["pos"]) for v in enemies))
                candidates=[p,way]
                for dx,dy in DIR[::2]:
                    for radius in (2.,4.2):
                        q=(max(pad,min(33-pad,p[0]+dx*radius)),max(pad,min(21-pad,p[1]+dy*radius)))
                        if not intersects(p,q,nav.walk):candidates.append(q)
                way=max(candidates,key=value)
    if cfg.get("game_plan") and not regroup and not memory.get("heal"):
        from xiaolong_r1472_08549228.evolution72_20261210.archetypes import choose
        way=choose(ar,uid,u,nav,way,cfg["game_plan"])
    if cfg.get("atlas") and not regroup and (not memory.get("heal") or ar.mode in ("gemGrab","bounty")):
        from xiaolong_r1472_08549228.evolution72_20261210.spaceplay import waypoint
        if ar.mode in e.MODE_SETTINGS:
            way=waypoint(ar,uid,u,nav,way,memory,cfg["atlas"])
    if cfg.get("pos_weights") and not regroup:
        from xiaolong_r1472_08549228.evolution72_20261210.positioning import move
        way=move(ar,uid,u,nav,way,cfg["pos_weights"],bool(memory.get("heal")))
    if cfg.get("ballistics"):
        way=bullets(ar,u,nav,way)
    action["move_to"]=list(way)
    if cfg.get("spells") and ar.f.get("ball",{}).get("carrier")!=uid:
        spell_range={"my":40.,"mortis":9.5,"colt":reach*1.3,"bibi":24.,"griff":8.33,"bull":10.8}
        can_cast=h in spell_range and u["super"]>=100 and not u.get("pending_shot") and not action["super"]
        if can_cast:
            choices=[v for v in ar.enemies.values() if e.in_realm(v,tick+1)==e.in_realm(u,tick+1)
                     and not v.get("controlled_by") and v.get("invuln_until",0)<=tick+1 and D(v["pos"],p)<spell_range[h]]
            if h=="bull" and (hp(u)<.48 or len(ar.ours)<ar.enemy_count):choices=[]
            choices=[v for v in choices if (h in ("my","mortis") or not intersects(p,v["pos"],nav.iron))
                     and (h in ("my","mortis","bull","colt") or not intersects(p,v["pos"],nav.solid))]
            if choices:
                target=min(choices,key=lambda v:D(p,v["pos"])+3*hp(v))
                v=target["vel"];dt=min(.72,D(p,target["pos"])/(22 if h=="my" else 14))
                action["aim_at"]=list(point((target["pos"][0]+v[0]*dt,target["pos"][1]+v[1]*dt)))
                action["super"]=True;action["hyper"]=u["hyper"]>=100
        if h=="buzz" and u["gadget_idx"]==0 and u["super"]<35 and not action["super"]:
            action["gadget"]=u.get("gadget_cd",0)<=tick+1 and any(4<D(p,v["pos"])<10 for v in ar.enemies.values())
    if cfg.get("bank") and not memory.get("heal"):
        from xiaolong_r1472_08549228.evolution72_20261210.ricochet import aim as bank
        bank(ar,uid,u,nav,action)
    if not cfg.get("marksman") or ar.f.get("ball",{}).get("carrier")==uid:return action
    aim=action["aim_at"]
    enemies=[(k,v) for k,v in ar.enemies.items() if e.in_realm(v,tick+1)==e.in_realm(u,tick+1) and not v.get("controlled_by")]
    if action["fire"] and enemies:
        k,v=min(enemies,key=lambda z:D(z[1]["pos"],aim))
        ahead=D(p,v["pos"])
        # Official target tracking resolves after movement. Use it for direct hits at short flight times.
        if not action["super"] and (ahead<STAT[h][4]*.32 or v.get("stun_until",0)>tick+1) and D(v["pos"],aim)<1.8 and not intersects(p,v["pos"],nav.solid):
            safe=ar.f.get("safes",{}).get(ar.other,{})
            if not (safe and D(safe["pos"],aim)<.18) and all(k==uid or D(a["pos"],aim)>.22 for k,a in ar.ours.items()):
                del action["aim_at"];action["target"]=k
    if not enemies and not action["fire"] and not memory.get("heal") and ar.f.get("hidden_enemies") and u["ammo"]>=2:
        recent=[(at,q) for k,(at,q) in history.items() if 0<tick-at<=5 and D(p,q)<=reach and not intersects(p,q,nav.solid)]
        if recent:
            _,pos=max(recent);action["aim_at"]=list(pos);action["fire"]=True
    return action
