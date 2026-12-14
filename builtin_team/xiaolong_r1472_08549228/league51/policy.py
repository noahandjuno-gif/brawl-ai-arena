"""Deployment: exact-context openings, contextual ranking and selected micro policies."""
import json
from pathlib import Path
from xiaolong_r1472_08549228.league51 import candidate,space

draft=candidate.draft
choose_loadout=candidate.choose_loadout
recommend_bp=candidate.recommend_bp
deployment=json.loads(Path(__file__).with_name('deployment.json').read_text())
def act(obs):
    return space.routed(obs,deployment["masks"].get(obs["mode"],0),deployment["routes"].get(obs["map"],0))
