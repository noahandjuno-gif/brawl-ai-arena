"""Continuous schematic 2D arena. Roster and map names identify reference data."""
import hashlib
import json
import math
import random
import sys
from pathlib import Path
from itertools import combinations

from engine import DRAFT_STEPS, SIDES, other, seed_for, unit_ids
import hero_mechanics as hm

_SIM = sys.modules[__name__]

PROTOCOL = 2
VIEWER = "2D观赛.html"
DEFAULT_MAP = "hard-rock-mine"
WIDTH, HEIGHT = 33, 21
DT, STEP_TICKS = .2, 1
TICK_LIMIT, LIMIT, GOAL = 450, 450, 24
GEM_GOAL, GEM_SPAWN_TICKS, GEM_SECOND_TICK, GEM_COUNTDOWN_TICKS, GEM_LIMIT = 10, 35, 20, 75, 1050
GEM_MAX_TOTAL, GEM_GROUND_CAP = 29, 10
BUSH_REVEAL_DIST, STEALTH_REVEAL_DIST, REVEAL_TICKS = 2.0, 4.0, 6
HEIST_SAFE_HP, HEIST_LIMIT = 80000, 750
HOTZONE_LIMIT, BOUNTY_GOAL, BOUNTY_LIMIT = 750, 20, 600
KNOCKOUT_ROUND_LIMIT, KNOCKOUT_GAS_START, KNOCKOUT_WIN_ROUNDS = 300, 120, 2
BALL_GOAL, BALL_LIMIT, BALL_OVERTIME = 2, 750, 600
DEFAULT_TOURNAMENT_MODE = "gemGrab"
RADIUS = .45
AUTO_CHARGE_PER_SECOND = {"edgar": 100/30, "darryl": 100/30, "kit": 5, "sirius": 10, "jaeyong": 15, "chuck": 20}
RUSH_SPEED = 10.0
CONTACT_GAP = .005
STEALTH_HEROES = {"leon", "sy", "alli"}
WALL_BREAKERS = {"colt", "brock", "shelly", "piper", "dynamike", "grom", "frank", "bull", "elprimo", "gene", "pearl"}

DATA = json.loads(Path(__file__).with_name("data2d.json").read_text(encoding="utf-8"))
MAPS = DATA["maps"]
ROSTER = DATA["heroes"]
BALANCE = DATA["calibration"]
REGEN_DELAY_TICKS = 15  # 3.0s out of combat before natural HP regeneration
SINGLE_AMMO_HEROES = {"carl", "charlie", "bea", "bonnie", "hank", "angelo"}
DOUBLE_AMMO_HEROES = {"lily", "lumi"}
CHARGE_HEROES = {"hank", "angelo"}  # charging blocks natural HP regen
HYPER_BASE_TICKS, HYPER_BUFFY_EXTRA_TICKS = 25, 7  # 5.0s + 1.4s Hyper Buffy = 6.4s
# Authentic mechanic calibrations:
# (effective_reload_sec, windup_ticks, root_on_windup, max_pspd, dmg_cap)
HERO_TUNING = {
    "frank":     (1.0,  3, True,  15.0, 2320),  # self-root hammer windup (scales faster at low HP)
    "hank":      (0.6, 12, False, 10.0, 4200),  # 2.4s full bubble charge -> 4200 dmg, 1 ammo, no regen while charging
    "angelo":    (0.8, 10, False, 14.0, 4000),  # 2.0s full bow charge -> 4000 dmg, 1 ammo, no regen while charging
    "bibi":      (1.2,  2, False, 12.0, 2600),  # delayed bat swing
    "ash":       (1.4,  2, False, 14.0, 2200),  # delayed broom swing
    "trunk":     (1.4,  2, False, 12.0, 2200),  # brief windup spin
    "amber":     (1.6,  0, False, 11.7, 2250),  # fuel bar burst cadence
    "nori":      (1.3,  1, False, 13.3, 1720),  # slash/rod charge cadence
    "ziggy":     (1.8,  3, False,  8.5, 2000),  # delayed ground lightning (dodgeable!)
    "moe":       (1.6,  0, False,  9.3, 2400),  # realistic stone + partial split average
    "spike":     (2.0,  0, False,  7.5, 2450),  # realistic cactus + partial spikes
    "nani":      (1.8,  0, False, 12.0, 2650),  # realistic partial orb convergence
}
# Fallback projectile speed and interval for this arena's single-shot model.
ROLE_TIMING = {
    "Tank": (12,.64), "Marksman": (19,.90), "Assassin": (15,.66),
    "Artillery": (12,.94), "Controller": (15,.65), "Damage Dealer": (16,.70),
    "Support": (15,.64),
}
MODE_SETTINGS = {
    "gemGrab": ([], "宝石争霸"),
    "brawlBall": ([], "乱斗足球"),
    "hotZone": ([(16.5,5.5),(16.5,15.5)], "热点争夺"),
    "heist": ([], "金库攻防"),
    "knockout": ([], "极限淘汰赛"),
    "bounty": ([], "赏金猎人"),
}
PUSH_MODES = {
    "brawlBall5V5", "brawlBallV2", "airHockey", "superHockey",
    "basketBrawl", "volleyBrawl", "presentPlunder", "paintBrawl",
}
ELIM_MODES = {
    "bounty", "knockout", "knockout5V5", "deathmatch", "deathmatch5v5",
    "killConfirmed", "tagTeam",
}


def mode_settings(info):
    mode = info["mode"]
    if mode in MODE_SETTINGS:
        return MODE_SETTINGS[mode]
    if mode in PUSH_MODES:
        return ([(11.5,10.5),(16.5,10.5),(21.5,10.5)], f"{info.get('modeCn', mode)} · 横向推进")
    if mode in ELIM_MODES:
        return ([(16.5,5.5),(16.5,15.5)], f"{info.get('modeCn', mode)} · 据点与击倒")
    return ([(16.5,5.5),(16.5,15.5)], f"{info.get('modeCn', mode)} · 控点")


def distance(a,b):
    return math.hypot(a[0]-b[0],a[1]-b[1])


def _merge_grid_rects(grid, tile_chars):
    """Merge contiguous grid cells matching tile_chars into minimal rectangles in 1:1 33x21 tile space."""
    H, W = len(grid), len(grid[0])
    tw = WIDTH / H
    th = HEIGHT / W
    used = [[False] * W for _ in range(H)]
    rects = []
    for r in range(H):
        for c in range(W):
            if used[r][c] or grid[r][c] not in tile_chars:
                continue
            c2 = c
            while c2 + 1 < W and not used[r][c2 + 1] and grid[r][c2 + 1] in tile_chars:
                c2 += 1
            r2 = r
            while r2 + 1 < H and all(not used[r2 + 1][cc] and grid[r2 + 1][cc] in tile_chars for cc in range(c, c2 + 1)):
                r2 += 1
            for rr in range(r, r2 + 1):
                for cc in range(c, c2 + 1):
                    used[rr][cc] = True
            # Exact 1:1 rotation (90 deg clockwise):
            # row r (0=top/Red/B -> H-1=bottom/Blue/A) -> x = WIDTH - (r2 + 1) * tw
            # col c (0=left -> W-1=right) -> y = c * th
            x = WIDTH - (r2 + 1) * tw
            y = c * th
            rw = (r2 - r + 1) * tw
            rh = (c2 - c + 1) * th
            rects.append([round(x, 3), round(y, 3), round(rw, 3), round(rh, 3)])
    return rects


