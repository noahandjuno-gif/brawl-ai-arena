"""Optional spatial policies. Conditions and route corrections use the shared team observation only."""
from pathlib import Path
from math import dist,hypot
import json
from xiaolong_r1472_08549228.league51.micro import control,STATS,MANUAL
import sim2d as e
PATHS=json.loads(Path(__file__).with_name("paths.json").read_text())
# left split, moderate spacing, coordinated side pushes, and a single flank
R=([3,10,17],[6,10,14],[6,6,10],[10,14,14],[3,10,10],[10,10,17],[10,10,10])
def routed(obs,mask,style):
    out=control(obs,mask)
    if not style:return out
    f=obs['field'];side=obs['you'];tick=round(f["t"]*5)
    units=f['units']
    if style<=7 and tick>36:return out
    enemy=e.other(side)
    sign=1 if side=="A" else -1
    geo=dict(obs['geometry'],walls=f['walls'],indestructible_walls=f['indestructible_walls'])
    state={"geometry":geo}
    ball=f.get("ball",{})
    foes=[v for j,v in units.items() if j[0]!=side and v['hp']>0 and not v.get("cocoon_hp") and v.get("realm_until",0)<=tick and v.get('fly_until',0)<=tick]
    for k,a in out.items():
        if ball.get("carrier")==k:continue
        u=units[k];p=u["pos"];h=u["hero"]
        hp,_,reach,dmg,ps,_=STATS[h]
        if u['hp']<=0 or u.get("realm_until",0)>tick or u.get("cocoon_hp"):continue
        near=min(foes,key=lambda v:dist(p,v['pos']),default=None)
        d=dist(near['pos'],p) if near else 50
        if style<=7:
            if d<min(7.,reach+.9) or u['hp']<.8*hp or a.get("super") or u.get("gems"):continue
            lane=R[style-1][int(k[1])]
            route=PATHS.get(f"{obs['map']}/{k}/{lane}")
            if not route or (p[0]-route[-1][0])*sign>-.25:continue
            best=min(range(len(route)),key=lambda t:dist(p,route[t]))
            if dist(p,route[best])>2.45:continue
            for i in range(min(best+6,len(route)-1),best,-1):
                q=route[i]
                if (q[0]-p[0])*sign>=-.45 and e.can_move(state,p,q,h):
                    a["move_to"]=q[:];break
        elif style==8:
            # Use the full effective range when an opponent is about to walk
            # into a shot. Do not turn a retreat into a fresh combat timer.
            if not near or h in MANUAL or a.get("super") or a.get("gadget") or a.get("fire") or u['hp']<hp*.6 or u['ammo']<1:continue
            if d>reach+1.15 or d<1.:continue
            vx,vy=near["vel"];dt=min(.52,d/ps) if ps else .2
            q=[near["pos"][0]+vx*dt,near["pos"][1]+vy*dt]
            if 0<q[0]<33 and 0<q[1]<21 and dist(p,q)<reach+.05 and e.line_of_fire(state,p,q,h):
                a.pop("target",None);a.update(fire=True,aim_at=q)
        elif style==9:
            if d<2. or d>8 or a.get("super"):continue
            # Break line of sight during reload and while recovering.
            if u["hp"]>.58*hp and u['ammo']>=1:continue
            options=[]
            for sx,sy in [(-1.,0.),(-.7,.7),(-.7,-.7),(0.,1.),(0.,-1.)]:
                q=[p[0]+sign*sx,p[1]+sy]
                if not e.can_move(state,p,q,h):continue
                block=sum(e.wall_entry(state,q,v["pos"])<=1. for v in foes)
                options.append((block*2+dist(q,near["pos"])+.5*e.inside_cover(state,q),q))
            if options:
                a['move_to']=max(options)[1]
                if d>4. and u['hp']<hp*.45 and h not in MANUAL:a['fire']=False
        elif style==10:
            if obs["mode"]=="hotZone":
                z=min(geo["sites"],key=lambda q:dist(q,p))
                if dist(p,z)<7. and (u['hp']>hp*.25 or max(f["score"].values())>=90) and e.can_move(state,p,z,h):
                    a['move_to']=list(z)
            elif obs["mode"]=="heist":
                q=f['safes'][enemy]['pos']
                if dist(p,q)>reach*.42 and e.can_move(state,p,q,h):a['move_to']=q[:]
            elif obs["mode"]=="brawlBall":
                if ball.get("pos") and dist(p,ball['pos'])<8 and e.can_move(state,p,ball['pos'],h):a['move_to']=ball['pos'][:]
            elif obs["mode"]=="gemGrab":
                if f["gems"].get('leader')!=side and not u.get("gems") and u['hp']>hp*.45:
                    q=geo['mine']
                    if dist(p,q)<6. and e.can_move(state,p,q,h):a['move_to']=list(q)
            elif near and not a.get("super") and d>reach*.72 and u['hp']>hp*.65 and u['ammo'] and e.can_move(state,p,near["pos"],h):
                a["move_to"]=near["pos"][:]
    return out
