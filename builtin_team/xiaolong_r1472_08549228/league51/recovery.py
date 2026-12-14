"""Fallback team path for prolonged scoreless Heist stalemates."""
import math,heapq
from functools import lru_cache
import sim2d as e

@lru_cache(80)
def gradient(mid,tx,ty):
    g=e.map_geometry(mid)
    blocked=set()
    for layer in ('walls','indestructible_walls','water','rope_fences'):
        for x,y,w,h in g.get(layer,[]):
            for i in range(math.floor(x),math.ceil(x+w)):
                for j in range(math.floor(y),math.ceil(y+h)):blocked.add((i,j))
    goal=min(((x,y) for x in range(33) for y in range(21) if (x,y) not in blocked),key=lambda p:math.hypot(p[0]+.5-tx,p[1]+.5-ty))
    cost={goal:0};queue=[(0,goal)]
    while queue:
        d,(x,y)=heapq.heappop(queue)
        if d>cost[x,y]:continue
        for i,j in ((x+1,y),(x-1,y),(x,y+1),(x,y-1),(x+1,y+1),(x-1,y-1),(x-1,y+1),(x+1,y-1)):
            if not (0<=i<33 and 0<=j<21) or (i,j) in blocked or (x,j) in blocked or (i,y) in blocked:continue
            value=d+(14 if x!=i and y!=j else 10)
            if value<cost.get((i,j),9999):
                cost[i,j]=value;heapq.heappush(queue,(value,(i,j)))
    return cost

def recover(o,orders):
    if o["mode"]!="heist":return orders
    f=o['field']
    if f['t']<30 or any(f['kills'].values()) or any(q['hp']<q['max_hp'] for q in f['safes'].values()):return orders
    safe=f["safes"][e.other(o["you"])]["pos"]
    path=gradient(o['map'],*safe)
    state={"geometry":dict(o["geometry"],walls=f["walls"],indestructible_walls=f["indestructible_walls"])}
    for k,a in orders.items():
        u=f['units'][k];p=u['pos']
        if not u['hp'] or math.dist(p,safe)<2.5:continue
        best=1e4;dest=None
        for i in range(int(p[0])-3,int(p[0])+4):
            for j in range(int(p[1])-3,int(p[1])+4):
                if (i,j) not in path:continue
                q=[i+.5,j+.5]
                score=path[i,j]+math.dist(p,q)*4
                if score<best and e.can_move(state,p,q,u["hero"]):
                    best=score;dest=q
        if dest:a["move_to"]=dest
    return orders