def _grid_spawns(grid):
    H, W = len(grid), len(grid[0])
    tw = WIDTH / H
    th = HEIGHT / W
    sp = {"A": [], "B": []}
    for r in range(H):
        for c in range(W):
            ch = grid[r][c]
            if ch in ("1", "2"):
                x = round(WIDTH - (r + 0.5) * tw, 2)
                y = round((c + 0.5) * th, 2)
                sp["A" if ch == "1" else "B"].append([x, y])
    for side in ("A", "B"):
        sp[side].sort(key=lambda pt: pt[1])
        if len(sp[side]) >= 3:
            idxs = [0, len(sp[side]) // 2, len(sp[side]) - 1]
            sp[side] = [sp[side][i] for i in idxs]
        else:
            sp[side] = [[2.5 if side == "A" else WIDTH - 2.5, 5.5 + 5.0 * i] for i in range(3)]
    return sp


def _grid_hotzones(grid):
    H, W = len(grid), len(grid[0])
    tw, th = WIDTH / H, HEIGHT / W
    pts = []
    for r in range(H):
        for c in range(W):
            if grid[r][c] == "8":
                pts.append([round(WIDTH - (r + 0.5) * tw, 2), round((c + 0.5) * th, 2)])
    return pts


def map_geometry(map_id):
    info=MAPS[map_id]
    sites,label=mode_settings(info)
    mine=[WIDTH/2,HEIGHT/2] if info["mode"]=="gemGrab" else None
    grid=info.get("grid")
    if grid:
        walls=_merge_grid_rects(grid, {"X"})
        indestructible_walls=_merge_grid_rects(grid, {"F"})
        water=_merge_grid_rects(grid, {"W"})
        cover=_merge_grid_rects(grid, {"G"})
        spawns=_grid_spawns(grid)
        if info["mode"]=="hotZone":
            hz_pts=_grid_hotzones(grid)
            if hz_pts:
                sites=hz_pts
        return {"walls":walls,"indestructible_walls":indestructible_walls,"water":water,"cover":cover,"sites":sites,"mine":mine,
                "spawns":spawns,"real_grid":True,"variant":label,"lanes":info["lanes"]}
    seed=int.from_bytes(hashlib.blake2s(map_id.encode(),digest_size=4).digest(),"big")
    rng=random.Random(seed)
    objectives=[mine] if mine else list(sites)
    if info["mode"]=="heist":
        objectives.extend([[3.2,HEIGHT/2],[WIDTH-3.2,HEIGHT/2]])
    elif info["mode"] in ("brawlBall","bounty"):
        objectives.append([WIDTH/2,HEIGHT/2])
    lanes=info["lanes"]
    walls,cover,water=[],[],[]
    def fits(rect,others,clearance=0):
        x,y,w,h=rect
        if any(distance((x+w/2,y+h/2),site)<1.8+clearance for site in objectives):
            return False
        return not any(x < ox+ow+.32 and x+w+.32 > ox and y < oy+oh+.32 and y+h+.32 > oy
                       for ox,oy,ow,oh in others)
    def mirror(rect):
        x,y,w,h=rect
        return [round(WIDTH-x-w,2),round(HEIGHT-y-h,2),w,h]
    def add_pair(output,shape,others,clearance=0):
        peer=mirror(shape)
        if fits(shape,others,clearance) and fits(peer,[*others,shape],clearance):
            output.extend([shape,peer])
    average_water=sum(lane["water"] for lane in lanes)/3
    if average_water>=.13:
        river=[6.7,4.2,9.9,1.05+round(min(.6,average_water),2)]
        if fits(river,[]) and fits(mirror(river),[river]):
            water.extend([river,mirror(river)])
    else:
        for i,lane in enumerate(lanes):
            if lane["water"]>=.025:
                y=[2.6,6.3,10.15][i]
                spot=[round(6.3+rng.uniform(-.55,.55),2),y,round(1.6+lane["water"]*6,2),1.05]
                add_pair(water,spot,water)

    for i,lane in enumerate(lanes):
        centre=[2.55,6.55,10.65][i]
        slots=[4.4,7.15,9.65]
        rng.shuffle(slots)
        count=min(3,max(0,round(lane["wall"]*17)))
        for index,x in enumerate(slots[:count]):
            y=round(centre+([-1,0,1][index]*.65)+rng.uniform(-.18,.18),2)
            width=round(.78+min(.72,lane["wall"]*3.35),2)
            depth=round(.7+min(.6,lane["wall"]*2.65),2)
            add_pair(walls,[x,y,width,depth],[*water,*walls])
        if lane["grass"]>=.035:
            length=round(1.3+lane["grass"]*9.2,2)
            thickness=round(min(1.6,.58+lane["grass"]*3.5),2)
            for x,offset in ((3.65,.6),(8.1,-.8))[:(2 if lane["grass"]>.13 else 1)]:
                shape=[x,round(centre+offset,2),min(length,11.6-x),thickness]
                for patch in (shape,mirror(shape)):
                    if fits(patch,water):
                        cover.append(patch)
    return {"walls":walls,"indestructible_walls":[],"water":water,"cover":cover,"sites":sites,"mine":mine,"real_grid":False,"variant":label,"lanes":lanes}


def make_match(map_id,seed,first=None):
    if map_id not in MAPS:
        raise ValueError("未知地图。")
    first=first or SIDES[seed%2]
    if first not in SIDES:
        raise ValueError("先手必须是 A 或 B。")
    state = {
        "protocol":PROTOCOL,"balance":BALANCE,"map":map_id,"map_name":MAPS[map_id]["name"],
        "map_image":MAPS[map_id].get("image"),
        "mode":MAPS[map_id]["mode"],"seed":seed,"first":first,"geometry":map_geometry(map_id),
        "revision":0,"phase":"draft","round":0,"tick":0,"bans":[],"picks":{s:[] for s in SIDES},
        "units":{},"bullets":[],"zones":[],"summons":[],"portals":[],"pickups":[],"temp_walls":[],"team_reveal_until":{},"score":dict.fromkeys(SIDES,0),"kills":dict.fromkeys(SIDES,0),
        "pending":{},"draft":[],"turns":[],"winner":None,"reason":None,
    }
    if state["mode"]=="gemGrab":
        state["gem_state"]={"ground":[],"next_spawn":1,"spawned":0,"leader":None,"since":None}
    elif state["mode"]=="heist":
        state["heist_state"]={"safes":{
            "A":{"pos":[4.5,HEIGHT/2],"hp":HEIST_SAFE_HP,"max_hp":HEIST_SAFE_HP,"shield_until":0,"thresholds":[0.75,0.50,0.25]},
            "B":{"pos":[WIDTH-4.5,HEIGHT/2],"hp":HEIST_SAFE_HP,"max_hp":HEIST_SAFE_HP,"shield_until":0,"thresholds":[0.75,0.50,0.25]},
        }}
    elif state["mode"]=="hotZone":
        state["hotzone_state"]={"progress":{s:[0.0 for _ in state["geometry"]["sites"]] for s in SIDES}}
    elif state["mode"]=="bounty":
        state["bounty_state"]={"blue_star":{"pos":[WIDTH/2,HEIGHT/2],"holder":None}}
    elif state["mode"]=="knockout":
        state["knockout_state"]={"round_wins":{"A":0,"B":0},"round_tick":0,"gas":0.0}
    elif state["mode"]=="brawlBall":
        state["ball_state"]={"pos":[WIDTH/2,HEIGHT/2],"vec":[0.0,0.0],"carrier":None,"overtime":False}
    return state


def draft_actor(state):
    if state["phase"]!="draft": return None,None
    offset,kind=DRAFT_STEPS[len(state["draft"])]
    return state["first"] if not offset else other(state["first"]),kind


def available(state):
    taken=set(state["bans"]+state["picks"]["A"]+state["picks"]["B"])
    return [hero for hero in ROSTER if hero not in taken]


def spawn(uid, state=None):
    if state is not None:
        sp = state["geometry"].get("spawns")
        if sp and uid[0] in sp and int(uid[1]) < len(sp[uid[0]]):
            return list(sp[uid[0]][int(uid[1])])
    return [2.5 if uid[0]=="A" else WIDTH-2.5, 5.5+5.0*int(uid[1])]


def respawn_pos(uid, state=None):
    """Authentic Brawl Ball mid-match respawn inside own goal; kickoff & goal-reset use spawn()."""
    if state is not None and state.get("mode") == "brawlBall":
        idx = int(uid[1]) % 3
        x = 1.5 if uid[0] == "A" else WIDTH - 1.5
        y = 9.0 + 1.5 * idx  # 9.0, 10.5, 12.0 inside the 7-tile goal box (y=7..14)
        return [round(x, 2), round(y, 2)]
    return spawn(uid, state)


def roster_stats(hero):
    profile=ROSTER[hero]
    stats=profile["stats"]
    class_speed,interval=ROLE_TIMING[profile["role"]]
    tuning=HERO_TUNING.get(hero)
    dmg=min(stats["damage_proxy"], tuning[4]) if tuning else stats["damage_proxy"]
    pspd=stats["projectile_speed"] or class_speed
    return (stats["health"],stats["speed"],max(1.05,stats["range"]),dmg,
            pspd,interval)


def max_ammo(hero, u=None):
    return hm.unit_max_ammo(_SIM, hero, u)


def hero_sp(hero, u=None):
    sps = ROSTER[hero].get("star_powers")
    if sps:
        idx = u.get("star_power_idx", ROSTER[hero].get("default_star_power", 0)) if isinstance(u, dict) else ROSTER[hero].get("default_star_power", 0)
        return sps[idx % len(sps)].get("type", "damage_passive")
    return ROSTER[hero].get("star_power", {}).get("type", "damage_passive")


def hero_gadget(hero, u=None):
    gs = ROSTER[hero].get("gadgets")
    if gs:
        idx = u.get("gadget_idx", ROSTER[hero].get("default_gadget", 0)) if isinstance(u, dict) else ROSTER[hero].get("default_gadget", 0)
        g = gs[idx % len(gs)]
        return g.get("type", "tactical_boost"), float(g.get("cooldown", 15.0))
    g = ROSTER[hero].get("gadget", {})
    return g.get("type", "tactical_boost"), float(g.get("cooldown", 15.0))


def hero_hc(hero):
    return ROSTER[hero].get("hypercharge", {"mult": 0.40, "speed": 20, "damage": 5, "shield": 5})


def hero_has_buffy(hero):
    return bool(ROSTER[hero].get("has_buffy", False))


def add_charge(u, gain, state=None, uid=None, tick=0):
    hc = hero_hc(u["hero"])
    mult = hm.unit_super_charge_mult(_SIM, state or {}, uid or "", u, tick)
    eff = gain * mult
    u["super"] = min(100, round(u.get("super", 0) + eff, 2))
    u["hyper"] = min(100, round(u.get("hyper", 0) + eff * float(hc.get("mult", 0.40)), 2))


def heal_from_ability(owner, target, amount, tick=0):
    return hm.apply_heal(_SIM, owner, target, amount, tick)


def hero_windup(hero, hp, max_hp):
    tuning=HERO_TUNING.get(hero)
    if not tuning or tuning[1]<=0:
        return 0, False
    wt, root=tuning[1], tuning[2]
    if hero=="frank":
        ratio=hp/max(1,max_hp)
        wt=1 if ratio<0.40 else 2 if ratio<0.70 else 3
    return wt, root


def hero_mechs(hero):
    return set(ROSTER[hero].get("mechanics", ()))


def hero_super(hero):
    return ROSTER[hero].get("super_type", "burst")


def init_unit(uid, name, mode, state=None):
    gears = list(ROSTER[name].get("default_gears", ["damage", "shield"]))
    u = {"hero": name, "pos": spawn(uid, state), "vel": [0.0, 0.0], "hp": roster_stats(name)[0],
         "gears": gears, "gear_shield": 900 if "shield" in gears else 0, "band_aid_cd": 0,
         "star_power_idx": ROSTER[name].get("default_star_power", 0),
         "gadget_idx": ROSTER[name].get("default_gadget", 0),
         "ammo": 3, "reload_tick": 0, "next_fire": 0, "revive": None,
         "super": 100 if "start_charged" in hero_mechs(name) else 0,
         "hyper": 0, "hyper_until": 0, "gadget_cd": 0, "boost_until": 0, "bea_charged": False,
         "surge_stage": 0, "freeze": 0, "last_freeze_tick": 0, "chester_stage": 1,
         "realm_until": 0, "cocoon_hp": 0, "cocoon_until": 0, "portal_cd": 0, "colette_return": None,
         "doug_revive_at": 0,
         "marks": {},
         "shield_until": 0, "slow_until": 0, "stun_until": 0, "mute_until": 0, "speed_until": 0,
         "poison_ticks": 0, "poison_dmg": 0,
         "reveal_until": 0, "stealth_until": 0,
         "root_until": 0, "last_combat_tick": 0, "pending_shot": None}
    if hero_has_buffy(name):
        u["buffie"] = ROSTER[name].get("default_buffie", "hyper")
    u["hp"] = hm.unit_max_hp(_SIM, u)
    u["ammo"] = max_ammo(name, u)
    if name == "wendy":
        u["personal_shield"] = round(u["hp"] * .4)
    if mode == "gemGrab":
        u["gems"] = 0
    elif mode == "bounty":
        u["bounty"] = 2
    return u


def apply_loadout(state, side, loadout_map):
    """Apply the supported gear, star power, gadget, and buffie selection and return machine-readable feedback."""
    if state["phase"] != "battle" or state["tick"] != 0:
        raise ValueError("强化装备只能在选人完成后、第一拍开始前设置。")
    if side not in SIDES:
        raise ValueError("需要有效阵营。")
    warnings = state.setdefault("loadout_warnings", {}).setdefault(side, [])
    if not isinstance(loadout_map, dict):
        warnings.append({"code": "invalid_loadout"})
        return warnings
    for uid, cfg in loadout_map.items():
        if uid not in unit_ids(side) or uid not in state["units"]:
            warnings.append({"code": "invalid_unit"})
            continue
        if not isinstance(cfg, dict):
            warnings.append({"unit": uid, "code": "invalid_unit_loadout"})
            continue
        if set(cfg) - {"gears", "star_power", "gadget", "buffie"}:
            warnings.append({"unit": uid, "code": "unsupported_field"})
        u = state["units"][uid]
        rec = state.setdefault("loadouts", {}).setdefault(uid, {})
        if "star_power" in cfg:
            sps = ROSTER[u["hero"]].get("star_powers", [])
            val = cfg["star_power"]
            idx = None
            if type(val) is int and 0 <= val < len(sps):
                idx = val
            elif isinstance(val, str):
                vl = val.strip().lower()
                idx = next((i for i, sp in enumerate(sps) if sp.get("name", "").lower() == vl), None)
            if idx is not None:
                u["star_power_idx"] = idx
                rec["star_power"] = sps[idx]["name"]
                u["hp"] = hm.unit_max_hp(_SIM, u)
                u["ammo"] = max_ammo(u["hero"], u)
            else:
                warnings.append({"unit": uid, "code": "invalid_star_power"})
        if "gadget" in cfg:
            gs = ROSTER[u["hero"]].get("gadgets", [])
            val = cfg["gadget"]
            idx = None
            if type(val) is int and 0 <= val < len(gs):
                idx = val
            elif isinstance(val, str):
                vl = val.strip().lower()
                idx = next((i for i, g in enumerate(gs) if g.get("name", "").lower() == vl), None)
            if idx is not None:
                u["gadget_idx"] = idx
                rec["gadget"] = gs[idx]["name"]
            else:
                warnings.append({"unit": uid, "code": "invalid_gadget"})
        if "buffie" in cfg:
            val = cfg["buffie"]
            avail_b = ROSTER[u["hero"]].get("buffies", [])
            if hero_has_buffy(u["hero"]) and isinstance(val, str) and val.strip().lower() in avail_b:
                u["buffie"] = val.strip().lower()
                rec["buffie"] = u["buffie"]
            else:
                warnings.append({"unit": uid, "code": "invalid_buffie"})
        if "gears" not in cfg:
            continue
        avail = set(ROSTER[u["hero"]].get("available_gears", ["damage", "shield", "speed", "health", "vision", "gadget_cd"]))
        raw_gears = cfg["gears"]
        if not isinstance(raw_gears, list):
            warnings.append({"unit": uid, "code": "invalid_gear_list"})
            continue
        chosen = []
        for gear in raw_gears:
            if isinstance(gear, str) and gear in avail and gear not in chosen and len(chosen) < 2:
                chosen.append(gear)
            else:
                warnings.append({"unit": uid, "code": "invalid_or_excess_gear"})
        if chosen:
            u["gears"] = chosen
            u["gear_shield"] = 900 if "shield" in chosen else 0
            rec["gears"] = chosen.copy()
    state["initial"] = frame(state)
    return warnings


def reload_ticks(hero, gears=(), u=None, state=None, uid=None, tick=0):
    rel=ROSTER[hero]["stats"]["reload"]
    if hero == "rt" and walks_on_water(u):
        rel = 1.8
    if u is not None:
        rel *= hm.unit_reload_mult(_SIM, state or {}, uid or "", u, tick)
    elif "reload_speed" in gears:
        rel *= 0.85
    return max(1,round(rel/DT,6))


def draft_move(state,side,hero):
    actor,kind=draft_actor(state)
    if side!=actor: raise ValueError("当前不是该队教练的回合。")
    if not isinstance(hero,str) or hero not in available(state):
        raise ValueError("角色不存在，或已被禁用或选走。")
    state["draft"].append({"side":side,"action":kind,"hero":hero})
    (state["bans"] if kind=="ban" else state["picks"][side]).append(hero)
    state["revision"]+=1
    if len(state["draft"]) != len(DRAFT_STEPS): return
    for team in SIDES:
        for uid,name in zip(unit_ids(team),state["picks"][team]):
            state["units"][uid]=init_unit(uid,name,state["mode"],state)
    state["phase"],state["round"]="battle",1
    state["initial"]=frame(state)


def box_t(start,end,box,margin=0):
    """Entry fraction of a segment into a rectangle."""
    x,y,w,h=box
    lo,hi=0.,1.
    for a,b,low,high in ((start[0],end[0],x-margin,x+w+margin),(start[1],end[1],y-margin,y+h+margin)):
        delta=b-a
        if abs(delta)<1e-9:
            if not low<=a<=high: return None
            continue
        t1,t2=sorted(((low-a)/delta,(high-a)/delta))
        lo,hi=max(lo,t1),min(hi,t2)
        if lo>hi: return None
    return lo


def circle_t(start,end,center,radius=RADIUS):
    dx,dy=end[0]-start[0],end[1]-start[1]
    x,y=start[0]-center[0],start[1]-center[1]
    a=dx*dx+dy*dy
    c=x*x+y*y-radius*radius
    if c<=0: return 0.
    if a<1e-12: return None
    b=x*dx+y*dy
    disc=b*b-a*c
    if disc<0: return None
    t=(-b-math.sqrt(disc))/a
    return t if 0<=t<=1 else None


def wall_entry(state,start,end,margin=0,walk=False,ignore_water=False):
    geometry=state["geometry"]
    all_walls=geometry["walls"]+geometry.get("indestructible_walls",[])
    blocks=all_walls+([] if ignore_water else geometry.get("water",[])) if walk else all_walls
    entries=(box_t(start,end,box,margin) for box in blocks)
    return min((t for t in entries if t is not None),default=2.)


def walks_on_water(actor):
    if not actor:
        return False
    hero = actor["hero"] if isinstance(actor, dict) else actor
    if hero == "rt":
        return isinstance(actor, dict) and actor.get("split_origin") is not None
    return "water_walk" in hero_mechs(hero)


def can_move(state,start,end,hero=None):
    ignore_water=walks_on_water(hero)
    return (RADIUS <= end[0] <= WIDTH-RADIUS and RADIUS <= end[1] <= HEIGHT-RADIUS
            and wall_entry(state,start,end,RADIUS,walk=True,ignore_water=ignore_water)>1)


def sweep_displacement(state, start, direction, length, *, ignore_water=False):
    """Travel along a segment until the first obstructed hitbox."""
    if length <= 0:
        return start[:], 0.0, ()
    end = [start[i] + direction[i] * length for i in range(2)]
    geometry = state["geometry"]
    blocks = list(geometry["walls"]) + list(geometry.get("indestructible_walls", ()))
    if not ignore_water:
        blocks.extend(geometry.get("water", ()))
    blocks.extend(([-1, -1, 1, HEIGHT + 2], [WIDTH, -1, 1, HEIGHT + 2],
                   [-1, -1, WIDTH + 2, 1], [-1, HEIGHT, WIDTH + 2, 1]))
    fraction = 1.0
    normal_axes = set()
    for box in blocks:
        contact = box_t(start, end, box, RADIUS)
        if contact is None or contact > fraction + 1e-8:
            continue
        axes = set()
        for i in range(2):
            if abs(direction[i]) < 1e-9:
                continue
            face = box[i] - RADIUS if direction[i] > 0 else box[i] + box[i + 2] + RADIUS
            if abs(start[i] + direction[i] * length * contact - face) < 1e-6:
                axes.add(i)
        if not axes and contact == 0:
            # A center on an expanded boundary may move away or along the face.
            if any(abs(start[i] - face) < 1e-8 and direction[i] * sign >= 0
                   for i in range(2)
                   for face, sign in ((box[i] - RADIUS, -1), (box[i] + box[i + 2] + RADIUS, 1))):
                continue
            axes = set(range(2))
        if contact < fraction - 1e-8:
            normal_axes.clear()
        fraction = min(fraction, contact)
        normal_axes.update(axes)
    traveled = max(0.0, fraction * length - (CONTACT_GAP if normal_axes else 0.0))
    return [round(start[i] + direction[i] * traveled, 3) for i in range(2)], traveled, tuple(sorted(normal_axes))


def knockback(state, unit, direction, length):
    norm = math.hypot(*direction)
    if norm < 1e-9:
        return
    direction = [component / norm for component in direction]
    ignore_water = walks_on_water(unit)
    unit["pos"], traveled, _ = sweep_displacement(state, unit["pos"], direction, length, ignore_water=ignore_water)
    if traveled > 0:
        unit.pop("rush", None)


def place_wall(state, rect):
    """Add a custom obstacle without overwriting an occupied or reserved tile."""
    if not isinstance(rect, (list, tuple)) or len(rect) != 4 or not all(
        type(value) in (int, float) and math.isfinite(value) for value in rect
    ):
        return False
    x, y, width, height = rect
    if width <= 0 or height <= 0 or x < 0 or y < 0 or x + width > WIDTH or y + height > HEIGHT:
        return False
    geometry = state["geometry"]
    obstacles = geometry["walls"] + geometry.get("indestructible_walls", []) + geometry.get("water", [])
    if any(x < a + w and x + width > a and y < b + h and y + height > b for a, b, w, h in obstacles):
        return False
    reserved = list(geometry.get("sites", ()))
    if geometry.get("mine") is not None:
        reserved.append(geometry["mine"])
    reserved.extend(spawn(uid, state) for side in SIDES for uid in unit_ids(side))
    reserved.extend(u["pos"] for u in state["units"].values() if u["hp"] > 0 or u.get("doug_revive_at"))
    reserved.extend(sm["pos"] for sm in state.get("summons", ()) if sm["hp"] > 0)
    reserved.extend(endpoint for portal in state.get("portals", ()) for endpoint in (portal["a"], portal["b"]))
    reserved.extend(safe["pos"] for safe in state.get("heist_state", {}).get("safes", {}).values())
    if state.get("ball_state"):
        reserved.append(state["ball_state"]["pos"])
    if state.get("bounty_state", {}).get("blue_star"):
        reserved.append(state["bounty_state"]["blue_star"]["pos"])
    if any(box_t(point, point, rect, RADIUS) is not None for point in reserved):
        return False
    geometry["walls"] = [*geometry["walls"], list(rect)]
    return True



def line_of_fire(state,start,end,hero=None):
    if hero and "over_wall" in hero_mechs(hero):
        return True
    return wall_entry(state,start,end)>1


def in_realm(u, tick):
    return u.get("realm_until",0)>tick


def is_detected(state,uid,observer_side):
    u=state["units"].get(uid)
    if not u or uid[0]==observer_side or u["hp"]<=0:
        return True
    tick=state["tick"]
    u_realm=in_realm(u,tick)
    observers=[o for oid,o in state["units"].items() if oid[0]==observer_side and o["hp"]>0 and in_realm(o,tick)==u_realm]
    if not observers:
        return False
    if u.get("stealth_until",0)>tick:
        return any(distance(u["pos"],o["pos"])<=STEALTH_REVEAL_DIST for o in observers)
    if inside_cover(state,u["pos"]):
        if u.get("reveal_until",0)>tick or u.get("crow_poison_until",0)>tick:
            return True
        if state.get("team_reveal_until",{}).get(observer_side,0)>tick:
            return True
        for z in state.get("zones",()):
            if z["side"]==observer_side and (z["kind"] in ("watchtower","reveal_root","residue") or (z["kind"]=="ants" and z.get("scout"))):
                if distance(u["pos"],z["pos"])<=z["r"]:
                    return True
        for o in observers:
            rad=hm.unit_bush_reveal_radius(_SIM, o)
            if o["hero"]=="buzz" and o.get("xray_until",0)>tick:
                rad=max(rad, 6.0)
            if distance(u["pos"],o["pos"])<=rad:
                return True
        return False
    return True


def visible(state,start,end,hero=None,target_uid=None,observer_side=None):
    if target_uid is not None and observer_side is not None:
        if not is_detected(state,target_uid,observer_side):
            return False
    return line_of_fire(state,start,end,hero)


def break_terrain(state,center,radius=2.2):
    cx,cy=center
    def keep(rect):
        x,y,w,h=rect
        nx=max(x,min(cx,x+w))
        ny=max(y,min(cy,y+h))
        return math.hypot(cx-nx,cy-ny)>radius
    state["geometry"]["walls"]=[r for r in state["geometry"]["walls"] if keep(r)]
    state["geometry"]["cover"]=[r for r in state["geometry"]["cover"] if keep(r)]


def advance(start,target,length):
    d=distance(start,target)
    if d<=length: return list(target)
    return [start[i]+(target[i]-start[i])*length/d for i in range(2)]


def inside_cover(state,pos):
    return any(x<=pos[0]<=x+w and y<=pos[1]<=y+h for x,y,w,h in state["geometry"]["cover"])


def clean_point(raw):
    if (not isinstance(raw,list) or len(raw)!=2 or
        any(type(n) not in (int,float) or not 0<=n<=limit for n,limit in zip(raw,(WIDTH,HEIGHT)))):
        raise ValueError("坐标需要是场内的 [x,y]。")
    return [round(float(n),3) for n in raw]


def validate_orders(state,side,orders):
    if not isinstance(orders,dict) or any(uid not in unit_ids(side) for uid in orders):
        raise ValueError("actions 必须是按本方 A0–A2 或 B0–B2 编号登记的对象。")
    result={}
    for uid,action in orders.items():
        if not isinstance(action,dict) or set(action)-{"move_to","aim_at","target","fire","gadget","hyper","super"}:
            raise ValueError(uid+" 指令只支持 move_to、aim_at、target、fire、gadget、hyper、super。")
        fresh={}
        for field in ("move_to","aim_at"):
            if field in action: fresh[field]=clean_point(action[field])
        if "aim_at" in action and "target" in action:
            raise ValueError(uid+" 只能选择定点瞄准或跟踪一个目标。")
        if "target" in action:
            if not isinstance(action["target"],str) or action["target"] not in unit_ids(other(side)):
                raise ValueError(uid+" 的跟踪目标必须是敌方单位编号。")
            fresh["target"]=action["target"]
        for bfield in ("fire","gadget","hyper"):
            if bfield in action and type(action[bfield]) is not bool:
                raise ValueError(uid+f" 的 {bfield} 需要 true 或 false。")
            fresh[bfield]=action.get(bfield,False)
        if "super" in action:
            if type(action["super"]) is not bool:
                raise ValueError(uid+" 的 super 需要 true 或 false。")
            fresh["super"]=action["super"]
        if fresh["fire"] and "aim_at" not in fresh and "target" not in fresh:
            raise ValueError(uid+" 开火需要 aim_at 或 target。")
        result[uid]=fresh
    return result


def separate_units(state,alive):
    pairs=list(combinations(alive.values(),2))
    for _ in range(3):
        for first,second in pairs:
            a,b=first["pos"],second["pos"]
            gap=distance(a,b)
            if gap>=2*RADIUS: continue
            dx,dy=((b[0]-a[0])/gap,(b[1]-a[1])/gap) if gap>1e-4 else (1.,0.)
            push=RADIUS-gap/2+.002
            left=[a[0]-dx*push,a[1]-dy*push]
            right=[b[0]+dx*push,b[1]+dy*push]
            if can_move(state,a,left,first): first["pos"]=[round(c,3) for c in left]
            if can_move(state,b,right,second): second["pos"]=[round(c,3) for c in right]


def finish_match(state,winner,reason):
    state.update(phase="finished",winner=winner,reason=reason)


def gem_drop_pos(state,index):
    mx,my=state["geometry"]["mine"]
    if index==0:
        return [round(mx,2),round(my,2)]
    side_bias=-.72 if index%2==1 else .72
    rng=random.Random(seed_for(state["seed"],"gem-drop",index))
    dy=rng.uniform(-.75,.75)
    return [round(mx+side_bias,2),round(my+dy,2)]


def settle_gems(state,alive):
    gems=state["gem_state"]
    tick=state["tick"]
    ground_total=sum(g["count"] for g in gems["ground"])
    if tick>=gems["next_spawn"]:
        if gems["spawned"]<GEM_MAX_TOTAL and ground_total<GEM_GROUND_CAP:
            pos=gem_drop_pos(state,gems["spawned"])
            gems["ground"].append({"pos":pos,"count":1,"ready":tick})
            gems["spawned"]+=1
            gems["next_spawn"]=(GEM_SECOND_TICK if gems["spawned"]==1 else tick+GEM_SPAWN_TICKS)
        else:
            gems["next_spawn"]=tick+5
    ground=[]
    for item in gems["ground"]:
        point=item["pos"]
        nearby=sorted((distance(u["pos"],point),uid) for uid,u in alive.items()
                      if u["hp"]>0 and distance(u["pos"],point)<=.95)
        contested=(len(nearby)>1 and nearby[0][1][0]!=nearby[1][1][0]
                   and abs(nearby[0][0]-nearby[1][0])<.025)
        if tick>=item["ready"] and nearby and not contested:
            alive[nearby[0][1]]["gems"]+=item["count"]
        else:
            ground.append(item)
    gems["ground"]=ground
    totals={side:sum(u["gems"] for uid,u in alive.items() if uid[0]==side and u["hp"]>0) for side in SIDES}
    state["score"]=totals
    leader=next((s for s in SIDES if totals[s]>=GEM_GOAL and totals[s]>totals[other(s)]),None)
    if leader!=gems["leader"]:
        gems.update(leader=leader,since=tick if leader else None)
    if leader and tick-gems["since"]>=GEM_COUNTDOWN_TICKS:
        finish_match(state,leader,"gem_countdown")
    elif tick>=GEM_LIMIT:
        winner=max(totals,key=totals.get) if totals["A"]!=totals["B"] else None
        finish_match(state,winner,"gem_time_limit" if winner else "draw")


def damage_safe(state, side, amount, tick):
    """Apply damage to Heist safe with authentic 75%/50%/25% brief invulnerability shields."""
    if state["mode"]!="heist" or amount<=0:
        return 0
    safe=state["heist_state"]["safes"][side]
    if safe["hp"]<=0 or tick<safe.get("shield_until",0):
        return 0
    old_hp=safe["hp"]
    new_hp=max(0,old_hp-round(amount))
    thresholds=safe.setdefault("thresholds",[0.75,0.50,0.25])
    if thresholds:
        thresh_hp=round(safe["max_hp"]*thresholds[0])
        if old_hp>thresh_hp and new_hp<=thresh_hp:
            new_hp=thresh_hp
            thresholds.pop(0)
            safe["shield_until"]=tick+12  # 2.4s invulnerability shield per 25% milestone
    safe["hp"]=new_hp
    return old_hp-new_hp


def settle_heist(state):
    safes=state["heist_state"]["safes"]
    state["score"]={s:round(safes[s]["hp"]/safes[s]["max_hp"]*100) for s in SIDES}
    dead=[s for s in SIDES if safes[s]["hp"]<=0]
    if dead:
        winner=None if len(dead)==2 else other(dead[0])
        finish_match(state,winner,"safe_destroyed" if winner else "draw")
    elif state["tick"]>=HEIST_LIMIT:
        winner=None if safes["A"]["hp"]==safes["B"]["hp"] else ("A" if safes["A"]["hp"]>safes["B"]["hp"] else "B")
        finish_match(state,winner,"safe_hp" if winner else "draw")


def settle_hotzone(state,alive):
    hz=state["hotzone_state"]
    sites=state["geometry"]["sites"]
    for i,pos in enumerate(sites):
        for s in SIDES:
            if hz["progress"][s][i]>=100.0: continue
            if any(uid[0]==s and distance(u["pos"],pos)<=2.8 for uid,u in alive.items()):
                hz["progress"][s][i]=min(100.0,round(hz["progress"][s][i]+.65,2))
    state["score"]={s:round(sum(hz["progress"][s])/max(1,len(sites))) for s in SIDES}
    done=[s for s in SIDES if all(p>=100.0 for p in hz["progress"][s])]
    if done:
        winner=None if len(done)==2 else done[0]
        finish_match(state,winner,"hotzone_complete" if winner else "draw")
    elif state["tick"]>=HOTZONE_LIMIT:
        a,b=sum(hz["progress"]["A"]),sum(hz["progress"]["B"])
        winner=None if abs(a-b)<1e-6 else ("A" if a>b else "B")
        finish_match(state,winner,"hotzone_progress" if winner else "draw")


def settle_bounty(state,alive):
    bs=state["bounty_state"]["blue_star"]
    if bs["holder"] is None:
        nearby=sorted((distance(u["pos"],bs["pos"]),uid) for uid,u in alive.items()
                      if distance(u["pos"],bs["pos"])<=.85 and not (uid==bs.get("kick_ignore") and state["tick"]<bs.get("kick_until",0)))
        if nearby:
            picker=nearby[0][1]
            bs["holder"]=picker[0]
            state["score"][picker[0]]+=1
    if max(state["score"].values())>=BOUNTY_GOAL or state["tick"]>=BOUNTY_LIMIT:
        a,b=state["score"]["A"],state["score"]["B"]
        if a!=b:
            finish_match(state,"A" if a>b else "B","bounty_stars")
        elif bs["holder"]:
            finish_match(state,bs["holder"],"blue_star_tiebreak")
        else:
            finish_match(state,None,"draw")


def reset_positions(state):
    # Remove any Sprout/Meeple temporary walls from geometry["walls"] before clearing temp_walls
    tw_rects = [tw.get("rect") for tw in state.get("temp_walls", []) if tw.get("rect") is not None]
    if tw_rects:
        rem_walls = []
        for w in state["geometry"]["walls"]:
            matched = False
            for idx, tr in enumerate(tw_rects):
                if w == tr:
                    tw_rects.pop(idx)
                    matched = True
                    break
            if not matched:
                rem_walls.append(w)
        state["geometry"]["walls"] = rem_walls
    state["bullets"]=[]
    state["zones"]=[]
    state["summons"]=[]
    state["portals"]=[]
    state["pickups"]=[]
    state["temp_walls"]=[]
    state["team_reveal_until"]={"A":0,"B":0}
    state["chuck_posts"]={}
    for uid,u in state["units"].items():
        for key in (
            "rush","roll_distance","roll_heading","split_origin","heat","enraged_until","tracked_enemies",
            "meg_form","bonnie_form","melodie_dashes","free_super_until","orbit_notes","decay_shield",
            "rage","fish","nova_stacks","sirius_shadows","kaze_form","airborne","charge_state",
            "willow_control","controlled_by","kit_attached","kit_rider","personal_shield",
            "dive_until","sleep_until","invuln_until","ghost_until","extra_dmg_until","extra_range_until",
        ):
            u.pop(key,None)
        u.update(pos=spawn(uid,state),vel=[0.0,0.0],reload_tick=0,next_fire=0,
                 revive=None,shield_until=0,slow_until=0,stun_until=0,mute_until=0,speed_until=0,
                 poison_ticks=0,poison_dmg=0,reveal_until=0,stealth_until=0,
                 root_until=0,last_combat_tick=state["tick"],pending_shot=None,
                 hyper_until=0,boost_until=0,bea_charged=False,surge_stage=0,
                 freeze=0,last_freeze_tick=0,chester_stage=1,realm_until=0,cocoon_hp=0,cocoon_until=0,
                 portal_cd=0,colette_return=None,doug_revive_at=0,marks={},
                 gear_shield=900 if "shield" in u.get("gears",()) else 0,band_aid_cd=0)
        u["hp"] = hm.unit_max_hp(_SIM, u)
        u["ammo"] = max_ammo(u["hero"], u)
        if u["hero"] == "wendy":
            u["personal_shield"] = round(u["hp"] * .4)
        if "start_charged" in hero_mechs(u["hero"]):
            u["super"]=100


def settle_knockout(state,alive):
    ko=state["knockout_state"]
    ko["round_tick"]+=1
    if ko["round_tick"]>=KNOCKOUT_GAS_START:
        ko["gas"]=min(9.5,round((ko["round_tick"]-KNOCKOUT_GAS_START)*.055,2))
        g=ko["gas"]
        if ko["round_tick"]%5==0:
            for uid,u in list(alive.items()):
                if u["pos"][0]<g or u["pos"][0]>WIDTH-g or u["pos"][1]<g or u["pos"][1]>HEIGHT-g:
                    u["hp"]=max(0,u["hp"]-1000)
                    if u["hp"]==0:
                        state["kills"][other(uid[0])]+=1
                        alive.pop(uid,None)
    alive_sides={s:sum(1 for uid in alive if uid[0]==s) for s in SIDES}
    round_over=alive_sides["A"]==0 or alive_sides["B"]==0 or ko["round_tick"]>=KNOCKOUT_ROUND_LIMIT
    if not round_over:
        return
    if alive_sides["A"]!=alive_sides["B"]:
        rw="A" if alive_sides["A"]>alive_sides["B"] else "B"
        ko["round_wins"][rw]+=1
    state["score"]=dict(ko["round_wins"])
    if max(ko["round_wins"].values())>=KNOCKOUT_WIN_ROUNDS or state["tick"]>=KNOCKOUT_ROUND_LIMIT*3:
        a,b=ko["round_wins"]["A"],ko["round_wins"]["B"]
        finish_match(state,None if a==b else ("A" if a>b else "B"),"knockout_rounds" if a!=b else "draw")
    else:
        ko["round_tick"]=0
        ko["gas"]=0.0
        reset_positions(state)


def settle_ball(state,alive):
    bs=state["ball_state"]
    if not bs["overtime"] and state["tick"]>=BALL_OVERTIME and state["score"]["A"]==state["score"]["B"]:
        bs["overtime"]=True
        state["geometry"]["walls"]=[]
        state["geometry"]["indestructible_walls"]=[]
        state["geometry"]["cover"]=[]
    if bs["carrier"] and bs["carrier"] not in alive:
        bs["carrier"]=None
    if bs["carrier"] is None:
        # Advance loose ball with real wall collision (margin=0.28) and normal-vector bounce
        b_rad = 0.28
        cur = bs["pos"][:]
        vx, vy = bs["vec"]
        rem_t = DT
        for _ in range(2):
            if abs(vx) < 0.05 and abs(vy) < 0.05 or rem_t <= 1e-4:
                break
            nxt = [max(b_rad, min(WIDTH - b_rad, cur[0] + vx * rem_t)),
                   max(b_rad, min(HEIGHT - b_rad, cur[1] + vy * rem_t))]
            wt = wall_entry(state, cur, nxt, margin=b_rad, walk=False)
            if wt <= 1.0:
                hit_t = max(0.0, wt - 0.02)
                hit_pt = [cur[0] + (nxt[0] - cur[0]) * wt, cur[1] + (nxt[1] - cur[1]) * wt]
                # Super kick breaks destructible walls upon actual impact (never telekinetically, never iron walls!)
                if bs.get("super_kick"):
                    before_n = len(state["geometry"]["walls"])
                    break_terrain(state, hit_pt, 1.35)
                    if len(state["geometry"]["walls"]) < before_n:
                        cur = nxt
                        break
                cur = [cur[0] + (nxt[0] - cur[0]) * hit_t, cur[1] + (nxt[1] - cur[1]) * hit_t]
                # Determine wall normal (X-face vs Y-face) for authentic bounce
                hit_x = wall_entry(state, cur, [cur[0] + (0.35 if vx >= 0 else -0.35), cur[1]], margin=b_rad, walk=False) <= 1.0
                if hit_x:
                    vx = -vx * 0.70
                    vy = vy * 0.85
                else:
                    vy = -vy * 0.70
                    vx = vx * 0.85
                rem_t *= (1.0 - wt)
            else:
                cur = nxt
                break
        bs["pos"] = [round(cur[0], 3), round(cur[1], 3)]
        bs["vec"] = [round(vx * 0.84, 3), round(vy * 0.84, 3)]
        if math.hypot(*bs["vec"]) < 3.0:
            bs["super_kick"] = False
        nearby=sorted((distance(u["pos"],bs["pos"]),uid) for uid,u in alive.items()
                      if distance(u["pos"],bs["pos"])<=.85 and not (uid==bs.get("kick_ignore") and state["tick"]<bs.get("kick_until",0)))
        if nearby:
            bs["carrier"]=nearby[0][1]
            bs["vec"]=[0.0,0.0]
    if bs["carrier"]:
        u=alive[bs["carrier"]]
        bs["pos"]=u["pos"][:]
        # Kicking / shooting requires explicit player fire+ammo (or Super) in combat_tick!
    # Check goals (7-tile wide goal centered at y=10.5)
    bx,by=bs["pos"]
    scored=None
    if bx>=WIDTH-1.6 and 7.0<=by<=14.0:
        scored="A"
    elif bx<=1.6 and 7.0<=by<=14.0:
        scored="B"
    if scored:
        state["score"][scored]+=1
        if state["score"][scored]>=BALL_GOAL or bs["overtime"]:
            finish_match(state,scored,"brawl_ball_goals")
            return
        bs["pos"]=[WIDTH/2,HEIGHT/2]
        bs["vec"]=[0.0,0.0]
        bs["carrier"]=None
        reset_positions(state)
    elif state["tick"]>=BALL_LIMIT:
        a,b=state["score"]["A"],state["score"]["B"]
        finish_match(state,None if a==b else ("A" if a>b else "B"),"brawl_ball_time" if a!=b else "draw")


def activate_hyper(u, tick):
    u["hyper"]=0
    # Authentic 5.0s (25 ticks); ONLY the 33 Buffies heroes with Hyper Buffie get +1.4s (32 ticks)
    buffy = hm.active_buffie(_SIM, u)
    dur=HYPER_BASE_TICKS+(HYPER_BUFFY_EXTRA_TICKS if buffy == "hyper" else 0)
    u["hyper_until"]=max(u.get("hyper_until",0), tick+dur)
    if buffy == "gadget":
        u["gadget_cd"] = min(u.get("gadget_cd", 0), tick)
    u["last_combat_tick"]=tick


def activate_gadget(state, uid, u, aim, alive, hits, tick, bullets=None):
    hm.execute_gadget(_SIM, state, uid, u, aim, alive, hits, bullets if bullets is not None else state["bullets"], tick)


def add_zone(state, pos, radius, side, kind, until, dps=0, owner=None):
    state.setdefault("zones", []).append({
        "pos": [round(pos[0], 2), round(pos[1], 2)],
        "r": round(radius, 2),
        "side": side,
        "kind": kind,
        "until": until,
        "dps": round(dps),
        "owner": owner,
    })


def start_rush(unit, aim, length, damage, scale, *, rolling=False):
    d = distance(unit["pos"], aim)
    if d < .03 or length <= 0:
        return False
    unit["rush"] = {
        "direction": [(aim[i] - unit["pos"][i]) / d for i in range(2)],
        "remaining": length,
        "bounces": int(rolling),
        "contacted_targets": [],
        "rolling": rolling,
        "damage": damage,
        "scale": scale,
    }
    return True


def resolve_rush_landing(state, uid, unit, alive, hits, damage, scale, tick, *, grounded=True):
    if unit["hero"] in WALL_BREAKERS:
        break_terrain(state, unit["pos"], 2.0 * scale)
    for eid, enemy in alive.items():
        if eid[0] == uid[0] or in_realm(enemy, tick) != in_realm(unit, tick):
            continue
        if grounded and wall_entry(state, unit["pos"], enemy["pos"]) <= 1:
            continue
        if distance(unit["pos"], enemy["pos"]) <= 1.9 * scale:
            hits[eid] = hits.get(eid, 0) + round(damage * 1.15)
            if unit["hero"] == "kaze":
                enemy.setdefault("marks", {})["kaze"] = {"by": uid, "explode_at": tick + 10,
                                                        "dmg": round(2200 * scale)}
            elif unit["hero"] == "buzz":
                enemy["stun_until"] = max(enemy.get("stun_until", 0), tick + round(7 * scale))
                enemy["pending_shot"] = None


def tick_rush(state, uid, unit, alive, hits, tick):
    rush = unit["rush"]
    origin = unit["pos"][:]
    direction = rush["direction"]
    remaining = rush["remaining"]
    bounces = rush["bounces"]
    contacted = set(rush["contacted_targets"])
    ignore_water = rush["rolling"] or walks_on_water(unit)
    budget = min(remaining, RUSH_SPEED * DT)
    while budget > 1e-6:
        start = unit["pos"]
        end, traveled, axes = sweep_displacement(state, start, direction, budget, ignore_water=ignore_water)
        unit["pos"] = end
        if rush["rolling"] and traveled > 0:
            for eid, enemy in alive.items():
                if eid[0] == uid[0] or eid in contacted or in_realm(enemy, tick) != in_realm(unit, tick):
                    continue
                contact = circle_t(start, end, enemy["pos"], radius=RADIUS + .6)
                if contact is None:
                    continue
                contact_pos = [start[i] + (end[i] - start[i]) * contact for i in range(2)]
                if wall_entry(state, contact_pos, enemy["pos"]) <= 1:
                    continue
                contacted.add(eid)
                hits[eid] = hits.get(eid, 0) + round(800 * rush["scale"])
                knockback(state, enemy, direction, 1.5)
        remaining -= traveled
        budget -= traveled
        if not axes:
            break
        if not bounces:
            remaining = 0
            break
        bounces -= 1
        direction = [(-direction[i] if i in axes else direction[i]) for i in range(2)]
    unit["vel"] = [round((unit["pos"][i] - origin[i]) / DT, 3) for i in range(2)]
    if rush.get("trunk_ants"):
        add_zone(state, unit["pos"], 2.0, uid[0], "ants", tick + 45, 0, uid)
        state["zones"][-1]["dmg_reduce"] = (hm.sp_idx(unit) == 0)
        state["zones"][-1]["scout"] = (hm.sp_idx(unit) == 1)
    if rush.get("darryl_hc"):
        for k in range(4):
            ang = (tick + k) * (math.pi / 2)
            state["bullets"].append({"pos": unit["pos"][:], "origin": unit["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                                     "left": 5.5, "reach": 5.5, "speed": 13.0, "damage": 500, "side": uid[0],
                                     "owner": uid, "hero": "darryl", "over_wall": False, "pierce": False,
                                     "bounces": 0, "hit": [], "is_super": True, "hyper": True})
    if remaining <= 1e-6:
        unit.pop("rush", None)
        if not rush["rolling"]:
            resolve_rush_landing(state, uid, unit, alive, hits, rush["damage"], rush["scale"], tick)
    else:
        unit["rush"] = dict(rush, direction=direction, remaining=remaining, bounces=bounces,
                            contacted_targets=sorted(contacted))


def is_airborne(u, tick):
    ab = u.get("airborne")
    return bool(ab and ab.get("until", 0) > tick)


def is_untargetable(u, tick):
    if is_airborne(u, tick):
        return True
    if u.get("dive_until", 0) > tick:
        return True
    ka = u.get("kit_attached")
    if ka and ka.get("until", 0) > tick:
        return True
    return False


def resolve_airborne_landing(state, uid, u, ab, alive, hits, bullets, tick):
    u["pos"] = [round(c, 3) for c in ab["end"]]
    u["vel"] = [0.0, 0.0]
    hero = ab["hero"]
    side = uid[0]
    h_mult = 1.20 if ab.get("is_hc") else 1.0
    damage = ab.get("damage", roster_stats(hero)[3])
    if hero == "elprimo":
        break_terrain(state, u["pos"], 2.4 * h_mult)
        for eid, enemy in alive.items():
            if eid[0] != side and not is_untargetable(enemy, tick) and distance(u["pos"], enemy["pos"]) <= 2.4 * h_mult:
                hits[eid] = hits.get(eid, 0) + round(1920 * h_mult)
                d_ep = max(0.05, distance(u["pos"], enemy["pos"]))
                knockback(state, enemy, [(enemy["pos"][i] - u["pos"][i]) / d_ep for i in range(2)], 1.8)
                enemy["poison_ticks"] = max(enemy.get("poison_ticks", 0), 3)
                enemy["poison_dmg"] = max(enemy.get("poison_dmg", 0), 300)
    elif hero == "edgar":
        u["speed_until"] = max(u.get("speed_until", 0), tick + 12)
        for eid, enemy in alive.items():
            if eid[0] != side and not is_untargetable(enemy, tick) and distance(u["pos"], enemy["pos"]) <= 2.2 * h_mult:
                hits[eid] = hits.get(eid, 0) + round(1490 * h_mult)
    elif hero == "crow":
        for k in range(10):
            ang = k * (2 * math.pi / 10)
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": 7.0, "reach": 7.0, "speed": 13.0, "damage": round(640 * h_mult),
                            "side": side, "owner": uid, "hero": "crow", "over_wall": False, "pierce": False,
                            "bounces": 0, "hit": [], "is_super": True, "hyper": ab.get("is_hc", False)})
    elif hero == "mico":
        for eid, enemy in alive.items():
            if eid[0] != side and not is_untargetable(enemy, tick) and distance(u["pos"], enemy["pos"]) <= 2.6 * h_mult:
                hits[eid] = hits.get(eid, 0) + round(2380 * h_mult)


