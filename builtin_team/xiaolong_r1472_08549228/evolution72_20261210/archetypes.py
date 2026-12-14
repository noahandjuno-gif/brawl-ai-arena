"""Independently initialized team plans used as opponents and as challengers in the league."""
import math
from xiaolong_r1472_08549228.coach import STAT,MECH
from xiaolong_r1472_08549228.navigation import point,intersects,contains
from xiaolong_r1472_08549228.evolution72_20261210.playbook import hp
D=math.dist
def choose(ar,uid,u,nav,way,style):
    p=u["pos"];sg=ar.sign;seat=int(uid[1]);reach=STAT[u["hero"]][2];mode=ar.mode
    friends=ar.ours;foes=list(ar.enemies.values());f=ar.f
    fast=style in ("rush","relay","collapse");wide=style in ("pincer","relay","siege")
    protected=style in ("guard","ambush")
    point_lane=ar.geo.get("mine",(16.5,10.5))
    def route(q):return nav.waypoint(p,point(q))
    if mode=="brawlBall":
        ball=f["ball"];q=ball["pos"];carrier=ball["carrier"]
        if carrier==uid:return way
        if carrier in friends:
            owner=friends[carrier]["pos"]
            # Closest healthy receiver runs beyond the opponent rather than behind the ball.
            lanes=[point((owner[0]+sg*dx,owner[1]+dy)) for dx in (4.,7.2,10.) for dy in (-4.6,-2.,2.,4.6)]
            others=[a["pos"] for k,a in friends.items() if k not in (uid,carrier)]
            def pass_value(z):
                open_lane=not intersects(owner,z,nav.solid)
                room=min((D(z,v["pos"]) for v in foes),default=8.)
                return 2.3*open_lane+.48*min(8,room)+.24*sg*(z[0]-owner[0])-.42*D(z,p)-1.8*contains(z,nav.walk)-sum(max(0,3.8-D(z,o)) for o in others)
            return route(max(lanes,key=pass_value))
        if uid==ar.ball_chaser:return route((q[0]+ball["vec"][0]*.25,q[1]+ball["vec"][1]*.25))
        if carrier in ar.enemies:
            goal=(1.2 if sg==1 else 31.8,10.5)
            t=.46 if protected or seat==1 else .25
            return route((q[0]*(1-t)+goal[0]*t,q[1]*(1-t)+goal[1]*t+(seat-1)*.72))
        return route((q[0]+sg*(4.8 if fast else -3.5),q[1]+(1 if seat%2 else -1)*(3.4 if wide else 1.4)))
    if mode=="gemGrab":
        g=f["gems"]
        if g["leader"]:return way
        neutral=(point_lane[0]+(0 if not g["spawned"] else -.72 if g["spawned"]%2 else .72),point_lane[1])
        ground=g["ground"]
        def best(k):
            v=friends[k];return D(v["pos"],neutral)/STAT[v["hero"]][1]+2.3*(1-hp(v))-.1*min(4,v.get("gems",0))
        runner=min(friends,key=best)
        if ground:
            item=min(ground,key=lambda z:D(p,z[:2])/(1+.36*z[2]))
            nearest=min(friends,key=lambda k:D(friends[k]["pos"],item[:2])+max(0,.62-hp(friends[k]))*4)
            if uid==nearest:return route(item[:2])
        if uid==runner:return route(neutral)
        return route((neutral[0]+sg*(3.7 if fast else .75),neutral[1]+(1 if uid==min(k for k in friends if k!=runner) else -1)*(3.4 if wide else 1.7)))
    if mode=="hotZone":
        site=ar.zone_assignment[uid]
        pals=[v for k,v in friends.items() if k!=uid and D(v["pos"],site)<2.65]
        if not pals or not foes:return route(site) if D(p,site)>2.65 else p
        occupiers=[v for v in foes if D(v["pos"],site)<3.4]
        if occupiers and fast:
            target=min(occupiers,key=hp)["pos"]
            return route((site[0]+.64*(target[0]-site[0]),site[1]+.64*(target[1]-site[1])))
        offset=sg*(2.0 if fast else -1.25)
        return route((site[0]+offset,site[1]+(seat-1)*1.1))
    if mode=="heist":
        target=f["safes"][ar.other];q=target["pos"];own=f["safes"][ar.side]["pos"]
        intruders=[v for v in foes if D(v["pos"],own)<STAT[v["hero"]][2]+1.8]
        if intruders and (protected or style=="pincer"):
            v=min(intruders,key=lambda x:D(own,x["pos"]))
            intercept=min(friends,key=lambda k:D(friends[k]["pos"],v["pos"])-.77*STAT[friends[k]["hero"]][2])
            if uid==intercept and D(p,q)>reach:return route(v["pos"])
        if D(p,q)<reach*.75 and ("over_wall" in MECH[u["hero"]] or not intersects(p,q,nav.solid)):
            if ar.tick+1>=target["shield_until"]:return p
            if protected:return way
        if wide and D(p,q)>reach+5:
            return route((q[0]-sg*(reach*.6+1.3),q[1]+(seat-1)*min(4,reach*.56)))
        return route(q)
    if mode=="bounty":
        blue=f["bounty"]["blue_star"]
        if blue["holder"] is None:
            k=min(friends,key=lambda k:D(friends[k]["pos"],blue["pos"])/STAT[friends[k]["hero"]][1])
            if k==uid:return route(blue["pos"])
        if ar.secure and not fast:
            return way
    gas=f.get("knockout",{}).get("gas",0)
    if not foes:
        depth=15.5 if fast else 9.5
        return route(((depth if sg==1 else 33-depth),10.5+(seat-1)*(3.4 if wide else 1.)))
    def target_value(v):
        q=v["pos"];allies=sum(D(a["pos"],q)<STAT[a["hero"]][2]+2 for a in friends.values())
        escort=sum(D(other["pos"],q)<5.5 for other in foes if other is not v)
        return 1.1*allies-1.9*hp(v)-.65*escort+.19*v.get("bounty",0)-.11*sum(D(a["pos"],q) for a in friends.values())/len(friends)
    rival=max(foes,key=target_value);q=rival["pos"];d=max(.1,D(p,q))
    if protected and d>reach+2. and f["score"][ar.side]>=f["score"][ar.other]:
        cover=[a for a in ar.bush_centers if D(p,a)<8 and min(a[0],33-a[0],a[1],21-a[1])>gas+.5]
        if cover:return route(min(cover,key=lambda a:D(a,p)+.35*abs(D(a,q)-reach)))
    standoff=max(.7,reach*(.46 if fast else .92)) if reach>4.5 else .9
    x,y=(p[0]-q[0])/d,(p[1]-q[1])/d
    flank=(seat-1)*(min(3.4,reach*.45) if wide else .72)
    goal=(q[0]+standoff*x-flank*y,q[1]+standoff*y+flank*x)
    mates=[a for k,a in friends.items() if k!=uid]
    if style=="collapse" and mates and min(D(p,a["pos"]) for a in mates)>5 and d>reach:
        goal=min(mates,key=lambda a:D(a["pos"],p))["pos"]
    pad=gas+.85 if gas else .47
    return route((max(pad,min(33-pad,goal[0])),max(pad,min(21-pad,goal[1]))))
