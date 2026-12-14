from functools import lru_cache
from xiaolong_r1472_08549228 import coach
def pair(a,b):return a+"/"+b if a<b else b+"/"+a
def side(a,b):return 1 if a<b else -1
@lru_cache(maxsize=16000)
def features(mid,h):
    return coach.individual(mid,h)
@lru_cache(maxsize=160000)
def bonds(mode,a,b):
    p=pair(a,b); ra,rb=coach.ROLE[a],coach.ROLE[b]
    return (("P/"+p,.52),("PM/"+mode+"/"+p,.23),("pr/"+a+"/"+rb,.24),("pr/"+b+"/"+ra,.24))
@lru_cache(maxsize=160000)
def versus(mode,a,b):
    p=pair(a,b);s=side(a,b);ra,rb=coach.ROLE[a],coach.ROLE[b]
    return (("V/"+p,.66*s),("VM/"+mode+"/"+p,.29*s),("vr/"+a+"/"+rb,.29),("vr/"+b+"/"+ra,-.29))