def activate_super(state,uid,u,aim,alive,hits,bullets,tick):
    hero=u["hero"]
    side=uid[0]
    is_hc=u.get("hyper_until",0)>tick
    h_mult=1.20 if is_hc else 1.0
    max_hp,_,reach,damage,speed,_=roster_stats(hero)
    # 1. Authentic multi-tick Z-axis airborne leaps (untargetable mid-air!)
    if hero in ("elprimo","piper","crow","edgar","mico"):
        u["super"]=0
        start_p=u["pos"][:]
        jump_rng=6.5 if hero in ("piper","crow","elprimo") else 5.5
        dest=advance(start_p,aim,min(jump_rng,distance(start_p,aim)))
        dest=[max(RADIUS,min(b-RADIUS,c)) for c,b in zip(dest,(WIDTH,HEIGHT))]
        if wall_entry(state,dest,dest,RADIUS,walk=True,ignore_water="water_walk" in hero_mechs(hero))<=1:
            dest=start_p[:]
        if hero=="piper":
            # Piper drops 4 grenades at takeoff position
            break_terrain(state,start_p,2.4*h_mult)
            for eid,enemy in alive.items():
                if eid[0]!=side and not is_untargetable(enemy,tick) and distance(start_p,enemy["pos"])<=2.6*h_mult:
                    hits[eid]=hits.get(eid,0)+round(1800*h_mult)
        elif hero=="crow":
            for k in range(8):
                ang=k*(math.pi/4)
                bullets.append({"pos":start_p[:],"origin":start_p[:],"vec":[math.cos(ang),math.sin(ang)],
                                "left":6.5,"reach":6.5,"speed":13.0,"damage":round(640*h_mult),
                                "side":side,"owner":uid,"hero":"crow","over_wall":False,"pierce":False,
                                "bounces":0,"hit":[],"is_super":True,"hyper":is_hc})
        air_ticks=4 if hero in ("elprimo","mico","piper") else 3
        u["airborne"]={"start":start_p,"end":dest,"start_tick":tick,"until":tick+air_ticks,
                       "hero":hero,"is_hc":is_hc,"damage":damage}
        return
    # 2. Authentic Willow true mind control (possess enemy to attack their own teammates!)
    if hero=="willow":
        u["super"]=0
        d=distance(u["pos"],aim)
        if d>=.03:
            vec=[(aim[i]-u["pos"][i])/d for i in range(2)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec,"left":8.5,"reach":8.5,
                            "speed":15.0,"damage":0,"side":side,"owner":uid,"hero":"willow",
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":True,
                            "hyper":is_hc,"super_special":"willow_mc"})
        return
    # 3. Authentic Kit ally-attach (ride ally + heal + yarn ball throw) OR enemy pounce!
    if hero=="kit":
        u["super"]=0
        dest=advance(u["pos"],aim,min(6.0,distance(u["pos"],aim)))
        # Check for nearby ally at aim to attach onto
        near_allies=[(distance(dest,ally["pos"]),oid,ally) for oid,ally in alive.items()
                     if oid[0]==side and oid!=uid and not is_untargetable(ally,tick) and distance(dest,ally["pos"])<=2.4]
        if near_allies:
            _,host_uid,host_u=min(near_allies)
            u["pos"]=host_u["pos"][:]
            u["kit_attached"]={"host":host_uid,"until":tick+30,"is_hc":is_hc}
            return
        # Otherwise pounce onto nearest enemy at aim
        dest=[max(RADIUS,min(b-RADIUS,c)) for c,b in zip(dest,(WIDTH,HEIGHT))]
        if wall_entry(state,dest,dest,RADIUS,walk=True)>1:
            u["pos"]=[round(c,3) for c in dest]
        for eid,enemy in alive.items():
            if eid[0]!=side and not is_untargetable(enemy,tick) and distance(u["pos"],enemy["pos"])<=2.2:
                hits[eid]=hits.get(eid,0)+round(1800*h_mult)
                enemy["stun_until"]=max(enemy.get("stun_until",0),tick+8)
                enemy["pending_shot"]=None
                break
        return
    # 4. Authentic Chuck railway posts (up to 4) & multi-segment rail dash!
    if hero=="chuck":
        u["super"]=0
        posts=state.setdefault("chuck_posts",{}).setdefault(uid,[])
        near_posts=[(distance(u["pos"],pt),i,pt) for i,pt in enumerate(posts) if distance(u["pos"],pt)<=8.0]
        if near_posts and (len(posts)>=2 or distance(u["pos"],aim)<=3.0):
            # Dash along connected rail posts starting from nearest post!
            _,start_i,_=min(near_posts)
            ordered=posts[start_i:]+posts[:start_i]
            if len(ordered)==1:
                ordered=[ordered[0]]
            u["shield_until"]=max(u.get("shield_until",0),tick+12)
            u["chuck_rail"]={"waypoints":[list(pt) for pt in ordered],"idx":0,"hit":[],"dmg":round(3500*h_mult)}
            return
        # Place a new railway post (max 4, FIFO)
        dest=advance(u["pos"],aim,min(7.5,distance(u["pos"],aim)))
        dest=[round(max(RADIUS,min(b-RADIUS,c)),2) for c,b in zip(dest,(WIDTH,HEIGHT))]
        posts.append(dest)
        if len(posts)>4:
            posts.pop(0)
        for eid,enemy in alive.items():
            if eid[0]!=side and not is_untargetable(enemy,tick) and distance(dest,enemy["pos"])<=2.0:
                hits[eid]=hits.get(eid,0)+round(1200*h_mult)
        return
    if hm.execute_super(_SIM, state, uid, u, aim, alive, hits, bullets, tick):
        return
    stype=hero_super(u["hero"])
    max_hp,_,reach,damage,speed,_=roster_stats(u["hero"])
    max_hp=hm.unit_max_hp(_SIM, u)
    is_hc=u.get("hyper_until",0)>tick
    sidx=hm.sp_idx(u)
    side=uid[0]
    u["super"]=0
    if u["hero"] == "rt":
        origin = u.pop("split_origin", None)
        if origin is None:
            u["split_origin"] = u["pos"][:]
            if is_hc:  # 360 Degrees: orbiting lasers
                for eid, enemy in alive.items():
                    if eid[0] != side and distance(u["pos"], enemy["pos"]) <= 4.0:
                        hits[eid] = hits.get(eid, 0) + 1400
        else:
            u["pos"] = origin
            heal_from_ability(u, u, 1000, tick)
        return
    if u["hero"] == "pearl":
        heat = u.get("heat", 0)
        dmg_p = round(3100 + (5422 - 3100) * heat)
        powers = ROSTER["pearl"]["star_powers"]
        selected = powers[u["star_power_idx"]]["name"]
        u["heat"] = heat / 2 if selected == "Heat Retention" else 0
        break_terrain(state, u["pos"], 3.33)
        if is_hc:  # Pyrolytic: leaves burning area
            add_zone(state, u["pos"], 3.33, side, "damage", tick + 20, 600, uid)
        for eid, enemy in alive.items():
            if eid[0] != side and in_realm(enemy,tick) == in_realm(u,tick) and distance(enemy["pos"],u["pos"]) <= 3.33:
                hits[eid] = hits.get(eid,0) + dmg_p
                knockback(state, enemy, [enemy["pos"][i]-u["pos"][i] for i in range(2)], 1.5)
        return
    if u["hero"] == "leon":
        u["stealth_until"]=max(u.get("stealth_until",0),tick+30)
        if is_hc:  # Limbo: stays invisible while attacking
            u["leon_hc_stealth_until"]=tick+30
        return
    if u["hero"]=="barley":
        impact=advance(u["pos"],aim,min(reach*1.1,distance(u["pos"],aim)))
        if is_hc:  # Bottled-Up Rage: larger zone & destroys bushes
            state["geometry"]["cover"]=[r for r in state["geometry"]["cover"] if distance((r[0]+r[2]/2,r[1]+r[3]/2),impact)>4.2]
        add_zone(state, impact, 4.2 if is_hc else 3.2, side, "damage", tick+20, 1400, uid)
        return
    if u["hero"]=="colette":
        # Colette Super: Push It SP0 pushes enemies; Mass Tax SP1 DR; HC Teen Spirit spirit hits twice
        d=distance(u["pos"],aim)
        if d>=.03:
            start_pos=u["pos"][:]
            far_pos=advance(start_pos,aim,7.5)
            far_pos=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(far_pos,(WIDTH,HEIGHT))]
            wt_hit=wall_entry(state,start_pos,far_pos,RADIUS,walk=True,ignore_water=True)
            if wt_hit<=1.0:
                far_pos=[start_pos[i]+(far_pos[i]-start_pos[i])*max(0.0,wt_hit-0.05) for i in range(2)]
            mult = 2.0 if is_hc else 1.0
            for eid,enemy in alive.items():
                if eid[0]!=side and circle_t(start_pos,far_pos,enemy["pos"],radius=RADIUS+0.6) is not None:
                    hits[eid]=hits.get(eid,0)+round(hm.unit_max_hp(_SIM, enemy)*0.20*mult)
                    if sidx==0:  # Push It
                        knockback(state, enemy, [far_pos[i]-start_pos[i] for i in range(2)], 2.5)
            if state["mode"]=="heist":
                esafe=state["heist_state"]["safes"][other(side)]
                if circle_t(start_pos,far_pos,esafe["pos"],radius=1.1) is not None:
                    damage_safe(state, other(side), round(2000*mult), tick)
            u["pos"]=[round(c,3) for c in far_pos]
            u["colette_return"]={"to":start_pos,"at":tick+2,"h_mult":mult}
            if sidx==1:  # Mass Tax
                u["mass_tax_until"]=tick+25
        return
    if u["hero"]=="hank":
        # Hank Super: 6-way radial torpedoes (2640 dmg each, homing with HC!) + heal 50% missing HP
        missing=max(0,max_hp-u["hp"])
        heal_from_ability(u, u, round(missing*0.50), tick)
        for k in range(6):
            ang=k*(math.pi/3.0)
            vec=[math.cos(ang),math.sin(ang)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec,"left":11.0,"reach":11.0,
                            "speed":14.0,"damage":2640,"side":side,"owner":uid,"hero":"hank",
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":True,"hyper":is_hc,
                            "homing":is_hc})
        return
    if u["hero"]=="gray":
        # Gray Super: bidirectional portal pair (+New Perspective SP1 heal 1000; HC Another Dimension 1000 shield)
        start_pos=u["pos"][:]
        dest_pos=advance(start_pos,aim,min(7.0,distance(start_pos,aim)))
        dest_pos=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(dest_pos,(WIDTH,HEIGHT))]
        if wall_entry(state,dest_pos,dest_pos,RADIUS,walk=True)>1:
            u["pos"]=[round(c,3) for c in dest_pos]
            if sidx==1:
                heal_from_ability(u, u, 1000, tick)
            if is_hc:
                u["decay_shield"]=u.get("decay_shield",0)+1000
                u["decay_rate"]=50
            state["portals"]=[p for p in state.get("portals",[]) if p.get("owner")!=uid]
            state.setdefault("portals",[]).append({
                "a":[round(start_pos[0],2),round(start_pos[1],2)],
                "b":[round(dest_pos[0],2),round(dest_pos[1],2)],
                "side":side,"owner":uid,"until":999999,"cd_until":tick+12,"locked":[uid],
                "heal_on_use":(sidx==1),"shield_on_use":is_hc,
            })
            u["portal_cd"]=tick+12
        return
    if u["hero"] in ("cordelius","charlie"):
        d=distance(u["pos"],aim)
        if d>=.03:
            direction=[(aim[i]-u["pos"][i])/d for i in range(2)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":8.5,"reach":8.5,
                            "speed":16.0,"damage":800 if u["hero"]=="charlie" else 0,
                            "side":side,"owner":uid,"hero":u["hero"],
                            "over_wall":u["hero"]=="cordelius","pierce":False,"bounces":0,"hit":[],
                            "is_super":True,"hyper":is_hc,"super_special":u["hero"],
                            "cord_shroom":(u["hero"]=="cordelius" and sidx==1),
                            "charlie_digest":(u["hero"]=="charlie" and sidx==0),
                            "charlie_slimy":(u["hero"]=="charlie" and sidx==1)})
        return
    if u["hero"]=="surge":
        # Surge Super: leap + slam + upgrade stage (HC Stage 5 -> stage 3 + 10s empowered)
        target_pos=advance(u["pos"],aim,min(2.6,distance(u["pos"],aim)))
        target_pos=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(target_pos,(WIDTH,HEIGHT))]
        if wall_entry(state,target_pos,target_pos,RADIUS,walk=True)>1:
            u["pos"]=[round(c,3) for c in target_pos]
        u["surge_stage"]=3 if is_hc else min(3,u.get("surge_stage",0)+1)
        for eid,enemy in alive.items():
            if eid[0]!=side and distance(u["pos"],enemy["pos"])<=2.4:
                hits[eid]=hits.get(eid,0)+2000
                knockback(state, enemy, [enemy["pos"][i]-u["pos"][i] for i in range(2)], 1.6)
        return
    if u["hero"]=="rey":
        u["shield_until"]=max(u.get("shield_until",0),tick+8)
        vis_enemies=[(distance(u["pos"],e["pos"]),eid,e) for eid,e in alive.items()
                     if eid[0]!=side and is_detected(state,eid,side) and distance(u["pos"],e["pos"])<=reach*1.2]
        vis_enemies.sort()
        for idx,(_,eid,e) in enumerate(vis_enemies[:(4 if is_hc else 3)]):
            d=max(.03,distance(u["pos"],e["pos"]))
            vec=[(e["pos"][i]-u["pos"][i])/d for i in range(2)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec,"left":reach*1.25,"reach":reach*1.25,
                            "speed":18.0,"damage":2400 if sidx==0 else 2000,"side":side,"owner":uid,"hero":"rey",
                            "over_wall":False,"pierce":is_hc,"bounces":0,"hit":[],"is_super":True,"hyper":is_hc,
                            "start_tick":tick+idx})
        return
    if u["hero"]=="ruby":
        impact=advance(u["pos"],aim,min(reach,distance(u["pos"],aim)))
        r_ruby=4.2 if is_hc else 3.4
        pct=0.15 if is_hc else 0.12
        state.setdefault("zones",[]).append({
            "pos":[round(impact[0],2),round(impact[1],2)],"r":r_ruby,"side":side,"kind":"root",
            "until":tick+18,"dps":0,"max_hp_pct":pct,"owner":uid,
        })
        for eid,enemy in alive.items():
            if eid[0]!=side and distance(impact,enemy["pos"])<=r_ruby:
                hits[eid]=hits.get(eid,0)+round(hm.unit_max_hp(_SIM, enemy)*pct)
                enemy["root_until"]=max(enemy.get("root_until",0),tick+8)
        return
    if u["hero"]=="doug":
        # Doug Super: hot-dog revive mark (+Fast Food SP0 speed boost on revive; HC burst on revive)
        cands=[(ally["hp"]/max(1,hm.unit_max_hp(_SIM, ally)),oid,ally) for oid,ally in alive.items()
               if oid[0]==side and distance(u["pos"],ally["pos"])<=4.8]
        if cands:
            _,oid,ally=min(cands)
            ally.setdefault("marks",{})["doug"]={"by":uid,"until":tick+25,"fast_food":(sidx==0),"hc":is_hc}
        return
    if u["hero"] in ("belle","cosmo"):
        d=distance(u["pos"],aim)
        if d>=.03:
            direction=[(aim[i]-u["pos"][i])/d for i in range(2)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":reach*1.25,"reach":reach*1.25,
                            "speed":max(16,speed*1.25),"damage":round(damage*0.85),"side":side,"owner":uid,"hero":u["hero"],
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":True,"hyper":is_hc,
                            "apply_mark":u["hero"],"homing":(u["hero"]=="belle" and is_hc),
                            "belle_grounded":(u["hero"]=="belle" and sidx==1),
                            "super_slow":10 if (u["hero"]=="cosmo" and is_hc) else 0})
        return


