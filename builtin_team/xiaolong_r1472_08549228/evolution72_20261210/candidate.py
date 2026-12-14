TEAM_NAME = "内置战队"

import json
from pathlib import Path
from functools import lru_cache
from xiaolong_r1472_08549228.evolution72_20261210.lineup_route import resolve
import sim2d as e
from xiaolong_r1472_08549228 import coach
from xiaolong_r1472_08549228.evolution72_20261210 import battle
from xiaolong_r1472_08549228.evolution72_20261210.draftsearch import H
from xiaolong_r1472_08549228.evolution72_20261210.fresh_draft import LeaguePolicy
ROOT=Path(__file__).resolve().parent
OLD=json.loads((ROOT.parent/"weights.json").read_text())
def read(name):return json.loads((ROOT/name).read_text())
MODELS={m:coach.mode_model(OLD,m) for m in e.MODE_SETTINGS}
FRESH=read("fresh_fit.json")["coef"]
SEARCH=LeaguePolicy(OLD,read("draftfit.json")["coef"],FRESH,read("bp_final.json"))
MICRO=read("micro_final.json")
ROUTES=read("route_model.json")
SCALES=read("route_scales.json")
GPU_SLOTS=read("gpu_map_slots.json") if (ROOT/"gpu_map_slots.json").is_file() else {}
from xiaolong_r1472_08549228.evolution72_20261210 import spaceplay
spaceplay.resource()
if (ROOT/"gpu_spaces.json").is_file():spaceplay.gpu_points()
CTRL=battle.Controller()
def draft(obs):
    return SEARCH.draft(obs)
def recommend_bp(map_id,bans=(),ours=(),enemy=(),action="pick",top_n=5):
    if map_id not in e.MAPS or action not in ("ban","pick"):raise ValueError("需要有效地图和 pick 或 ban。")
    info=e.MAPS[map_id];first=not bans if action=="ban" else (len(ours),len(enemy)) in ((0,0),(1,2),(2,2))
    ranked=SEARCH.cached(map_id,tuple(ours),tuple(enemy),tuple(bans),action,first)
    if len(ranked)<top_n:
        used=set(bans)|set(ours)|set(enemy)
        extra=coach.rank_position(map_id,ours,enemy,[h for h in H if h not in used],action,first,MODELS.get(info["mode"],OLD))
        prior={r[1] for r in ranked};ranked=list(ranked)
        floor=ranked[-1][0] if ranked else 0.
        for i,(v,h,tags) in enumerate(extra):
            if h not in prior:ranked.append((floor-(i+1)*.001,h,["扩展候选排序",*tags]))
    rec=[{"hero":h,"name":e.ROSTER[h]["name"],"role":e.ROSTER[h]["roleCn"],"score":round(v,3),"reasons":tags}
         for v,h,tags in ranked[:max(0,top_n)]]
    return {"map":map_id,"map_name":info["name"],"mode":info["modeCn"],"action":action,
            "bans":list(bans),"ours":list(ours),"enemy":list(enemy),"recommendations":rec}
def choose_loadout(obs):
    mode=obs["mode"];model=MODELS.get(mode,OLD)
    return coach.select_loadout(obs,model["coef"],coach.gear_adjustment(model,mode))
@lru_cache(maxsize=4096)
def settings(mode,mid,us,them,side):
    if mode not in MICRO:return battle.DEFAULT|OLD["micro"].get(mode,{})
    profile=MICRO[mode]
    default=profile.get("by_map",{}).get(mid,profile.get("default",profile))
    selected=resolve(ROUTES[mode],mid,us,them,side,default,SCALES[mode])
    if side in GPU_SLOTS.get(mid,()):selected=selected|{"atlas":"gpu"}
    return battle.DEFAULT|OLD["micro"].get(mode,{})|selected
def control(obs,ctrl):
    s=obs["you"];roster=obs["picks"]
    tune=settings(obs["mode"],obs["map"],tuple(roster[s]),tuple(roster[e.other(s)]),s)
    return ctrl.act(obs,tune)
def act(obs):
    return control(obs,CTRL)
