TEAM_NAME = "内置战队"

import gzip
import hashlib
import json
from pathlib import Path
import sys

_here = Path(__file__).resolve().parent
if str(_here) not in sys.path:
    sys.path.insert(0, str(_here))

from xiaolong_r1472_08549228.run72.finalist import Agent

ENGINE = "522734d13e37f7db55b6900771a19102d478c4622e65c0ca02c2d83f252aa6f0"
MODEL_SHA256 = "08549228b131205311f5413bfa0cc9ac8b57ae3d5f5dd91db72f47005c406a0f"
_raw = gzip.decompress((_here / "weights.json.gz").read_bytes())
if hashlib.sha256(_raw).hexdigest() != MODEL_SHA256:
    raise ValueError("R1472 权重校验失败")
_agent = Agent(json.loads(_raw))
del _raw

draft = _agent.draft
choose_loadout = _agent.choose_loadout
act = _agent.act
recommend_bp = _agent.recommend_bp
