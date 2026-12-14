TEAM_NAME = "内置战队"

from pathlib import Path
import json
from xiaolong_r1472_08549228.league51 import adapter, strategy, micro

model=json.loads(Path(__file__).with_name("model.json").read_text())
def choose_loadout(obs):
    configs=adapter.choose_loadout(obs)
    return {uid:{k+"_idx" if k in ("star_power","gadget") else k:v for k,v in cfg.items()}
            for uid,cfg in configs.items()}

def recommend_bp(map_id,bans,ours,enemy,action="pick",top_n=5):
    return strategy.rank(model,map_id,bans,ours,enemy,action,top_n)

def draft(obs):
    us=obs["you"];them="B" if us=="A" else "A"
    mid=obs['map'];a=obs['draft_action'];b=obs['bans'];x=obs['picks'][us];y=obs['picks'][them]
    k=strategy.key(mid,a,b,x,y)
    pref=model['book'].get(k)
    if pref and pref[0] in obs['available']:return pref[0]
    recs=recommend_bp(mid,b,x,y,a,111)['recommendations']
    return next((r["hero"] for r in recs if r['hero'] in obs['available']),obs['available'][0])

def act(obs):
    return micro.control(obs,model["masks"].get(obs["mode"],0))
