"""Five-Hz team controller. All dynamic inputs come from the team's observation."""
import math
from functools import lru_cache
from xiaolong_r1472_08549228.coach import H, STAT, MECH, ROLE
from xiaolong_r1472_08549228.navigation import boxes, contains, intersects, terrain, point
import sim2d as e
from xiaolong_r1472_08549228.evolution72_20261210 import fieldplay,playbook

dist=math.dist
CENTER=(16.5,10.5)
DEFAULT={"retreat":.34,"spacing":.86,"lead":.87,"dodge":1.,"push":1.,"focus":1.}
DIRS=tuple((math.cos(i*math.pi/4),math.sin(i*math.pi/4)) for i in range(8))
JUMP={"elprimo","piper","crow","edgar","mico"}
SUMMON={"sirius","nita","jessie","penny","eve","mrp","larrylawrie","juju","lola","ash","tick"}
WALL_GADGETS={"Silver Bullet","Rocket Fuel","Piggy Bank","Breakthrough"}
DAMAGE_ZONES={"mine","slow_damage","damage","poison","fire","ants","residue","amber_fire","barley_puddle","explosion","storm","spike","ice"}
def unit(a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    length=max(.001,math.hypot(dx,dy))
    return dx/length,dy/length

def step(a,b,length):
    dx,dy=unit(a,b)
    return point((a[0]+dx*length,a[1]+dy*length))

def health(u):
    return min(1.,u["hp"]/max(1,e.hm.unit_max_hp(e,u)))

def live(u,t):
    return u["hp"]>0 and not e.is_untargetable(u,t) and not u.get("cocoon_hp",0)

@lru_cache(maxsize=48)
def bush_info(rects):
    return boxes(rects),tuple((a+w/2,b+h/2) for a,b,w,h in rects)

class Field:
    def __init__(self,obs,tune):
        self.tune=tune
        self.mid=obs["map"]
        self.f=f=obs["field"]
        self.side=s=obs["you"]
        self.other=e.other(s)
        self.sign=1 if s=="A" else -1
        self.mode=obs["mode"]
        self.tick=round(f["t"]/e.DT)
        self.geo=obs["geometry"]
        self.ours={k:u for k,u in f["units"].items() if k[0]==s and u["hp"]>0}
        self.enemies={k:u for k,u in f["units"].items() if k[0]!=s and live(u,self.tick+1)}
        self.respawn_soon=any(k[0]==s and u["hp"]<=0 and u.get("revive") is not None and
                              u["revive"]-self.tick<=19 for k,u in f["units"].items())
        self.enemy_count=3-sum(k[0]!=s and u["hp"]<=0 for k,u in f["units"].items())
        soft=tuple(map(tuple,f["walls"]))
        if f.get("temp_walls"):
            active=(tuple(w["rect"]) for w in f["temp_walls"] if w.get("until",self.tick+1)>self.tick and w.get("rect"))
            soft=tuple(dict.fromkeys((*soft,*active)))
        self.shape=soft,tuple(map(tuple,f["indestructible_walls"])),tuple(map(tuple,self.geo["water"]))
        self.brush,self.bush_centers=bush_info(tuple(map(tuple,f["cover"])))
        self.secure=f["score"][s]>f["score"][self.other]
        self.home=(3.5 if s=="A" else 29.5,10.5)
        self.zone_assignment={}
        sites=self.geo["sites"]
        if self.mode=="hotZone":
            todo={i for i,_ in enumerate(sites) if f["hotzone"][s][i]<100}
            free=set(self.ours)
            while free and todo:
                _,k,i=min((dist(self.ours[k]["pos"],sites[i])-.02*f["hotzone"][s][i],k,i) for k in free for i in todo)
                self.zone_assignment[k]=sites[i]
                free.remove(k)
                todo.remove(i)
            for k in free:
                self.zone_assignment[k]=min((p for i,p in enumerate(sites) if f["hotzone"][s][i]<100),
                                            key=lambda p:dist(self.ours[k]["pos"],p),default=CENTER)
        self.ball_chaser=None
        if self.mode=="brawlBall" and self.ours:
            b=f["ball"]
            self.ball_chaser=min(self.ours,key=lambda k:dist(self.ours[k]["pos"],b["pos"])/STAT[self.ours[k]["hero"]][1])
        self.core=max(self.ours,key=lambda k:(self.ours[k].get("gems",0),health(self.ours[k]),k),default=None)
        self.bullets=[b for b in f["bullets"] if b[2]!=s]
        self.threat_zones=[z for z in f["zones"] if z["side"]!=s and (z.get("dps",0)>0 or z["kind"] in DAMAGE_ZONES)]

    def defensive(self,seat,depth=5):
        return (depth if self.sign==1 else 33-depth,7.5+3.0*seat)

    def zone_spot(self,uid,u,nav,site):
        p=u["pos"]
        foes=[v for v in self.enemies.values() if dist(v["pos"],site)<13]
        spots=[tuple(site)]
        for dx,dy in DIRS:
            spots.append((site[0]+dx*2.24,site[1]+dy*2.24))
        if dist(p,site)<2.43:
            spots.append(p)
        friends=[v for k,v in self.ours.items() if k!=uid]
        def value(q):
            if contains(q,nav.walk):
                return -100.
            pressure=sum(max(0.,STAT[v["hero"]][2]+1.1-dist(q,v["pos"]))*
                         (.18 if intersects(q,v["pos"],nav.solid) else 1.) for v in foes)
            stacking=sum(max(0,1.45-dist(q,v["pos"])) for v in friends)
            return -.64*dist(p,q)-.8*pressure-.7*stacking+.65*contains(q,self.brush)
        return max(spots,key=value)

    def objective(self,uid,u,reach,nav):
        p=u["pos"]
        seat=int(uid[1])
        lane=seat-1
        f=self.f
        if self.mode=="hotZone":
            site=self.zone_assignment[uid]
            # One circle advances once per tick regardless of its occupant count.
            return self.zone_spot(uid,u,nav,site),"zone"
        if self.mode=="gemGrab":
            g=f["gems"]
            if g["leader"]==self.side:
                if uid==self.core or u.get("gems",0)>=3:
                    return self.defensive(seat,2.8),"protect"
                core=self.ours[self.core]["pos"]
                return (core[0]+self.sign*3.3,core[1]+lane*2),"screen"
            if g["leader"]==self.other:
                carriers=[v for v in self.enemies.values() if v.get("gems",0)>0]
                if carriers:
                    return max(carriers,key=lambda v:v["gems"])["pos"],"chase"
                return self.defensive(seat,24),"chase"
            loose=g["ground"]
            if loose:
                best=min(loose,key=lambda v:dist(p,v[:2])-min(5,v[2])*.95)
                collector=min(self.ours,key=lambda k:dist(self.ours[k]["pos"],best[:2])+(1-health(self.ours[k]))*3)
                if collector==uid or best[2]>=3:
                    return best[:2],"collect"
            return (16.5+self.sign*(1.4 if uid!=self.core else -.6),10.5+lane*2.1),"mine"
        if self.mode=="heist":
            safe=f["safes"][self.other]["pos"]
            own=f["safes"][self.side]["pos"]
            invaders=[v for v in self.enemies.values() if dist(v["pos"],own)<min(10,STAT[v["hero"]][2]+1.2)]
            if invaders:
                front=min(invaders,key=lambda v:dist(own,v["pos"]))
                defender=min(self.ours,key=lambda k:dist(self.ours[k]["pos"],front["pos"])-min(9,STAT[self.ours[k]["hero"]][2])*.55)
                if defender==uid and dist(p,safe)>reach+1:
                    return front["pos"],"defend"
            if dist(p,safe)<=reach*.87 and ("over_wall" in MECH[u["hero"]] or not intersects(p,safe,nav.solid)):
                return p,"siege"
            return safe,"siege"
        if self.mode=="brawlBall":
            ball=f["ball"]
            carrier=ball["carrier"]
            if carrier==uid:
                goal=(32.25 if self.sign==1 else .75,10.5+lane*1.1)
                blockers=[v["pos"] for v in self.enemies.values() if
                          -.7<(v["pos"][0]-p[0])*self.sign<5.8 and abs(v["pos"][1]-p[1])<3.4]
                if blockers and dist(p,goal)>4:
                    options=[point((p[0]+self.sign*3.3,p[1]+dy)) for dy in (-3.4,0,3.4)]
                    options=[q for q in options if not intersects(p,q,nav.walk)]
                    if options:
                        goal=max(options,key=lambda q:min(dist(q,b) for b in blockers)-.38*dist(q,goal))
                return goal,"carry"
            if carrier in self.ours:
                q=self.ours[carrier]["pos"]
                return point((q[0]+self.sign*5.,10.5+lane*3.8)),"receive"
            if uid==self.ball_chaser:
                q=ball["pos"]
                return point((q[0]+ball["vec"][0]*.28,q[1]+ball["vec"][1]*.28)),"ball"
            q=ball["pos"]
            return point((q[0]+self.sign*(-3 if carrier else 1.4),q[1]+lane*2.1)),"intercept"
        if self.mode=="bounty":
            star=f["bounty"]["blue_star"]
            if self.secure or f["score"][self.side]==f["score"][self.other] and star["holder"]==self.side:
                return self.defensive(seat,5.3),"protect"
            if star["holder"] is None:
                runner=min(self.ours,key=lambda k:dist(self.ours[k]["pos"],star["pos"])/STAT[self.ours[k]["hero"]][1])
                if runner==uid:
                    return star["pos"],"collect"
            if self.enemies:
                target=min(self.enemies.values(),key=lambda v:dist(p,v["pos"])-v.get("bounty",2)*.65)
                return target["pos"],"hunt"
            return self.defensive(seat,19.5),"hunt"
        return (16.5-self.sign*1.8,10.5+lane*2.3),"survive"

    def kick(self,uid,u,nav):
        p=u["pos"]
        charged=u["super"]>=100
        limit=18.6 if charged else 14.3
        goalx=31.9 if self.sign==1 else 1.1
        enemies=[v["pos"] for v in self.enemies.values()]
        friends=[v["pos"] for k,v in self.ours.items() if k!=uid]
        def clear(q):
            d=dist(p,q)
            if d>limit or d<.2:
                return False
            if intersects(p,q,boxes(self.shape[1],.28)):
                return False
            soft=boxes(self.shape[0],.28)
            if intersects(p,q,soft):
                if not charged:
                    return False
                # Drag clears the wall-breaking flag once ball speed drops below 3.
                # Only soft walls actually reached before that transition can be removed.
                speed, travel = 16., 0.
                while speed >= 3.:
                    travel += speed * e.DT
                    speed *= .84
                for rect in self.shape[0]:
                    hit = e.box_t(p, q, rect, .28)
                    if hit is not None and hit * d > travel:
                        return False
            return True
        def margin(q,blockers):
            dx,dy=unit(p,q)
            d=dist(p,q)
            return min((abs((a[0]-p[0])*dy-(a[1]-p[1])*dx) for a in blockers
                        if .2<(a[0]-p[0])*dx+(a[1]-p[1])*dy<d),default=8)
        shots=[(margin(q,enemies+friends)-.035*dist(q,p),q) for y in (10.5,8.,13.,9.2,11.8)
               if clear(q:=(goalx,y))]
        if shots:
            value,q=max(shots)
            if value>.45 or dist(p,q)<4.5:
                return q,True
        options=[]
        for k,v in self.ours.items():
            if k==uid:
                continue
            q=point((v["pos"][0]+.22*v["vel"][0],v["pos"][1]+.22*v["vel"][1]))
            gain=(q[0]-p[0])*self.sign
            if gain>2.8 and clear(q) and margin(q,enemies)>1.3 and health(v)>.40:
                options.append((gain-.2*dist(q,p),q))
        if options:
            return max(options)[1],True
        return (goalx,min(13,max(8,p[1]))),False

    def pickup(self,uid,u,dest,role):
        if role in ("protect","carry","ball","collect"):
            return dest
        p=u["pos"]
        candidates=[]
        for pk in self.f["pickups"]:
            kind=pk["kind"]
            if pk.get("side")!=self.side or self.tick+1<pk.get("ready",0):
                continue
            if kind in ("shell","knuckles","caterpillar") and pk.get("owner")!=uid:
                continue
            if kind in ("spirit","damian_mic","shroom") and health(u)>.82:
                continue
            if kind=="shroom" and u.get("realm_until",0)<=self.tick:
                continue
            if kind=="ruffs_buff" and u.get("ruffs_buff"):
                continue
            d=dist(p,pk["pos"])
            if d< (5.5 if kind=="knuckles" else 3.5) and self.tick+d*1.7<pk.get("until",99999):
                candidates.append((d,pk["pos"]))
        return min(candidates,key=lambda x:x[0])[1] if candidates else dest

    def dodge(self,p,destination,nav,speed,site=None):
        threats=[]
        for bx,by,_,vx,vy,spd,left in self.bullets:
            dx,dy=p[0]-bx,p[1]-by
            t=(dx*vx+dy*vy)/max(1,spd)
            if -.06<t<.78 and t*spd<left+.85 and abs(dx*vy-dy*vx)<1.6:
                threats.append((dx,dy,vx*spd,vy*spd,min(.8,(left+.2)/max(1,spd))))
        zones=[z for z in self.threat_zones if dist(p,z["pos"])<z["r"]+1.]
        if not threats and not zones:
            return destination
        forward=unit(p,destination)
        best=(-1e9,destination)
        for dx,dy in (forward,*DIRS,(0.,0.)):
            sample=point((p[0]+dx*.85,p[1]+dy*.85))
            if intersects(p,sample,nav.walk):
                continue
            cost=0.
            for bx,by,vx,vy,ttl in threats:
                rx,ry=vx-dx*speed,vy-dy*speed
                t=max(.0,min(ttl,(bx*rx+by*ry)/max(.01,rx*rx+ry*ry)))
                separation=math.hypot(bx-rx*t,by-ry*t)
                cost+=max(0,1.2-separation)*(2.0-t)
            cost+=sum(max(0,z["r"]+.45-dist(sample,z["pos"])) for z in zones)
            value=.70*(dx*forward[0]+dy*forward[1])-self.tune["dodge"]*cost
            if site and dist(sample,site)>2.75:
                value-=.85
            if value>best[0]:
                best=(value,sample)
        return best[1]

def seek_angle(p,enemy,reach,nav,sign):
    # Move to a visible firing angle around cover, retaining distance from the opponent.
    best=None
    for dx,dy in DIRS:
        q=point((enemy[0]+dx*reach*.75,enemy[1]+dy*reach*.75))
        if intersects(q,enemy,nav.solid) or intersects(q,q,nav.walk):
            continue
        score=dist(q,p)+max(0,(q[0]-enemy[0])*sign)*.25
        if best is None or score<best[0]:
            best=score,q
    return best[1] if best else enemy


def combat_order(ar,uid,u,memory):
    p=u["pos"]
    hero=u["hero"]
    tick=ar.tick
    hp=health(u)
    maxhp,speed,reach,damage,pspeed,_=STAT[hero]
    lob="over_wall" in MECH[hero] or bool(u.get("kit_attached"))
    if u.get("kit_attached"):
        reach,pspeed=7.5,10.
    nav=terrain(*ar.shape,e.walks_on_water(u))
    dest,role=ar.objective(uid,u,reach,nav)
    if ar.tune.get("objectives",0):
        dest,role=fieldplay.goal(ar,uid,u,dest,role)
    dest=ar.pickup(uid,u,dest,role)
    obj=dest
    foes=[(k,v) for k,v in ar.enemies.items() if e.in_realm(v,tick+1)==e.in_realm(u,tick+1)
          and not (v.get("controlled_by") or {}).get("side")==ar.side]
    target=None
    best=-math.inf
    closest=99.
    for eid,v in foes:
        q=v["pos"]
        d=dist(p,q)
        closest=min(closest,d)
        sight=lob or not intersects(p,q,nav.solid)
        score=3.4*sight+2.4*(d<=reach+.35)-.26*d+ar.tune["focus"]*(1.6*(1-health(v))+.85*(v["hp"]<damage))
        score-=1.5*(v.get("invuln_until",0)>tick+1)+.45*(v.get("shield_until",0)>tick+1)
        score+=.4*min(6,v.get("gems",0))+.21*v.get("bounty",0)
        score+=1.9*(ar.f.get("ball",{}).get("carrier")==eid)
        score+=.35*sum(dist(a["pos"],q)<=STAT[a["hero"]][2] for a in ar.ours.values())
        if ar.tune.get("finish",0):
            inrange=sum(dist(a["pos"],q)<STAT[a["hero"]][2]+.6 for a in ar.ours.values())
            score+=ar.tune["finish"]*(.50*inrange+1.7*min(1.3,damage/max(300,v["hp"]))-.60*(not sight))
        if score>best:
            best,target=score,(eid,v,d,sight)
    capacity=e.max_ammo(hero,u)
    threshold=ar.tune["retreat"]+.11*(u.get("gems",0)>=3)+.06*(ar.mode in ("bounty","knockout"))
    emergency=(role in ("ball","defend","chase") and closest<5) or role=="carry"
    wounded=hp<threshold or (memory.get("heal") and hp<.78)
    low_ammo=capacity>1 and not u["ammo"] and hp<.62/ar.tune["push"] and closest<6
    recover=bool(wounded or low_ammo) and not emergency
    memory["heal"]=recover
    outnumbered=len(ar.ours)<ar.enemy_count and not emergency
    regroup=outnumbered and (len(ar.ours)==1 or closest<8.5 or ar.respawn_soon)
    aim=dest
    fire=False
    rival=None
    d=99.
    sight=False
    if target:
        _,rival,d,sight=target
        q=rival["pos"]
        vx,vy=rival.get("vel",(0.,0.))
        t=min(.92,d/max(5,pspeed)+.08)*ar.tune["lead"]
        # The simulator resolves movement before shots. A locked wind-up retains the launch aim.
        if hero in ("frank","ash","ziggy","bibi"):
            t+=.19
        aim=point((q[0]+vx*t,q[1]+vy*t))
        if ar.tune.get("predict",0):
            aim=fieldplay.intercept(ar,u,rival,reach,pspeed)
        if not lob and intersects(q,aim,nav.solid):
            aim=q
        fire=sight and d<=reach+.32
    siege=False
    if role=="siege":
        safe=ar.f["safes"][ar.other]
        q=safe["pos"]
        ready=tick+1>=safe.get("shield_until",0)
        angle=lob or not intersects(p,q,nav.solid)
        if ready and angle and dist(p,q)<=reach+.45 and not (hp<.28 and closest<2 and rival and rival["hp"]<damage):
            aim,fire,siege=q,True,True
            if hp>.52 or safe["hp"]<safe["max_hp"]*.12 or closest>reach:
                regroup=False
            if hp>.40 or not foes:
                recover=False
        elif not angle and dist(p,q)<reach+5 and (tick%5==0 or "siege_angle" not in memory):
            memory["siege_angle"]=seek_angle(p,q,reach,nav,ar.sign)
        if ar.tune.get("objectives",0) and angle and ready and siege and reach<5.8:
            dest=e.advance(q,p,min(reach*.46,2.1))
        if not angle and "siege_angle" in memory:
            dest=memory["siege_angle"]
        if (not ready or not siege) and angle and dist(p,q)<reach*.84 and closest>6:
            dest=p
        if not ready and closest>6:
            recover|=hp<.75
    if not siege and not fire and role!="carry":
        # Incidentally visible enemy deployables can be shot by aiming at their public position.
        for sm in ar.f["summons"]:
            q=sm["pos"]
            if sm["side"]==ar.side or dist(p,q)>reach+.1 or contains(q,ar.brush) and dist(p,q)>2:
                continue
            if lob or not intersects(p,q,nav.solid):
                aim,fire=q,True
                break
    if not siege and hero in ("byron","poco","wendy","doug","gus"):
        injured=[a for k,a in ar.ours.items() if k!=uid and health(a)<.61 and dist(p,a["pos"])<reach and not intersects(p,a["pos"],nav.solid)]
        if injured and (not fire or hp>.6 and closest>4):
            pal=min(injured,key=health)
            aim,fire=pal["pos"],True
    if rival and role not in ("carry","protect","ball","collect","chase","siege","zone","receive","intercept") and not recover:
        q=rival["pos"]
        spacing=reach*ar.tune["spacing"]
        if "close_range_scale" in MECH[hero]:
            spacing*=.55
        if not sight and d<reach+3 and role not in ("mine","screen"):
            if tick%4==0 or "angle" not in memory:
                memory["angle"]=seek_angle(p,q,reach,nav,ar.sign)
            dest=memory["angle"]
        elif sight and d<spacing-1. and reach>=5. and (role in ("survive","hunt","defend") or d<4):
            dest=step(q,p,spacing+.65)
        elif sight and d<reach and role in ("hunt","survive"):
            dx,dy=unit(p,q)
            flank=(1 if (tick//16+int(uid[1]))%2 else -1)
            dest=point((q[0]-dx*spacing-dy*flank*1.1,q[1]-dy*spacing+dx*flank*1.1))
        elif d>reach and role in ("hunt","survive","defend"):
            dest=q
    holding=False
    if role=="zone":
        site=ar.zone_assignment[uid]
        relief=any(k!=uid and dist(v["pos"],site)<2.55 for k,v in ar.ours.items())
        holding=not relief and (hp>.20 or not foes or closest>5.0)
        if holding:
            # Recover behind cover inside the circle while it still awards progress.
            regroup=False
            if recover and (hp>.29 or closest>6):
                fire=False
            recover=False
        elif not relief and outnumbered and hp<.25:
            regroup=True
    if role in ("collect","mine") and not wounded and u.get("gems",0)<3:
        recover=False
    if role=="protect" and u.get("gems",0)>0:
        recover|=hp<.60 and closest<9
    if recover or regroup or role=="protect":
        retreat=ar.defensive(int(uid[1]),5 if regroup else 3)
        if regroup and len(ar.ours)>1:
            mates=[v["pos"] for k,v in ar.ours.items() if k!=uid]
            far=min(mates,key=lambda q:ar.sign*q[0])
            retreat=point((far[0]-ar.sign*2,far[1]))
        if closest<8.5 and rival:
            q=rival["pos"]
            choices=[retreat,step(q,p,max(7.0,reach+1)),*(
                (a+w/2-ar.sign*(w/2+.72),max(b+.1,min(b+h-.1,p[1])))
                for a,b,w,h in ar.shape[0]+ar.shape[1]
                if abs(a+w/2-p[0])<5.5 and abs(b+h/2-p[1])<5)]
            valid=[point(x) for x in choices if not intersects(point(x),point(x),nav.walk)]
            if valid:
                retreat=max(valid,key=lambda x:(2.4*intersects(q,x,nav.solid)+.56*min(12,dist(q,x))
                                                 -.40*dist(p,x)-.11*dist(x,retreat)))
        if role!="protect" or closest<8.5:
            dest=retreat
        if recover:
            if closest>7 and dist(p,retreat)<1.8:
                dest=p
            if not (rival and d<2.8 and rival["hp"]<damage):
                fire=False
    if ar.mode=="knockout":
        gas=ar.f["knockout"]["gas"]
        pad=gas+.8 if ar.f["knockout"]["round_tick"]>110 else .5
        dest=(max(pad,min(33-pad,dest[0])),max(pad,min(21-pad,dest[1])))
    memory["regroup"]=regroup
    waypoint=nav.waypoint(p,dest)
    if u.get("shade_ghost_until",0)>tick or u.get("fly_until",0)>tick:
        waypoint=point(dest)
    # An unrevealed approach to a bush is probed from outside, with reserve ammunition.
    if not fire and not recover and u["ammo"]>=min(2,capacity) and ar.f.get("hidden_enemies",0) and tick%8==int(uid[1])*2:
        candidates=[b for b in ar.bush_centers if 2.05<dist(p,b)<=reach+.25 and (lob or not intersects(p,b,nav.solid))]
        if candidates:
            probe=min(candidates,key=lambda b:dist(b,waypoint)+.28*dist(p,b))
            aim,fire=probe,True
    if ar.f.get("hidden_enemies",0) and role not in ("carry","ball","collect","zone") and reach>5 and not contains(p,ar.brush):
        nxt=step(p,waypoint,min(1.1,dist(p,waypoint)))
        if contains(nxt,ar.brush) and u["ammo"]<=1 and not recover and closest<9:
            waypoint=p
    if not foes and not recover and role in ("protect","survive","screen") and contains(p,ar.brush) and dist(p,obj)<2.8:
        waypoint=p
    if ar.tune.get("planner",0) and not regroup and not (recover and closest>7 and not ar.bullets):
        waypoint=fieldplay.steer(ar,uid,u,nav,waypoint,role,ar.zone_assignment.get(uid))
    else:
        waypoint=ar.dodge(p,waypoint,nav,speed,ar.zone_assignment.get(uid))
    charged=u["super"]>=100 or u.get("melodie_dashes",0)>0 or u.get("free_super_until",0)>tick
    stype=H[hero]["super_type"]
    sup=charged and ((fire and (sight or siege)) or hero in SUMMON and (closest<13 or role in ("zone","siege")))
    pets=[sm for sm in ar.f["summons"] if sm.get("owner")==uid] if hero in SUMMON else []
    if charged and hero in SUMMON:
        if not fire:
            aim=obj if not target else rival["pos"]
        if hero=="sirius":
            # Recasting replaces all living shadows. Preserve a healthy pack already in range.
            ready=min(3,u.get("sirius_shadows",0))
            effective=sum(sm["hp"]>.38*sm.get("max_hp",sm["hp"]) and
                          dist(sm["pos"],aim)<sm.get("range",5)+2 for sm in pets)
            sup=ready>0 and (not pets or ready>effective and (closest<11 or siege or role=="zone"))
        elif hero in ("nita","jessie","penny","lola","juju") and pets and sup:
            pet=pets[0]
            if pet["hp"]>.65*pet.get("max_hp",pet["hp"]) and dist(pet["pos"],aim)<pet["range"]*.85:
                sup=False
    if charged and (hero in ("pam","8bit","sy","max","surge","rosa","buster","jaeyong") or stype in ("heal","shield")):
        sup=hp<.76 or closest<reach+1.8 or siege or (hero in ("pam","8bit","surge") and dist(p,CENTER)<10)
        if hero in ("pam","8bit") and sup:
            aim=p
    if charged and hero=="sy" and sup:
        # A sandstorm follows the fight for its full duration. Cover teammates
        # and the objective when possible, including while retreating with gems.
        options=[p,obj]+[v["pos"] for v in ar.ours.values()]
        landings=[e.advance(p,q,min(reach,dist(p,q))) if dist(p,q)>.05 else p for q in options]
        def storm_value(q):
            allies=sum((1.25 if health(v)<.65 else 1.) for v in ar.ours.values() if dist(v["pos"],q)<4.2)
            overlap=any(z["side"]==ar.side and z["kind"]=="stealth" and dist(q,z["pos"])<3.2
                        for z in ar.f["zones"])
            return allies+.8*(dist(q,obj)<4.2)-2.2*overlap
        aim=max(landings,key=storm_value)
        sup=storm_value(aim)>=1.6
    if charged and hero in JUMP:
        retreat_jump=(hero=="piper" and closest<4.8) or recover and closest<6
        if retreat_jump:
            aim=nav.waypoint(p,ar.defensive(int(uid[1]),2.))
        landing=e.advance(p,aim,min(6.5 if hero in ("piper","elprimo","crow") else 5.5,dist(p,aim)))
        sup=not contains(landing,nav.walk) and (retreat_jump or hero!="piper" and target is not None and 2.5<d<7.3 and not outnumbered)
    if charged and hero=="willow":
        sup=bool(rival and d<8.4 and not intersects(p,aim,nav.solid) and not u.get("willow_control"))
    if charged and hero=="kit":
        hosts=[v for k,v in ar.ours.items() if k!=uid and dist(v["pos"],p)<6.5]
        if hosts and (hp<.7 or not sight or d>4):
            host=max(hosts,key=lambda v:STAT[v["hero"]][0]*(1.5-health(v)*.4))
            aim,sup=host["pos"],True
        else:
            sup=bool(rival and d<6 and not outnumbered)
        sup=sup and not u.get("kit_attached")
    if hero=="chuck" and charged and not u.get("chuck_rail"):
        posts=ar.f["chuck_posts"].get(uid,[])
        near=any(dist(p,pt)<=8 for pt in posts)
        if len(posts)<2 or not near and len(posts)<4:
            # Place separated stations along the approach. Close aiming at a lone existing station triggers a dash.
            line=ar.f["safes"][ar.other]["pos"] if ar.mode=="heist" else obj
            candidates=[line,point((line[0]+ar.sign*4,line[1]+3)),point((line[0]+ar.sign*4,line[1]-3)),
                        point((p[0]+ar.sign*6,p[1]+2)),point((p[0]+ar.sign*6,p[1]-2)),
                        point((p[0]+ar.sign*2.5,p[1]+4)),point((p[0]+ar.sign*2.5,p[1]-4)),
                        point((p[0]-ar.sign*3.6,p[1]))]
            valid=[]
            for q in candidates:
                land=e.advance(p,q,min(7.5,dist(p,q)))
                separation=min((dist(land,st) for st in posts),default=8)
                if dist(p,q)>3.1 and separation>2.7 and not contains(land,nav.walk):
                    valid.append((min(7,separation)-.40*dist(land,line),q))
            sup=bool(valid)
            if valid:
                aim=max(valid,key=lambda it:it[0])[1]
        else:
            sup=near and (closest<8 or role in ("siege","chase"))
    if hero=="melodie" and charged:
        aim=waypoint if recover or not rival else aim
        if not recover and rival and d<2.8:
            aim=point((p[0]+ar.sign*2, p[1]+(3 if p[1]<10.5 else -3)))
        dash=e.advance(p,aim,min(4,dist(p,aim)))
        remaining=u.get("melodie_dashes",0)
        ready_again=tick-memory.get("last_dash",-20)>=2
        reserve=remaining==1 and outnumbered and not recover and not siege
        sup=ready_again and not reserve and not intersects(p,dash,nav.walk) and dist(p,dash)>1.9 and (recover or siege or 2<d<9)
        if sup:
            memory["last_dash"]=tick
    gd=H[hero]["gadgets"][u["gadget_idx"]]
    gadget=(fire and (d<reach+1 or siege)) or gd["type"] in ("heal","shield") and hp<.63
    if gd["type"]=="cc":
        gadget=closest<min(reach+.5,5.8)
    if gd["type"]=="reload_boost":
        gadget=u["ammo"]<=1 and (closest<reach+1.5 or siege)
    if gd["type"]=="dash":
        gadget=bool((recover or closest<reach+1) and dist(p,aim)>2 and not intersects(p,step(p,aim,2.5),nav.walk))
    if gd["type"]=="wallbreak" or gd["name"] in WALL_GADGETS:
        gadget=False
        candidate=rival["pos"] if rival else obj
        if intersects(p,candidate,nav.soft) and not intersects(p,candidate,nav.iron) and dist(p,candidate)<reach+3:
            aim,gadget=candidate,True
    if hero in e.WALL_BREAKERS and intersects(p,aim,nav.iron):
        sup=False
    if hero=="nita":
        gadget=any(any(dist(sm["pos"],v["pos"])<2.6 for _,v in foes) for sm in pets)
    if hero=="sirius" and u["gadget_idx"]==1:
        gadget=bool(pets and closest<6 and all(dist(sm["pos"],p)>5 or sm["hp"]<sm["max_hp"]*.55 for sm in pets))
    if hero=="kit" and u.get("kit_attached"):
        host=ar.ours.get(u["kit_attached"]["host"])
        gadget=u["gadget_idx"]==1 and (hp<.71 or host is not None and health(host)<.71)
    if hero in e.CHARGE_HEROES and u.get("pending_shot"):
        ps=u["pending_shot"]
        frac=(tick+1-ps.get("start_tick",tick))/max(1,ps.get("full_wt",1))
        fire=bool(not recover and not (rival and (rival["hp"]<damage*(.25+.75*frac) or d<2.8 and frac>.42)))
    hyper=u["hyper"]>=100 and (bool(sup) or siege or closest<reach and hp<.85)
    if role=="carry":
        aim,kick=ar.kick(uid,u,nav)
        fire=kick and (u["ammo"]>0 or u["super"]>=100)
        needs_power = (not u["ammo"] or dist(p,aim)>14.3
                       or intersects(p,aim,boxes(ar.shape[0],.28))
                       or tick+1<u.get("next_fire",0))
        sup=bool(fire and u["super"]>=100 and needs_power)
        gadget,hyper=False,hyper and not fire
    if u.get("controlled_by"):
        friends=[a["pos"] for k,a in ar.ours.items() if k!=uid]
        if friends:
            near=min(friends,key=lambda q:dist(p,q))
            waypoint=nav.waypoint(p,step(near,p,8))
    if u.get("willow_control") and closest<7:
        waypoint=nav.waypoint(p,ar.defensive(int(uid[1]),4))
    if u.get("airborne") or u.get("controlled_by"):
        fire=sup=gadget=hyper=False
    return {"move_to":list(point(waypoint)),"aim_at":list(point(aim)), "fire":bool(fire),"super":bool(sup),
            "gadget":bool(gadget and u.get("gadget_cd",0)<=tick+1),"hyper":bool(hyper)}

class Controller:
    def __init__(self):
        self.memory={}
    def act(self,obs,tune):
        ar=Field(obs,tune)
        side=ar.side
        session=self.memory.get(side)
        if not session or session[0]!=obs["map"] or ar.tick<=session[1]:
            session=[obs["map"],-1,{},{}]
            self.memory[side]=session
        session[1]=ar.tick
        states=session[2]
        for uid in list(states):
            if uid not in ar.ours:
                del states[uid]
        actions={uid:combat_order(ar,uid,u,states.setdefault(uid,{})) for uid,u in ar.ours.items()}
        if any(tune.get(key) for key in ("formation","ballistics","marksman","shelter","spells","pos_weights","game_plan","atlas","bank")):
            seen=session[3]
            for k,v in ar.f["units"].items():
                if k[0]!=side and k not in ar.enemies:seen.pop(k,None)
            for k,v in ar.enemies.items():seen[k]=(ar.tick,tuple(v["pos"]))
            for uid,u in ar.ours.items():
                playbook.revise(ar,uid,u,actions[uid],states[uid],seen)
        return actions

