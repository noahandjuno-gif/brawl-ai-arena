"""Advanced tactical micro (dodging, strafing, lead aiming, bush scouting), deep BP coach, and custom team.py loader."""
import importlib.util
import json
import math
from copy import deepcopy
from pathlib import Path

import sim2d as e


_TEAM_CACHE = {}


def _load_team_module(path_str):
    resolved = str(Path(path_str).resolve())
    mod = _TEAM_CACHE.get(resolved)
    if mod is not None:
        return mod
    spec = importlib.util.spec_from_file_location(f"custom_team_{abs(hash(resolved))}", resolved)
    if spec is None or spec.loader is None:
        raise ValueError(f"无法加载自定义战队模块：{path_str}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not callable(getattr(mod, "draft", None)) or not callable(getattr(mod, "act", None)):
        raise ValueError(f"{path_str} 必须实现 draft(obs) 和 act(obs) 两个函数。")
    _TEAM_CACHE[resolved] = mod
    return mod


CORE_MODES = ("gemGrab", "brawlBall", "hotZone", "heist", "knockout", "bounty")

STYLES = {
    "balanced": {},
    "pressure": {"range": .74, "risk": .30, "relay": .35, "dodge": 1.1, "strafe": .95, "lead": 1.0, "reach": .75, "speed": 1.1},
    "control": {"relay": .82, "risk": .85, "range": .92, "dodge": 1.35, "strafe": 1.05, "scout": 1.1, "diversity": .85, "counter": 1.2},
}
PILOT = {
    "relay": .52,
    "risk": .55,
    "range": .86,
    "dodge": 1.0,
    "strafe": .85,
    "lead": .9,
    "scout": .75,
    "focus_low": .9,
    "focus_obj": 1.0,
}
COACH = {
    "map_weight": 1.7,
    "diversity": .7,
    "reach": .65,
    "speed": .85,
    "wall_artillery": .9,
    "water_trait": 1.1,
    "bush_scout": .8,
    "counter": .9,
    "ban_power": 1.0,
}
FIELDS = {"pilot": PILOT, "coach": COACH}
BOUNDS = {
    "relay": (0, 1.5),
    "risk": (0, 1.5),
    "range": (.45, 1.05),
    "dodge": (0, 2.0),
    "strafe": (0, 1.5),
    "lead": (0, 1.5),
    "scout": (0, 1.5),
    "focus_low": (0, 2.0),
    "focus_obj": (0, 2.0),
    "map_weight": (0, 5.0),
    "diversity": (0, 2.5),
    "reach": (0, 2.5),
    "speed": (0, 2.5),
    "wall_artillery": (0, 3.0),
    "water_trait": (0, 3.0),
    "bush_scout": (0, 3.0),
    "counter": (0, 3.0),
    "ban_power": (0, 3.0),
}
MODE_COACH_KEYS = ("map_weight", "reach", "speed", "wall_artillery", "bush_scout", "counter")
HERO_BIAS_BOUND = (-3.0, 3.0)


def baseline(style="balanced"):
    options = STYLES[style]
    return {
        "protocol": e.PROTOCOL,
        "balance": e.BALANCE,
        **{
            group: dict(values) | {k: v for k, v in options.items() if k in values}
            for group, values in FIELDS.items()
        },
        "mode_coach": {},
        "hero_bias": {},
    }


def load(path):
    result = baseline()
    if path is None:
        return result
    if str(path) in ("builtin", "builtin_team"):
        builtin_py = Path(__file__).with_name("builtin_team") / "team.py"
        if builtin_py.is_file():
            path = str(builtin_py)
        else:
            return result
    p_obj = Path(path)
    if p_obj.suffix == ".py":
        resolved = str(p_obj.resolve())
        mod = _load_team_module(resolved)
        tname = getattr(mod, "TEAM_NAME", None)
        out = {"protocol": e.PROTOCOL, "balance": e.BALANCE, "custom_team": resolved}
        if isinstance(tname, str) and tname.strip():
            out["name"] = tname.strip()
        return out
    raw = json.loads(p_obj.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("protocol") != e.PROTOCOL:
        raise ValueError("2D 策略需要 protocol: 2。")
    for group, defaults in FIELDS.items():
        weights = raw.get(group, {})
        if not isinstance(weights, dict) or set(weights) - set(defaults):
            raise ValueError(group + " 有未知字段。")
        for key, value in weights.items():
            low, high = BOUNDS[key]
            if type(value) not in (int, float) or not low <= value <= high:
                raise ValueError(f"{group}.{key} 需要为 {low} 至 {high} 的数字。")
        result[group].update(weights)
    if "mode_coach" in raw:
        mc = raw["mode_coach"]
        if not isinstance(mc, dict):
            raise ValueError("mode_coach 必须是按模式名映射的对象。")
        clean_mc = {}
        for mode_name, overrides in mc.items():
            if not isinstance(overrides, dict) or set(overrides) - set(COACH):
                raise ValueError(f"mode_coach.{mode_name} 有未知字段。")
            clean_ov = {}
            for k, v in overrides.items():
                low, high = BOUNDS[k]
                if type(v) not in (int, float) or not low <= v <= high:
                    raise ValueError(f"mode_coach.{mode_name}.{k} 超出范围 {low}..{high}。")
                clean_ov[k] = float(v)
            clean_mc[mode_name] = clean_ov
        result["mode_coach"] = clean_mc
    if "hero_bias" in raw:
        hb = raw["hero_bias"]
        if not isinstance(hb, dict):
            raise ValueError("hero_bias 必须是英雄 ID 到偏置分的对象。")
        clean_hb = {}
        lo, hi = HERO_BIAS_BOUND
        for hid, v in hb.items():
            if hid not in e.ROSTER:
                raise ValueError(f"hero_bias 包含未知英雄：{hid}")
            if type(v) not in (int, float) or not lo <= v <= hi:
                raise ValueError(f"hero_bias.{hid} 需要为 {lo} 至 {hi} 的数字。")
            clean_hb[hid] = float(v)
        result["hero_bias"] = clean_hb
    return result


def mutate(profile, rng):
    new = {
        "protocol": profile["protocol"],
        "balance": profile.get("balance", e.BALANCE),
        "pilot": dict(profile["pilot"]),
        "coach": dict(profile["coach"]),
        "mode_coach": {m: dict(v) for m, v in profile.get("mode_coach", {}).items()},
        "hero_bias": dict(profile.get("hero_bias", {})),
    }
    roll = rng.random()
    if roll < 0.42:
        # Mutate pilot micro weights
        for key in rng.sample(list(PILOT), rng.randint(1, 2)):
            low, high = BOUNDS[key]
            val = new["pilot"][key] + rng.gauss(0, (high - low) * .16)
            new["pilot"][key] = round(max(low, min(high, val)), 4)
    elif roll < 0.76:
        # Mutate global coach weights
        for key in rng.sample(list(COACH), rng.randint(1, 2)):
            low, high = BOUNDS[key]
            val = new["coach"][key] + rng.gauss(0, (high - low) * .16)
            new["coach"][key] = round(max(low, min(high, val)), 4)
    elif roll < 0.90:
        # Mutate mode-specific coach override
        mode = rng.choice(CORE_MODES)
        key = rng.choice(MODE_COACH_KEYS)
        low, high = BOUNDS[key]
        base_val = new["mode_coach"].get(mode, {}).get(key, new["coach"][key])
        val = round(max(low, min(high, base_val + rng.gauss(0, (high - low) * .18))), 4)
        new["mode_coach"].setdefault(mode, {})[key] = val
    else:
        # Mutate per-hero meta bias for 1-3 heroes
        lo, hi = HERO_BIAS_BOUND
        for hid in rng.sample(list(e.ROSTER), rng.randint(1, 3)):
            cur = new["hero_bias"].get(hid, 0.0)
            val = round(max(lo, min(hi, cur + rng.gauss(0, .55))), 4)
            new["hero_bias"][hid] = val
    return new


def _effective_coach_weights(profile, mode):
    w = dict(profile["coach"])
    mc = profile.get("mode_coach", {}).get(mode)
    if mc:
        w.update(mc)
    return w


def rate_hero_detail(map_id, hero, taken, enemy_picks, profile, is_ban=False):
    info = e.MAPS[map_id]
    mode = info["mode"]
    weights = _effective_coach_weights(profile, mode)
    bias_map = profile.get("hero_bias", {})
    wall_amount, grass_amount, water = info["density"]

    prof = e.ROSTER[hero]
    kind = prof["role"]
    mechs = e.hero_mechs(hero)
    stype = e.hero_super(hero)
    hp, speed, reach, damage, _, interval = e.roster_stats(hero)
    dps = damage / max(0.35, interval)
    reasons = []

    map_eff = info["effect"].get(hero, 0) / 35 * weights["map_weight"]
    bias = bias_map.get(hero, 0.0)
    base_stat = hp * .000065 + (speed - 2.3) * 1.15 * weights["speed"] + dps * .00018 + reach * .20 * weights["reach"]
    value = map_eff + bias + base_stat
    if map_eff >= 0.7:
        reasons.append("该图历史胜率高")
    if bias >= 0.45:
        reasons.append("训练自学习 T0")

    # Terrain synergy
    terrain_bonus = 0.0
    if kind == "Marksman":
        terrain_bonus -= 3.2 * wall_amount
    if kind == "Tank":
        terrain_bonus += 1.5 * wall_amount + 0.8 * grass_amount
    if e.primary_reaches_over_wall(hero) or hero in e.WALL_BREAKERS:
        tb = 3.8 * wall_amount * weights["wall_artillery"]
        terrain_bonus += tb
        if tb >= 0.45:
            reasons.append("多墙图越墙/拆墙优势")
    if "water_walk" in mechs:
        wb = 5.5 * water * weights["water_trait"]
        terrain_bonus += wb
        if wb >= 0.35:
            reasons.append("水面通行优势")
    if "pierce" in mechs or "close_range_scale" in mechs or hero in e.STEALTH_HEROES:
        gb = 2.6 * grass_amount * weights["bush_scout"]
        terrain_bonus += gb
        if gb >= 0.45:
            reasons.append("多草图探草/隐身优势")
    value += terrain_bonus

    # Mode-intrinsic synergy
    if mode == "heist":
        value += dps * .00022 + (0.6 if hero in e.WALL_BREAKERS or stype == "summon" else 0.0)
        if dps >= 2600 or stype == "summon":
            reasons.append("金库高爆发/拆家")
    elif mode in e.FOOTBALL_MODES:
        value += hp * .00005 + (speed - 2.4) * .8 + (0.5 if hero in e.WALL_BREAKERS else 0.0)
        if hero in e.WALL_BREAKERS:
            reasons.append("足球拆门墙")
    elif mode in ("bounty", "knockout", "knockout5V5","deathmatch5v5"):
        value += reach * .14 + (0.5 if stype in ("pierce_beam", "leap") else 0.0)
        if reach >= 9.0:
            reasons.append("长手压制")
    elif mode == "hotZone":
        value += hp * .00004 + (0.55 if stype in ("heal", "shield", "summon") else 0.0)
        if stype in ("heal", "shield", "summon"):
            reasons.append("热区阵地续航")

    # Dynamic counter-pick against already-picked opponents
    if enemy_picks and not is_ban:
        cw = weights["counter"]
        e_tanks = sum(e.ROSTER[g]["role"] == "Tank" or e.roster_stats(g)[0] >= 9500 for g in enemy_picks)
        e_long = sum(e.roster_stats(g)[2] >= 8.5 for g in enemy_picks)
        e_slow = sum(e.roster_stats(g)[1] <= 2.35 for g in enemy_picks)
        e_short = sum(e.roster_stats(g)[2] <= 4.5 for g in enemy_picks)
        e_artillery = sum(e.ROSTER[g]["role"] == "Artillery" or e.primary_reaches_over_wall(g) for g in enemy_picks)
        e_stealth = sum(g in e.STEALTH_HEROES for g in enemy_picks)
        if e_tanks and (dps >= 2600 or "slow" in mechs or "close_range_scale" in mechs or reach >= 8.5):
            value += .48 * e_tanks * cw
            reasons.append("克制敌方高血坦克")
        if e_long and (e.primary_reaches_over_wall(hero) or stype in ("leap", "dash") or speed >= 2.75 or hero in e.STEALTH_HEROES):
            value += .45 * e_long * cw
            reasons.append("突进/越墙切敌方长手")
        if e_slow and (speed >= 2.65 or e.primary_reaches_over_wall(hero) or "bounce" in mechs):
            value += .55 * e_slow * cw
            reasons.append("高机动/越墙克制慢速炮台")
        if e_short and (reach >= 8.0 or "slow" in mechs):
            value += .42 * e_short * cw
            reasons.append("拉扯/减速风筝敌方近战")
        if e_artillery and (stype in ("leap", "dash") or hero in e.WALL_BREAKERS):
            value += .45 * e_artillery * cw
            reasons.append("拆墙/突脸反制敌方投手")
        if e_stealth and ("pierce" in mechs or "poison" in mechs or stype == "summon"):
            value += .38 * e_stealth * cw
            reasons.append("穿透/毒伤/召唤反隐")

    if is_ban:
        value *= weights["ban_power"]
    else:
        same_role = sum(e.ROSTER[g]["role"] == kind for g in taken)
        value -= weights["diversity"] * same_role
        if taken and same_role == 0:
            reasons.append("补齐阵容定位")
    return round(value, 3), reasons[:3]


def rate_hero(map_id, hero, taken, enemy_picks, profile, is_ban=False):
    return rate_hero_detail(map_id, hero, taken, enemy_picks, profile, is_ban=is_ban)[0]


def recommend_bp(profile, map_id, bans=(), ours=(), enemy=(), action="pick", top_n=5):
    """Real-time dynamic BP recommendation given current bans, ally picks, and enemy picks."""
    if map_id not in e.MAPS:
        raise ValueError(f"未知地图：{map_id}")
    if "custom_team" in profile:
        mod = _load_team_module(profile["custom_team"])
        if callable(getattr(mod, "recommend_bp", None)):
            return mod.recommend_bp(map_id, list(bans), list(ours), list(enemy), action=action, top_n=top_n)
        # Fallback: iteratively query draft(obs) to produce Top-N picks/bans
        used = set(bans) | set(ours) | set(enemy)
        recs = []
        avail = [h for h in e.ROSTER if h not in used]
        for _ in range(min(top_n, len(avail))):
            fake_obs = {
                "protocol": e.PROTOCOL, "map": map_id, "map_name": e.MAPS[map_id]["name"],
                "mode": e.MAPS[map_id]["mode"], "geometry": e.map_geometry(map_id),
                "phase": "draft", "role": "coach", "you": "A", "draft_action": action,
                "bans": list(bans), "picks": {"A": list(ours), "B": list(enemy)},
                "available": list(avail),
            }
            pick = mod.draft(fake_obs)
            if pick not in avail:
                break
            avail.remove(pick)
            recs.append({
                "hero": pick, "name": e.ROSTER[pick]["name"], "role": e.ROSTER[pick]["roleCn"],
                "score": round(top_n - len(recs), 2), "reasons": ["自定义 AI 教练实时决策"],
            })
        info = e.MAPS[map_id]
        return {
            "map": map_id, "map_name": info["name"], "mode": info["modeCn"],
            "action": action, "bans": list(bans), "ours": list(ours), "enemy": list(enemy),
            "recommendations": recs,
        }
    used = set(bans) | set(ours) | set(enemy)
    is_ban = action == "ban"
    scored = []
    for hid in e.ROSTER:
        if hid in used:
            continue
        score, reasons = rate_hero_detail(map_id, hid, list(ours), list(enemy), profile, is_ban=is_ban)
        scored.append((score, hid, reasons))
    scored.sort(key=lambda row: row[0], reverse=True)
    info = e.MAPS[map_id]
    return {
        "map": map_id,
        "map_name": info["name"],
        "mode": info["modeCn"],
        "action": action,
        "bans": list(bans),
        "ours": list(ours),
        "enemy": list(enemy),
        "recommendations": [
            {
                "hero": hid,
                "name": e.ROSTER[hid]["name"],
                "role": e.ROSTER[hid]["roleCn"],
                "score": score,
                "reasons": reasons or ["综合属性均衡"],
            }
            for score, hid, reasons in scored[:top_n]
        ],
    }


def coach(state, side, profile):
    _, visible_picks, _ = e.draft_view(state, side)
    taken = visible_picks[side]
    enemy_picks = [hero for team,heroes in visible_picks.items() if team!=side for hero in heroes]
    is_ban = e.draft_actor(state)[1] == "ban"
    # Support legacy callers passing only the coach weights dict
    if "coach" not in profile:
        profile = baseline() | {"coach": dict(COACH) | profile}
    return max(
        e.available(state),
        key=lambda hero: rate_hero(state["map"], hero, taken, enemy_picks, profile, is_ban=is_ban),
    )


def coach_report(profile, map_id=None, mode=None, top_n=10):
    """Export human-readable Ban & Pick recommendations for a map or all 6 core modes."""
    current_maps = [row["playable_map"] for row in e.ranked_rotation() if row["playable_map"]]
    if map_id:
        targets = [map_id]
    elif mode:
        pool = current_maps if mode in CORE_MODES else e.MAPS
        targets = [mid for mid in pool if e.MAPS[mid]["mode"] == mode][:3]
    else:
        targets = []
        for mode_id in CORE_MODES:
            representative = next((mid for mid in current_maps if e.MAPS[mid]["mode"] == mode_id), None)
            if representative:
                targets.append(representative)
    out = []
    for mid in targets:
        info = e.MAPS[mid]
        row = {"map": mid, "map_name": info["name"], "mode": info["modeCn"]}
        for action, field, limit in (("pick", "top_picks", top_n), ("ban", "top_bans", 5)):
            recommended = recommend_bp(profile, mid, action=action, top_n=limit)["recommendations"]
            row[field] = [{"hero": pick["hero"], "name": e.ROSTER[pick["hero"]]["name"],
                           "role": e.ROSTER[pick["hero"]]["roleCn"]} for pick in recommended[:limit]]
        out.append(row)
    return out


def waypoint(state, start, dst, hero=None):
    if e.can_move(state, start, dst, hero):
        return dst
    candidates = []
    blocks = state["geometry"]["walls"] + ([] if hero and "water_walk" in e.hero_mechs(hero) else state["geometry"].get("water", []))
    delta = e.RADIUS + .16
    for x, y, w, h in blocks:
        if min(abs(start[0] - x), abs(start[0] - (x + w))) > 6.0 and min(abs(dst[0] - x), abs(dst[0] - (x + w))) > 6.0:
            continue
        for pos in ([x - delta, y - delta], [x + w + delta, y - delta],
                    [x - delta, y + h + delta], [x + w + delta, y + h + delta]):
            if e.distance(start, pos) > .22 and e.can_move(state, start, pos, hero):
                viable = e.can_move(state, pos, dst, hero)
                candidates.append((e.distance(start, pos) + e.distance(pos, dst) + (0 if viable else 3.2), pos))
    if candidates:
        return min(candidates, key=lambda row: row[0])[1]
    # Local 8-direction detour around tight real-grid corridors
    ang0 = math.atan2(dst[1] - start[1], dst[0] - start[0])
    for turn in (0.45, -0.45, 0.95, -0.95, 1.5, -1.5, 2.2, -2.2):
        step = [
            max(e.RADIUS, min(e.WIDTH - e.RADIUS, start[0] + math.cos(ang0 + turn) * 1.15)),
            max(e.RADIUS, min(e.HEIGHT - e.RADIUS, start[1] + math.sin(ang0 + turn) * 1.15)),
        ]
        if e.can_move(state, start, step, hero):
            return step
    return dst


def visible_projectile_view(state, side):
    return e.projectile_view(state,e.visible_combat_planes(state,side))


def dodge_vector(state, pos, side, hero, dodge_w, projectiles=None):
    """Compute lateral sidestep vector away from incoming enemy bullets."""
    if dodge_w <= 0.02:
        return None
    if projectiles is None:
        projectiles,_=visible_projectile_view(state,side)
    best_threat = None
    best_t = 1.6
    px, py = pos
    for bx,by,shooter_side,vx,vy,speed,left in projectiles:
        if shooter_side == side or (vx == 0 and vy == 0):
            continue
        spd = max(1.0, speed)
        dx, dy = px - bx, py - by
        # Project unit onto bullet ray
        along = dx * vx + dy * vy
        if along < -0.2 or along > left + 0.6:
            continue
        t_hit = along / spd
        if t_hit > best_t:
            continue
        perp = abs(dx * (-vy) + dy * vx)
        if perp <= e.RADIUS + 0.65:
            best_t = t_hit
            # Choose perpendicular side away from ray centerline
            sign = 1.0 if (dx * (-vy) + dy * vx) >= 0 else -1.0
            best_threat = (sign * (-vy), sign * vx)
    if best_threat is None:
        return None
    step = min(2.0, 0.95 * dodge_w)
    cand1 = [max(e.RADIUS, min(e.WIDTH - e.RADIUS, px + best_threat[0] * step)),
             max(e.RADIUS, min(e.HEIGHT - e.RADIUS, py + best_threat[1] * step))]
    if e.can_move(state, pos, cand1, hero):
        return cand1
    cand2 = [max(e.RADIUS, min(e.WIDTH - e.RADIUS, px - best_threat[0] * step)),
             max(e.RADIUS, min(e.HEIGHT - e.RADIUS, py - best_threat[1] * step))]
    if e.can_move(state, pos, cand2, hero):
        return cand2
    return None


def strafe_point(state, pos, rival_pos, destination, reach, hero, weights, seat):
    """Keep moving laterally & maintaining ideal kiting range instead of standing still."""
    dx = pos[0] - rival_pos[0]
    dy = pos[1] - rival_pos[1]
    dist = math.hypot(dx, dy)
    if dist < 1e-4:
        return destination
    nx, ny = dx / dist, dy / dist
    # Alternate strafe direction every 2 rounds + seat offset for unpredictable juking
    phase = 1.0 if ((state["round"] // 2 + seat) % 2 == 0) else -1.0
    tx, ty = -ny * phase, nx * phase
    desired_dist = reach * weights["range"]
    radial = 0.0
    if dist < desired_dist * 0.85:
        radial = 0.9
    elif dist > desired_dist * 1.05:
        radial = -0.6
    amp = max(0.35, weights["strafe"] * 1.15)
    # Blend toward objective destination slightly so units don't drift off objective
    ox, oy = destination[0] - pos[0], destination[1] - pos[1]
    od = math.hypot(ox, oy)
    bx, by = (ox / od * 0.45, oy / od * 0.45) if od > 0.4 else (0.0, 0.0)
    cand = [
        max(e.RADIUS, min(e.WIDTH - e.RADIUS, pos[0] + tx * amp + nx * radial + bx)),
        max(e.RADIUS, min(e.HEIGHT - e.RADIUS, pos[1] + ty * amp + ny * radial + by)),
    ]
    if e.can_move(state, pos, cand, hero):
        return cand
    alt = [
        max(e.RADIUS, min(e.WIDTH - e.RADIUS, pos[0] - tx * amp + nx * radial)),
        max(e.RADIUS, min(e.HEIGHT - e.RADIUS, pos[1] - ty * amp + ny * radial)),
    ]
    return alt if e.can_move(state, pos, alt, hero) else destination


def lead_aim(pos, rival, p_speed, lead_w):
    """Predict target intercept point using target velocity and projectile speed."""
    vx, vy = rival.get("vel", (0.0, 0.0))
    if lead_w <= 0.05 or (abs(vx) < 0.05 and abs(vy) < 0.05):
        return None
    dist = e.distance(pos, rival["pos"])
    t_fly = min(0.85, dist / max(4.0, p_speed)) * lead_w
    ax = max(0.2, min(e.WIDTH - 0.2, rival["pos"][0] + vx * t_fly))
    ay = max(0.2, min(e.HEIGHT - 0.2, rival["pos"][1] + vy * t_fly))
    return [round(ax, 3), round(ay, 3)]


def scout_bush_aim(state, pos, reach, hero, side, scout_w):
    """When enemies are hidden in fog-of-war, fire a scouting shot into nearby bushes."""
    if scout_w <= 0.05:
        return None
    hidden_exists = any(
        uid[0] != side and u["hp"] > 0 and not e.is_detected(state, uid, side)
        for uid, u in state["units"].items()
    )
    if not hidden_exists:
        return None
    candidates = []
    for x, y, w, h in state["geometry"]["cover"]:
        cx, cy = x + w / 2, y + h / 2
        d = e.distance(pos, (cx, cy))
        if 1.2 <= d <= reach * 0.95 and e.line_of_fire(state, pos, (cx, cy), hero):
            candidates.append((d, [round(cx, 3), round(cy, 3)]))
    if not candidates:
        return None
    # Deterministic cadence controlled by scout_w
    if (state["round"] + int(pos[1])) % max(1, round(3.0 - scout_w * 1.4)) != 0:
        return None
    return min(candidates, key=lambda row: row[0])[1]


def gem_positions(state, side, weights):
    units = {uid: u for uid, u in state["units"].items() if u["hp"] > 0}
    ours = [(uid, u) for uid, u in units.items() if uid[0] == side]
    if not ours:
        return {}
    mine = state["geometry"]["mine"]
    objective = state["gem_state"]
    own_dir = -1 if side == "A" else 1
    if objective["leader"] == side:
        carrier_id, _ = max(ours, key=lambda v: v[1]["gems"])
        home = [mine[0] + own_dir * (3.2 + weights["relay"] * 1.9), mine[1]]
        return {
            uid: home if uid == carrier_id else [home[0] - own_dir * 1.9, home[1] + (-1 if uid[-1] == "0" else 1) * 1.65]
            for uid, _ in ours
        }
    if objective["leader"] == e.other(side):
        opponents = [(uid, u) for uid, u in units.items() if uid[0] != side and e.is_detected(state, uid, side)]
        if opponents:
            _, carrier = max(opponents, key=lambda v: v[1]["gems"])
            return {
                uid: [min(e.WIDTH - 1, max(1, carrier["pos"][0] + own_dir * .9)),
                      min(e.HEIGHT - 1, max(1, carrier["pos"][1] + (seat - 1) * .75))]
                for seat, (uid, _) in enumerate(ours)
            }
    pick = mine
    if objective["ground"]:
        pick = max(objective["ground"], key=lambda item:
                   item["count"] * 2 + 1 / (1 + e.distance(item["pos"], mine)))["pos"]
    collector = min(ours, key=lambda v: e.distance(v[1]["pos"], pick) - .18 * v[1]["gems"])[0]
    return {
        uid: pick if uid == collector else [mine[0] + own_dir * .9, mine[1] + (-1 if seat == 0 else 1) * 1.45]
        for seat, (uid, _) in enumerate(ours)
    }


def mode_destination(state, side, seat, uid, pos, weights):
    mode = state["mode"]
    own_dir = -1 if side == "A" else 1
    if "raid" in state:
        return next((sm["pos"][:] for sm in state["summons"] if sm["kind"]=="raid_boss"),list(pos))
    if "showdown" in state:
        if not e.in_realm(state["units"][uid],state["tick"]):
            cubes=state["showdown"]["cubes"]
            if cubes:
                dest=min(cubes,key=lambda c:e.distance(c["pos"],pos))["pos"]
                if e.distance(dest,pos)<5.:return list(dest)
        return [e.WIDTH/2, e.HEIGHT/2]
    if mode == "heist":
        esafe = state["heist_state"]["safes"][e.other(side)]["pos"]
        osafe = state["heist_state"]["safes"][side]["pos"]
        if seat == 2:
            return [osafe[0] - own_dir * 3.5, osafe[1]]
        return [esafe[0] + own_dir * 2.6, max(1.5, min(e.HEIGHT - 1.5, esafe[1] + (seat - .5) * 2.0))]
    if mode == "hotZone":
        sites = state["geometry"]["sites"]
        prog = state["hotzone_state"]["progress"][side]
        open_sites = [sites[i] for i, p in enumerate(prog) if p < 100.0] or sites
        target = open_sites[seat % len(open_sites)]
        return [target[0] + own_dir * .5, target[1] + (seat - 1) * .45]
    if mode == "bounty":
        bs = state["bounty_state"]["blue_star"]
        if bs["holder"] is None and seat == 1:
            return list(bs["pos"])
        return [e.WIDTH / 2 + own_dir * 2.2, 3.0 + seat * 4.0]
    if mode=="brawlBall5V5":
        ball=state["ball_state"]
        if ball["carrier"]==uid:return e.football_target(state,side)
        if not ball["carrier"] or seat==2:return list(ball["pos"])
        return [max(1.,min(e.WIDTH-1.,ball["pos"][0]+(seat-2)*1.6)),ball["pos"][1]-own_dir*1.2]
    if mode in e.KNOCKOUT_MODES:
        g = state["knockout_state"]["gas"] + 1.6
        tx = max(g, min(e.WIDTH - g, e.WIDTH / 2 + own_dir * 1.8))
        if mode=="knockout5V5":
            g=min(g,e.WIDTH/2)
            gy=min(state["knockout_state"].get("gas_y",0.)+1.,e.HEIGHT/2)
            return [max(g,min(e.WIDTH-g,tx)), max(gy,min(e.HEIGHT-gy,3.2+seat*3.6))]
        ty = max(g, min(e.HEIGHT - g, 3.2 + seat * 3.8))
        return [tx, ty]
    if mode == "brawlBall":
        ball = state["ball_state"]
        if ball["carrier"] == uid:
            return [e.WIDTH - 1.0 if side == "A" else 1.0, e.HEIGHT / 2]
        if seat == 1 or ball["carrier"] is None:
            return list(ball["pos"])
        return [max(2.0, min(e.WIDTH - 2.0, ball["pos"][0] - own_dir * 2.0)),
                max(2.0, min(e.HEIGHT - 2.0, ball["pos"][1] + (-2.0 if seat == 0 else 2.0)))]
    sites = state["geometry"]["sites"]
    if not sites:
        return [e.WIDTH / 2 + own_dir * 1.5, 3.5 + seat * 3.5]
    relay = e.active_site(state)
    primary = sites[seat % len(sites)]
    hot = sites[relay] if 0 <= relay < len(sites) else primary
    dest = hot if e.distance(pos, hot) < e.distance(pos, primary) * (1 + weights["relay"]) - .4 else primary
    return [dest[0] + (-.62 if side == "A" else .62), dest[1] + (seat - 1) * .39]


def orders(state, side, weights):
    w = dict(PILOT) | weights
    units = state["units"]
    enemy = [(uid, u) for uid, u in units.items() if uid[0] != side and u["hp"] > 0
             and u.get("fly_until",0)<=state["tick"] and e.is_detected(state, uid, side)]
    is_gem = state["mode"] == "gemGrab"
    gem_plan = gem_positions(state, side, w) if is_gem else {}
    ball_carrier = state.get("ball_state", {}).get("carrier")
    result = {}
    projectile_rows, projectile_planes = visible_projectile_view(state,side)
    shots_by_plane = {False: [], True: []}
    for row, plane in zip(projectile_rows, projectile_planes):
        shots_by_plane[plane].append(row)
    for seat, uid in enumerate(e.unit_ids(side,state)):
        unit = units[uid]
        if not unit["hp"]:
            continue
        pos = unit["pos"]
        hero = unit["hero"]
        hp, _, reach, _, p_speed, _ = e.roster_stats(hero)
        if hero=="nani" and (peep:=unit.get("nani_peep")):
            targets=[v["pos"] for _,v in enemy if e.in_realm(v,state["tick"])==peep["realm"]]
            if state["mode"]=="heist":
                targets.append(state["heist_state"]["safes"][e.other(side)]["pos"])
            destination=min(targets,key=lambda target:e.distance(peep["pos"],target),default=peep["pos"])
            result[uid]={"move_to":list(destination),"fire":False,"super":False,
                         "gadget":unit.get("gadget_idx")==0 and unit["hp"]<hp*.35}
            continue
        if hero=="janet":
            reach=25/3
        if hero=="mina":
            reach=(8.,6.,14/3)[e.mina_combo_step(unit,state["tick"])]
        if hero=="moe" and unit.get("moe_driller_until",0)>state["tick"]:
            reach=(10 if unit.get("moe_form_hyper") else 5)/3
            p_speed=3500/300
        destination = gem_plan[uid] if is_gem else mode_destination(state, side, seat, uid, pos, w)
        if e.distance(pos, destination) <= .18:
            destination = pos

        # 1. Real-time bullet dodging takes priority when a projectile threatens us
        plane = e.in_realm(unit,state["tick"])
        evade = dodge_vector(state, pos, side, hero, w["dodge"], shots_by_plane[plane])

        # 2. Brawl Ball carrier logic: explicitly shoot at goal (costs ammo or Super), otherwise dribble
        if state["mode"] in e.FOOTBALL_MODES and ball_carrier == uid:
            goal_pos = [e.WIDTH - .6, e.HEIGHT / 2] if side == "A" else [.6, e.HEIGHT / 2]
            if state["mode"]=="brawlBall5V5":goal_pos=e.football_target(state,side)
            can_shoot = e.distance(pos, goal_pos) <= 6.5 and (e.line_of_fire(state, pos, goal_pos) or unit.get("super", 0) >= 100)
            if can_shoot and (unit["ammo"] >= 1 or unit.get("super", 0) >= 100):
                action = {"aim_at": goal_pos, "fire": True}
            else:
                action = {"fire": False}
            opponents = []
        # 2b. Target selection with low-HP finish & objective-carrier focus
        else:
            opponents = [
                (tid, target) for tid, target in enemy
                if e.distance(pos, target["pos"]) <= reach * 1.04 and e.line_of_fire(state, pos, target["pos"], hero)
            ]
        if state["mode"] in e.FOOTBALL_MODES and ball_carrier == uid:
            pass
        elif opponents:
            def threat_key(pair):
                tid, t = pair
                thp = e.roster_stats(t["hero"])[0]
                hp_ratio = t["hp"] / max(1, thp)
                obj_val = t.get("gems", 0) * .65 + (2.5 if tid == ball_carrier else 0.0) + max(0, t.get("bounty", 2) - 2) * .5
                return e.distance(pos, t["pos"]) + hp_ratio * 3.5 * w["focus_low"] - obj_val * w["focus_obj"]

            target, rival = min(opponents, key=threat_key)
            if evade is not None:
                destination = evade
            elif (unit["hp"] < hp * .28 * w["risk"] or unit["ammo"] == 0) and e.distance(pos, rival["pos"]) < reach * .78:
                angle = math.atan2(pos[1] - rival["pos"][1], pos[0] - rival["pos"][0])
                opts = [[pos[0] + 1.6 * math.cos(angle + turn), pos[1] + 1.6 * math.sin(angle + turn)] for turn in (0, .7, -.7)]
                destination = next((v for v in opts if e.can_move(state, pos, v, hero)), pos)
            elif state["mode"] not in e.FOOTBALL_MODES or ball_carrier != uid:
                # Active combat strafing & kiting instead of standing still!
                destination = strafe_point(state, pos, rival["pos"], destination, reach, hero, w, seat)

            predicted = lead_aim(pos, rival, p_speed, w["lead"])
            if predicted is not None and e.line_of_fire(state, pos, predicted, hero):
                action = {"aim_at": predicted, "fire": True}
            else:
                action = {"target": target, "fire": True}
        elif "raid" in state:
            action={"fire":False}
            for sm in state["summons"]:
                point=sm["pos"]
                if sm["kind"] in ("raid_boss","raid_minion") and sm["hp"]>0 and e.distance(pos,point)<=reach and e.line_of_fire(state,pos,point,hero):
                    action={"fire":True,"aim_at":point[:]}
                    if evade is None and e.distance(pos,point)>reach*.55:destination=pos[:]
                    break
        elif "showdown" in state:
            action={"fire":False}
            crates=[v for v in state["summons"] if v["kind"]=="cube_box" and v["hp"]>0
                    and e.distance(pos,v["pos"])<=reach and e.line_of_fire(state,pos,v["pos"],hero)
                    and e.summon_visible(state,v,side,for_observation=True)]
            if crates and not e.in_realm(unit,state["tick"]):
                box=min(crates,key=lambda v:e.distance(pos,v["pos"]))
                action={"fire":True,"aim_at":box["pos"][:]}
        elif state["mode"] == "heist":
            esafe = state["heist_state"]["safes"][e.other(side)]["pos"]
            if evade is not None:
                destination = evade
            if e.distance(pos, esafe) <= reach * 1.05 and e.line_of_fire(state, pos, esafe, hero):
                action = {"aim_at": esafe, "fire": True}
            elif enemy:
                target, rival = min(enemy, key=lambda pair: e.distance(pos, pair[1]["pos"]))
                action = {"target": target, "fire": e.line_of_fire(state, pos, rival["pos"], hero) and e.distance(pos, rival["pos"]) <= reach + 1.3}
            else:
                scout_pt = scout_bush_aim(state, pos, reach, hero, side, w["scout"])
                action = {"aim_at": scout_pt, "fire": True} if scout_pt else {"fire": False}
        elif enemy:
            if evade is not None:
                destination = evade
            target, rival = min(enemy, key=lambda pair: e.distance(pos, pair[1]["pos"]))
            can_poke = e.line_of_fire(state, pos, rival["pos"], hero) and e.distance(pos, rival["pos"]) <= reach + 1.3
            predicted = lead_aim(pos, rival, p_speed, w["lead"]) if can_poke else None
            if predicted is not None and e.line_of_fire(state, pos, predicted, hero):
                action = {"aim_at": predicted, "fire": True}
            else:
                action = {"target": target, "fire": can_poke}
        else:
            if evade is not None:
                destination = evade
            scout_pt = scout_bush_aim(state, pos, reach, hero, side, w["scout"])
            action = {"aim_at": scout_pt, "fire": True} if scout_pt else {"fire": False}

        if hero=="janet" and action.get("fire") and ball_carrier!=uid:
            target_point=action.get("aim_at")
            if target_point is None and action.get("target") in units:
                target_point=units[action["target"]]["pos"]
            focused_reach=(12+13*e.janet_focus_fraction(unit,state["tick"]))/3
            if target_point is not None and e.distance(pos,target_point)>focused_reach+.25:
                action["fire"]=False

        charge = unit.get("charge_shot")
        if charge and hero in e.CHARGE_ATTACK and ball_carrier != uid:
            hold_seconds = (state["tick"] - charge["start_tick"]) * e.DT
            if hold_seconds + 1e-9 >= e.CHARGE_ATTACK[hero][0]:
                action["fire"] = False

        # 1b. Opportunistically collect nearby friendly/own pickups (Sam knuckles, Gus spirit, Cordelius shroom, Pierce shell, etc.)
        if evade is None and unit["hp"] > hp * .35:
            want_pks = []
            for pk in state.get("pickups", []):
                if e.pickup_in_shadow(pk) != plane:
                    continue
                pkind = pk.get("kind")
                pside = pk.get("side")
                powner = pk.get("owner")
                if pkind == "knuckles" and powner != uid:
                    continue
                if pkind in ("shell", "caterpillar", "damian_mic") and powner != uid:
                    continue
                if pside is not None and pside != side:
                    continue
                pd = e.distance(pos, pk["pos"])
                if pd <= 4.5:
                    want_pks.append((pd, pk["pos"]))
            if want_pks:
                destination = min(want_pks)[1]

        # 3. Gadget, Hypercharge & Melodie multi-dash Super activation
        tick = state["tick"]
        use_hyper = bool(unit.get("hyper", 0) >= 100 and unit.get("hyper_until", 0) <= tick and (opponents or action.get("fire")))
        use_gadget = False
        if tick >= unit.get("gadget_cd", 0):
            gtype, _ = e.hero_gadget(hero, unit)
            near_enemy_d = min((e.distance(pos, t["pos"]) for _, t in enemy), default=99.0)
            if gtype in ("heal", "shield") and unit["hp"] < hp * .62:
                use_gadget = True
            elif gtype == "chester_gd_prankster_s_surprise" and opponents and near_enemy_d <= 6:
                use_gadget = True
            elif gtype == "rico_gd_multiball_launcher" and opponents and near_enemy_d <= 22/3:
                use_gadget = True
            elif gtype == "cc" and near_enemy_d <= 3.5:
                use_gadget = True
            elif gtype == "dash" and (unit["hp"] < hp * .48 or (opponents and near_enemy_d <= 4.5)):
                use_gadget = True
            elif gtype in ("reload_boost", "tactical_boost", "boost", "charge_boost") and unit["ammo"] <= 1 and (opponents or action.get("fire")):
                use_gadget = True
            elif gtype == "wallbreak" and near_enemy_d <= 6.5 and action.get("fire"):
                # Only use wallbreak gadget if there is actually a destructible wall nearby (ignore indestructible F-walls)
                has_break_wall = any(e.distance(pos, [wx + ww / 2, wy + wh / 2]) <= 6.0 for wx, wy, ww, wh in state["geometry"].get("walls", []))
                if has_break_wall:
                    use_gadget = True

        extra_act = {"gadget": use_gadget, "hyper": use_hyper}
        # Melodie 3-dash chain: actively trigger remaining dashes when chasing or carrying ball
        if hero == "melodie" and unit.get("melodie_dashes", 0) > 0 and (opponents or (state["mode"] in e.FOOTBALL_MODES and ball_carrier == uid)):
            extra_act["super"] = True
            if "aim_at" not in action and "target" not in action:
                action["aim_at"] = list(destination)

        result[uid] = {"move_to": list(waypoint(state, pos, destination, hero)), **action, **extra_act}
    return result


def decision(state, side, profile):
    if not e.can_submit(state, side):
        raise ValueError("当前不能为该阵营提交。")
    packet = {"revision": state["revision"]}
    if "custom_team" in profile:
        mod = _load_team_module(profile["custom_team"])
        obs = e.observation(state, side)
        if state["phase"] == "draft":
            packet["hero"] = mod.draft(obs)
        else:
            packet["actions"] = mod.act(obs)
        return packet
    if state["phase"] == "draft":
        packet["hero"] = coach(state, side, profile)
    else:
        packet["actions"] = orders(state, side, profile["pilot"])
    return packet


def default_coach_loadout(state, side):
    """Built-in coach picks Gears (including 16 hero-specific epic/mythic gears) and 33 Buffies."""
    base_gears = {"damage", "shield", "speed", "health", "vision", "gadget_cd"}
    lanes = state["geometry"].get("lanes", [])
    bush_d = sum(l.get("grass", 0) for l in lanes) / max(1, len(lanes)) if lanes else 0.0
    out = {}
    for uid in e.unit_ids(side,state):
        u = state["units"][uid]
        h = u["hero"]
        avail = list(e.ROSTER[h].get("available_gears", []))
        avail_set = set(avail)
        specials = [g for g in avail if g not in base_gears]
        gears = list(e.ROSTER[h].get("default_gears", ["damage", "shield"]))
        if bush_d >= 0.14:
            if e.ROSTER[h]["role"] in ("Tank", "Assassin") and "speed" in avail_set:
                gears = ["speed", "damage"]
            elif "vision" in avail_set:
                gears = ["vision", "damage"]
        # Prioritize hero-specific epic/mythic gear (e.g. thicc_head, pet_power, super_charge, reload)
        if specials and specials[0] not in gears:
            gears = [specials[0], gears[0] if gears[0] != specials[0] else "damage"]
        cfg = {"gears": gears[:2]}
        if e.hero_has_buffy(h) and not state.get("full_loadout"):
            cfg["buffie"] = "hyper" if state["mode"] in ("heist", "brawlBall") else "star"
        out[uid] = cfg
    return out


def prepare_match(map_id, seed, players, first=None, *, ranked_tier=None, fast=False, full_loadout=False, raid_level=1):
    if first is None and e.MAPS[map_id]["mode"]=="megaBoss" and len(players)==1:first=next(iter(players))
    state = e.make_match(map_id, seed, first, raid_level=raid_level, ranked_tier=ranked_tier, full_loadout=full_loadout, controllers=players.keys() if e.MAPS[map_id]["mode"] in (*e.SHOWDOWN,"gunGame") else None)
    if fast:
        state["fast"] = True
    while state["phase"] == "draft":
        side, _ = e.draft_actor(state)
        e.submit(state, side, decision(state, side, players[side]))
    if "drum" in state:return state
    # Collect both choices before applying either side's changes.
    loadouts = {}
    for side in state.get("controllers",e.SIDES):
        prof = players[side]
        if "custom_team" in prof:
            mod = _load_team_module(prof["custom_team"])
            fn = getattr(mod, "choose_loadout", None)
            if callable(fn):
                # A cached module may reuse its result buffers on the next callback.
                loadouts[side] = deepcopy(fn(e.observation(state, side)))
        else:
            loadouts[side] = default_coach_loadout(state, side)
    for side, loadout in loadouts.items():
        e.apply_loadout(state, side, loadout)
    return state


def play_prepared_match(state, players):
    while state["phase"] == "battle":
        for side in state.get("controllers",e.SIDES):
            e.submit(state, side, decision(state, side, players[side]))
    return state


def run_match(map_id, seed, players, first=None, *, fast=False, full_loadout=False, raid_level=1):
    if e.MAPS[map_id]["mode"]=="megaBoss" and set(players)==set(e.SIDES):
        # Each entry faces the same boss alone. Keep both original results for replay.
        first=first or e.SIDES[seed%2]
        order=(first,e.other(first))
        # Use the same physical seat for both runs. Side-relative dodge and seeded
        # abilities otherwise turn identical policies into unequal competitors.
        attempts={side:run_match(map_id,seed,{"A":players[side]},"A",fast=fast,
                                 full_loadout=full_loadout,raid_level=raid_level) for side in order}
        state=attempts[first]
        race={s:deepcopy(e.finish_summary(attempts[s])) for s in order}
        score={s:race[s]["score"]["A"] for s in order}
        ranks={s:(score[s],-attempts[s]["tick"] if race[s]["reason"]=="raid_clear" else attempts[s]["tick"]) for s in order}
        winner=None if ranks["A"]==ranks["B"] else max(ranks,key=ranks.get)
        state.update(raid_race=race,race_order=list(order),second_replay=attempts[order[1]],winner=winner,
                     reason="raid_race" if winner else "draw",score=score,
                     kills={s:race[s]["kills"]["A"] for s in order},
                     loadout_warnings={s:race[s]["loadout_warnings"].get("A",[]) for s in order})
        return state
    state = prepare_match(map_id, seed, players, first, raid_level=raid_level, fast=fast, full_loadout=full_loadout)
    return play_prepared_match(state, players)


def run_ranked(tier, map_id, seed, players, first=None):
    template = prepare_match(map_id, seed, players, first, ranked_tier=tier, fast=True)
    wins_required = template["ranked_format"]["wins_required"]
    score = dict.fromkeys(e.SIDES, 0)
    games = []
    for index in range(2 * wins_required - 1):
        if index == 0:
            state = template
        else:
            game_seed = e.seed_for(seed, "ranked", index)
            state = e.make_match(map_id, game_seed, template["first"], ranked_tier=tier)
            state["fast"] = True
            for move in template["draft"]:
                e.draft_move(state, move["side"], move["hero"])
            for side in e.SIDES:
                loadout = {
                    uid: {key: value for key, value in cfg.items() if key != "active_buffies"}
                    for uid, cfg in template.get("loadouts", {}).items() if uid[0] == side
                }
                e.apply_loadout(state, side, loadout)
        game = e.finish_summary(play_prepared_match(state, players))
        games.append(game)
        if game["winner"] in score:
            score[game["winner"]] += 1
            if score[game["winner"]] == wins_required:
                break
    winner = max(score, key=score.get) if score["A"] != score["B"] else None
    return {"tier": tier, "map": map_id, "engine_build": template["engine_build"], "seed": seed, "score": score, "winner": winner,
            "games": games, "draft": template["draft"], "loadouts": template.get("loadouts", {}),
            "loadout_warnings": template.get("loadout_warnings", {}),
            "settlement": "tied_score" if winner is None else "wins"}


def run_match_fast(map_id, seed, players, *, full_loadout=False):
    return run_match(map_id, seed, players, fast=True, full_loadout=full_loadout)
