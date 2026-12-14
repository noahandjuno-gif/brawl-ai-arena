"""Choose a team movement policy once per draft, using the publicly announced lineups."""
from functools import lru_cache
from xiaolong_r1472_08549228 import coach
@lru_cache(maxsize=10000)
def line(heroes):
    stats=[coach.STAT[h] for h in heroes]
    a={"one":1.}
    for h,s in zip(heroes,stats):
        a["h:"+h]=.65
        key="r:"+coach.ROLE[h];a[key]=a.get(key,0.)+.47
        for t in coach.MECH[h]:
            k="t:"+t;a[k]=a.get(k,0.)+.18
    a.update(range=(sum(s[2] for s in stats)/3-6.5)*.28,health=(sum(s[0] for s in stats)/3-7700)/2900,
             close=sum(s[2]<5. for s in stats)*.42,long=sum(s[2]>=8 for s in stats)*.38)
    return a
@lru_cache(maxsize=30000)
def features(mid,ours,enemy,side):
    a=line(ours);b=line(enemy)
    f=[("intercept",1.),("side",.2 if side=="A" else -.2)]
    f.extend(("us/"+k,v) for k,v in a.items())
    f.extend(("foe/"+k,v) for k,v in b.items())
    wall,iron,bush,water,sites=coach.terrain_features(mid)
    f.extend((("wall",wall*3),("iron",iron*4),("bush",bush*3),("water",water*4),("sites",sites*.4)))
    for i in ("range","health","close","long"):
        for j in ("range","health","close","long"):f.append((i+"/"+j,.30*a[i]*b[j]))
    return tuple(f)
def resolve(models,mid,ours,enemy,side,default,scale):
    if not models or not scale:return default
    f=features(mid,tuple(sorted(ours)),tuple(sorted(enemy)),side)
    def value(k):
        row=models[k]
        v=sum(row["weights"].get(key,0.)*x for key,x in f)
        return v*scale+row["prior"]+(.012 if row["config"]==default else 0.)
    return models[max(models,key=value)]["config"]
