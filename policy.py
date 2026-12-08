"""A deliberately simple baseline and the policy format accepted by the runner."""
import json
import math
import random
from collections import deque
from functools import lru_cache
from pathlib import Path

import engine as e


WEIGHTS = {
    "zone": 2.2, "attack": 1.7, "risk": .8, "heal": 1.3,
    "spacing": .55, "pressure": .25, "patience": .6,
}
DRAFT_BASE = {hid: .5 for hid in e.ROSTER}
STYLES = {
    "balanced": {},
    "pressure": {"attack": 2.3, "pressure": .45, "risk": .5, "zone": 1.8},
    "control": {"zone": 3.0, "patience": .9, "spacing": .85, "attack": 1.4},
}


def baseline(style="balanced"):
    return {"protocol": 1, "pilot": WEIGHTS | STYLES[style], "coach": dict(DRAFT_BASE)}


def load(path):
    if path is None:
        return baseline()
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict) or type(value.get("protocol")) is not int or value["protocol"] != 1:
        raise ValueError("策略需要 protocol: 1。")
    policy = baseline()
    for key, bounds in (("pilot", (0, 8)), ("coach", (-10, 10))):
        weights = value.get(key, {})
        if not isinstance(weights, dict) or set(weights) - set(policy[key]):
            raise ValueError(f"{key} 字段包含未知的参数。")
        for name, weight in weights.items():
            if type(weight) not in (float, int) or not bounds[0] <= weight <= bounds[1] or not math.isfinite(weight):
                raise ValueError(f"{key}.{name} 必须是 {bounds[0]} 到 {bounds[1]} 的有限数字。")
        policy[key].update(weights)
    return policy


def mutate(policy, rng):
    new = {key: value.copy() if isinstance(value, dict) else value for key, value in policy.items()}
    group, bounds = rng.choice([("pilot", (0, 8)), ("coach", (-10, 10))])
    fields = new[group]
    for name in rng.sample(list(fields), rng.randint(1, 3)):
        fields[name] = round(max(bounds[0], min(bounds[1], fields[name]+rng.gauss(0, .5))), 4)
    return new


def coach(state, side, policy):
    heroes = e.available(state)
    team = state["picks"][side]
    opponent = state["picks"][e.other(side)]
    weights = policy["coach"]
    is_ban = e.draft_actor(state)[1] == "ban"
    wall_count = sum(row.count("#") for row in e.field(state))

    def score(hero):
        hp, reach, damage, _, skill = e.ROSTER[hero][1:]
        score = weights[hero] + .10 * hp + .16 * reach + .18 * damage
        score += (.65 if skill == "arc" else -.22 if skill == "pierce" else 0) * (wall_count/14)
        if is_ban:
            return score
        covered = [e.ROSTER[x][5] for x in team]
        score -= .7 * covered.count(skill)
        if not any(e.ROSTER[x][1]>=11 for x in team) and hp>=11:
            score += .55
        if opponent and sum(e.ROSTER[x][1]>=11 for x in opponent)>=2:
            score += .45 if damage>=4 or skill=="pierce" else 0
        return score

    return max(heroes, key=score)


@lru_cache(maxsize=None)
def routes(map_id, goal):
    grid = e.MAPS[map_id][1]
    result = {goal: 0}
    queue = deque([goal])
    while queue:
        x,y=queue.popleft()
        for dx,dy in e.DIRECTIONS:
            p=(x+dx,y+dy)
            if (p not in result and 0<=p[1]<len(grid) and 0<=p[0]<len(grid[p[1]])
                    and grid[p[1]][p[0]]!="#"):
                result[p]=result[x,y]+1
                queue.append(p)
    return result