def _spawn_shot(state, uid, u, aim, alive, bullets, tick, hits=None, full_ammo_shot=False, charge_frac=1.0, fire_side=None):
    _,_,reach,damage,speed,_=roster_stats(u["hero"])
    eff_side=fire_side or uid[0]
    # Kit attached to ally switches basic attack to over-wall Yarn Ball lob (7.5 range, 1.6 AoE, 3200 dmg)!
    ka=u.get("kit_attached")
    if ka and ka.get("until",0)>tick:
        d=distance(u["pos"],aim)
        if d>=.03:
            vec=[(aim[i]-u["pos"][i])/d for i in range(2)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec,"left":min(7.5,d),"reach":7.5,
                            "speed":10.0,"damage":3200,"side":eff_side,"owner":uid,"hero":"kit",
                            "over_wall":True,"pierce":False,"bounces":0,"hit":[],"is_super":False,
                            "hyper":u.get("hyper_until",0)>tick,"aoe_r":1.6,"charge_gain":0})
        return
    # Hank / Angelo proportional scaling when releasing charge early!
    if u["hero"] in CHARGE_HEROES and charge_frac < 0.999:
        scale=0.25+0.75*max(0.0,min(1.0,charge_frac))
        damage=round(damage*scale)
        if u["hero"]=="hank":
            reach=round(1.33+2.0*max(0.0,min(1.0,charge_frac)),2)
    # Bea supercharged bee sting (4400 dmg after landing a normal shot)
    bea_super_shot=False
    if u["hero"]=="bea" and u.get("bea_charged"):
        damage=4400
        u["bea_charged"]=False
        bea_super_shot=True
    # Damage Gear: +15% damage when below 50% HP
    if "damage" in u.get("gears",()) and u["hp"]<hm.unit_max_hp(_SIM, u)*0.50:
        damage=round(damage*1.15)
    if u["hero"]=="surge" and u.get("surge_stage",0)>=2:
        reach+=2.0  # Surge Stage 2+ bonus range
    # 8-Bit Damage Booster turret aura (+35%, or +50% with Boosted Booster)
    best_boost = 1.0
    for sm in state.get("summons", ()):
        if sm["kind"] == "booster" and sm["side"] == uid[0] and sm["hp"] > 0 and distance(u["pos"], sm["pos"]) <= sm.get("buff_r", 3.2):
            best_boost = max(best_boost, sm.get("buff_mult", 1.35))
    if best_boost == 1.0 and any(z["kind"]=="damage_buff" and z["side"]==uid[0] and distance(u["pos"],z["pos"])<=z["r"] for z in state.get("zones",[])):
        best_boost = 1.35
    if best_boost > 1.0:
        damage=round(damage*best_boost)
    is_hyper=u.get("hyper_until",0)>tick
    if is_hyper:
        damage=round(damage*(1+hero_hc(u["hero"])["damage"]/100))
    mechs=hero_mechs(u["hero"])
    if u["hero"] == "rt" and walks_on_water(u) and hits is not None:
        for oid,enemy in alive.items():
            if oid[0] == uid[0] or in_realm(enemy,tick) != in_realm(u,tick):
                continue
            if any(distance(center,enemy["pos"]) <= 3.33 for center in (u["pos"],u["split_origin"])):
                marked = enemy.setdefault("marks",{}).pop("rt",None)
                hits[oid] = hits.get(oid,0) + 2480 + (1400 if marked else 0)
                add_charge(u,44.95)
        return
    # Authentic per-hero main attack patterns (111 heroes)
    if hits is not None and hm.execute_attack(_SIM, state, uid, u, aim, alive, bullets, tick, hits, full_ammo_shot, reach, damage, speed, is_hyper):
        return
    damage = round(damage * hm.unit_outgoing_damage_mult(_SIM, state, uid, u, tick))
    # Self-centered circular AOE fallback (Jacky 3.3 quake)
    if u["hero"] in ("hank","jacky","doug") and hits is not None:
        side=uid[0]
        if u["hero"]=="doug":
            for oid,ally in alive.items():
                if oid[0]==side and oid!=uid and distance(u["pos"],ally["pos"])<=reach:
                    heal_from_ability(u, ally, 1200)
        hit_any=False
        for eid,enemy in alive.items():
            if eid[0]!=side and distance(u["pos"],enemy["pos"])<=reach:
                edmg=damage
                if "belle" in enemy.get("marks",{}): edmg*=1.35
                if enemy.get("shield_until",0)>tick: edmg*=.55
                if "rt" in enemy.get("marks",{}) and enemy["marks"]["rt"].get("by","")[:1]==side:
                    enemy["marks"].pop("rt",None)
                    edmg+=1400
                hits[eid]=hits.get(eid,0)+round(edmg)
                if inside_cover(state,enemy["pos"]):
                    enemy["reveal_until"]=max(enemy.get("reveal_until",0),tick+REVEAL_TICKS)
                hit_any=True
        for sm in state.get("summons", []):
            if sm["side"] != side and sm["hp"] > 0 and distance(u["pos"], sm["pos"]) <= reach + 0.4:
                sm["hp"] = max(0, sm["hp"] - round(damage))
                hit_any = True
        if state["mode"] == "heist":
            esafe = state["heist_state"]["safes"][other(side)]
            if distance(u["pos"], esafe["pos"]) <= reach + 0.85:
                if damage_safe(state, other(side), round(damage), tick) > 0:
                    hit_any = True
        if hit_any:
            add_charge(u, 26)
        return
    # Mortis authentic shovel dash: dashes forward along aim, damaging all enemies in path
    if u["hero"]=="mortis" and hits is not None:
        d=distance(u["pos"],aim)
        if d>=.03:
            start_pos=u["pos"][:]
            dash_end=advance(start_pos,aim,min(reach,2.7))
            dash_end=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(dash_end,(WIDTH,HEIGHT))]
            wt_hit=wall_entry(state,start_pos,dash_end,RADIUS,walk=True)
            if wt_hit<=1.0:
                dash_end=[start_pos[i]+(dash_end[i]-start_pos[i])*max(0.0,wt_hit-0.05) for i in range(2)]
            u["pos"]=[round(c,3) for c in dash_end]
            hit_any=False
            for eid,enemy in alive.items():
                if eid[0]!=uid[0] and circle_t(start_pos,dash_end,enemy["pos"],radius=RADIUS+0.55) is not None:
                    edmg=damage*(1.35 if "belle" in enemy.get("marks",{}) else 1.0)
                    if enemy.get("shield_until",0)>tick: edmg*=.55
                    hits[eid]=hits.get(eid,0)+round(edmg)
                    hit_any=True
            if hit_any:
                add_charge(u, 22)
        return
    d=distance(u["pos"],aim)
    if d<.03: return
    direction=[(aim[i]-u["pos"][i])/d for i in range(2)]
    if "ally_heal" in mechs:
        # Directional ally heal: ally MUST be in front along aim ray (dot>=0.75, perp<=1.2)
        partner_only = {"ruby": "rey", "rey": "ruby"}.get(u["hero"])
        damaged=[]
        for oid,o in alive.items():
            if oid[0]!=uid[0] or oid==uid or o["hp"]>=roster_stats(o["hero"])[0]: continue
            if partner_only is not None and o["hero"]!=partner_only: continue
            dx,dy=o["pos"][0]-u["pos"][0],o["pos"][1]-u["pos"][1]
            od=math.hypot(dx,dy)
            if od<.01 or od>reach: continue
            proj=dx*direction[0]+dy*direction[1]
            perp=abs(dx*direction[1]-dy*direction[0])
            if proj/od>=0.75 and perp<=1.2:
                # Non-thrower healers (e.g. Ruby/Rey/Byron) CANNOT heal through walls!
                if "over_wall" in mechs or line_of_fire(state,u["pos"],o["pos"]):
                    damaged.append((o["hp"]/roster_stats(o["hero"])[0],oid,o))
        if damaged:
            _,oid,ally=min(damaged)
            heal_from_ability(u, ally, round(damage*.45))
    # Colt authentic 6-bullet burst fired sequentially from muzzle (never behind!)
    if u["hero"]=="colt":
        per_bullet=round(720*(damage/max(1,roster_stats("colt")[3])))
        for bi in range(6):
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":reach,"reach":reach,"speed":speed,
                            "damage":per_bullet,"side":uid[0],"owner":uid,"hero":"colt",
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":False,"hyper":is_hyper,
                            "bea_super_shot":False,"aoe_r":0.0,"spawn_zone":None,"knockback":0.0,"charge_gain":6,
                            "start_tick":tick+(bi//2)})
        return
    # Stu 2-shot burst (1080 x 2 = 2160 authentic) where a single hit fully charges Super (100%)
    if u["hero"]=="stu":
        per_b=round(1080*(damage/max(1,roster_stats("stu")[3])))
        for bi in range(2):
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":reach,"reach":reach,"speed":speed,
                            "damage":per_b,"side":uid[0],"owner":uid,"hero":"stu",
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":False,"hyper":is_hyper,
                            "bea_super_shot":False,"aoe_r":0.0,"spawn_zone":None,"knockback":0.0,"charge_gain":100,
                            "start_tick":tick+bi})
        return
    # Authentic multi-pellet fan shots (Shelly 5, Bull 5, Crow 3, Leon 4)
    fan_cfg={"shelly":(5,0.42,600,6),"bull":(5,0.48,880,6),"crow":(3,0.30,640,9),"leon":(4,0.22,960,7)}.get(u["hero"])
    if u["hero"] == "pearl":
        fan_cfg = (6, math.radians(18), 560, 6.5)
    if fan_cfg is not None:
        n_pel,spread,base_p,cg=fan_cfg
        scale=damage/max(1,roster_stats(u["hero"])[3])
        per_p=round(base_p*scale)
        base_ang=math.atan2(direction[1],direction[0])
        for pi in range(n_pel):
            if u["hero"] == "pearl":
                heat = u.get("heat", 0)
                per_p = round((560 + 420 * heat) * scale)
                u["heat"] = max(0, heat - .38 / 9)
            ang=base_ang+(pi-(n_pel-1)/2.0)*(spread/max(1,n_pel-1))
            vec=[math.cos(ang),math.sin(ang)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec,"left":reach,"reach":reach,"speed":speed,
                            "damage":per_p,"side":uid[0],"owner":uid,"hero":u["hero"],
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":False,"hyper":is_hyper,
                            "bea_super_shot":False,"aoe_r":0.0,"spawn_zone":None,"knockback":0.0,"charge_gain":cg})
        return
    # Juju terrain-affinity basic attack: grass -> +2.5 range, water -> slow, ground -> +20% dmg
    juju_slow=False
    if u["hero"]=="juju":
        if inside_cover(state,u["pos"]):
            reach+=2.5
        elif any(x<=u["pos"][0]<=x+w and y<=u["pos"][1]<=y+h for x,y,w,h in state["geometry"].get("water",[])):
            juju_slow=True
        else:
            damage=round(damage*1.20)
    # Tick authentic 3-mine cluster spread around target point (mines linger 2.0s on ground & detonate when stepped on!)
    if u["hero"]=="tick":
        target_pt=advance(u["pos"],aim,min(reach,d))
        for mi in range(3):
            ang=mi*(2*math.pi/3.0)
            pt=[max(RADIUS,min(WIDTH-RADIUS,target_pt[0]+math.cos(ang)*1.1)),
                max(RADIUS,min(HEIGHT-RADIUS,target_pt[1]+math.sin(ang)*1.1))]
            md=max(.03,distance(u["pos"],pt))
            mvec=[(pt[i]-u["pos"][i])/md for i in range(2)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":mvec,"left":md,"reach":reach,"speed":speed,
                            "damage":round(damage*0.46),"side":uid[0],"owner":uid,"hero":"tick",
                            "over_wall":True,"pierce":False,"bounces":0,"hit":[],"is_super":False,"hyper":is_hyper,
                            "aoe_r":0.0,"spawn_zone":("mine",1.2,10,round(damage*0.46)),"charge_gain":10})
        return
    if u["hero"] == "clancy" and u.get("tokens",0) >= 5:
        angles = [0,0] if u["tokens"] < 29 else [0,0,-math.pi/6,math.pi/6]
        for i,offset in enumerate(angles):
            ang = math.atan2(direction[1],direction[0]) + offset
            bullets.append(dict(pos=u["pos"][:], origin=u["pos"][:], vec=[math.cos(ang),math.sin(ang)],
                                left=reach, reach=reach, speed=speed, damage=damage, side=uid[0],
                                owner=uid, hero="clancy", start_tick=tick+int(i==1)))
        return
    # Chester authentic 1-2-3-4 bell cycle
    if u["hero"]=="chester":
        n_bells=u.get("chester_stage",1)
        u["chester_stage"]=(n_bells%4)+1
        base_ang=math.atan2(direction[1],direction[0])
        per_b=round(1280*(damage/max(1,roster_stats("chester")[3])))
        for bi in range(n_bells):
            ang=base_ang+(0.0 if n_bells==1 else (bi-(n_bells-1)/2.0)*(0.36/max(1,n_bells-1)))
            vec=[math.cos(ang),math.sin(ang)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec,"left":reach,"reach":reach,"speed":speed,
                            "damage":per_b,"side":uid[0],"owner":uid,"hero":"chester",
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":False,"hyper":is_hyper,
                            "charge_gain":10})
        return
    # Ground-zone & true AOE splash metadata for throwers/zone-creators
    aoe_r=0.0
    spawn_zone=None
    h=u["hero"]
    if h=="barley":
        aoe_r=1.6; spawn_zone=("damage",1.6,10,1100)
    elif h=="berry":
        aoe_r=1.6; spawn_zone=("heal_damage",1.6,15,660)
    elif h=="brock":
        aoe_r=1.2; spawn_zone=("damage",1.2,10,600)
    elif h in ("dynamike","grom","sprout","larrylawrie","juju","willow","ziggy"):
        aoe_r=1.5
    elif h=="surge" and u.get("surge_stage",0)>=3:
        aoe_r=1.6  # Surge Stage 3 split splash
    flight_dist=min(reach,d) if (aoe_r>0 and "over_wall" in mechs) else reach
    bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":flight_dist,"reach":reach,"speed":speed,
                    "damage":damage,"side":uid[0],"owner":uid,"hero":h,
                    "over_wall":"over_wall" in mechs,"pierce":"pierce" in mechs,
                    "bounces":1 if "bounce" in mechs else 0,"hit":[],"is_super":False,"hyper":is_hyper,
                    "bea_super_shot":bea_super_shot,"aoe_r":aoe_r,"spawn_zone":spawn_zone,
                    "knockback":1.8 if (h=="bibi" and full_ammo_shot) else 0.0,
                    "chain_left":2 if h=="jessie" else 0,
                    "penny_splash":h=="penny",
                    "super_slow":8 if juju_slow else 0})


