"""Continuous segment tests and lazy routing on the arena's one-tile lattice."""
import math
from collections import deque
from functools import lru_cache

W,H=33,21
CENTRES=tuple((x+.5,y+.5) for x in range(W) for y in range(H))

def point(p):
    return (min(32.54,max(.46,p[0])),min(20.54,max(.46,p[1])))

def boxes(rectangles,margin=0):
    return tuple((x-margin,y-margin,x+w+margin,y+h+margin) for x,y,w,h in rectangles)

def intersects(a,b,rects):
    x,y=a
    dx,dy=b[0]-x,b[1]-y
    left,right=(x,b[0]) if dx>=0 else (b[0],x)
    low,high=(y,b[1]) if dy>=0 else (b[1],y)
    for x0,y0,x1,y1 in rects:
        if right<x0 or left>x1 or high<y0 or low>y1:
            continue
        near,far=0.,1.
        if dx:
            t0,t1=(x0-x)/dx,(x1-x)/dx
            near,far=max(near,min(t0,t1)),min(far,max(t0,t1))
        if dy:
            t0,t1=(y0-y)/dy,(y1-y)/dy
            near,far=max(near,min(t0,t1)),min(far,max(t0,t1))
        if near<=far:
            return True
    return False

def contains(p,rects):
    return any(a<=p[0]<=c and b<=p[1]<=d for a,b,c,d in rects)

class Navigation:
    def __init__(self,walls,iron,water,amphibious):
        self.iron=boxes(iron)
        self.soft=boxes(walls)
        self.solid=self.soft+self.iron
        obstacles=walls+iron+(() if amphibious else water)
        self.walk=boxes(obstacles,.451)
        self.rectilinear=all(float(v).is_integer() for r in obstacles for v in r)
        blocked=set()
        for xmin,ymin,xmax,ymax in self.walk:
            for x in range(max(0,math.ceil(xmin-.5)),min(W-1,math.floor(xmax-.5))+1):
                for y in range(max(0,math.ceil(ymin-.5)),min(H-1,math.floor(ymax-.5))+1):
                    blocked.add(x*H+y)
        self.free=set(range(W*H))-blocked
        self.edges={}
        self.fields={}

    def neighbors(self,i):
        if i in self.edges:
            return self.edges[i]
        x,y=divmod(i,H)
        nodes=[]
        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,-1),(1,-1),(-1,1)):
            xx,yy=x+dx,y+dy
            j=xx*H+yy
            if not (0<=xx<W and 0<=yy<H and j in self.free):
                continue
            if dx and dy and (xx*H+y not in self.free or x*H+yy not in self.free):
                continue
            if not self.rectilinear and intersects(CENTRES[i],CENTRES[j],self.walk):
                continue
            nodes.append(j)
        self.edges[i]=nodes
        return nodes

    def nearest(self,p,reachable=False):
        x,y=min(W-1,max(0,int(p[0]))),min(H-1,max(0,int(p[1])))
        i=x*H+y
        if i in self.free and (not reachable or not intersects(p,CENTRES[i],self.walk)):
            return i
        for radius in (1,3,7,33):
            opts=(xx*H+yy for xx in range(max(0,x-radius),min(W,x+radius+1))
                  for yy in range(max(0,y-radius),min(H,y+radius+1)) if xx*H+yy in self.free)
            for j in sorted(opts,key=lambda j:math.dist(p,CENTRES[j])):
                if not reachable or not intersects(p,CENTRES[j],self.walk):
                    return j
            if reachable and radius>=3:
                return None
        return None

    def waypoint(self,p,destination):
        goal=point(destination)
        if not intersects(p,goal,self.walk):
            return goal
        dst=self.nearest(goal)
        src=self.nearest(p,True)
        if dst is None or src is None:
            return p
        if dst not in self.fields:
            if len(self.fields)>=72:
                self.fields.pop(next(iter(self.fields)))
            self.fields[dst]=({dst:dst},deque([dst]))
        parents,fringe=self.fields[dst]
        while src not in parents and fringe:
            cur=fringe.popleft()
            for j in self.neighbors(cur):
                if j not in parents:
                    parents[j]=cur
                    fringe.append(j)
        if src not in parents:
            # Objective in a disconnected pocket. Approach the nearest accessible bank.
            seen={src:src}
            queue=deque([src])
            best=src
            bd=math.dist(CENTRES[src],goal)
            while queue:
                cur=queue.popleft()
                for j in self.neighbors(cur):
                    if j in seen:
                        continue
                    seen[j]=j if cur==src else seen[cur]
                    queue.append(j)
                    d=math.dist(CENTRES[j],goal)
                    if d<bd:
                        bd,best=d,j
            return CENTRES[seen[best]]
        cur=src
        waypoint=CENTRES[src]
        for _ in range(5):
            nxt=parents[cur]
            if nxt==cur or intersects(p,CENTRES[nxt],self.walk):
                break
            cur=nxt
            waypoint=CENTRES[cur]
        return waypoint

@lru_cache(maxsize=18)
def terrain(walls,iron,water,amphibious):
    return Navigation(walls,iron,water,amphibious)

