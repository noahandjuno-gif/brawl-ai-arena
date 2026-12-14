"""Search legal draft continuations to two full lineups using a learned game value."""
import json
from functools import lru_cache
from pathlib import Path
from xiaolong_r1472_08549228 import coach
import sim2d as e
from xiaolong_r1472_08549228.evolution72_20261210.relations import bonds,versus
OUT=Path(__file__).resolve().parent
H=tuple(sorted(e.ROSTER)); INDEX={h:i for i,h in enumerate(H)}
def value(feat,w):return sum(w.get(k,0.)*v for k,v in feat)
class Search:
    def __init__(self,base,coef,profiles):
        self.base=base;self.w=coef;self.profiles=profiles
    @lru_cache(maxsize=112)
    def edges(self,mode,blend):
        root=coach.mode_model(self.base,mode)["coef"];pw=self.w
        friend=[];foe=[]
        for a in H:
            f=[];v=[]
            for b in H:
                p=coach.synergy(a,b);k,sg=coach.duel(a,b)
                f.append((1-blend)*.42*root.get(p,0)+blend*value(bonds(mode,a,b),pw)-(.15 if coach.ROLE[a]==coach.ROLE[b] else 0.))
                v.append((1-blend)*.40*sg*root.get(k,0)+blend*value(versus(mode,a,b),pw))
            friend.append(tuple(f));foe.append(tuple(v))
        return friend,foe
    @lru_cache(maxsize=512)
    def base_values(self,mid,blend):
        z=coach.mode_model(self.base,e.MAPS[mid]["mode"])
        bias=z.get("map_bias",{}).get(mid,{})
        prior=coach.draft_rows(mid,[],[],H,z["coef"],bias)
        scores={h:s for s,h,_ in prior}
        return tuple((1-blend)*scores[h]+blend*(value(coach.individual(mid,h),self.w)+.25*bias.get(h,0.)) for h in H)
    def rank(self,mid,ours,enemy,available,action,first,cfg):
        b,depth=cfg["blend"],cfg["depth"]
        base=self.base_values(mid,b);f,v=self.edges(e.MAPS[mid]["mode"],b)
        bias=cfg.get("bias",{}).get(mid,{})
        us=[INDEX[h] for h in ours];them=[INDEX[h] for h in enemy]
        field=[INDEX[h] for h in available]
        def scores(a,r):
            return {h:base[h]+bias.get(H[h],0.)+sum(f[h][j] for j in a)+sum(v[h][j] for j in r) for h in field}
        mine,its=scores(us,them),scores(them,us)
        order=[1,-1,-1,1,1,-1] if first else [-1,1,1,-1,-1,1]
        order=order[len(us)+len(them):]
        if action=="ban":order=([2,-2] if first and len(field)==len(H) else [2])+order
        if not order or (action=="pick" and order[0]!=1):
            order=[1]+[-1]*(3-len(them))+[1]*max(0,2-len(us))
        start=order[0];mine_sorted=sorted(field,key=mine.get,reverse=True);its_sorted=sorted(field,key=its.get,reverse=True)
        short=list(dict.fromkeys(mine_sorted[:15]+its_sorted[:15]))
        def follow(idx,pool,plus,minus):
            if idx==len(order) or not pool:return 0.
            turn=order[idx];points=plus if turn>0 else minus
            rank=(minus if turn>0 else plus) if abs(turn)==2 else points
            breadth=2 if idx<=depth else 1
            options=sorted(pool,key=rank.__getitem__,reverse=True)[:breadth+(1 if abs(turn)==2 else 0)]
            return (max if turn>0 else min)(branch(idx,h,pool,plus,minus) for h in options)
        def branch(idx,h,pool,plus,minus):
            turn=order[idx];remaining=[k for k in pool if k!=h]
            if abs(turn)==2:return follow(idx+1,remaining,plus,minus)
            gain=plus[h] if turn>0 else -minus[h]
            if idx==len(order)-1:return gain
            if turn>0:
                a={k:plus[k]+f[k][h] for k in remaining};z={k:minus[k]+v[k][h] for k in remaining}
            else:
                a={k:plus[k]+v[k][h] for k in remaining};z={k:minus[k]+f[k][h] for k in remaining}
            return gain+follow(idx+1,remaining,a,z)
        rank=its if action=="ban" else mine
        opts=list(dict.fromkeys(sorted(field,key=rank.get,reverse=True)[:8]+(mine_sorted[:3] if action=="ban" else its_sorted[:3])))
        if cfg.get("all_roots"):opts=field
        rows=[]
        for h in opts:
            predicted=branch(0,h,short,mine,its)
            # Regularize the full-roster counterfactual by the one-pick estimate.
            s=predicted+cfg.get("greedy",.45)*rank[h]
            rows.append((s,H[h],[f"完整阵容推演 {predicted:+.2f}",f"当前英雄边际评分 {rank[h]:+.2f}"]))
        rows.sort(reverse=True)
        return rows
    def draft(self,obs):
        side=obs["you"]
        return self.cached(obs["map"],tuple(obs["picks"][side]),tuple(obs["picks"][e.other(side)]),
                           tuple(obs["bans"]),obs["draft_action"],obs["first"]==side)[0][1]
    @lru_cache(maxsize=24000)
    def cached(self,mid,us,them,bans,act,first):
        cfg=self.profiles.get(e.MAPS[mid]["mode"],{"legacy":True})
        cfg=cfg.get("by_map",{}).get(mid,{}).get("first" if first else "second",cfg)
        avail=[h for h in H if h not in us and h not in them and h not in bans]
        if cfg.get("legacy"):
            return coach.rank_position(mid,us,them,avail,act,first,coach.mode_model(self.base,e.MAPS[mid]["mode"]))
        return self.rank(mid,us,them,avail,act,first,cfg)
