"""Regularized draft value function and context-dependent opening table."""
from functools import lru_cache
from itertools import combinations
from math import sqrt
import sim2d as e
from xiaolong_r1472_08549228.league51 import adapter as base

@lru_cache(160)
def terrain(mid):
    g=e.map_geometry(mid)
    z=[sum(w*h for x,y,w,h in g[k])/693 for k in ('walls','indestructible_walls','cover','water')]
    return tuple(min(1.4,max(-1.4,(x-m)/d)) for x,m,d in zip(z,[.09,.04,.12,.045],[.07,.06,.1,.065]))+(float(len(g['sites'])>1),)

def role(h):
    hp,_,reach,_,_,_=e.roster_stats(h)
    t=e.ROSTER[h]['role']
    if t=='Assassin':return 'dive'
    if hp>=9500 or t=='Tank':return 'tank'
    if t=='Artillery':return 'lob'
    if reach>=9 or t=='Marksman':return 'sniper'
    if t=='Support':return 'support'
    return 'mid'
ROLES={h:role(h) for h in e.ROSTER}

def features(mid,us,them):
    mode=e.MAPS[mid]['mode']
    land=terrain(mid)
    for team,other,sign in ((us,them,1),(them,us,-1)):
        for h in team:
            yield h,sign
            yield mode+':'+h,1.16*sign
            for i,v in enumerate(land):
                if v:yield h+'@'+str(i),v*.34*sign
            for g in other:
                yield h+'>'+ROLES[g],.34*sign
                yield h+'!'+g,.34*sign
        for a,b in combinations(sorted(team),2):
            yield a+'+'+b,.46*sign
            yield '+'.join(sorted([ROLES[a],ROLES[b]]))+mode,.27*sign

def value(weights,mid,ours,opponents):
    return sum(weights.get(k,0)*x for k,x in features(mid,ours,opponents))

def key(mid,action,bans,ours,foes):
    return '|'.join((mid,action,','.join(bans),','.join(ours),','.join(foes)))
def counter(h,foes):
    roles=[ROLES[x] for x in foes]
    rules=(('tank',{'colette','emz','shelly','griff','gale','lou','spike','bea','nita','bull'},'压制前排'),
           ('dive',{'shelly','bull','doug','jacky','gale','frank','buster','tara','chester','clancy'},'拦截突进'),
           ('sniper',{'mico','mortis','lily','edgar','darryl','nani','piper','kenji','fang'},'突进或射程反制'))
    for r,hs,note in rules:
        if r in roles and h in hs:return .26*roles.count(r),note
    return 0,None

def rank(model,mid,bans,ours,foes,action,top_n=5):
    prior=base.recommend_bp(mid,list(bans),list(ours),list(foes),action,top_n=111)
    preferred=model["book"].get(key(mid,action,bans,ours,foes))
    weights=model['w']
    us,them=(foes,ours) if action=='ban' else (ours,foes)
    res=[]
    base_v=value(weights,mid,us,them)
    for i,ent in enumerate(prior['recommendations']):
        h=ent['hero']
        if h in bans or h in us or h in them:continue
        learned=value(weights,mid,[*us,h],them)-base_v
        extra,note=counter(h,them)
        strength=.53 if action=='ban' else .72
        score=learned+extra+strength*max(-3,min(3,ent['score']))-.045*min(i,22)
        reasons=[f"新引擎阵容估值 {learned:+.2f}"]
        if note:reasons.append(note)
        if preferred and preferred[0]==h:
            score+=8
            reasons.insert(0,"该选禁局面经过换边对局筛选")
        res.append(dict(ent,score=round(score,4),reasons=reasons+list(ent['reasons'])[:1]))
    res.sort(key=lambda a:-a['score'])
    return dict(prior,recommendations=res[:top_n])
