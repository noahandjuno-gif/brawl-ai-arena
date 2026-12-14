"""Bank a shot off a visible wall face if both legs avoid every other obstacle."""
import math
from xiaolong_r1472_08549228.navigation import intersects,point
from xiaolong_r1472_08549228.coach import STAT
import sim2d as e
def find(p,q,nav,reach):
    best=None
    for left,top,right,bottom in nav.solid:
        if left>p[0]+reach or right<p[0]-reach or top>p[1]+reach or bottom<p[1]-reach:continue
        for axis,face,lo,hi in ((0,left,top,bottom),(0,right,top,bottom),(1,top,left,right),(1,bottom,left,right)):
            if (p[axis]-face)*(q[axis]-face)<=.01:continue
            mirror=list(q);mirror[axis]=2*face-q[axis];delta=mirror[axis]-p[axis]
            if abs(delta)<.001:continue
            t=(face-p[axis])/delta
            if not .05<t<.95:continue
            impact=(p[0]+t*(mirror[0]-p[0]),p[1]+t*(mirror[1]-p[1]))
            if not lo+.06<impact[1-axis]<hi-.06:continue
            d1=math.dist(p,impact);d2=math.dist(q,impact);total=d1+d2
            if total>reach or (best and total>=best[0]):continue
            pre=e.advance(impact,p,min(.08,d1));post=e.advance(impact,q,min(.08,d2))
            if intersects(p,pre,nav.solid) or intersects(post,q,nav.solid):continue
            best=(total,impact)
    return best
def aim(ar,uid,u,nav,action):
    h=u["hero"];t=ar.tick
    if h not in ("rico","ruffs") or u["ammo"]<=0 or u.get("next_fire",0)>t+1:return
    if any(action.get(k) for k in ("fire","super","gadget","hyper")) or ar.f.get("ball",{}).get("carrier")==uid:return
    p=u["pos"];reach=STAT[h][2]+(1.5 if h=="rico" else 0.)
    targets=[(v["pos"],v["vel"]) for v in ar.enemies.values() if e.in_realm(v,t+1)==e.in_realm(u,t+1)
             and v.get("invuln_until",0)<=t+1 and not v.get("controlled_by")]
    if ar.mode=="heist":
        safe=ar.f["safes"][ar.other]
        if safe["shield_until"]<=t+1:targets.append((safe["pos"],(0,0)))
    for q,v in sorted(targets,key=lambda a:math.dist(p,a[0])):
        d=math.dist(q,p)
        if d>reach or not intersects(p,q,nav.solid):continue
        dt=min(.6,d/max(8.,STAT[h][4]))
        pred=point((q[0]+dt*v[0],q[1]+dt*v[1]))
        path=find(p,pred,nav,reach)
        if path:
            action["aim_at"]=list(path[1]);action.pop("target",None);action["fire"]=True
            break
