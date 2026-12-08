"""Deterministic 3v3 arena rules. Coordinates are zero-based (x, y)."""
import hashlib
import json
from collections import Counter
from pathlib import Path


SIDES = ("A", "B")
SEATS = ("0", "1", "2")
MAPS = {
    "warehouse": ("回声仓库", (
        ".............",
        "...#..+..#...",
        "....#...#....",
        "..::.....::..",
        ".A.#..+..#.B.",
        "..::.....::..",
        "....#...#....",
        "...#..+..#...",
        ".............",
    )),
    "spillway": ("双桥泄洪道", (
        "......#......",
        "...:.....:...",
        "......+......",
        "...#.:.:.#...",
        ".A...#+#...B.",
        "...#.:.:.#...",
        "......+......",
        "...:.....:...",
        "......#......",
    )),
    "courtyard": ("折灯中庭", (
        ".............",
        "..:.#.+.#.:..",
        "..#.......#..",
        ".....:.:.....",
        ".A.#..+..#.B.",
        ".....:.:.....",
        "..#.......#..",
        "..:...+...:..",
        ".............",
    )),
}
def _load_brawl_roster():
    data = json.loads(Path(__file__).with_name("data2d.json").read_text(encoding="utf-8"))
    roster = {}
    for hid, h in data["heroes"].items():
        s = h["stats"]
        hp = max(6, min(14, round(s["health"] / 1000)))
        reach = max(2, min(7, round(s["range"] * 0.72)))
        dmg = max(2, min(4, round(s["damage_proxy"] / 780)))
        mechs = set(h.get("mechanics", ()))
        stype = h.get("super_type", "burst")
        role = h.get("role", "")
        if "over_wall" in mechs or role == "Artillery":
            s_range, skill = 6, "arc"
        elif stype == "heal":
            s_range, skill = 5, "heal"
        elif stype == "shield":
            s_range, skill = (4, "ward") if role == "Support" else (0, "shield")
        elif stype in ("leap", "dash"):
            s_range, skill = 2, "dash"
        elif stype == "pierce_beam" or role == "Marksman":
            s_range, skill = 9, "pierce"
        else:
            s_range, skill = 5, "burst"
        roster[hid] = (h["name"], hp, reach, dmg, s_range, skill)
    return roster


# (display name, max HP, basic range, damage, special range, special)
ROSTER = _load_brawl_roster()
SPECIAL_COST = 4
GOAL = 24
LIMIT = 48
DRAFT_STEPS = (
    (0, "ban"), (1, "ban"),
    (0, "pick"), (1, "pick"), (1, "pick"),
    (0, "pick"), (0, "pick"), (1, "pick"),
)
DIRECTIONS = ((0, -1), (-1, 0), (0, 1), (1, 0))


def other(side):
    return SIDES[1 - SIDES.index(side)]


def unit_ids(side):
    return tuple(side + seat for seat in SEATS)