def combat_tick(state,actions):
    tick=state["tick"]+1
    state["tick"]=tick
    for uid,u in state["units"].items():
        if u["revive"] is not None and u["revive"]<=tick:
            keep_stage = 1 if (u["hero"]=="surge" and hm.sp_idx(u)==1 and u.get("surge_stage",0)>=1) else 0
            u.pop("meg_form", None)
            u.pop("bonnie_form", None)
            u.pop("melodie_dashes", None)
            u.update(pos=respawn_pos(uid,state),vel=[0.0,0.0],revive=None,
                     gear_shield=900 if "shield" in u.get("gears",()) else 0,band_aid_cd=0,
                     shield_until=0,slow_until=0,stun_until=0,mute_until=0,speed_until=0,
                     poison_ticks=0,poison_dmg=0,reveal_until=0,stealth_until=0,
                     root_until=0,last_combat_tick=tick,pending_shot=None,
                     hyper_until=0,boost_until=0,bea_charged=False,surge_stage=keep_stage,
                     freeze=0,last_freeze_tick=0,chester_stage=1,realm_until=0,cocoon_hp=0,cocoon_until=0,portal_cd=0,colette_return=None,doug_revive_at=0,marks={})
            u["hp"] = hm.unit_max_hp(_SIM, u)
            u["ammo"] = max_ammo(u["hero"], u)
            if u["hero"] == "wendy":
                u["personal_shield"] = round(u["hp"] * .4)
            if "start_charged" in hero_mechs(u["hero"]):
                u["super"]=100
    # Complete Doug 2.0s delayed full-HP revives & exclude reviving units from active combat
    for uid,u in state["units"].items():
        if u.get("doug_revive_at",0)>0 and tick>=u["doug_revive_at"]:
            u["doug_revive_at"]=0
            u["hp"]=hm.unit_max_hp(_SIM, u)
            u["shield_until"]=max(u.get("shield_until",0),tick+5)
            if u.pop("doug_fast_food", False):
                u["speed_until"]=max(u.get("speed_until",0),tick+15)
            u["last_combat_tick"]=tick
    alive={uid:u for uid,u in state["units"].items() if u["hp"]>0 and u.get("doug_revive_at",0)==0}
    hits = {}
    rushing = set()
    hm.tick_hero_states(_SIM, state, alive, hits, state["bullets"], tick)
    for uid,u in alive.items():
        mechs=hero_mechs(u["hero"])
        hero = u["hero"]
        if hero == "pearl":
            u["heat"] = min(1, u.get("heat", 0) + DT / 9)
        if hero in AUTO_CHARGE_PER_SECOND:
            add_charge(u, AUTO_CHARGE_PER_SECOND[hero] * DT)
        if "near_charge" in mechs or hero == "buster":
            allies = hero == "buster"
            radius = 2.83 if allies else 6
            count = sum(oid != uid and ((oid[0] == uid[0]) == allies)
                        and in_realm(o,tick) == in_realm(u,tick)
                        and distance(u["pos"],o["pos"]) <= radius for oid,o in alive.items())
            if count:
                rate = 2.75 if allies else 3.375
                if hero == "shade":
                    rate *= .85 * .88
                add_charge(u, rate * (count + 1) * DT)
        # Hank/Angelo cannot naturally heal while charging a shot
        if u.get("pending_shot") is not None and u["hero"] in CHARGE_HEROES:
            u["last_combat_tick"]=tick
        # Expire Charlie cocoon if timer elapsed
        if u.get("cocoon_hp",0)>0 and tick>=u.get("cocoon_until",0):
            u["cocoon_hp"]=0
            u["cocoon_until"]=0
        # Inside Charlie cocoon: block natural HP regen and ammo reload!
        if u.get("cocoon_hp",0)>0:
            u.pop("rush", None)
            u["last_combat_tick"]=tick
            u["reload_tick"]=max(u.get("reload_tick",0),tick+1)
            u["vel"]=[0.0,0.0]
            u["pending_shot"]=None
            continue
        # Advance Z-axis airborne leaps (untargetable while mid-air!)
        ab=u.get("airborne")
        if ab is not None:
            if tick>=ab["until"]:
                u.pop("airborne",None)
                resolve_airborne_landing(state,uid,u,ab,alive,hits,state["bullets"],tick)
            else:
                frac=(tick-ab["start_tick"])/max(1,ab["until"]-ab["start_tick"])
                u["pos"]=[round(ab["start"][i]+(ab["end"][i]-ab["start"][i])*frac,3) for i in range(2)]
                u["vel"]=[0.0,0.0]
            continue
        # Sync Kit attached to ally host (moves with host, heals host 10%/s)
        ka=u.get("kit_attached")
        if ka is not None:
            host=alive.get(ka["host"])
            if not host or tick>=ka["until"]:
                u.pop("kit_attached",None)
            else:
                u["pos"]=host["pos"][:]
                u["vel"]=host["vel"][:]
                if tick%5==0:
                    hmhp=hm.unit_max_hp(_SIM,host)
                    heal_from_ability(u,host,round(hmhp*0.10),tick)
                continue
        # Advance Chuck multi-segment railway dash!
        cr=u.get("chuck_rail")
        if cr is not None:
            wps=cr["waypoints"]
            idx=cr["idx"]
            if idx>=len(wps):
                u.pop("chuck_rail",None)
            else:
                tgt_wp=wps[idx]
                prev_p=u["pos"][:]
                nxt_p=advance(prev_p,tgt_wp,3.4)
                u["pos"]=[round(c,3) for c in nxt_p]
                u["vel"]=[round((nxt_p[i]-prev_p[i])/DT,3) for i in range(2)]
                for eid,enemy in alive.items():
                    if eid[0]!=uid[0] and eid not in cr["hit"] and not is_untargetable(enemy,tick) and circle_t(prev_p,nxt_p,enemy["pos"],radius=RADIUS+0.65) is not None:
                        cr["hit"].append(eid)
                        hits[eid]=hits.get(eid,0)+cr["dmg"]
                        d_c=max(0.05,distance(prev_p,nxt_p))
                        knockback(state,enemy,[(nxt_p[i]-prev_p[i])/d_c for i in range(2)],1.5)
                if distance(u["pos"],tgt_wp)<=0.3:
                    cr["idx"]+=1
                    if cr["idx"]>=len(wps):
                        u.pop("chuck_rail",None)
                continue
        # Strict Willow Dive / Sandy Sleep Stimulator: blocks movement & actions!
        if u.get("dive_until",0)>tick or u.get("sleep_heal_at",0)>tick:
            u.pop("rush",None)
            u["vel"]=[0.0,0.0]
            u["pending_shot"]=None
            continue
        # Lou freeze meter decays smoothly (-3 per 0.2s tick = -15/s) after 2.5s (13 ticks)
        if u.get("freeze",0)>0 and tick-u.get("last_freeze_tick",0)>=13:
            u["freeze"]=max(0,u["freeze"]-3)
        if u.get("stun_until",0)>tick:
            u.pop("rush", None)
            u["vel"]=[0.0,0.0]
            u["pending_shot"]=None
            continue
        if u.get("root_until",0)>tick:
            u.pop("rush", None)
            u["vel"]=[0.0,0.0]
            continue
        if "rush" in u:
            rushing.add(uid)
            tick_rush(state, uid, u, alive, hits, tick)
            continue
        dest=actions.get(uid,{}).get("move_to")
        if hero == "bolt" and (dest is None or distance(dest,u["pos"]) < .01):
            u["roll_distance"] = 0
        if dest is None:
            u["vel"]=[0.0,0.0]
            continue
        origin=u["pos"]
        spd_mult=(.72 if u.get("slow_until",0)>tick else 1.0)
        spd_mult *= hm.unit_speed_mult(_SIM, state, uid, u, alive, tick)
        if "speed" in u.get("gears",()) and inside_cover(state,u["pos"]): spd_mult*=1.15  # Authentic Speed Gear in bushes!
        if u.get("speed_until",0)>tick: spd_mult*=1.30
        if u["hero"]=="surge" and u.get("surge_stage",0)>=1: spd_mult*=1.20
        if u["hero"]=="cordelius" and in_realm(u,tick): spd_mult*=1.20
        if u.get("hyper_until",0)>tick: spd_mult*=1+hero_hc(u["hero"])["speed"]/100
        speed=roster_stats(hero)[1]*spd_mult
        partner = {"rey":"ruby", "ruby":"rey"}.get(hero)
        if partner and any(oid[0] == uid[0] and ally["hero"] == partner
                and in_realm(ally,tick) == in_realm(u,tick)
                and sum((dest[i]-origin[i])*(ally["pos"][i]-origin[i]) for i in range(2)) > 0
                for oid,ally in alive.items()):
            speed *= 1.10
        if hero == "alli":
            tracked = [oid for oid,enemy in alive.items() if oid[0] != uid[0]
                       and in_realm(enemy,tick) == in_realm(u,tick)
                       and enemy["hp"] < hm.unit_max_hp(_SIM, enemy)/2 and is_detected(state,oid,uid[0])]
            if tracked:
                u["tracked_enemies"] = tracked
                u["enraged_until"] = tick + 25
            if tick < u.get("enraged_until",0) and any(oid in alive for oid in u.get("tracked_enemies",())):
                speed *= 1.30
        if hero == "clancy" and u.get("tokens",0) >= 29:
            speed *= 850/750
        if hero == "rt" and walks_on_water(u):
            speed *= 850/750
        if hero == "bolt":
            previous = u.get("roll_heading")
            aim_length = distance(dest, origin)
            heading = [(dest[i]-origin[i])/aim_length for i in range(2)] if aim_length else [0,0]
            if previous and sum(a*b for a,b in zip(previous,heading)) < .5:
                u["roll_distance"] = 0
            u["roll_heading"] = heading
            speed *= 1 + 2 * min(1, u.get("roll_distance",0)/8)
        dest=[max(RADIUS,min(bound-RADIUS,d)) for d,bound in zip(dest,(WIDTH,HEIGHT))]
        next_pos=advance(origin,dest,speed*DT)
        ghost_walk = (u.get("shade_ghost_until", 0) > tick or u.get("fly_until", 0) > tick
                      or any(z["kind"]=="meeple_zone" and z.get("hc_walk") and z["side"]==uid[0] and distance(origin,z["pos"])<=z["r"] for z in state.get("zones",())))
        if not ghost_walk and not can_move(state,origin,next_pos,u):
            options=([next_pos[0],origin[1]],[origin[0],next_pos[1]])
            next_pos=min((p for p in options if can_move(state,origin,p,u)),key=lambda pos:distance(pos,dest),default=origin)
        u["vel"]=[round((next_pos[0]-origin[0])/DT,3),round((next_pos[1]-origin[1])/DT,3)]
        u["pos"]=[round(c,3) for c in next_pos]
        moved = distance(origin,u["pos"])
        if hero == "bolt":
            u["roll_distance"] = min(8,u.get("roll_distance",0)+moved) if moved > .001 else 0
        if hero in ("bolt","max") and moved:
            add_charge(u, moved, state, uid, tick)

    # Evaluate the recovery bonus after resolving this tick's movement.
    for u in alive.values():
        elapsed = tick - u.get("last_combat_tick", 0)
        if u.get("cocoon_hp", 0) > 0 or elapsed < REGEN_DELAY_TICKS or (elapsed - REGEN_DELAY_TICKS) % 5:
            continue
        max_hp = hm.unit_max_hp(_SIM, u)
        gears = u.get("gears", ())
        if u["hp"] < max_hp:
            rate = 0.195 if "health" in gears and not any(u["vel"]) else 0.13
            hm.apply_heal(_SIM, None, u, round(max_hp * rate), tick)
        elif "shield" in gears and u.get("gear_shield", 0) < 900:
            u["gear_shield"] = min(900, u.get("gear_shield", 0) + 90)

    separate_units(state,alive)
    for uid,u in alive.items():
        ka=u.get("kit_attached")
        if ka is not None and ka["host"] in alive and tick<ka["until"]:
            u["pos"]=alive[ka["host"]]["pos"][:]
            u["vel"]=alive[ka["host"]]["vel"][:]
    # Process Gray bidirectional portals (allies ONLY, portal built-in CD + must leave & re-step to trigger)
    active_portals=[pt for pt in state.get("portals",[]) if pt["until"]>tick]
    for pt in active_portals:
        locked=set(pt.get("locked",()))
        for uid,u in alive.items():
            if uid[0]!=pt["side"] or u.get("cocoon_hp",0)>0: continue
            on_a=distance(u["pos"],pt["a"])<=0.9
            on_b=distance(u["pos"],pt["b"])<=0.9
            if not on_a and not on_b:
                locked.discard(uid)
                continue
            # Must step off and re-enter after teleport, and wait for portal built-in CD
            if uid in locked or tick<pt.get("cd_until",0) or tick<u.get("portal_cd",0):
                continue
            if on_a:
                u["pos"]=list(pt["b"])
            else:
                u["pos"]=list(pt["a"])
            if pt.get("heal_on_use"):
                heal_from_ability(state["units"].get(pt.get("owner")), u, 1000, tick)
            if pt.get("shield_on_use"):
                u["decay_shield"]=u.get("decay_shield",0)+1000
                u["decay_rate"]=50
            pt["cd_until"]=tick+12  # 2.4s built-in portal CD
            u["portal_cd"]=tick+12
            locked.add(uid)
        pt["locked"]=sorted(locked)
    state["portals"]=active_portals
    # Settle active Ground Zones
    next_zones=[]
    for z in state.get("zones",[]):
        zk,zr,zpos,zside,zdps=z["kind"],z["r"],z["pos"],z["side"],z["dps"]
        if zk=="delayed_blast":
            att=z.get("attach")
            if att and att in alive:
                z["pos"]=alive[att]["pos"][:]
                zpos=z["pos"]
            if tick>=z["until"]:
                targets=[eid for eid,enemy in alive.items() if eid[0]!=zside and not in_realm(enemy,tick) and not is_untargetable(enemy,tick) and distance(enemy["pos"],zpos)<=zr]
                mult=1.0+0.15*max(0,len(targets)-1) if z.get("chain_react") else 1.0
                dmg_out=round(zdps*mult)
                for eid in targets:
                    hits[eid]=hits.get(eid,0)+dmg_out
                    if z.get("stun",0)>0:
                        alive[eid]["stun_until"]=max(alive[eid].get("stun_until",0),tick+z["stun"])
                        alive[eid]["pending_shot"]=None
                    if z.get("slow",0)>0:
                        alive[eid]["slow_until"]=max(alive[eid].get("slow_until",0),tick+z["slow"])
                if state["mode"]=="heist":
                    esafe=state["heist_state"]["safes"][other(zside)]
                    if distance(esafe["pos"],zpos)<=zr+0.85:
                        damage_safe(state,other(zside),dmg_out,tick)
                z_owner=alive.get(z.get("owner"))
                if z_owner:
                    if targets and z.get("cg",0)>0:
                        add_charge(z_owner,z["cg"],state,z.get("owner"),tick)
                    if z.get("ziggy_sp1"):
                        z_owner["ziggini_bonus"]=min(5,z_owner.get("ziggini_bonus",0)+1) if targets else 0
            else:
                next_zones.append(z)
            continue
        if zk=="delayed_triangle":
            if tick>=z["until"]:
                pts=z.get("verts",())
                if len(pts)==3:
                    p0,p1,p2=pts
                    def _pt_seg_d(p,a,b):
                        abx,aby=b[0]-a[0],b[1]-a[1]
                        l2=abx*abx+aby*aby
                        t=0.0 if l2<=1e-9 else max(0.0,min(1.0,((p[0]-a[0])*abx+(p[1]-a[1])*aby)/l2))
                        return math.hypot(p[0]-(a[0]+t*abx),p[1]-(a[1]+t*aby))
                    def _in_tri(p):
                        def _sign(a,b,c): return (a[0]-c[0])*(b[1]-c[1])-(b[0]-c[0])*(a[1]-c[1])
                        d1,d2,d3=_sign(p,p0,p1),_sign(p,p1,p2),_sign(p,p2,p0)
                        return not ((d1<0 or d2<0 or d3<0) and (d1>0 or d2>0 or d3>0))
                    if z.get("heal_ally"):
                        for oid,ally in alive.items():
                            if oid[0]==zside and (_in_tri(ally["pos"]) or min(_pt_seg_d(ally["pos"],p0,p1),_pt_seg_d(ally["pos"],p1,p2),_pt_seg_d(ally["pos"],p2,p0))<=0.9):
                                heal_from_ability(alive.get(z.get("owner")),ally,3000,tick)
                    for eid,enemy in alive.items():
                        if eid[0]!=zside and not in_realm(enemy,tick) and not is_untargetable(enemy,tick):
                            ed=min(_pt_seg_d(enemy["pos"],p0,p1),_pt_seg_d(enemy["pos"],p1,p2),_pt_seg_d(enemy["pos"],p2,p0))
                            if _in_tri(enemy["pos"]) or ed<=0.85:
                                on_edge=ed<=0.95
                                hits[eid]=hits.get(eid,0)+round(zdps*(1.35 if on_edge else 0.90))
                                if z.get("slow_edge") and on_edge:
                                    enemy["slow_until"]=max(enemy.get("slow_until",0),tick+10)
                    for sm in state.get("summons",[]):
                        if sm["side"]!=zside and sm["hp"]>0:
                            sd=min(_pt_seg_d(sm["pos"],p0,p1),_pt_seg_d(sm["pos"],p1,p2),_pt_seg_d(sm["pos"],p2,p0))
                            if _in_tri(sm["pos"]) or sd<=1.0:
                                sm["hp"]=max(0,sm["hp"]-round(zdps*(1.35 if sd<=0.95 else 0.90)))
                    if state["mode"]=="heist":
                        esafe=state["heist_state"]["safes"][other(zside)]
                        sd=min(_pt_seg_d(esafe["pos"],p0,p1),_pt_seg_d(esafe["pos"],p1,p2),_pt_seg_d(esafe["pos"],p2,p0))
                        if _in_tri(esafe["pos"]) or sd<=1.4:
                            damage_safe(state,other(zside),round(zdps*(1.35 if sd<=1.1 else 0.90)),tick)
            else:
                next_zones.append(z)
            continue
        if zk=="mine":
            stepped=[eid for eid,enemy in alive.items() if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr]
            if stepped or tick>=z["until"]:
                for eid,enemy in alive.items():
                    if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr+0.25:
                        hits[eid]=hits.get(eid,0)+zdps
                if state["mode"]=="heist":
                    esafe=state["heist_state"]["safes"][other(zside)]
                    if distance(esafe["pos"],zpos)<=zr+0.85:
                        damage_safe(state,other(zside),zdps,tick)
            else:
                next_zones.append(z)
            continue
        if zk=="bo_mine":
            if z.get("armed_at"):
                if tick>=z["armed_at"]:
                    break_terrain(state,zpos,1.8)
                    for eid,enemy in alive.items():
                        if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr+0.6:
                            hits[eid]=hits.get(eid,0)+zdps
                            if z.get("snare"):
                                enemy["stun_until"]=max(enemy.get("stun_until",0),tick+10)
                                enemy["pending_shot"]=None
                    continue
            else:
                if any(eid[0]!=zside and not in_realm(e,tick) and distance(e["pos"],zpos)<=zr for eid,e in alive.items()):
                    z["armed_at"]=tick+4
            if tick<z["until"]:
                next_zones.append(z)
            continue
        if zk=="piggy_bank":
            if tick>=z["until"]:
                break_terrain(state,zpos,zr)
                for eid,enemy in alive.items():
                    if eid[0]!=zside and distance(enemy["pos"],zpos)<=zr:
                        hits[eid]=hits.get(eid,0)+zdps
            else:
                next_zones.append(z)
            continue
        if zk=="belle_trap":
            stepped=[eid for eid,e in alive.items() if eid[0]!=zside and not in_realm(e,tick) and distance(e["pos"],zpos)<=zr]
            if stepped:
                for eid in stepped:
                    hits[eid]=hits.get(eid,0)+zdps
                    alive[eid]["slow_until"]=max(alive[eid].get("slow_until",0),tick+15)
                continue
            if tick<z["until"]:
                next_zones.append(z)
            continue
        if z["until"]<=tick:
            continue
        next_zones.append(z)
        if zk=="emz_spray" and tick%2==0:
            hc_map=z.setdefault("hit_counts",{})
            for eid,enemy in alive.items():
                if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr:
                    cnt=hc_map.get(eid,0)
                    hc_map[eid]=cnt+1
                    edmg=round(zdps*(1.0+0.25*cnt if z.get("bad_karma") else 1.0))
                    hits[eid]=hits.get(eid,0)+edmg
                    if alive.get(z.get("owner")):
                        add_charge(alive[z["owner"]], 9, state, z["owner"], tick)
            for sm in state.get("summons",[]):
                if sm["side"]!=zside and sm["hp"]>0 and distance(sm["pos"],zpos)<=zr+0.3:
                    sm["hp"]=max(0,sm["hp"]-round(zdps))
            if state["mode"]=="heist":
                esafe=state["heist_state"]["safes"][other(zside)]
                if distance(esafe["pos"],zpos)<=zr+0.85:
                    damage_safe(state,other(zside),round(zdps),tick)
            continue
        if zk=="twister":
            for eid,enemy in alive.items():
                if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr:
                    knockback(state, enemy, [enemy["pos"][i]-zpos[i] for i in range(2)], 1.2)
            continue
        if zk=="reveal_root":
            for eid,enemy in alive.items():
                if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr:
                    enemy["root_until"]=max(enemy.get("root_until",0),tick+3)
            continue
        if zk=="stealth":
            for oid,ally in alive.items():
                if oid[0]==zside and not in_realm(ally,tick) and distance(ally["pos"],zpos)<=zr:
                    ally["stealth_until"]=max(ally.get("stealth_until",0),tick+3)
                    if z.get("healing_winds") and tick%5==0:
                        heal_from_ability(state["units"].get(z.get("owner")), ally, 380, tick)
            if z.get("rude_sands") and tick%5==0:
                for eid,enemy in alive.items():
                    if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr:
                        hits[eid]=hits.get(eid,0)+216
        elif zk=="root":
            for eid,enemy in alive.items():
                if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr:
                    enemy["root_until"]=max(enemy.get("root_until",0),tick+3)
                    if tick%5==0 and z.get("max_hp_pct",0)>0:
                        edmg=hm.unit_max_hp(_SIM, enemy)*z["max_hp_pct"]
                        if enemy.get("shield_until",0)>tick: edmg*=.55
                        hits[eid]=hits.get(eid,0)+round(edmg)
        if tick%5==0 and zdps>0:
            if zk in ("damage","slow_damage","heal_damage","angelo_swamp","damian_ring"):
                for eid,enemy in alive.items():
                    if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr:
                        edmg=zdps*(1.35 if "belle" in enemy.get("marks",{}) else 1.0)
                        if enemy.get("shield_until",0)>tick: edmg*=.55
                        dmg_i=round(edmg)
                        hits[eid]=hits.get(eid,0)+dmg_i
                        if z.get("fertilize") and alive.get(z.get("owner")):
                            heal_from_ability(alive[z["owner"]], alive[z["owner"]], round(dmg_i*0.75), tick)
                        if zk=="slow_damage":
                            enemy["slow_until"]=max(enemy.get("slow_until",0),tick+7)
                            if z.get("owner") and state["units"].get(z["owner"],{}).get("hero")=="lou":
                                enemy["freeze"]=enemy.get("freeze",0)+25
                                enemy["last_freeze_tick"]=tick
                                if enemy["freeze"]>=100:
                                    enemy["freeze"]=0
                                    enemy["stun_until"]=max(enemy.get("stun_until",0),tick+7)
                                    enemy["pending_shot"]=None
                        if inside_cover(state,enemy["pos"]):
                            enemy["reveal_until"]=max(enemy.get("reveal_until",0),tick+REVEAL_TICKS)
                if state["mode"]=="heist":
                    esafe=state["heist_state"]["safes"][other(zside)]
                    if distance(esafe["pos"],zpos)<=zr+0.85:
                        damage_safe(state, other(zside), round(zdps*0.5), tick)
            if zk in ("heal","heal_damage"):
                for oid,ally in alive.items():
                    if oid[0]==zside and not in_realm(ally,tick) and distance(ally["pos"],zpos)<=zr:
                        heal_from_ability(state["units"].get(z.get("owner")), ally, zdps, tick)
    state["zones"]=next_zones
    bullets=state["bullets"]
    # Step persistent summons (all pet/turret/spawn kinds)
    new_summons=[]
    active_summons=[]
    for sm in state.get("summons",[]):
        if sm.get("until") and tick>=sm["until"]:
            sm["hp"]=0
        if sm["hp"]<=0:
            if sm.get("death_heal",0)>0 and not sm.get("death_handled"):
                sm["death_handled"]=True
                for oid,ally in alive.items():
                    if oid[0]==sm["side"] and distance(sm["pos"],ally["pos"])<=3.0:
                        heal_from_ability(state["units"].get(sm.get("owner")), ally, sm["death_heal"], tick)
            continue
        if sm.get("decay_dps",0)>0 and tick%5==0:
            sm["hp"]=max(0,sm["hp"]-sm["decay_dps"])
            if sm["hp"]<=0:
                continue
        active_summons.append(sm)
    for sm in active_summons:
        sside=sm["side"]
        owner_u=state["units"].get(sm.get("owner"))
        sk=sm["kind"]
        if sk=="pam_turret":
            if tick>=sm["next_atk"]:
                sm["next_atk"]=tick+sm["cd"]
                for oid,ally in alive.items():
                    if oid[0]==sside and distance(sm["pos"],ally["pos"])<=sm["range"]:
                        before=ally["hp"]
                        cap=hm.unit_max_hp(_SIM, ally)
                        heal_from_ability(owner_u, ally, sm.get("heal",960), tick)
                        if sm.get("hyper"):
                            over=max(0,(before+sm.get("heal",960))-cap)
                            if over>0:
                                ally["decay_shield"]=min(3000,ally.get("decay_shield",0)+over)
                                ally["decay_rate"]=50
                if sm["dmg"]>0:
                    for eid,enemy in alive.items():
                        if eid[0]!=sside and distance(sm["pos"],enemy["pos"])<=sm["range"]:
                            hits[eid]=hits.get(eid,0)+sm["dmg"]
            continue
        if sk=="shield_gen":
            if sm.get("slow_enemies") and tick%5==0:
                for eid,enemy in alive.items():
                    if eid[0]!=sside and distance(sm["pos"],enemy["pos"])<=sm["range"]:
                        enemy["slow_until"]=max(enemy.get("slow_until",0),tick+7)
            continue
        if sk=="mrp_base":
            if tick>=sm["next_atk"]:
                sm["next_atk"]=tick+sm["cd"]
                max_p=2 if sm.get("hyper") else 1
                cur_p=sum(1 for x in active_summons+new_summons if x["kind"]=="porter" and x.get("owner")==sm.get("owner") and x["hp"]>0)
                if cur_p<max_p:
                    hp_p=round(3000*(1.20 if sm.get("rev_door") else 1.0)*(1.35 if sm.get("hyper") else 1.0))
                    dmg_p=round(760*(1.30 if sm.get("rev_door") else 1.0)*(1.25 if sm.get("hyper") else 1.0))
                    new_summons.append({"kind":"porter","side":sside,"owner":sm.get("owner"),"pos":sm["pos"][:],
                                        "hp":hp_p,"max_hp":hp_p,"speed":2.3,"range":4.5,"dmg":dmg_p,
                                        "cd":5,"next_atk":tick+2,"over_wall":False})
            continue
        if sk=="eve_egg":
            if tick>=sm["next_atk"]:
                for i in range(sm.get("hatch_count",3)):
                    ang=i*(2*math.pi/max(1,sm.get("hatch_count",3)))
                    pt=hm.clamp_pos(_SIM,[sm["pos"][0]+math.cos(ang)*0.6,sm["pos"][1]+math.sin(ang)*0.6])
                    new_summons.append({"kind":"hatchling","side":sside,"owner":sm.get("owner"),"pos":pt,
                                        "hp":2200,"max_hp":2200,"speed":3.0,"range":1.4,"dmg":900,
                                        "cd":4,"next_atk":tick+2,"over_wall":False})
                if not sm.get("hyper"):
                    sm["hp"]=0
                else:
                    sm["next_atk"]=tick+15
            continue
        if sk=="tara_healer":
            allies=[(ally["hp"]/max(1,hm.unit_max_hp(_SIM, ally)),oid,ally) for oid,ally in alive.items() if oid[0]==sside]
            if allies:
                _,oid,ally=min(allies)
                if distance(sm["pos"],ally["pos"])>sm["range"]*0.85:
                    nxt=advance(sm["pos"],ally["pos"],sm["speed"]*DT)
                    if can_move(state,sm["pos"],nxt): sm["pos"]=[round(c,3) for c in nxt]
                if distance(sm["pos"],ally["pos"])<=sm["range"] and tick>=sm["next_atk"]:
                    sm["next_atk"]=tick+sm["cd"]
                    heal_from_ability(owner_u, ally, sm.get("heal",400), tick)
            continue
        if sk in ("vending","life_plant","totem","lollipop","barrel","sandbag") or (sk=="booster" and sm["dmg"]==0):
            continue
        enemies=[(eid,e) for eid,e in alive.items() if eid[0]!=sside and is_detected(state,eid,sside)]
        target_pt=None
        target_eid=None
        best_d=1e9
        if enemies:
            target_eid,te=min(enemies,key=lambda p:distance(sm["pos"],p[1]["pos"]))
            target_pt=te["pos"]
            best_d=distance(sm["pos"],target_pt)
        if state["mode"]=="heist":
            spos=state["heist_state"]["safes"][other(sside)]["pos"]
            sd=distance(sm["pos"],spos)
            if sd<best_d:
                target_eid=None
                target_pt=spos
        if target_pt is not None:
            dist_t=distance(sm["pos"],target_pt)
            if sm["speed"]>0 and tick>=sm.get("freeze_until",0) and dist_t>sm["range"]*0.85:
                nxt=advance(sm["pos"],target_pt,sm["speed"]*DT)
                nxt=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(nxt,(WIDTH,HEIGHT))]
                if can_move(state,sm["pos"],nxt):
                    sm["pos"]=[round(c,3) for c in nxt]
                dist_t=distance(sm["pos"],target_pt)
            eff_cd=max(1,sm["cd"]//2) if sm.get("fast_until",0)>tick else sm["cd"]
            if dist_t<=sm["range"] and tick>=sm["next_atk"]:
                sm["next_atk"]=tick+eff_cd
                pet_dmg=sm["dmg"]
                if sk in ("tick_head","rat"):
                    rad=2.4 if sk=="tick_head" else 1.6
                    if sk=="tick_head":
                        break_terrain(state,sm["pos"],2.0)
                        if sm.get("hyper"):
                            for mi in range(6):
                                ang=mi*(math.pi/3)
                                mp=hm.clamp_pos(_SIM,[sm["pos"][0]+math.cos(ang)*1.6,sm["pos"][1]+math.sin(ang)*1.6])
                                add_zone(state,mp,1.2,sside,"mine",tick+10,1200,sm.get("owner"))
                    for eid,enemy in alive.items():
                        if eid[0]!=sside and distance(sm["pos"],enemy["pos"])<=rad:
                            hits[eid]=hits.get(eid,0)+pet_dmg
                    if state["mode"]=="heist":
                        esafe=state["heist_state"]["safes"][other(sside)]
                        if distance(sm["pos"],esafe["pos"])<=rad+0.2:
                            damage_safe(state,other(sside),pet_dmg,tick)
                    sm["hp"]=0
                elif sk in ("bear","hatchling","spider","snake","tara_shadow"):
                    if target_eid:
                        hits[target_eid]=hits.get(target_eid,0)+pet_dmg
                        if sk=="bear" and owner_u and owner_u["hp"]>0 and hm.sp_idx(owner_u)==0:
                            heal_from_ability(owner_u, owner_u, 1094, tick)
                    elif state["mode"]=="heist":
                        damage_safe(state,other(sside),pet_dmg,tick)
                else:
                    d=max(.03,dist_t)
                    vec=[(target_pt[i]-sm["pos"][i])/d for i in range(2)]
                    shots=2 if (sk=="mortar" and sm.get("hyper")) else 1
                    for si in range(shots):
                        bullets.append({"pos":sm["pos"][:],"origin":sm["pos"][:],"vec":vec,"left":min(sm["range"],dist_t+.5),
                                        "reach":sm["range"],"speed":14.0 if sk in ("turret","booster","lawrie","lawrie_hc") else 8.0,
                                        "damage":pet_dmg,"side":sside,"owner":sm["owner"],"hero":sk,
                                        "over_wall":sm["over_wall"],"pierce":False,"bounces":0,"hit":[],
                                        "is_super":True,"hyper":sm.get("hyper",False),
                                        "aoe_r":1.4 if sk=="mortar" else 0.0,
                                        "spawn_zone":("damage",1.4,15,400) if (sk=="mortar" and sm.get("fire_zone")) else None,
                                        "chain_left":2 if sm.get("shocky") else 0,
                                        "super_slow":6 if sm.get("slow_hit") else 0,
                                        "lawrie_assist":(sk in ("lawrie","lawrie_hc") and owner_u and hm.sp_idx(owner_u)==1),
                                        "start_tick":tick+si})
    state["summons"]=[sm for sm in active_summons+new_summons if sm["hp"]>0]
    for uid,u in alive.items():
        # Expire timed marks & trigger Kaze delayed explosion mark
        umarks=u.get("marks")
        if umarks:
            for mk in list(umarks.keys()):
                mv=umarks[mk]
                if mk=="kaze" and tick>=mv.get("explode_at",999999):
                    hits[uid]=hits.get(uid,0)+mv.get("dmg",2200)
                    umarks.pop(mk,None)
                elif "until" in mv and tick>=mv["until"]:
                    umarks.pop(mk,None)
        if u.get("poison_ticks",0)>0 and tick%5==0:
            hits[uid]=hits.get(uid,0)+u.get("poison_dmg",0)
            u["poison_ticks"]-=1
        # Execute Colette Super return dash (Phase 2 of round-trip)
        cret=u.get("colette_return")
        if cret is not None and tick>=cret["at"]:
            u["colette_return"]=None
            cur_p=u["pos"][:]
            ret_p=cret["to"]
            h_mul=cret["h_mult"]
            for eid,enemy in alive.items():
                if eid[0]!=uid[0] and circle_t(cur_p,ret_p,enemy["pos"],radius=RADIUS+0.6) is not None:
                    hits[eid]=hits.get(eid,0)+round(hm.unit_max_hp(_SIM, enemy)*0.20*h_mul)
            if state["mode"]=="heist":
                esafe=state["heist_state"]["safes"][other(uid[0])]
                if circle_t(cur_p,ret_p,esafe["pos"],radius=1.1) is not None:
                    damage_safe(state,other(uid[0]),round(2000*h_mul),tick)
            u["pos"]=[round(c,3) for c in ret_p]
        cap_ammo=max_ammo(u["hero"], u)
        if u.get("cocoon_hp",0)<=0 and tick>=u.get("grounded_until",0) and u["ammo"]<cap_ammo and u["reload_tick"]<=tick:
            u["ammo"]+=1
            u["reload_tick"]=max(tick-1, u["reload_tick"])+reload_ticks(u["hero"], u.get("gears",()), u, state, uid, tick)
        if uid in rushing:
            continue
        # Release any windup/charged pending shot (full charge OR early release for Hank/Angelo when fire=False!)
        ps=u.get("pending_shot")
        order=actions.get(uid,{})
        if ps is not None:
            early_rel=(u["hero"] in CHARGE_HEROES and tick>ps.get("start_tick",tick) and not order.get("fire"))
            if tick>=ps["fire_tick"] or early_rel:
                u["pending_shot"]=None
                if early_rel:
                    u["next_fire"]=min(u["next_fire"],tick+1)
                c_frac=1.0 if tick>=ps["fire_tick"] else min(1.0,(tick-ps.get("start_tick",tick))/max(1,ps.get("full_wt",1)))
                _spawn_shot(state,uid,u,ps["aim"],alive,bullets,tick,hits=hits,full_ammo_shot=ps.get("full_ammo",False),charge_frac=c_frac)
        # Airborne, Dive, Sleep, Stunned or cocooned units cannot act
        if is_airborne(u,tick) or u.get("dive_until",0)>tick or u.get("sleep_heal_at",0)>tick or u.get("cocoon_hp",0)>0 or u.get("stun_until",0)>tick:
            continue
        # Willow Mind Control: controlled unit attacks its OWN teammates under Willow's side!
        cb=u.get("controlled_by")
        if cb is not None:
            if tick>=cb["until"] or cb["by"] not in alive:
                u.pop("controlled_by",None)
            else:
                w_side=cb["side"]
                # Find nearest original teammate to attack
                orig_allies=[(distance(u["pos"],o["pos"]),oid,o) for oid,o in alive.items()
                             if oid[0]==uid[0] and oid!=uid and not is_untargetable(o,tick)]
                if orig_allies and tick>=u["next_fire"] and u["ammo"]>0:
                    _,tid,tobj=min(orig_allies)
                    u["ammo"]-=1
                    u["next_fire"]=tick+4
                    # Spawn a shot tagged with Willow's side so it genuinely damages original teammates!
                    d_mc=max(.03,distance(u["pos"],tobj["pos"]))
                    vec_mc=[(tobj["pos"][i]-u["pos"][i])/d_mc for i in range(2)]
                    _,_,rng_mc,dmg_mc,spd_mc,_=roster_stats(u["hero"])
                    bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec_mc,"left":rng_mc,"reach":rng_mc,
                                    "speed":spd_mc,"damage":dmg_mc,"side":w_side,"owner":cb["by"],"hero":u["hero"],
                                    "over_wall":"over_wall" in hero_mechs(u["hero"]),"pierce":False,"bounces":0,
                                    "hit":[uid],"is_super":False,"hyper":False})
                continue
        # Muted units (Otis Super / Cordelius Poison Mushroom) cannot use Gadgets, Hypercharge, Supers, or fire!
        if u.get("mute_until",0)>tick:
            continue
        target=order.get("target")
        # Vision anti-cheat: target tracking ONLY works if target is actually visible to uid's side!
        aim=alive[target]["pos"] if (target in alive and is_detected(state,target,uid[0])) else order.get("aim_at")
        # Explicit Hypercharge activation (disabled inside Cordelius Shadow Realm!)
        if order.get("hyper") and u.get("hyper",0)>=100 and u.get("hyper_until",0)<=tick and not in_realm(u,tick):
            activate_hyper(u, tick)
        # Explicit Gadget activation (disabled inside Cordelius Shadow Realm!)
        if order.get("gadget") and tick>=u.get("gadget_cd",0) and not in_realm(u,tick):
            activate_gadget(state, uid, u, aim or order.get("move_to") or u["pos"], alive, hits, tick, bullets)
        # Brawl Ball authentic kicking: carrier must explicitly fire with ammo (>=1) or full Super
        if state["mode"]=="brawlBall" and state["ball_state"].get("carrier")==uid:
            if (order.get("fire") or order.get("super")) and aim is not None and distance(u["pos"],aim)>=.03:
                d=distance(u["pos"],aim)
                want_super = bool(order.get("super")) or (order.get("fire") and u["ammo"] < 1)
                if want_super and u.get("super",0)>=100:
                    u["super"]=0
                    u["last_combat_tick"]=tick
                    state["ball_state"]["vec"]=[(aim[0]-u["pos"][0])/d*16.0,(aim[1]-u["pos"][1])/d*16.0]
                    state["ball_state"]["super_kick"]=True
                    state["ball_state"]["carrier"]=None
                    state["ball_state"]["kick_ignore"]=uid
                    state["ball_state"]["kick_until"]=tick+3
                elif order.get("fire") and u["ammo"]>=1 and tick>=u["next_fire"]:
                    if u["ammo"]==cap_ammo: u["reload_tick"]=tick+reload_ticks(u["hero"], u.get("gears",()), u, state, uid, tick)
                    u["ammo"]-=1
                    u["next_fire"]=tick+3
                    u["last_combat_tick"]=tick
                    state["ball_state"]["vec"]=[(aim[0]-u["pos"][0])/d*12.5,(aim[1]-u["pos"][1])/d*12.5]
                    state["ball_state"]["super_kick"]=False
                    state["ball_state"]["carrier"]=None
                    state["ball_state"]["kick_ignore"]=uid
                    state["ball_state"]["kick_until"]=tick+3
            continue
        has_super=(u.get("super",0)>=100 or u.get("melodie_dashes",0)>0 or u.get("free_super_until",0)>tick)
        if has_super and u.get("pending_shot") is None and not in_realm(u,tick):
            stype=hero_super(u["hero"])
            max_hp=hm.unit_max_hp(_SIM, u)
            super_aim=aim or u["pos"]
            if "super" in order:
                should_super=bool(order["super"]) and (stype in ("heal","shield") or u["hero"] in STEALTH_HEROES or u["hero"] in ("sy","sandy","8bit","pam","max","jaeyong","emz","rey","surge","rosa","draco","bolt","janet","carl","buster","jacky") or aim is not None)
            else:
                should_super=False
                if u["hero"] in STEALTH_HEROES or u["hero"] in ("sy","sandy","8bit","pam","max","jaeyong","emz","rey"):
                    should_super=True
                elif stype in ("heal","shield") and (u["hp"]<max_hp*.78 or any(oid[0]==uid[0] and o["hp"]<hm.unit_max_hp(_SIM, o)*.78 for oid,o in alive.items())):
                    should_super=True
                elif stype not in ("heal","shield") and order.get("fire") and aim is not None:
                    should_super=True
                    super_aim=aim
            if should_super:
                if u["hero"] != "stu":
                    u["free_super_until"] = 0
                u["last_combat_tick"]=tick
                activate_super(state,uid,u,super_aim,alive,hits,bullets,tick)
                if "rush" in u:
                    continue
        if not order.get("fire") or tick<u["next_fire"] or not u["ammo"] or u.get("pending_shot") is not None:
            continue
        if aim is None or distance(u["pos"],aim)<.03: continue
        u["last_combat_tick"]=tick
        if inside_cover(state,u["pos"]):
            u["reveal_until"]=max(u.get("reveal_until",0),tick+REVEAL_TICKS)
        if u.get("stealth_until",0)>tick and u["hero"]!="alli" and u.get("leon_hc_stealth_until",0)<=tick:
            u["stealth_until"]=0
        max_hp,_,_,_,_,interval=roster_stats(u["hero"])
        max_hp=hm.unit_max_hp(_SIM, u)
        wt,should_root=hero_windup(u["hero"],u["hp"],max_hp)
        was_full=(u["ammo"]==cap_ammo)
        if u["hero"]=="amber":
            u["ammo"]=max(0,u["ammo"]-2)
            u["reload_tick"]=tick+reload_ticks(u["hero"], u.get("gears",()), u, state, uid, tick)
            u["next_fire"]=tick+1
        else:
            if was_full: u["reload_tick"]=tick+reload_ticks(u["hero"], u.get("gears",()), u, state, uid, tick)
            u["ammo"]-=1
            u["next_fire"]=tick+max(wt+1,math.ceil(interval/DT))
        if wt>0:
            u["pending_shot"]={"fire_tick":tick+wt,"start_tick":tick,"full_wt":wt,"aim":list(aim),"full_ammo":was_full}
            if should_root:
                u["root_until"]=max(u.get("root_until",0),tick+wt)
        else:
            _spawn_shot(state,uid,u,aim,alive,bullets,tick,hits=hits,full_ammo_shot=was_full)
    remaining=[]
    for b in bullets:
        st_tick=b.get("start_tick",0)
        if st_tick>tick:
            owner_u=alive.get(b.get("owner"))
            if owner_u:
                if not b.get("keep_pos"):
                    b["pos"]=owner_u["pos"][:]
                    b["origin"]=owner_u["pos"][:]
                remaining.append(b)
            continue
        if b.get("accel",0)>0:
            b["speed"]=min(24.0, b["speed"]+b["accel"]*DT)
        # Finx Time Warp speed modulation + Meeple wall-pierce zone
        eff_spd=b["speed"]
        for zn in state.get("zones",()):
            if zn["kind"]=="time_warp" and distance(b["pos"],zn["pos"])<=zn["r"]:
                eff_spd *= (1.35 if zn["side"]==b["side"] else 0.45)
            elif zn["kind"]=="meeple_zone" and zn["side"]==b["side"] and distance(b["pos"],zn["pos"])<=zn["r"]:
                if not b.get("over_wall") and b.get("pass_go"):
                    b["damage"]+=600
                    b["pass_go"]=False
                b["over_wall"]=True
        # Homing guidance (limited to forward 7.0-tile cone so bullets never curve toward far-off enemies behind!)
        if b.get("homing"):
            hcands=[]
            for eid,e in alive.items():
                if eid[0]!=b["side"] and is_detected(state,eid,b["side"]):
                    hd0=distance(b["pos"],e["pos"])
                    if 0.05<hd0<=7.0:
                        dot0=((e["pos"][0]-b["pos"][0])*b["vec"][0]+(e["pos"][1]-b["pos"][1])*b["vec"][1])/hd0
                        if dot0>=0.45:
                            hcands.append((hd0,eid,e))
            if hcands:
                _,_,te=min(hcands,key=lambda item:(item[0],item[1]))
                hd=max(0.03,distance(b["pos"],te["pos"]))
                tvec=[(te["pos"][i]-b["pos"][i])/hd for i in range(2)]
                nv=[b["vec"][i]*0.72+tvec[i]*0.28 for i in range(2)]
                nn=max(0.01,math.hypot(*nv))
                b["vec"]=[nv[0]/nn,nv[1]/nn]
        length=min(b["left"],eff_spd*DT)
        a=b["pos"]
        z=[a[i]+b["vec"][i]*length for i in range(2)]
        # Carl Heat Ejector burning trail
        if b.get("heat_trail"):
            add_zone(state, a, 1.0, b["side"], "damage", tick+12, 600, b.get("owner"))
        # Amber ignites oil puddles when firing over them
        if b.get("ignite_oil"):
            for zn in state.get("zones",()):
                if zn["kind"]=="amber_oil" and zn["side"]==b["side"] and distance(z,zn["pos"])<=zn["r"]:
                    zn["kind"]="damage"
                    zn["dps"]=960 if zn.get("hc_burn") else 800
                    zn["until"]=tick+20
        # Wind wall intercepts non-lobbed enemy projectiles
        if not b.get("over_wall") and any(zn["kind"]=="wind_wall" and zn["side"]!=b["side"] and circle_t(a,z,zn["pos"],zn["r"]) is not None for zn in state.get("zones",())):
            continue
        first=2. if (b.get("over_wall") or b.get("break_wall")) else wall_entry(state,a,z)
        if b.get("break_wall") and wall_entry(state,a,z)<=1.0:
            break_terrain(state,z,1.2)
        already=set(b.get("hit",()))
        target=None
        hit_safe=None
        if state["mode"]=="heist":
            esafe=state["heist_state"]["safes"][other(b["side"])]
            when=circle_t(a,z,esafe["pos"],radius=.85)
            if when is not None and when<first:
                first,hit_safe=when,other(b["side"])
        hit_radius=RADIUS+b.get("extra_radius",0.0)
        b_owner=alive.get(b.get("owner"))
        b_realm=in_realm(b_owner,tick) if b_owner else False
        # Ally healing / shielding projectiles along path
        if b.get("heal_ally",0)>0 or b.get("byron_heal_ally",0)>0 or b.get("partner_heal") or b.get("wendy_ally_shield",0)>0:
            for aid,ally in alive.items():
                if aid[0]!=b["side"] or aid==b.get("owner") or aid in already or (b.get("hit_group") is not None and aid in b["hit_group"]) or in_realm(ally,tick)!=b_realm:
                    continue
                if circle_t(a,z,ally["pos"],radius=hit_radius+0.25) is not None:
                    ph=b.get("partner_heal")
                    if ph and ally["hero"]==ph[0]:
                        heal_from_ability(b_owner, ally, ph[1], tick)
                        b["hit"].append(aid)
                    elif b.get("heal_ally",0)>0:
                        heal_from_ability(b_owner, ally, b["heal_ally"], tick)
                        b["hit"].append(aid)
                        if b.get("hit_group") is not None and aid not in b["hit_group"]:
                            b["hit_group"].append(aid)
                    elif b.get("byron_heal_ally",0)>0:
                        per_h=round(b["byron_heal_ally"]/3.0)
                        heal_from_ability(b_owner, ally, per_h, tick)
                        ally["hot_until"]=max(ally.get("hot_until",0),tick+11)
                        ally["hot_hps"]=max(ally.get("hot_hps",0),per_h)
                        b["hit"].append(aid)
                        if not b.get("pierce"):
                            first=-1
                            break
                    elif b.get("wendy_ally_shield",0)>0:
                        ally["decay_shield"]=min(2500,ally.get("decay_shield",0)+b["wendy_ally_shield"])
                        ally["decay_rate"]=50
                        b["hit"].append(aid)
            if first<0:
                continue
        hit_summon=None
        reflected=False
        for uid,u in alive.items():
            if uid in already or (b.get("hit_group") is not None and uid in b["hit_group"]) or is_untargetable(u,tick): continue
            if b.get("spawn_zone") and b["spawn_zone"][0]=="mine": continue
            if u.get("cocoon_hp",0)>0:
                if uid[0]!=b["side"]: continue
            elif uid[0]==b["side"]:
                continue
            if in_realm(u,tick)!=b_realm: continue
            u_rad=hit_radius+(0.35 if "cosmo" in u.get("marks",{}) else 0.0)
            when=circle_t(a,z,u["pos"],radius=u_rad)
            if when is not None and when<first:
                first,target,hit_safe,hit_summon=when,uid,None,None
        for sm in state.get("summons",[]):
            if sm["side"]==b["side"] or sm["hp"]<=0: continue
            when=circle_t(a,z,sm["pos"],radius=hit_radius)
            if when is not None and when<first:
                first,target,hit_safe,hit_summon=when,None,None,sm
        end = [a[i] + (z[i]-a[i])*min(first,1) for i in range(2)]
        for observer_id, observer in alive.items():
            if observer["hero"] != "gigi" or observer_id[0] == b["side"] or in_realm(observer,tick) != b_realm:
                continue
            if b.get("hero") in ("shade", "kit") and not b.get("is_super"):
                continue
            gigi_r = 4.2 if observer.get("gigi_big_ring_until",0)>tick else 2.4
            if observer_id not in b.get("charged_observers", ()) and circle_t(a,end,observer["pos"],gigi_r) is not None:
                b["charged_observers"] = [*b.get("charged_observers",()), observer_id]
                add_charge(observer, 7.8 if observer.get("star_power_idx",0) == 0 else 6, state, observer_id, tick)
        # Buster directional / 360 HC reflecting shield intercepts non-lobbed projectiles
        if target and not b.get("over_wall"):
            tu=alive[target]
            if tu["hero"]=="buster" and tu.get("buster_shield_until",0)>tick:
                sdir=tu.get("buster_shield_dir",[1,0])
                dot=-(b["vec"][0]*sdir[0]+b["vec"][1]*sdir[1])
                if tu.get("buster_shield_360") or dot>=0.25:
                    remaining.append({"pos":tu["pos"][:],"origin":tu["pos"][:],"vec":[-b["vec"][0],-b["vec"][1]],
                                      "left":7.0,"reach":7.0,"speed":15.0,"damage":1600,"side":target[0],
                                      "owner":target,"hero":"buster","over_wall":False,"pierce":False,
                                      "bounces":0,"hit":[],"is_super":True,"hyper":False})
                    reflected=True
        if reflected:
            continue
        if hit_summon is not None:
            sdmg=2000 if (b.get("hero")=="colette" and not b.get("is_super")) else round(b["damage"])
            if hit_summon.get("shield_until",0)>tick:
                sdmg=round(sdmg*(0.50 if hit_summon["kind"]=="ego" else 0.65))
            hit_summon["hp"]=max(0,hit_summon["hp"]-sdmg)
        elif hit_safe:
            if b.get("sticky"):
                spos=state["heist_state"]["safes"][hit_safe]["pos"]
                add_zone(state,spos,2.0,b["side"],"delayed_blast",tick+6,round(b["damage"]),b.get("owner"))
                state["zones"][-1]["chain_react"]=bool(b.get("chain_react"))
                state["zones"][-1]["cg"]=b.get("charge_gain",18) if not b.get("is_super") else 0
                if b.get("residue"):
                    add_zone(state,spos,2.6,b["side"],"residue",tick+30,0,b.get("owner"))
            else:
                sdmg=2000 if (b.get("hero")=="colette" and not b.get("is_super")) else round(b["damage"])
                dealt_safe=damage_safe(state, hit_safe, sdmg, tick)
                owner=alive.get(b.get("owner"))
                if owner and owner["hero"] != "jaeyong" and not b.get("is_super") and dealt_safe>0:
                    add_charge(owner, b.get("charge_gain", 18), state, b.get("owner"), tick)
        elif target:
            t_unit=alive[target]
            if b.get("hero")=="colette" and not b.get("is_super"):
                dmg=max(1000.0, t_unit["hp"]*0.37)
            elif b.get("ruby_pct",0)>0:
                dmg=hm.unit_max_hp(_SIM, t_unit)*b["ruby_pct"]
            else:
                dmg=b["damage"]
            bmechs=hero_mechs(b["hero"]) if b.get("hero") in ROSTER else set()
            reach=max(1.0,b.get("reach",6.0))
            traveled=distance(b.get("origin",a),t_unit["pos"])
            if "long_range_scale" in bmechs:
                if b.get("hero")=="piper":
                    base_cap = 3600 * (b["damage"] / max(1, roster_stats("piper")[3]))
                    dmg*=max(.28,min(1.385,.28+1.105*(traveled/reach)))
                    dmg=min(dmg, round(base_cap))
                elif b.get("hero")=="draco":
                    dmg*=max(.50,min(1.47,.50+.97*(traveled/reach)))
                    dmg=min(dmg,2800*(1+hero_hc(b["hero"])["damage"]/100 if b.get("hyper") else 1.0))
                else:
                    dmg*=max(.50,min(1.47,.50+.97*(traveled/reach)))
            elif "close_range_scale" in bmechs:
                if b.get("hero")=="leon":
                    dmg*=max(.34,min(1.0,1.0-.66*(traveled/reach)))
                elif b.get("hero")=="buster":
                    dmg*=max(.67,min(1.33,1.33-.66*(traveled/reach)))
                # All other close_range_scale tagged heroes (bull, shelly, griff, nani, chuck, elprimo, bonnie, kaze)
                # have constant per-projectile damage (multi-pellet spread already scales naturally by distance).
            if b.get("pinpoint") and traveled>=reach*0.75:
                dmg*=1.20
            if b.get("finish_them"):
                dmg+=max(0,hm.unit_max_hp(_SIM, t_unit)-t_unit["hp"])*0.30
            if b.get("grow_dmg",0)>1.0:
                dmg*=1.0+(b["grow_dmg"]-1.0)*min(1.0,traveled/reach)
            if b.get("carrion") and t_unit["hp"]<hm.unit_max_hp(_SIM, t_unit)*0.50:
                dmg+=280
            if b.get("combo_shroom"):
                dmg*=1.20
            if b.get("jaeyong_pierce_amp") and b.get("hit"):
                dmg*=1.0+0.20*len(b["hit"])
            t_marks=t_unit.setdefault("marks",{})
            if "belle" in t_marks:
                dmg*=1.35
            owner=alive.get(b.get("owner"))
            if "vince" in t_marks and b.get("hero")=="vince" and not b.get("is_super"):
                dmg*=1.40
                t_unit["slow_until"]=max(t_unit.get("slow_until",0),tick+6)
                if owner:
                    owner["ammo"]=min(max_ammo("vince", owner),owner["ammo"]+1)
            rt_pop=0
            if "rt" in t_marks and t_marks["rt"].get("by","")[:1]==b["side"]:
                t_marks.pop("rt",None)
                rt_pop=1400
            rey_pop=0
            if b.get("hero")=="rey" and not b.get("is_super"):
                if "rey" in t_marks:
                    prog=min(1.0,max(0.0,(tick-t_marks["rey"].get("since",tick))/15.0))
                    rey_pop=round(400+1000*prog)
                t_marks["rey"]={"by":b.get("owner"),"since":tick,"until":tick+30}
            if t_unit.get("shield_until",0)>tick:
                dmg*=.55
            damage=round(dmg)+rt_pop+rey_pop
            if b.get("hit_group") is not None and target not in b["hit_group"]:
                b["hit_group"].append(target)
            if b.get("pure_dot",0)>1:
                dot_n=b["pure_dot"]
                per_dot=round(damage/dot_n)
                t_unit["poison_ticks"]=max(t_unit.get("poison_ticks",0),dot_n-1)
                t_unit["poison_dmg"]=max(t_unit.get("poison_dmg",0),per_dot)
                damage=per_dot+b.get("pure_dot_bonus",0)
            if not b.get("sticky"):
                hits[target]=hits.get(target,0)+damage
            if owner and "vision" in owner.get("gears",()):
                t_unit["reveal_until"]=max(t_unit.get("reveal_until",0),tick+10)
            if b.get("hero")=="rt" and not b.get("is_super") and rt_pop==0:
                t_marks["rt"]={"by":b.get("owner"),"until":tick+25}
            am=b.get("apply_mark")
            if am=="belle":
                for _oid,_ou in state["units"].items():
                    if _ou.get("marks",{}).get("belle",{}).get("by")==b.get("owner"):
                        _ou["marks"].pop("belle",None)
                t_marks["belle"]={"by":b.get("owner")}
                if b.get("belle_grounded"):
                    t_unit["grounded_until"]=max(t_unit.get("grounded_until",0),tick+15)
            elif am=="vince":
                t_marks["vince"]={"by":b.get("owner"),"until":tick+40}
            elif am=="cosmo":
                t_marks["cosmo"]={"by":b.get("owner"),"until":tick+30}
            if inside_cover(state,t_unit["pos"]):
                t_unit["reveal_until"]=max(t_unit.get("reveal_until",0),tick+REVEAL_TICKS)
            if owner:
                if owner["hero"] == "clancy":
                    inc = 2 if owner.get("clancy_double_tokens_until",0)>tick else 1
                    owner["tokens"] = min(29, owner.get("tokens",0)+inc)
                if owner["hero"] == "wendy" and not b.get("is_super"):
                    cap = round(hm.unit_max_hp(_SIM, owner) * .4)
                    owner["personal_shield"] = min(cap, owner.get("personal_shield",0) + round(damage*.38))
                if not b.get("is_super") and owner["hero"] != "jaeyong":
                    add_charge(owner, b.get("charge_gain", 26), state, b.get("owner"), tick)
                    if owner["hero"]=="bea" and not b.get("bea_super_shot"):
                        owner["bea_charged"]=True
                if "lifesteal" in bmechs or b.get("lifesteal_ratio",0)>0:
                    ratio=b.get("lifesteal_ratio",0.25)
                    heal_from_ability(owner, owner, round(damage*ratio), tick)
                if owner["hero"]=="nita" and hm.sp_idx(owner)==0:
                    for sm in state.get("summons",[]):
                        if sm.get("owner")==b.get("owner") and sm["kind"]=="bear" and sm["hp"]>0:
                            sm["hp"]=min(sm["max_hp"],sm["hp"]+1094)
                if b.get("belle_sp0"):
                    owner["belle_shield_until"]=max(owner.get("belle_shield_until",0),tick+15)
                if b.get("snappy"):
                    owner["snappy_frac"]=owner.get("snappy_frac",0.0)+0.4
                    if owner["snappy_frac"]>=1.0:
                        owner["snappy_frac"]-=1.0
                        owner["ammo"]=min(max_ammo("piper", owner),owner["ammo"]+1)
                if b.get("in_my_sights") and b.get("mandy_focused"):
                    owner["focus_bonus_range"]=min(4.0,owner.get("focus_bonus_range",0.0)+1.0)
                if b.get("pam_hug"):
                    for oid,ally in alive.items():
                        if oid[0]==b["side"] and distance(owner["pos"],ally["pos"])<=3.0:
                            heal_from_ability(owner, ally, 96, tick)
                if b.get("steal_ammo") and t_unit["ammo"]>0:
                    t_unit["scrap_lost"]=t_unit.get("scrap_lost",0.0)+0.25
                    if t_unit["scrap_lost"]>=1.0:
                        t_unit["scrap_lost"]-=1.0
                        t_unit["ammo"]=max(0,t_unit["ammo"]-1)
                    owner["scrap_gain"]=owner.get("scrap_gain",0.0)+0.125
                    if owner["scrap_gain"]>=1.0:
                        owner["scrap_gain"]-=1.0
                        owner["ammo"]=min(max_ammo("pam", owner),owner["ammo"]+1)
                if b.get("spawn_note"):
                    notes=owner.setdefault("orbit_notes",[])
                    if len(notes)<3:
                        dur=50 if b.get("ext_mix") else 40
                        notes.append({"ang":len(notes)*(2*math.pi/3),"until":tick+dur,"dmg":1840})
                if b.get("drop_spirit"):
                    state.setdefault("pickups",[]).append({"kind":"spirit","pos":t_unit["pos"][:],"side":b["side"],"owner":b.get("owner"),"bonanza":b.get("bonanza",False),"until":tick+60})
                if b.get("drop_shell"):
                    sp_p=hm.clamp_pos(_SIM,[t_unit["pos"][0]+0.9,t_unit["pos"][1]])
                    state.setdefault("pickups",[]).append({"kind":"shell","pos":sp_p,"side":b["side"],"owner":b.get("owner"),"until":tick+50})
                if b.get("sirius_hit",0)>0:
                    owner["sirius_shadows"]=min(3,owner.get("sirius_shadows",0)+b["sirius_hit"])
                if b.get("nori_fish"):
                    owner["fish"]=min(10,owner.get("fish",0)+1)
                    if b.get("nori_speed"):
                        owner["speed_until"]=max(owner.get("speed_until",0),tick+8)
                if b.get("ash_rage",0)>0:
                    owner["rage"]=min(100.0,owner.get("rage",0.0)+b["ash_rage"])
                    owner["last_rage_tick"]=tick
                if b.get("nova_hit"):
                    owner["nova_stacks"]=min(5,owner.get("nova_stacks",0)+1)
                if b.get("mina_capo"):
                    owner["super"]=100
                if b.get("lawrie_assist"):
                    owner["ammo"]=min(max_ammo("larrylawrie", owner),owner["ammo"]+1)
                if b.get("sam_hc_recharge"):
                    add_charge(owner, 35, state, b.get("owner"), tick)
                if b.get("lily_tp"):
                    behind=hm.clamp_pos(_SIM,[t_unit["pos"][0]+b["vec"][0]*1.1,t_unit["pos"][1]+b["vec"][1]*1.1])
                    if wall_entry(state,behind,behind,RADIUS,walk=True)>1:
                        owner["pos"]=behind
                    if hm.sp_idx(owner)==0:
                        owner["lily_spiky"]=True
                    if b.get("lily_hc_realm"):
                        owner["realm_until"]=tick+20
                        t_unit["realm_until"]=tick+20
                if b.get("eve_big"):
                    state.setdefault("summons",[]).append({"kind":"hatchling","side":b["side"],"owner":b.get("owner"),"pos":t_unit["pos"][:],"hp":2200,"max_hp":2200,"speed":3.0,"range":1.4,"dmg":900,"cd":4,"next_atk":tick+2,"over_wall":False})
                if b.get("spawn_shadow"):
                    state.setdefault("summons",[]).append({"kind":"shadow","side":b["side"],"owner":b.get("owner"),"pos":t_unit["pos"][:],"hp":3000,"max_hp":3000,"speed":2.5,"range":5.0,"dmg":900,"cd":5,"next_atk":tick+2,"over_wall":False})
            # Debuffs & CC on hit target
            if b.get("crow_poison"):
                t_unit["poison_ticks"]=4
                t_unit["poison_dmg"]=160
                t_unit["crow_poison_until"]=tick+20
                if b.get("extra_toxic"):
                    t_unit["extra_toxic_until"]=tick+20
            if b.get("gadget_poison",0)>0:
                t_unit["poison_ticks"]=max(t_unit.get("poison_ticks",0),4)
                t_unit["poison_dmg"]=max(t_unit.get("poison_dmg",0),b["gadget_poison"])
            if b.get("super_slow",0)>0:
                t_unit["slow_until"]=max(t_unit.get("slow_until",0),tick+b["super_slow"])
            if b.get("gadget_stun",0)>0 and tick>=t_unit.get("cc_immune_until",0):
                t_unit["stun_until"]=max(t_unit.get("stun_until",0),tick+b["gadget_stun"])
                t_unit["pending_shot"]=None
            if b.get("gadget_root",0)>0 and tick>=t_unit.get("cc_immune_until",0):
                t_unit["root_until"]=max(t_unit.get("root_until",0),tick+b["gadget_root"])
            if b.get("mute_ticks",0)>0 and tick>=t_unit.get("cc_immune_until",0):
                t_unit["mute_until"]=max(t_unit.get("mute_until",0),tick+b["mute_ticks"])
            if b.get("antiheal",0)>0:
                t_unit["antiheal_until"]=max(t_unit.get("antiheal_until",0),tick+b["antiheal"])
            if b.get("expose"):
                t_unit["expose_until"]=max(t_unit.get("expose_until",0),tick+25)
            if b.get("willow_love") or b.get("finx_halt"):
                t_unit["reload_slow_until"]=max(t_unit.get("reload_slow_until",0),tick+15)
            if b.get("finx_freeze"):
                t_unit["time_freeze_until"]=tick+10
                t_unit["stun_until"]=max(t_unit.get("stun_until",0),tick+10)
            if b.get("willow_hex"):
                t_unit["hex_until"]=tick+20
                t_unit["hex_obsession"]=b.get("hex_obsession",False)
                t_unit["stun_until"]=max(t_unit.get("stun_until",0),tick+10)
                if b.get("hex_hc") and owner:
                    owner["invuln_until"]=max(owner.get("invuln_until",0),tick+20)
            if b.get("gadget_pull") and owner:
                pull_pos=advance(owner["pos"],t_unit["pos"],max(1.2,distance(owner["pos"],t_unit["pos"])-2.2))
                if wall_entry(state,pull_pos,pull_pos,RADIUS,walk=True)>1:
                    t_unit["pos"]=[round(c,3) for c in pull_pos]
            sp_spec=b.get("super_special")
            if sp_spec=="willow_mc" and owner:
                t_unit["controlled_by"]={"by":b.get("owner"),"side":b["side"],"until":tick+20}
                owner["willow_control"]={"target":target,"until":tick+20}
                t_unit["pending_shot"]=None
            elif sp_spec=="cordelius" and owner:
                owner["realm_until"]=tick+40
                t_unit["realm_until"]=tick+40
                if b.get("hyper"):
                    t_unit["slow_until"]=max(t_unit.get("slow_until",0),tick+20)
                if b.get("cord_shroom"):
                    for k in range(3):
                        ang=k*(2*math.pi/3)
                        mp=hm.clamp_pos(_SIM,[owner["pos"][0]+math.cos(ang)*2.5,owner["pos"][1]+math.sin(ang)*2.5])
                        state.setdefault("pickups",[]).append({"kind":"shroom","pos":mp,"side":b["side"],"owner":b.get("owner"),"until":tick+40})
            elif sp_spec=="charlie":
                if b.get("charlie_digest"):
                    hits[target]=hits.get(target,0)+round(t_unit["hp"]*0.25)
                t_unit["cocoon_hp"]=4400
                t_unit["cocoon_until"]=tick+25
                t_unit["pending_shot"]=None
                if b.get("charlie_slimy"):
                    add_zone(state,t_unit["pos"],2.4,b["side"],"slow_damage",tick+25,50,b.get("owner"))
                if b.get("hyper"):
                    for off in (-0.6,0.0,0.6):
                        state.setdefault("summons",[]).append({"kind":"spider","side":b["side"],"owner":b.get("owner"),"pos":hm.clamp_pos(_SIM,[t_unit["pos"][0]+off,t_unit["pos"][1]]),"hp":1400,"max_hp":1400,"speed":3.1,"range":1.3,"dmg":700,"cd":4,"next_atk":tick+2,"over_wall":False,"until":tick+40})
                if state["mode"]=="gemGrab" and t_unit.get("gems",0)>0:
                    ng=t_unit["gems"]
                    t_unit["gems"]=0
                    for gi in range(ng):
                        ang=(2*math.pi*gi/max(1,ng))
                        gx=max(RADIUS,min(WIDTH-RADIUS,t_unit["pos"][0]+math.cos(ang)*0.5))
                        gy=max(RADIUS,min(HEIGHT-RADIUS,t_unit["pos"][1]+math.sin(ang)*0.5))
                        state["gem_state"]["ground"].append({"pos":[round(gx,2),round(gy,2)],"count":1,"ready":tick+2})
            if (b.get("hero")=="lou" and not b.get("is_super")) or b.get("add_freeze",0)>0:
                frz_add=b.get("add_freeze",28)
                if b.get("hypo"):
                    t_unit["hypothermia"]=True
                t_unit["freeze"]=t_unit.get("freeze",0)+frz_add
                t_unit["last_freeze_tick"]=tick
                if t_unit["freeze"]>=100:
                    t_unit["freeze"]=0
                    t_unit["stun_until"]=max(t_unit.get("stun_until",0),tick+7)
                    t_unit["pending_shot"]=None
            # Chain bounce (Belle authentic 3-bounce 50% ping-pong lightning vs Jessie/Shocky 75% unique-target chain)
            if b.get("belle_bounces",0)>0:
                nxt_e=[(distance(t_unit["pos"],oe["pos"]),oid,oe) for oid,oe in alive.items()
                       if oid[0]!=b["side"] and oid!=target and in_realm(oe,tick)==b_realm and distance(t_unit["pos"],oe["pos"])<=3.33]
                if nxt_e:
                    _,nid,ne=min(nxt_e)
                    nd=max(.03,distance(t_unit["pos"],ne["pos"]))
                    nvec=[(ne["pos"][i]-t_unit["pos"][i])/nd for i in range(2)]
                    bdmg=b.get("belle_bounce_dmg", round(b["damage"]*0.50))
                    remaining.append({"pos":t_unit["pos"][:],"origin":t_unit["pos"][:],"vec":nvec,"left":3.6,"reach":3.6,
                                      "speed":14.0,"damage":bdmg,"side":b["side"],"owner":b.get("owner"),
                                      "hero":"belle","over_wall":True,"pierce":False,"bounces":0,"hit":[target],
                                      "is_super":False,"hyper":b.get("hyper",False),"start_tick":tick+2,"keep_pos":True,
                                      "belle_bounces":b["belle_bounces"]-1,"belle_bounce_dmg":bdmg,"charge_gain":10})
            if b.get("chain_left",0)>0:
                seen_hit=set(b.get("hit",()))|{target}
                nxt_e=[(distance(t_unit["pos"],oe["pos"]),oid,oe) for oid,oe in alive.items()
                       if oid[0]!=b["side"] and oid not in seen_hit and in_realm(oe,tick)==b_realm and distance(t_unit["pos"],oe["pos"])<=4.5]
                if nxt_e:
                    _,nid,ne=min(nxt_e)
                    nd=max(.03,distance(t_unit["pos"],ne["pos"]))
                    nvec=[(ne["pos"][i]-t_unit["pos"][i])/nd for i in range(2)]
                    remaining.append({"pos":t_unit["pos"][:],"origin":t_unit["pos"][:],"vec":nvec,"left":4.8,"reach":4.8,
                                      "speed":b["speed"],"damage":round(b["damage"]*0.75),"side":b["side"],"owner":b.get("owner"),
                                      "hero":b["hero"],"over_wall":False,"pierce":False,"bounces":0,"hit":list(seen_hit),
                                      "is_super":b.get("is_super",False),"hyper":b.get("hyper",False),"chain_left":b["chain_left"]-1})
            # Split-on-hit (Bibi HC, Rico Multiball, Surge, Spike, Ruby, Bea HC)
            if b.get("bibi_hc_split"):
                b["bibi_hc_split"]=False
                base_ang=math.atan2(b["vec"][1],b["vec"][0])
                for off in (-0.35,0.35):
                    ang=base_ang+off
                    remaining.append({"pos":t_unit["pos"][:],"origin":t_unit["pos"][:],"vec":[math.cos(ang),math.sin(ang)],
                                      "left":12.0,"reach":12.0,"speed":11.0,"damage":1800,"side":b["side"],"owner":b.get("owner"),
                                      "hero":"bibi","over_wall":False,"pierce":True,"bounces":3,"hit":[target],"is_super":True,"hyper":True})
            if b.get("split_on_hit",0)>0:
                n_sp=b["split_on_hit"]
                base_ang=math.atan2(b["vec"][1],b["vec"][0])
                for si in range(n_sp):
                    ang=base_ang+(si-(n_sp-1)/2.0)*0.40
                    remaining.append({"pos":t_unit["pos"][:],"origin":t_unit["pos"][:],"vec":[math.cos(ang),math.sin(ang)],
                                      "left":4.5,"reach":4.5,"speed":12.0,"damage":round(b["damage"]*0.60),"side":b["side"],
                                      "owner":b.get("owner"),"hero":b["hero"],"over_wall":False,"pierce":False,"bounces":0,
                                      "hit":[target],"is_super":b.get("is_super",False),"hyper":b.get("hyper",False)})
            if b.get("surge_split",0)>0:
                n_sp=b["surge_split"]
                base_ang=math.atan2(b["vec"][1],b["vec"][0])
                for si in range(n_sp):
                    ang=base_ang+(math.pi/2 if n_sp==2 else 0)+si*(2*math.pi/n_sp)
                    remaining.append({"pos":t_unit["pos"][:],"origin":t_unit["pos"][:],"vec":[math.cos(ang),math.sin(ang)],
                                      "left":3.5,"reach":3.5,"speed":14.0,"damage":round(b["damage"]*0.50),"side":b["side"],
                                      "owner":b.get("owner"),"hero":"surge","over_wall":False,"pierce":False,"bounces":0,
                                      "hit":[target],"is_super":False,"hyper":False})
            if b.get("spike_burst",0)>0:
                for si in range(b["spike_burst"]):
                    ang=si*(2*math.pi/b["spike_burst"])+(0.35 if b.get("curveball") else 0.0)
                    remaining.append({"pos":t_unit["pos"][:],"origin":t_unit["pos"][:],"vec":[math.cos(ang),math.sin(ang)],
                                      "left":4.0,"reach":4.0,"speed":11.0,"damage":round(b["damage"]*0.90),"side":b["side"],
                                      "owner":b.get("owner"),"hero":"spike","over_wall":False,"pierce":False,"bounces":0,
                                      "hit":[target],"is_super":False,"hyper":False})
            if b.get("mrp_bounce"):
                ep=hm.clamp_pos(_SIM,[t_unit["pos"][0]+b["vec"][0]*2.6,t_unit["pos"][1]+b["vec"][1]*2.6])
                for eid,oe in alive.items():
                    if eid[0]!=b["side"] and distance(ep,oe["pos"])<=1.8:
                        hits[eid]=hits.get(eid,0)+round(b["damage"]*(1.40 if b.get("mrp_hwc") else 1.0))
            if b.get("penny_splash"):
                base_ang=math.atan2(b["vec"][1],b["vec"][0])
                for sp_i in (-1,0,1):
                    ang=base_ang+sp_i*0.24
                    svec=[math.cos(ang),math.sin(ang)]
                    remaining.append({"pos":t_unit["pos"][:],"origin":t_unit["pos"][:],"vec":svec,"left":3.5,"reach":3.5,
                                      "speed":14.0,"damage":1400,"side":b["side"],"owner":b.get("owner"),
                                      "hero":"penny","over_wall":False,"pierce":True,"bounces":0,"hit":[target],
                                      "is_super":False,"hyper":b.get("hyper",False)})
            scc=b.get("super_cc")
            if scc=="otis":
                t_unit["mute_until"]=max(t_unit.get("mute_until",0),tick+b.get("otis_mute_ticks",15))
                t_unit["poison_ticks"]=max(t_unit.get("poison_ticks",0),3)
                t_unit["poison_dmg"]=max(t_unit.get("poison_dmg",0),450)
            elif scc=="gene" and owner:
                pull_pos=advance(owner["pos"],t_unit["pos"],1.2)
                pull_pos=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(pull_pos,(WIDTH,HEIGHT))]
                t_unit["pos"]=[round(c,3) for c in pull_pos]
                t_unit["stun_until"]=max(t_unit.get("stun_until",0),tick+3)
                t_unit["pending_shot"]=None
            elif scc=="gale" or b.get("knockback",0)>0:
                kb=3.0 if scc=="gale" else b["knockback"]
                pre_p=t_unit["pos"][:]
                knockback(state, t_unit, b["vec"], kb)
                if (b.get("blustery") or b.get("crowdkill")) and distance(pre_p,t_unit["pos"])<kb*0.85:
                    t_unit["stun_until"]=max(t_unit.get("stun_until",0),tick+6)
                    t_unit["pending_shot"]=None
                if scc=="gale":
                    t_unit["slow_until"]=max(t_unit.get("slow_until",0),tick+8)
            if b.get("sticky"):
                add_zone(state,t_unit["pos"],2.0,b["side"],"delayed_blast",tick+6,round(damage),b.get("owner"))
                state["zones"][-1]["attach"]=target
                state["zones"][-1]["chain_react"]=bool(b.get("chain_react"))
                state["zones"][-1]["slow"]=b.get("super_slow",0)
                if b.get("residue"):
                    add_zone(state,t_unit["pos"],2.6,b["side"],"residue",tick+30,0,b.get("owner"))
            if b.get("double_blast"):
                add_zone(state,t_unit["pos"],1.8,b["side"],"delayed_blast",tick+3,round(b["damage"]),b.get("owner"))
            if b.get("spawn_zone"):
                zk,zr,zdur,zdps=b["spawn_zone"]
                add_zone(state,t_unit["pos"],zr,b["side"],zk,tick+zdur,zdps,b.get("owner"))
            if b.get("aoe_r",0)>0:
                for eid,other_e in alive.items():
                    if eid[0]!=b["side"] and eid!=target and distance(t_unit["pos"],other_e["pos"])<=b["aoe_r"]:
                        hits[eid]=hits.get(eid,0)+round(damage*0.85)
            if b.get("grand_piano"):
                break_terrain(state,t_unit["pos"],2.4)
                for eid,oe in alive.items():
                    if eid[0]!=b["side"] and distance(t_unit["pos"],oe["pos"])<=2.4:
                        hits[eid]=hits.get(eid,0)+2320
            if b.get("meeple_mansion"):
                rect=[round(t_unit["pos"][0]-1.0,2),round(t_unit["pos"][1]-1.0,2),2.0,2.0]
                if place_wall(state,rect):
                    state.setdefault("temp_walls",[]).append({"rect":rect,"until":tick+25,"owner":b.get("owner"),"side":b["side"]})
            if "poison" in bmechs and not b.get("crow_poison") and not b.get("spawn_zone") and not b.get("pure_dot"):
                t_unit["poison_ticks"]=3
                t_unit["poison_dmg"]=max(80,round(damage*.14))
            if "slow" in bmechs:
                t_unit["slow_until"]=max(t_unit.get("slow_until",0),tick+8)
            if b.get("pierce") and b["left"]>length and 0<=z[0]<=WIDTH and 0<=z[1]<=HEIGHT:
                b["hit"].append(target)
                b.update(pos=z,left=b["left"]-length)
                remaining.append(b)
        elif first<=1 and b.get("bounces",0)>0 and b["left"]>length:
            hit_pos=[a[0]+b["vec"][0]*length*max(0,first-.02),a[1]+b["vec"][1]*length*max(0,first-.02)]
            vx,vy=b["vec"]
            flip_x=wall_entry(state,hit_pos,[hit_pos[0]+vx*.25,hit_pos[1]])<=1
            b["vec"]=[-vx,vy] if flip_x else [vx,-vy]
            b["bounces"]-=1
            if b.get("hero")=="rico":
                b["left"]+=1.67
            if b.get("super_bouncy") and not b.get("bounced_once"):
                b["damage"]+=240
                b["bounced_once"]=True
            b.update(pos=hit_pos,left=b["left"]-length*first)
            remaining.append(b)
        elif first>1 and b["left"]>length and 0<=z[0]<=WIDTH and 0<=z[1]<=HEIGHT:
            b.update(pos=z,left=b["left"]-length)
            remaining.append(b)
        else:
            land_pos=z if first>1 else [a[0]+b["vec"][0]*length*max(0,first-.02),a[1]+b["vec"][1]*length*max(0,first-.02)]
            # Boomerang return (Carl, Charlie, Griff, Mortis HC, Crow HC, Clancy HC, Ziggy HC)
            if b.get("boomerang"):
                owner=alive.get(b.get("owner"))
                if not b.get("returning") and owner:
                    if b.get("flying_hook") and wall_entry(state,land_pos,land_pos,RADIUS,walk=True)>1:
                        owner["pos"]=hm.clamp_pos(_SIM,land_pos)
                    rd=max(0.03,distance(land_pos,owner["pos"]))
                    b["returning"]=True
                    b["pos"]=land_pos[:]
                    b["vec"]=[(owner["pos"][i]-land_pos[i])/rd for i in range(2)]
                    b["left"]=rd
                    b["hit"]=[]
                    b["over_wall"]=True
                    remaining.append(b)
                    continue
                elif b.get("returning") and owner and b.get("hero") in ("carl","charlie"):
                    owner["ammo"]=min(max_ammo(owner["hero"], owner),owner["ammo"]+1)
            if b.get("drop_knuckles"):
                state.setdefault("pickups",[]).append({"kind":"knuckles","pos":hm.clamp_pos(_SIM,land_pos),"side":b["side"],"owner":b.get("owner"),"ready":tick+3,"until":tick+500})
                if b.get("sam_repellent"):
                    for eid,enemy in alive.items():
                        if eid[0]!=b["side"] and distance(land_pos,enemy["pos"])<=2.6:
                            knockback(state,enemy,[enemy["pos"][i]-land_pos[i] for i in range(2)],2.2)
            if b.get("otis_dormant"):
                add_zone(state,land_pos,1.6,b["side"],"mine",tick+60,1200,b.get("owner"))
            if b.get("sticky"):
                add_zone(state,land_pos,2.0,b["side"],"delayed_blast",tick+6,round(b["damage"]),b.get("owner"))
                state["zones"][-1]["chain_react"]=bool(b.get("chain_react"))
                state["zones"][-1]["slow"]=b.get("super_slow",0)
                state["zones"][-1]["cg"]=b.get("charge_gain",18) if not b.get("is_super") else 0
                if b.get("residue"):
                    add_zone(state,land_pos,2.6,b["side"],"residue",tick+30,0,b.get("owner"))
            if b.get("gene_split",0)>0:
                base_ang=math.atan2(b["vec"][1],b["vec"][0])
                for si in range(b["gene_split"]):
                    ang=base_ang+(si-(b["gene_split"]-1)/2.0)*0.12
                    remaining.append({"pos":land_pos[:],"origin":land_pos[:],"vec":[math.cos(ang),math.sin(ang)],
                                      "left":5.0,"reach":5.0,"speed":13.0,"damage":round(b["damage"]/6.0),"side":b["side"],
                                      "owner":b.get("owner"),"hero":"gene","over_wall":False,"pierce":False,"bounces":0,
                                      "hit":[],"is_super":False,"hyper":False})
            if b.get("grom_cross"):
                for ang in (0.0,math.pi/2,math.pi,3*math.pi/2):
                    remaining.append({"pos":land_pos[:],"origin":land_pos[:],"vec":[math.cos(ang),math.sin(ang)],
                                      "left":4.0,"reach":4.0,"speed":14.0,"damage":round(b["damage"]*(1.30 if b.get("x_factor") else 1.0)),
                                      "side":b["side"],"owner":b.get("owner"),"hero":"grom","over_wall":False,"pierce":True,
                                      "bounces":0,"hit":[],"is_super":False,"hyper":False})
            if b.get("moe_split",0)>0:
                for si in range(b["moe_split"]):
                    ang=si*(2*math.pi/b["moe_split"])+math.pi/4
                    remaining.append({"pos":land_pos[:],"origin":land_pos[:],"vec":[math.cos(ang),math.sin(ang)],
                                      "left":3.2,"reach":3.2,"speed":12.0,"damage":round(b["damage"]*0.75),"side":b["side"],
                                      "owner":b.get("owner"),"hero":"moe","over_wall":False,"pierce":False,"bounces":0,
                                      "hit":[],"is_super":False,"hyper":False})
            if b.get("spike_burst",0)>0:
                for si in range(b["spike_burst"]):
                    ang=si*(2*math.pi/b["spike_burst"])+(0.35 if b.get("curveball") else 0.0)
                    remaining.append({"pos":land_pos[:],"origin":land_pos[:],"vec":[math.cos(ang),math.sin(ang)],
                                      "left":4.0,"reach":4.0,"speed":11.0,"damage":round(b["damage"]*0.90),"side":b["side"],
                                      "owner":b.get("owner"),"hero":"spike","over_wall":False,"pierce":False,"bounces":0,
                                      "hit":[],"is_super":False,"hyper":False})
            if b.get("double_blast"):
                add_zone(state,land_pos,1.8,b["side"],"delayed_blast",tick+3,round(b["damage"]),b.get("owner"))
            if b.get("fuse_delay",0)>0:
                add_zone(state,land_pos,b.get("fuse_r",1.5),b["side"],"delayed_blast",tick+b["fuse_delay"],round(b["damage"]),b.get("owner"))
                state["zones"][-1]["stun"]=b.get("gadget_stun",0)
                state["zones"][-1]["cg"]=b.get("charge_gain",14) if not b.get("is_super") else 0
            if b.get("spawn_porter"):
                state.setdefault("summons",[]).append({"kind":"porter","side":b["side"],"owner":b.get("owner"),"pos":hm.clamp_pos(_SIM,land_pos),"hp":2400,"max_hp":2400,"speed":2.3,"range":4.5,"dmg":600,"cd":5,"next_atk":tick+2,"over_wall":False})
            if b.get("spawn_zone"):
                zk,zr,zdur,zdps=b["spawn_zone"]
                add_zone(state,land_pos,zr,b["side"],zk,tick+zdur,zdps,b.get("owner"))
            if b.get("aoe_r",0)>0:
                hit_any=False
                for eid,enemy in alive.items():
                    if eid[0]!=b["side"] and distance(land_pos,enemy["pos"])<=b["aoe_r"]:
                        if b.get("pure_dot",0)>1:
                            dot_n=b["pure_dot"]
                            per_dot=round(b["damage"]/dot_n)
                            enemy["poison_ticks"]=max(enemy.get("poison_ticks",0),dot_n-1)
                            enemy["poison_dmg"]=max(enemy.get("poison_dmg",0),per_dot)
                            hits[eid]=hits.get(eid,0)+per_dot+b.get("pure_dot_bonus",0)
                        else:
                            hits[eid]=hits.get(eid,0)+round(b["damage"])
                        if b.get("gadget_stun",0)>0:
                            enemy["stun_until"]=max(enemy.get("stun_until",0),tick+b["gadget_stun"])
                        if b.get("super_slow",0)>0:
                            enemy["slow_until"]=max(enemy.get("slow_until",0),tick+b["super_slow"])
                        if b.get("antiheal",0)>0:
                            enemy["antiheal_until"]=max(enemy.get("antiheal_until",0),tick+b["antiheal"])
                        if b.get("add_freeze",0)>0:
                            enemy["freeze"]=enemy.get("freeze",0)+b["add_freeze"]
                            enemy["last_freeze_tick"]=tick
                            if enemy["freeze"]>=100:
                                enemy["freeze"]=0
                                enemy["stun_until"]=max(enemy.get("stun_until",0),tick+7)
                        hit_any=True
                if hit_any and alive.get(b.get("owner")) and not b.get("is_super"):
                    add_charge(alive[b["owner"]], 22, state, b.get("owner"), tick)
    state["bullets"]=remaining
    reflect_hits={}
    for pass_i in range(2):
        cur_hits = hits if pass_i == 0 else reflect_hits
        for uid,damage in list(cur_hits.items()):
            if uid not in alive or alive[uid]["hp"]<=0:
                continue
            u=alive[uid]
            if u.get("cocoon_hp",0)>0:
                u["cocoon_hp"]=max(0,u["cocoon_hp"]-damage)
                if u["cocoon_hp"]==0:
                    u["cocoon_until"]=0
                continue
            damage = hm.unit_damage_taken_mod(_SIM, state, uid, u, damage, tick, alive=alive, hits=(reflect_hits if pass_i == 0 else None))
            if damage <= 0:
                continue
            u["last_combat_tick"]=tick
            if u["hero"] == "pearl" and u.get("star_power_idx") == 1 and u.get("heat",0) >= .8:
                damage = round(damage * .8)
            if u.get("hyper_until",0)>tick:
                damage=round(damage*(1-hero_hc(u["hero"])["shield"]/100))
            if u.get("gear_shield",0)>0:
                absorbed=min(u["gear_shield"],damage)
                u["gear_shield"]-=absorbed
                damage-=absorbed
            if "tank_charge" in hero_mechs(u["hero"]):
                add_charge(u, min(damage,u["hp"])/hm.unit_max_hp(_SIM, u)*45, state, uid, tick)
            if u["hero"] == "wendy" and u.get("personal_shield",0):
                absorbed = min(damage,u["personal_shield"])
                u["personal_shield"] -= absorbed
                damage -= absorbed
                add_charge(u, 15 * absorbed / (.4 * hm.unit_max_hp(_SIM, u)), state, uid, tick)
            u["hp"]=max(0,u["hp"]-damage)
            # Draco Last Stand: cannot drop below 1 HP
            if u["hero"]=="draco" and u["hp"]==0 and u.get("last_stand_until",0)>tick:
                u["hp"]=1
            # Shelly Band-Aid Star Power: heals 2340 HP when dropping below 40% HP (15s CD)
            if u["hp"]>0 and u["hero"]=="shelly" and hm.sp_idx(u)==1 and tick>=u.get("band_aid_cd",0):
                umhp=hm.unit_max_hp(_SIM, u)
                if u["hp"]<umhp*0.40:
                    hm.apply_heal(_SIM, u, u, 2340, tick)
                    u["band_aid_cd"]=tick+75
            # Meg Mecha destroyed -> ejects to Human form (4600 HP + Force Field SP0 30% shield 10s)
            if u["hp"]==0 and u["hero"]=="meg" and u.get("meg_form","mecha")!="human":
                u["meg_form"]="human"
                u["hp"]=hm.unit_max_hp(_SIM, u)
                if hm.sp_idx(u)==0:
                    u["meg_shield_until"]=tick+50
                continue
            if u["hp"]==0:
                for key in ("rush","roll_distance","roll_heading","split_origin","heat","enraged_until","tracked_enemies"):
                    u.pop(key,None)
                dm=u.get("marks",{}).pop("doug",None)
                if dm and tick<dm.get("until",0):
                    u["doug_revive_at"]=tick+10
                    u["doug_fast_food"]=dm.get("fast_food",False)
                    if dm.get("hc"):
                        for eid,enemy in alive.items():
                            if eid[0]!=uid[0] and distance(u["pos"],enemy["pos"])<=3.0:
                                enemy["hp"]=max(0,enemy["hp"]-2400)
                    u["vel"]=[0.0,0.0]
                    u["pending_shot"]=None
                    u["root_until"]=0
                    if state["mode"]=="brawlBall" and state["ball_state"].get("carrier")==uid:
                        state["ball_state"]["carrier"]=None
                    continue
                u["marks"]={}
                u["pending_shot"]=None
                u["root_until"]=0
                killer_side=other(uid[0])
                state["kills"][killer_side]+=1
                killers=[(distance(o["pos"],u["pos"]),oid,o) for oid,o in alive.items() if oid[0]==killer_side and o["hp"]>0]
                if killers:
                    _,k_uid,k_obj=min(killers)
                    hm.on_unit_kill(_SIM, state, k_uid, k_obj, uid, u, tick)
                u["revive"]=None if state["mode"]=="knockout" else tick+20
                if state["mode"]=="gemGrab" and u["gems"]:
                    n_gems=u["gems"]
                    u["gems"]=0
                    for gi in range(n_gems):
                        ang=(2*math.pi*gi/max(1,n_gems))+(tick%7)*.3
                        rad=0.0 if n_gems==1 else min(.65,.28+.05*gi)
                        gx=max(RADIUS,min(WIDTH-RADIUS,u["pos"][0]+math.cos(ang)*rad))
                        gy=max(RADIUS,min(HEIGHT-RADIUS,u["pos"][1]+math.sin(ang)*rad))
                        state["gem_state"]["ground"].append({"pos":[round(gx,2),round(gy,2)],"count":1,"ready":tick+2})
                elif state["mode"]=="bounty":
                    stars=u.get("bounty",2)
                    state["score"][killer_side]+=stars
                    u["bounty"]=2
                    if killers:
                        k_obj["bounty"]=min(7,k_obj.get("bounty",2)+1)
                elif state["mode"] in ELIM_MODES and state["mode"]!="knockout":
                    state["score"][killer_side]+=2

    alive_after={uid:u for uid,u in state["units"].items() if u["hp"]>0}
    if state["mode"]=="gemGrab":
        settle_gems(state,alive_after)
        return
    if state["mode"]=="heist":
        settle_heist(state)
        return
    if state["mode"]=="hotZone":
        settle_hotzone(state,alive_after)
        return
    if state["mode"]=="bounty":
        settle_bounty(state,alive_after)
        return
    if state["mode"]=="knockout":
        settle_knockout(state,alive_after)
        return
    if state["mode"]=="brawlBall":
        settle_ball(state,alive_after)
        return

    # Award control on whole seconds. A seeded relay rotates the double-value site.
    if tick%5==0:
        for index,pos in enumerate(state["geometry"]["sites"]):
            counts={s:sum(uid[0]==s and u["hp"]>0 and distance(u["pos"],pos)<=1.25 for uid,u in alive_after.items()) for s in SIDES}
            if counts["A"]!=counts["B"]:
                state["score"][max(counts,key=counts.get)]+=1+(index==active_site(state))
    if max(state["score"].values())>=GOAL or tick>=TICK_LIMIT:
        outcomes={s:(state["score"][s],state["kills"][s]) for s in SIDES}
        state["winner"]=None if outcomes["A"]==outcomes["B"] else max(outcomes,key=outcomes.get)
        state["reason"]="points" if outcomes["A"][0]!=outcomes["B"][0] else "knockouts" if state["winner"] else "draw"
        state["phase"]="finished"