def suggested_orders(state, side, policy):
    weights = policy["pilot"]
    units = e.living(state)
    allies = [(uid,u) for uid,u in units.items() if uid[0]==side]
    enemies = [(uid,u) for uid,u in units.items() if uid[0]!=side]
    taken = {tuple(u["pos"]) for u in units.values()}
    claimed = set()
    points = e.zones(state)
    charged = e.charged_zone(state)
    orders = {}
    for uid, unit in allies:
        current = tuple(unit["pos"])
        name,hp,reach,damage,radius,skill = e.ROSTER[unit["hero"]]
        goal = points[int(uid[1])]
        distance_map = routes(state["map"], goal)
        charged_map = routes(state["map"], charged)
        charge_factor = .42 if charged!=goal else 0
        going = lambda p: max(0,distance_map.get(p,99)-1) + charge_factor*max(0,charged_map.get(p,99)-1)
        choices = [(weights["patience"]*(3-unit["ammo"])*.9, {"op":"guard"}, ())]
        danger_at = {}
        for dx, dy in e.DIRECTIONS:
            for length in (1,2) if skill=="dash" and unit["energy"]==e.SPECIAL_COST else (1,):
                target = (current[0]+dx*length,current[1]+dy*length)
                blocked = e.move_path(state,unit,target,length)
                if not blocked or any(p in taken or p in claimed for p in blocked):
                    continue
                progress = (going(current)-going(target))*weights["zone"]
                tactical = []
                for pos in (current,target):
                    if pos not in danger_at:
                        incoming, outgoing = 0, 0
                        for _,enemy in enemies:
                            distal = e.distance(pos,enemy["pos"])
                            if distal <= max(reach,e.ROSTER[enemy["hero"]][2]) and e.visible(state,pos,enemy["pos"]):
                                incoming += (distal<=e.ROSTER[enemy["hero"]][2] and enemy["ammo"]>=2)
                                outgoing += (distal<=reach)
                        danger_at[pos]=(incoming,outgoing)
                    tactical.append(danger_at[pos])
                (before_risk,before_shot),(after_risk,after_shot)=tactical
                score = progress + (before_risk-after_risk)*weights["risk"] * (1+(hp-unit["hp"])/hp)
                score += (after_shot-before_shot)*weights["pressure"]
                score += .2*weights["spacing"]*((e.tile(state,target)==":")-(e.tile(state,current)==":"))
                score += weights["spacing"]*(sum(e.distance(current,a["pos"])<=1 for key,a in allies if key!=uid)
                                              -sum(e.distance(target,a["pos"])<=1 for key,a in allies if key!=uid))
                score -= .6 if length==2 else 0
                choices.append((score,{"op":"move" if length==1 else "skill","target":list(target)},blocked))
        for enemy_id, enemy in enemies:
            length=e.distance(current,enemy["pos"])
            sight=e.visible(state,current,enemy["pos"]) if length<=max(reach,radius) else False
            if unit["ammo"]>=2 and length<=reach and sight:
                net=damage-(e.tile(state,enemy["pos"])==":")
                value=weights["attack"]*(net/2.0 + (1.3 if enemy["hp"]<=net else 0))
                choices.append((value,{"op":"shoot","target":enemy_id},()))
            if unit["energy"] < e.SPECIAL_COST or length>radius:
                continue
            if skill=="pierce" and sight:
                choices.append((weights["attack"]*(3.0+(enemy["hp"]<=6)),{"op":"skill","target":enemy_id},()))
            if skill in ("arc","burst") and (skill=="arc" or sight):
                count=sum(e.distance(enemy["pos"],u["pos"])<=1 for _,u in enemies)
                choices.append((weights["attack"]*(1.8*count+(skill=="arc")*.35),
                                {"op":"skill","target":enemy["pos"][:]},()))
        if unit["energy"]==e.SPECIAL_COST:
            if skill in ("heal","ward"):
                for target, ally in allies:
                    gap = e.ROSTER[ally["hero"]][1]-ally["hp"]
                    if e.distance(current,ally["pos"])>radius or not e.visible(state,current,ally["pos"]):
                        continue
                    exposed = sum(e.distance(ally["pos"],enemy["pos"])<=e.ROSTER[enemy["hero"]][2]
                                  and e.visible(state,ally["pos"],enemy["pos"]) for _,enemy in enemies)
                    reward = min(5,gap)*.85 if skill=="heal" else min(exposed,2)*(1.1+gap*.2)
                    choices.append((reward*weights["heal"],{"op":"skill","target":target},()))
            if skill=="shield":
                exposure=sum(e.distance(current,enemy["pos"])<=e.ROSTER[enemy["hero"]][2]
                             and e.visible(state,current,enemy["pos"]) for _,enemy in enemies)
                if exposure:
                    choices.append((weights["risk"]*(1.1+exposure*.85),{"op":"skill"},()))
        _, orders[uid], path = max(choices, key=lambda item:item[0])
        claimed.update(path)
    return orders


def decision(state, side, policy):
    """Return the same protocol packet a remote coach/player can submit."""
    if not e.observation(state,side)["can_submit"]:
        raise ValueError("当前不能为该阵营提交。")
    packet={"revision":state["revision"]}
    if state["phase"]=="draft":
        packet["hero"]=coach(state,side,policy)
    else:
        packet["actions"]=suggested_orders(state,side,policy)
    return packet


def run_match(map_id, seed, players, first=None):
    state=e.make_match(map_id,seed,first)
    while state["phase"]=="draft":
        side,_=e.draft_actor(state)
        e.submit(state,side,decision(state,side,players[side]))
    while state["phase"]=="battle":
        for side in e.SIDES:
            e.submit(state,side,decision(state,side,players[side]))
    return state
