"""Observation-only situational control. Each switch is evaluated on paired replays."""
import math
from functools import lru_cache
from math import dist,hypot
import sim2d as e
from xiaolong_r1472_08549228.league51 import adapter

FOCUS=1; DODGE=2; FLANK=4; SUSTAIN=8; PRESS=16; GOAL=32; TRACK=64; TIGHT=128
STATS={h:e.roster_stats(h) for h in e.ROSTER}
MANUAL=set("hank angelo janet amber cordelius willow mico mortis edgar bibi doug gus kit poco byron gray alli sam gigi kenji melodie chuck kaze ollie shade glowy rey".split())
DIRS=[(math.cos(i*math.pi/4),math.sin(i*math.pi/4)) for i in range(8)]
def clamp(x,y):
    return [min(32.94,max(.06,x)),min(20.94,max(.06,y))]

def threats(bullets,side,p):
    out=[]
    for x,y,team,dx,dy,speed,left in bullets:
        if side==team or speed<=0:continue
        rx,ry=p[0]-x,p[1]-y
        ahead=rx*dx+ry*dy
        cross=rx*dy-ry*dx
        if 0<ahead<min(left+.7,speed*.57+.2) and abs(cross)<1.6:
            out.append((cross,dy,-dx,min(1,ahead/(speed*.2))))
    return out

def dodge(state,p,m,h,shots,speed):
    goal=m or p
    dx,dy=goal[0]-p[0],goal[1]-p[1]
    scale=.28/max(.3,hypot(dx,dy))
    def cost(x,y):
        return sum(max(0, .83-abs(c+(x*a+y*b)*dt))**2 for c,a,b,dt in shots)
    best=cost(0,0)
    if best<=.012:return m
    dest=m
    for x,y in DIRS:
        x*=speed*.2;y*=speed*.2
        value=cost(x,y)+.035-scale*(x*dx+y*dy)
        q=[p[0]+x,p[1]+y]
        if value<best and e.can_move(state,p,q,h):
            dest=q;best=value
    return dest

def football(a,u,k,ball,f,state,side,foes,tick):
    p=u["pos"]
    sign=1 if side=="A" else -1
    if ball.get("carrier")!=k:return
    best=None
    for y in (10.5,8.,13.,9.3,11.7,7.35,13.65):
        q=[31.55 if sign==1 else 1.45,y]
        d=dist(p,q)
        if d>12. or (d>7.9 or not u["ammo"]) and u["super"]<100:continue
        if e.wall_entry(state,p,q,.21)<=1.:continue
        if any(e.circle_t(p,q,v["pos"],.91)!=None for uid,v in f['units'].items() if uid!=k and v['hp']>0):continue
        if best is None or d<best[0]:best=d,q
    if best:
        d,q=best
        a.pop('target',None)
        a.update(aim_at=q,fire=True,super=bool(d>7.9 or not u["ammo"]),move_to=q)
    elif u['ammo'] and any(dist(p,v['pos'])<3. for _,v in foes):
        for uid,mate in f['units'].items():
            if uid[0]!=side or mate['hp']<2200:continue
            q=mate["pos"]
            if (q[0]-p[0])*sign>3 and dist(p,q)<7.5 and e.wall_entry(state,p,q,.21)>1 and all(e.circle_t(p,q,v["pos"],1.) is None for _,v in foes):
                a.pop("target",None)
                a.update(aim_at=q,fire=True,super=False)
                break

