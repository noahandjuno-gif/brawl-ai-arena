TEAM_NAME = "内置战队"

import json
from pathlib import Path

import sim2d
from builtin_team.coach import gear_adjustment, mode_model, rank_position, select_loadout
from builtin_team.tactics import Controller, DEFAULT

_WEIGHTS = json.loads(Path(__file__).with_name("weights.json").read_text(encoding="utf-8"))
_MODELS = {mode: mode_model(_WEIGHTS, mode) for mode in sim2d.MODE_SETTINGS}
_MICRO = {mode: DEFAULT | params for mode, params in _WEIGHTS.get("micro", {}).items()}
_controller = Controller()


def _ranking(map_id, ours, enemy, available, action, first):
    mode = sim2d.MAPS[map_id]["mode"]
    return rank_position(map_id, ours, enemy, available, action, first, _MODELS.get(mode, _WEIGHTS))


def draft(obs):
    """根据官方 BP 观测、先后手与阵容返回一个合法英雄 ID。"""
    side = obs["you"]
    ranking = _ranking(
        obs["map"], obs["picks"][side], obs["picks"][sim2d.other(side)],
        obs["available"], obs["draft_action"], obs.get("first") == side,
    )
    return ranking[0][1]


def recommend_bp(map_id, bans=(), ours=(), enemy=(), action="pick", top_n=5):
    """返回官方 BP 命令所需的地图信息、推荐顺序、分数与理由。"""
    if map_id not in sim2d.MAPS or action not in ("ban", "pick"):
        raise ValueError("需要有效地图 ID 和 pick 或 ban。")
    used = set(bans) | set(ours) | set(enemy)
    available = [hero for hero in sim2d.ROSTER if hero not in used]
    first = action == "pick" and (len(ours), len(enemy)) in ((0, 0), (1, 2), (2, 2))
    ranking = _ranking(map_id, ours, enemy, available, action, first)
    info = sim2d.MAPS[map_id]
    recommendations = []
    for score, hero, reasons in ranking[:max(0, top_n)]:
        entry = sim2d.ROSTER[hero]
        recommendations.append({
            "hero": hero, "name": entry["name"], "role": entry["roleCn"],
            "score": round(score, 3), "reasons": reasons,
        })
    return {
        "map": map_id, "map_name": info["name"], "mode": info["modeCn"],
        "action": action, "bans": list(bans), "ours": list(ours), "enemy": list(enemy),
        "recommendations": recommendations,
    }


def choose_loadout(obs):
    """引擎将提交键 star_power 和 gadget 的整数值写入对应的 *_idx 字段。"""
    mode = obs["mode"]
    model = _MODELS.get(mode, _WEIGHTS)
    return select_loadout(obs, model["coef"], gear_adjustment(model, mode))


def act(obs):
    """每 0.2 秒根据本方观测为所有存活队员下达行动。"""
    return _controller.act(obs, _MICRO.get(obs["mode"], DEFAULT))

