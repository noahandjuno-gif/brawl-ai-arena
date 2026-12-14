import json
from pathlib import Path
from xiaolong_r1472_08549228.league51 import policy,advanced,recovery
choose_loadout=policy.choose_loadout
draft=policy.draft
recommend_bp=policy.recommend_bp
mods=json.loads(Path(__file__).with_name('admission.json').read_text())["selected"]

def act(obs):
    return recovery.recover(obs,advanced.adjust(obs,mods.get(obs['mode'],0)))