def active_site(state):
    if state["mode"] in ("gemGrab","heist","hotZone","bounty","knockout","brawlBall") or not state["geometry"]["sites"]:
        return -1
    period=state["tick"]//50
    return seed_for(state["seed"],"2d-relay",period)%len(state["geometry"]["sites"])


def frame(state, viewer_side=None):
    gems=state.get("gem_state")
    extra={}
    if gems is not None:
        leader=gems["leader"]
        extra["gems"]={"ground":[[round(g["pos"][0],2),round(g["pos"][1],2),g["count"]] for g in gems["ground"]],
                       "spawned":gems.get("spawned",0),"max_total":GEM_MAX_TOTAL,
                       "leader":leader,
                       "remaining":round(max(0,GEM_COUNTDOWN_TICKS-(state["tick"]-gems["since"]))*DT,1) if leader else None}
    if state.get("heist_state"):
        extra["safes"]={s:dict(v) for s,v in state["heist_state"]["safes"].items()}
    if state.get("hotzone_state"):
        extra["hotzone"]={s:list(v) for s,v in state["hotzone_state"]["progress"].items()}
    if state.get("bounty_state"):
        extra["bounty"]={"blue_star":dict(state["bounty_state"]["blue_star"])}
    if state.get("knockout_state"):
        extra["knockout"]=dict(state["knockout_state"])
    if state.get("ball_state"):
        extra["ball"]=dict(state["ball_state"])
    units_out={}
    hidden_count=0
    for k,u in state["units"].items():
        if viewer_side is not None and k[0]!=viewer_side and u["hp"]>0 and not is_detected(state,k,viewer_side):
            hidden_count+=1
            continue
        entry=dict(u)
        if viewer_side is None and u["hp"]>0:
            entry["hidden_for"]=[s for s in SIDES if s!=k[0] and not is_detected(state,k,s)]
        units_out[k]=entry
    if viewer_side is not None:
        extra["hidden_enemies"]=hidden_count
    return {"t":round(state["tick"]*DT,1),"score":dict(state["score"]),"kills":dict(state["kills"]),
            "active_site":active_site(state),**extra,
            "walls":state["geometry"]["walls"],
            "indestructible_walls":state["geometry"].get("indestructible_walls",[]),
            "temp_walls":[dict(tw) for tw in state.get("temp_walls",[])],
            "cover":state["geometry"]["cover"],
            "zones":state.get("zones",[]),
            "summons":[dict(sm) for sm in state.get("summons",[]) if sm["hp"]>0],
            "pickups":[dict(pk) for pk in state.get("pickups",[])],
            "portals":state.get("portals",[]),
            "chuck_posts":{k:[list(pt) for pt in v] for k,v in state.get("chuck_posts",{}).items()},
            "units":units_out,
            "bullets":[[round(b["pos"][0],2),round(b["pos"][1],2),b["side"],round(b["vec"][0],3),round(b["vec"][1],3),round(b["speed"],2),round(b["left"],2)] for b in state["bullets"]]}


