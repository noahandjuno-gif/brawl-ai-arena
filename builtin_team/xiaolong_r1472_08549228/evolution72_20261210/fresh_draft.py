"""Independent full-roster value model with no incumbent priors and selectable matchup emphasis."""
from functools import lru_cache
import sim2d as e
from xiaolong_r1472_08549228 import coach
from xiaolong_r1472_08549228.evolution72_20261210.draftsearch import H,Search,value
from xiaolong_r1472_08549228.evolution72_20261210.relations import bonds,versus
class ColdSearch(Search):
    @lru_cache(maxsize=80)
    def base_values(self,mid,blend):
        return tuple(value(coach.individual(mid,h),self.w) for h in H)
    @lru_cache(maxsize=18)
    def edges(self,mode,blend):
        cfg=self.profiles[mode];ally=cfg.get("ally",1);foe=cfg.get("foe",1)
        return ([[ally*value(bonds(mode,a,b),self.w) for b in H] for a in H],
                [[foe*value(versus(mode,a,b),self.w) for b in H] for a in H])
class LeaguePolicy:
    def __init__(self,old,learned,fresh,profiles):
        self.w=learned;self.profiles=profiles;self.previous=old;self.fitted=fresh
        self.local=Search(old,learned,profiles)
        self.cold=ColdSearch(old,fresh,profiles)
    def builtin(self,mid):
        return self.cold if self.profiles.get(e.MAPS[mid]["mode"],{}).get("fresh") else self.local
    @lru_cache(maxsize=12)
    def specialist(self,ally,enemy):
        return ColdSearch(self.previous,self.fitted,{m:{"ally":ally,"foe":enemy} for m in e.MODE_SETTINGS})
    @lru_cache(maxsize=12000)
    def cached(self,mid,ours,enemy,bans,action,first):
        profile=self.profiles.get(e.MAPS[mid]["mode"],{})
        cfg=profile.get("restart",{}).get(mid,{}).get("first" if first else "second")
        if not cfg:return self.builtin(mid).cached(mid,ours,enemy,bans,action,first)
        field=[h for h in H if h not in ours+enemy+bans]
        model=self.specialist(cfg["ally"],cfg["foe"]) if cfg.get("fresh") else self.local
        return model.rank(mid,ours,enemy,field,action,first,cfg)
    def draft(self,obs):
        side=obs["you"]
        return self.cached(obs["map"],tuple(obs["picks"][side]),tuple(obs["picks"][e.other(side)]),tuple(obs["bans"]),obs["draft_action"],obs["first"]==side)[0][1]
