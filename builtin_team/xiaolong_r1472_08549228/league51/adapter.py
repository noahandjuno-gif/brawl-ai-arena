"""Translate the v4.7.19 inventory for the current public policy."""
from xiaolong_r1472_08549228.league51 import frozen
draft=frozen.draft
choose_loadout=frozen.choose_loadout
recommend_bp=frozen.recommend_bp

def act(obs):
    units=obs["field"]["units"]
    changes={k:dict(u,sirius_shadows=len(u["sirius_shadows"])) for k,u in units.items() if isinstance(u.get("sirius_shadows"),list)}
    if changes:obs=dict(obs,field=dict(obs["field"],units={**units,**changes}))
    return frozen.act(obs)