def submit(state,side,packet):
    if state.get("balance")!=BALANCE: raise ValueError("该场使用旧定标，请用 live-new 新开局。")
    if side not in SIDES or not isinstance(packet,dict): raise ValueError("需要阵营和 JSON 对象。")
    if type(packet.get("revision")) is not int or packet["revision"]!=state["revision"]:
        raise ValueError("局面版本已变化，请重新读取 state。")
    if state["phase"]=="draft":
        draft_move(state,side,packet.get("hero"))
        return
    if state["phase"]!="battle": raise ValueError("比赛已结束。")
    if side in state["pending"]: raise ValueError("本方已提交，等待对手。")
    state["pending"][side]=validate_orders(state,side,packet.get("actions"))
    if len(state["pending"])<2: return
    orders=state["pending"]["A"]|state["pending"]["B"]
    frames=[]
    for _ in range(STEP_TICKS):
        combat_tick(state,orders)
        if not state.get("fast") or state["phase"]=="finished":
            frames.append(frame(state))
        if state["phase"]=="finished": break
    if not state.get("fast"):
        state["turns"].append({"round":state["round"],"actions":orders,"frames":frames})
    state["revision"]+=1
    state["pending"]={}
    if state["phase"]=="battle": state["round"]+=1


def finish_summary(state):
    return {"map":state["map"],"balance":state.get("balance"),"seed":state["seed"],"first":state["first"],"winner":state["winner"],
            "reason":state["reason"],"mode":state["mode"],"rounds":state["round"],"seconds":round(state["tick"]*DT,1),
            "score":state["score"],"kills":state["kills"],"draft":state["draft"],
            "league_points":{s:3 if state["winner"]==s else 0 for s in SIDES}}