def control(obs,mask):
    out=adapter.act(obs)
    if not mask:return out
    f=obs["field"];side=obs["you"];mode=obs['mode']
    direction=1 if side=="A" else -1
    state={"geometry":dict(obs['geometry'],walls=f['walls'],indestructible_walls=f['indestructible_walls'])}
    units=f["units"];tick=round(f['t']*5)+1
    ball=f.get("ball",{})
    foes=[(j,v) for j,v in units.items() if j[0]!=side and v['hp']>0 and v.get("spawn_protection_until",0)<=tick and v.get("fly_until",0)<=tick and not v.get("cocoon_hp")]
    team=[u for k,u in units.items() if k[0]==side and u['hp']>0]
    for k,a in out.items():
        u=units[k];h=u["hero"];p=u['pos']
        if not u['hp'] or u.get("cocoon_hp") or u.get("realm_until",0)>tick:continue
        hp,speed,reach,dmg,ps,interval=STATS[h]
        hp=u['hp']/max(1,hp)
        if k==ball.get("carrier"):
            if mask&GOAL:football(a,u,k,ball,f,state,side,foes,tick)
            continue
        all_d=[(dist(p,v["pos"]),j,v) for j,v in foes if v.get("realm_until",0)<=tick]
        nearest=min(all_d,default=(99,None,None))
        gap,uid,near=nearest
        target=None;hold=False
        if mask&FLANK and k[1]!="1" and gap>7. and f['t']<5.8 and abs(p[0]-16.5)>4:
            lane=(1 if k[1]=='2' else -1)
            center=10.5+lane*5.6
            for step in (3.,1.6,.7):
                q=[p[0]+direction*step,p[1]+max(-step*.83,min(step*.83,center-p[1]))]
                if e.can_move(state,p,q,h):
                    a["move_to"]=q;break
        if mask&TIGHT and len(team)>1 and gap>4:
            q=min((b['pos'] for b in team if b is not u),key=lambda v:dist(p,v))
            if 3.<dist(p,q)<9 and e.can_move(state,p,q,h):a["move_to"]=q[:]
        if mask&GOAL:
            if mode=="heist":
                safe=f['safes'][e.other(side)]
                q=safe["pos"]
                if dist(p,q)<reach+.2 and safe['shield_until']<=tick and e.line_of_fire(state,p,q,h) and not a.get('super'):
                    a.pop('target',None)
                    a.update(aim_at=q[:],fire=True)
                    hold=True
                if e.can_move(state,p,q,h) and (gap>3 or hp>.5) and dist(p,q)>max(1.55,reach*.68):a['move_to']=q[:]
            elif mode=="hotZone":
                z=min(obs["geometry"]["sites"],key=lambda q:dist(q,p))
                if 2.35<dist(z,p)<7. and hp>.3 and e.can_move(state,p,z,h):a['move_to']=list(z)
            elif mode=="brawlBall" and ball.get("pos") and (not ball.get("carrier") or ball["carrier"][0]!=side):
                q=ball["pos"]
                if dist(q,p)<7 and e.can_move(state,p,q,h):a['move_to']=list(q)
            elif mode=="gemGrab" and u.get("gems",0)>=3 and (hp<.45 or f["gems"].get("leader")==side):
                q=[p[0]-direction*2,p[1]]
                if e.can_move(state,p,q,h):a['move_to']=q
        if mask&SUSTAIN and hp<.53 and gap>max(3.,reach*.56) and not hold and not a.get("super"):
            if h not in MANUAL and not u.get('pending_shot') and (not near or near['hp']>dmg):a['fire']=False
            for delta in (0,1.5,-1.5):
                q=[p[0]-direction*1.8,p[1]+delta]
                if e.can_move(state,p,q,h):a['move_to']=q;break
        elif gap<reach+.6 and mask&(FOCUS|TRACK) and not hold and h not in MANUAL and not a.get("super") and not a.get('gadget') and u["ammo"]>0 and u['next_fire']<=tick:
            choices=[]
            for d,j,v in all_d:
                if d>reach+.18 or not e.line_of_fire(state,p,v["pos"],h):continue
                score=d*.21+min(3,v['hp']/max(dmg,1))-.75*v.get('gems',0)-2*(ball.get("carrier")==j)
                choices.append((score,j,d,v))
            if choices:
                _,j,d,v=min(choices)
                if mask&FOCUS:
                    a.pop('aim_at',None)
                    a.update(target=j,fire=True)
                if mask&TRACK and (a.get("fire") or d<reach-.25):
                    x,y=v["pos"];vx,vy=v["vel"]
                    dt=min(.44,.62*d/max(3,ps))
                    q=clamp(x+vx*dt,y+vy*dt)
                    if hypot(vx,vy)<4 and e.line_of_fire(state,p,q,h):
                        a.pop('target',None)
                        a.update(aim_at=q,fire=True)
        if mask&PRESS and hp>.44 and not u.get("gems") and u['ammo'] and near and not hold:
            q=near["pos"]
            if (reach<=5.5 or h in ("bull","darryl","shelly","leon","griff","frank")) and 1.1<gap<8. and e.can_move(state,p,q,h):
                a["move_to"]=q[:]
            elif reach>=7. and gap<reach*.66 and not (mode=='hotZone' or ball):
                q=[p[0]+(p[0]-q[0])/max(gap,.1),p[1]+(p[1]-q[1])/max(gap,.1)]
                if e.can_move(state,p,q,h):a['move_to']=q
        if mask&DODGE and gap>2.4 and f["bullets"]:
            danger=threats(f["bullets"],side,p)
            if danger:
                dest=dodge(state,p,a.get("move_to"),h,danger,speed)
                if dest:a["move_to"]=dest
    return out

class Player:
    def __init__(self,mask):self.mask=mask
    def act(self,ob):return control(ob,self.mask)