def distance(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def field(state):
    return state["grid"]


def zones(state):
    return [(x, y) for y, row in enumerate(field(state)) for x, cell in enumerate(row) if cell == "+"]


def charged_zone(state):
    points = zones(state)
    period = (max(1, state["round"]) - 1) // 5
    return points[seed_for(state["seed"], "relay", period) % len(points)]


def tile(state, pos):
    x, y = pos
    grid = field(state)
    if 0 <= y < len(grid) and 0 <= x < len(grid[y]):
        return grid[y][x]
    return "#"


def visible(state, start, end):
    """Walls block shots including true diagonal corner pinches."""
    x, y = start
    ex, ey = end
    nx, ny = abs(ex - x), abs(ey - y)
    sx, sy = (1 if ex > x else -1), (1 if ey > y else -1)
    ix = iy = 0
    while ix < nx or iy < ny:
        a = (1 + 2 * ix) * ny
        b = (1 + 2 * iy) * nx
        if a == b:
            if tile(state, (x + sx, y)) == "#" and tile(state, (x, y + sy)) == "#":
                return False
            x, y, ix, iy = x + sx, y + sy, ix + 1, iy + 1
        elif a < b:
            x, ix = x + sx, ix + 1
        else:
            y, iy = y + sy, iy + 1
        if tile(state, (x, y)) == "#":
            return False
    return True


def spawn_slots(state, side):
    x = 1 if side == "A" else len(field(state)[0]) - 2
    return [(x, y) for y in (1, 4, 7, 2, 3, 5, 6, 0, 8)]


def living(state):
    return {key: unit for key, unit in state["units"].items() if unit["hp"] > 0}


def make_match(map_id, seed, first=None):
    if map_id not in MAPS:
        raise ValueError("未知地图。")
    first = first or SIDES[seed % 2]
    if first not in SIDES:
        raise ValueError("先手必须是 A 或 B。")
    return {
        "protocol": 1, "map": map_id, "map_name": MAPS[map_id][0],
        "grid": list(MAPS[map_id][1]), "seed": seed, "first": first,
        "revision": 0, "phase": "draft", "round": 0,
        "bans": [], "picks": {s: [] for s in SIDES}, "units": {}, "initial": {},
        "score": dict.fromkeys(SIDES, 0), "kills": dict.fromkeys(SIDES, 0),
        "pending": {}, "draft": [], "turns": [], "winner": None, "reason": None,
    }


def draft_actor(state):
    if state["phase"] != "draft":
        return None, None
    offset, kind = DRAFT_STEPS[len(state["draft"])]
    return state["first"] if offset == 0 else other(state["first"]), kind


def available(state):
    locked = set(state["bans"])
    for team in state["picks"].values():
        locked.update(team)
    return [key for key in ROSTER if key not in locked]


def draft_move(state, side, hero):
    actor, kind = draft_actor(state)
    if side != actor:
        raise ValueError("当前不是这一方教练的回合。")
    if not isinstance(hero, str) or hero not in available(state):
        raise ValueError("英雄不存在，或已被禁用或选走。")
    state["draft"].append({"side": side, "action": kind, "hero": hero})
    (state["bans"] if kind == "ban" else state["picks"][side]).append(hero)
    state["revision"] += 1
    if len(state["draft"]) != len(DRAFT_STEPS):
        return
    for team in SIDES:
        for uid, family, pos in zip(unit_ids(team), state["picks"][team], spawn_slots(state, team)):
            state["units"][uid] = {
                "hero": family, "hp": ROSTER[family][1], "pos": list(pos),
                "ammo": 3, "energy": 0, "return_round": None,
            }
    state["initial"] = {uid: dict(unit) for uid, unit in state["units"].items()}
    state["phase"], state["round"] = "battle", 1


def move_path(state, unit, target, length):
    start = unit["pos"]
    x, y = target
    dx, dy = x - start[0], y - start[1]
    if (dx and dy) or not 1 <= abs(dx) + abs(dy) <= length:
        return []
    step_x = (dx > 0) - (dx < 0)
    step_y = (dy > 0) - (dy < 0)
    path = [(start[0] + i * step_x, start[1] + i * step_y) for i in range(1, abs(dx) + abs(dy) + 1)]
    return path if all(tile(state, p) != "#" for p in path) else []


def target_point(value):
    if not isinstance(value, list) or len(value) != 2 or any(type(n) is not int for n in value):
        raise ValueError("位置格式为 [x,y]，两项都用整数。")
    return tuple(value)


def validate_orders(state, side, supplied):
    if not isinstance(supplied, dict) or any(key not in unit_ids(side) for key in supplied):
        raise ValueError("actions 应为对象，键只能是本方选手编号。")
    active = living(state)
    normalized = {}
    for key, order in supplied.items():
        if key not in active:
            raise ValueError(key + " 正在等复活，不能下指令。")
        if not isinstance(order, dict) or not isinstance(order.get("op"), str):
            raise ValueError(key + " 需要 op 字段。")
        unit = active[key]
        stat = ROSTER[unit["hero"]]
        op, target = order["op"], order.get("target")
        if op == "guard":
            normalized[key] = {"op": op}
            continue
        if op == "move":
            if not move_path(state, unit, target_point(target), 1):
                raise ValueError(key + " 移动需要相邻且可通行的地格。")
        elif op == "shoot":
            if unit["ammo"] < 2:
                raise ValueError(key + " 射击需要两格弹药。")
            if not isinstance(target, str) or target not in active or target[0] == side:
                raise ValueError(key + " 射击目标应为存活敌方编号。")
        elif op == "skill":
            if unit["energy"] < SPECIAL_COST:
                raise ValueError(key + " 技能需要四格能量。")
            special = stat[5]
            if special == "dash":
                if not move_path(state, unit, target_point(target), stat[4]):
                    raise ValueError(key + " 冲刺需要一到两格直线可通行路线。")
            elif special in ("burst", "arc"):
                if tile(state, target_point(target)) == "#":
                    raise ValueError(key + " 技能落点需要可通行地格。")
            elif special in ("heal", "ward", "pierce"):
                target_side = other(side) if special == "pierce" else side
                if not isinstance(target, str) or target not in active or target[0] != target_side:
                    raise ValueError(key + " 技能目标阵营错误，或目标已阵亡。")
            else:
                normalized[key] = {"op": op}
                continue
        else:
            raise ValueError(key + " 的动作只能是 move、shoot、skill、guard。")
        normalized[key] = {"op": op, "target": target}
    for uid in unit_ids(side):
        if uid in active and uid not in normalized:
            normalized[uid] = {"op": "guard"}
    return normalized


def settle_round(state, actions):
    active = living(state)
    occupied = {tuple(u["pos"]) for u in active.values()}
    paths = {}
    events = []
    for uid, item in actions.items():
        unit = active[uid]
        dash = item["op"] == "skill" and ROSTER[unit["hero"]][5] == "dash"
        if dash:
            unit["energy"] -= SPECIAL_COST
        if item["op"] == "move" or dash:
            route = move_path(state, unit, item["target"], 2 if dash else 1)
            if route and not any(p in occupied for p in route):
                paths[uid] = route
            else:
                events.append([uid, "blocked"])
    usage = Counter(p for route in paths.values() for p in route)
    for uid, route in paths.items():
        if all(usage[p] == 1 for p in route):
            active[uid]["pos"] = list(route[-1])
            events.append([uid, "move", active[uid]["pos"][:]])
        else:
            events.append([uid, "blocked"])

    armor, heals, hits = Counter(), Counter(), Counter()
    for uid, item in actions.items():
        unit = active[uid]
        spec = ROSTER[unit["hero"]]
        op, target = item["op"], item.get("target")
        origin = unit["pos"]
        if op == "guard":
            armor[uid] += 1
            unit["ammo"] = min(3, unit["ammo"] + 1)
        elif op == "shoot":
            unit["ammo"] -= 2
            dst = active[target]["pos"]
            if distance(origin, dst) <= spec[2] and visible(state, origin, dst):
                hits[target] += max(1, spec[3] - (tile(state, dst) == ":"))
                events.append([uid, "hit", target])
            else:
                events.append([uid, "miss", target])
        elif op == "skill" and spec[5] != "dash":
            unit["energy"] -= SPECIAL_COST
            skill_range, kind = spec[4:]
            if kind == "shield":
                armor[uid] += 4
                events.append([uid, kind, uid])
                continue
            dst = active[target]["pos"] if isinstance(target, str) else target
            if distance(origin, dst) > skill_range or (kind != "arc" and not visible(state, origin, dst)):
                events.append([uid, "miss", target])
                continue
            events.append([uid, kind, target])
            if kind == "heal":
                heals[target] += 5
            elif kind == "ward":
                armor[target] += 4
            elif kind == "pierce":
                hits[target] += 6
            else:
                for victim, enemy in active.items():
                    if victim[0] != uid[0] and distance(dst, enemy["pos"]) <= 1:
                        hits[victim] += 4 if kind == "arc" else 3
    for uid, unit in active.items():
        maximum = ROSTER[unit["hero"]][1]
        unit["hp"] = max(0, min(maximum, unit["hp"] + heals[uid] - max(0, hits[uid] - armor[uid])))
        if unit["hp"] == 0:
            state["kills"][other(uid[0])] += 1
            unit["return_round"] = state["round"] + 3
            events.append([uid, "ko"])
        else:
            unit["ammo"] = min(3, unit["ammo"] + 1)
            unit["energy"] = min(SPECIAL_COST, unit["energy"] + 1)

    zone_results = []
    charged = charged_zone(state)
    for point in zones(state):
        count = Counter(uid[0] for uid, unit in living(state).items() if distance(unit["pos"], point) <= 1)
        owner = next((side for side in SIDES if count[side] > count[other(side)]), None)
        if owner:
            state["score"][owner] += 1 + (point == charged)
        zone_results.append([*point, owner])
    state["turns"].append({
        "round": state["round"], "actions": actions, "events": events,
        "score": dict(state["score"]), "zones": zone_results,
        "charged_zone": charged,
        "units": {uid: dict(unit) for uid, unit in state["units"].items()},
    })
    state["pending"] = {}
    state["revision"] += 1
    if max(state["score"].values()) >= GOAL or state["round"] >= LIMIT:
        state["phase"] = "finished"
        totals = {s: (state["score"][s], state["kills"][s]) for s in SIDES}
        state["winner"] = None if totals["A"] == totals["B"] else max(totals, key=totals.get)
        state["reason"] = "points" if totals["A"][0] != totals["B"][0] else "knockouts" if state["winner"] else "draw"
        return
    state["round"] += 1
    occupied = {tuple(u["pos"]) for u in living(state).values()}
    for uid, unit in state["units"].items():
        if unit["return_round"] is None or state["round"] < unit["return_round"]:
            continue
        spawns = spawn_slots(state, uid[0])
        seat = int(uid[1])
        order = [spawns[seat], *spawns[:seat], *spawns[seat + 1:]]
        pos = next((p for p in order if p not in occupied and tile(state, p) != "#"), None)
        if pos is not None:
            occupied.add(pos)
            unit.update(hp=ROSTER[unit["hero"]][1], pos=list(pos), ammo=2, energy=0, return_round=None)


def submit(state, side, packet):
    if side not in SIDES or not isinstance(packet, dict):
        raise ValueError("需要 A/B 阵营及 JSON 对象。")
    if type(packet.get("revision")) is not int or packet["revision"] != state["revision"]:
        raise ValueError("局面版本已变化，请重新读取 state。")
    if state["phase"] == "draft":
        draft_move(state, side, packet.get("hero"))
        return
    if state["phase"] != "battle":
        raise ValueError("比赛已结束。")
    if side in state["pending"]:
        raise ValueError("本方已提交，等待对手。")
    state["pending"][side] = validate_orders(state, side, packet.get("actions"))
    if len(state["pending"]) == 2:
        settle_round(state, state["pending"]["A"] | state["pending"]["B"])


def finish_summary(state):
    return {
        "map": state["map"], "seed": state["seed"], "first": state["first"],
        "winner": state["winner"], "reason": state["reason"], "rounds": state["round"],
        "score": state["score"], "kills": state["kills"],
        "league_points": {s: 3 if state["winner"] == s else 0 for s in SIDES},
        "draft": state["draft"],
    }


def observation(state, side):
    actor, action = draft_actor(state)
    can_submit = actor == side if actor else state["phase"] == "battle" and side not in state["pending"]
    request = "coach" if state["phase"] == "draft" else "player" if state["phase"] == "battle" else None
    public = {
        "protocol": state["protocol"], "map": state["map"], "grid": field(state),
        "revision": state["revision"], "phase": state["phase"], "round": state["round"],
        "you": side, "first": state["first"], "goal": GOAL, "round_limit": LIMIT,
        "charged_zone": charged_zone(state) if request == "player" else None,
        "score": state["score"], "kills": state["kills"], "units": state["units"],
        "picks": state["picks"], "bans": state["bans"], "draft": state["draft"],
        "available": available(state) if request == "coach" else [],
        "coach_turn": actor, "draft_action": action, "role": request, "can_submit": can_submit,
        "own_order_received": side in state["pending"],
        "last_round": state["turns"][-1] if state["turns"] else None,
    }
    if state["phase"] == "finished":
        public["result"] = finish_summary(state)
    return public


def seed_for(seed, label, index):
    raw = f"{seed}:{label}:{index}".encode("utf-8")
    return int.from_bytes(hashlib.blake2b(raw, digest_size=6).digest(), "big")