def can_submit(state,side):
    return draft_actor(state)[0]==side if state["phase"]=="draft" else state["phase"]=="battle" and side not in state["pending"]


def mode_time_limit_ticks(mode):
    if mode=="gemGrab": return GEM_LIMIT
    if mode=="heist": return HEIST_LIMIT
    if mode=="hotZone": return HOTZONE_LIMIT
    if mode=="brawlBall": return BALL_LIMIT
    if mode=="bounty": return BOUNTY_LIMIT
    if mode=="knockout": return KNOCKOUT_ROUND_LIMIT*3
    return TICK_LIMIT


def observation(state,side):
    actor,kind=draft_actor(state)
    is_gem=state["mode"]=="gemGrab"
    return {"protocol":PROTOCOL,"balance":state.get("balance"),"map":state["map"],"map_name":state["map_name"],"map_image":state.get("map_image"),"geometry":state["geometry"],
            "revision":state["revision"],"phase":state["phase"],"round":state["round"],"you":side,
            "first":state["first"],"mode":state["mode"],"goal":GEM_GOAL if is_gem else GOAL,"world":[WIDTH,HEIGHT],
            "seconds_per_submission":DT*STEP_TICKS,"time_limit":round(DT*mode_time_limit_ticks(state["mode"]),1),
            "role":"coach" if actor else "player" if state["phase"]=="battle" else None,
            "coach_turn":actor,"draft_action":kind,"can_submit":can_submit(state,side),
            "bans":state["bans"],"picks":state["picks"],"draft":state["draft"],"available":available(state) if actor else [],
            "loadout_warnings":state.get("loadout_warnings", {}).get(side, []),
            "field":frame(state, viewer_side=side),"own_order_received":side in state["pending"],
            **({"result":finish_summary(state)} if state["phase"]=="finished" else {})}


def rules_data():
    return {"protocol":PROTOCOL,"world":[WIDTH,HEIGHT],"data_date":DATA["snapshot"],
            "model":"2D 战术沙盘。英雄使用参考面板及模拟技能。支持草丛视野、墙体和六种独立模式结算。",
            "balance":BALANCE,
            "maps":MAPS,"roster":ROSTER,"model_timing":{k:dict(zip(
                ("fallback_projectile_speed","shot_interval"),v)) for k,v in ROLE_TIMING.items()},
            "physics_tick_seconds":DT,"seconds_per_submission":DT*STEP_TICKS,"default_mode":DEFAULT_TOURNAMENT_MODE,"goal":GEM_GOAL,
            "duration":DT*GEM_LIMIT,"draft":"先后各一禁，随后 1–2–2–1 选人。",
            "vision":{"bush_reveal_dist":BUSH_REVEAL_DIST,"stealth_reveal_dist":STEALTH_REVEAL_DIST,
                      "reveal_seconds":round(REVEAL_TICKS*DT,1),
                      "rule":"草丛隐藏敌方单位，近身 2 格或草内攻击/受伤显形；技能隐身近身 4 格显形。选手 observation() 仅返回可见敌人。"},
            "loadout":{"selectable_fields":["gears","star_power","gadget","buffie"],"max_gears":2,
                       "fixed_fields":[],
                       "warning_field":"loadout_warnings",
                       "rule":"开战前可选强化装备（含16位英雄专属装备）、星徽、妙具与芭菲（33位英雄支持 gadget/star/hyper）。星徽与妙具接受槽位 0、1 或名称。未支持的字段和无效装备会出现在本方警告中。健康装备仅在这一拍实际未移动时增强自然回复。"},
            "buffies":"支持 33 位官方芭菲英雄独立配置 gadget / star / hyper 芭菲（默认 hyper +1.4s 极限威能）。",
            "hypercharge":{"activation":"explicit","duration_seconds":round(DT*HYPER_BASE_TICKS,1),"duration_with_buffy_seconds":round(DT*(HYPER_BASE_TICKS+HYPER_BUFFY_EXTRA_TICKS),1)},
            "movement":{"rush_tiles_per_second":RUSH_SPEED,"collision":"冲刺每拍检测墙和边界，并按位移类型处理水域。击退止于首个阻挡处。自定义墙体通过 place_wall 验证占位。"},
            "coach_packet":{"revision":0,"hero":"piper"},
            "player_packet":{"revision":8,"actions":{"A0":{"move_to":[7.5,4.2],"target":"B2","fire":True,"gadget":False,"hyper":False,"super":False}}},
            "actions":"move_to 为连续目的地。定点射击用 aim_at [x,y]，跟踪射击用 target；两者选其一。gadget、hyper 和 super 可独立提交。旧策略省略 super 时沿用自动大招。",
            "gem_grab":{"goal":GEM_GOAL,"spawn_seconds":DT*GEM_SPAWN_TICKS,"second_gem_seconds":DT*GEM_SECOND_TICK,
                        "max_total":GEM_MAX_TOTAL,"ground_pause_cap":GEM_GROUND_CAP,
                        "countdown_seconds":DT*GEM_COUNTDOWN_TICKS,"time_limit":DT*GEM_LIMIT,
                        "rule":"首矿开场出，第二矿约 4 秒出，后续每 7 秒交替偏向出矿；地上未捡满 10 颗停矿，全场上限 29 颗。持有至少 10 颗且领先触发 15 秒倒计时。"},
            "score":"宝石争霸、金库攻防、热点争夺、赏金猎人、极限淘汰赛、乱斗足球均按独立规则结算。胜 3 分，负或平 0 分。"}


def narrate(state,index):
    if not 0<=index<=len(state["turns"]): raise ValueError("回放段落不存在。")
    current=state["turns"][index-1]["frames"][-1] if index else frame(state)
    print(state["map_name"],"｜",state["geometry"]["variant"],"｜",current["t"],"秒")
    print("A",current["score"]["A"],":",current["score"]["B"],"B", "（持有宝石）" if current.get("gems") else "")
    if current.get("gems",{}).get("leader"):
        print("宝石倒计时",current["gems"]["leader"],current["gems"]["remaining"],"秒")
    for uid,u in current["units"].items():
        print(uid,ROSTER[u["hero"]]["name"],u["pos"],u["hp"],"HP",u["ammo"],"弹")
    if state["phase"]=="finished": print("比赛结果",state["winner"] or "平局")
