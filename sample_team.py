"""Custom AI Team template for Brawl AI Arena v4.

Any competing AI can create its own `<team_dir>/team.py` implementing:
  - draft(obs) -> hero_id   (real-time dynamic BP coach)
  - act(obs)   -> actions   (0.4s real-time player micro: dodging, pathing, aiming, scouting)

Usage:
  python3 arena2d.py bo7 --a TeamA/team.py --b TeamB/team.py --seed 951782 --out finals
  python3 arena2d.py bp  --policy TeamA/team.py --map bridge-too-far --interactive
"""
import math
import sim2d as e


def draft(obs):
    """Dynamic BP coach: choose the best ban or pick from obs['available'].

    Available fields in obs:
      obs['map'], obs['mode'], obs['geometry'] (walls/water/cover/spawns),
      obs['you'], obs['draft_action'] ('ban' or 'pick'),
      obs['bans'], obs['picks'] ({'A': [...], 'B': [...]}), obs['available'].
    """
    side = obs["you"]
    enemy_side = "B" if side == "A" else "A"
    ours = obs["picks"][side]
    enemy = obs["picks"][enemy_side]
    info = e.MAPS[obs["map"]]
    wall_d, grass_d, water_d = info["density"]
    is_ban = obs["draft_action"] == "ban"

    def score(hid):
        h = e.ROSTER[hid]
        hp, spd, rng, dmg, _, itv = e.roster_stats(hid)
        mechs = e.hero_mechs(hid)
        val = info["effect"].get(hid, 0) / 30.0
        val += (dmg / max(0.35, itv)) * 0.00022 + rng * 0.22 + (spd - 2.3) * 1.1
        if water_d >= 0.08:
            # Open water maps (e.g. Bridge Too Far): strongly reward water_walk & long range, penalize short melee tanks!
            if "water_walk" in mechs:
                val += 2.2
            if rng < 5.0:
                val -= 2.5
        if wall_d >= 0.14 and ("over_wall" in mechs or hid in e.WALL_BREAKERS):
            val += 1.2
        if not is_ban:
            # Dynamic counter-pick against enemy picks
            for eg in enemy:
                ehp, espd, erng, *_ = e.roster_stats(eg)
                if ehp >= 9500 and (dmg / max(0.35, itv) >= 2500 or rng >= 8.5):
                    val += 0.65
                if erng >= 8.5 and (spd >= 2.75 or "over_wall" in mechs or hid in e.STEALTH_HEROES):
                    val += 0.55
            # Avoid duplicate roles
            val -= 0.75 * sum(e.ROSTER[g]["role"] == h["role"] for g in ours)
        return val

    return max(obs["available"], key=score)


def _dodge_bullet(pos, side, bullets):
    px, py = pos
    for b in bullets:
        if b[2] == side or len(b) < 7:
            continue
        bx, by, _, vx, vy, spd, left = b
        dx, dy = px - bx, py - by
        along = dx * vx + dy * vy
        if -0.2 <= along <= left + 0.5:
            perp = dx * (-vy) + dy * vx
            if abs(perp) <= e.RADIUS + 0.65 and along / max(1.0, spd) <= 1.2:
                sign = 1.0 if perp >= 0 else -1.0
                return [
                    max(e.RADIUS, min(e.WIDTH - e.RADIUS, px + sign * (-vy) * 1.3)),
                    max(e.RADIUS, min(e.HEIGHT - e.RADIUS, py + sign * vx * 1.3)),
                ]
    return None


def act(obs):
    """Real-time player micro called every 0.4s (with strict fog-of-war in obs['field'])."""
    side = obs["you"]
    field = obs["field"]
    units = field["units"]
    bullets = field["bullets"]
    mode = obs["mode"]
    enemies = [(uid, u) for uid, u in units.items() if uid[0] != side and u["hp"] > 0]
    actions = {}
    for uid, u in units.items():
        if uid[0] != side or u["hp"] <= 0:
            continue
        pos = u["pos"]
        hero = u["hero"]
        _, _, reach, _, p_spd, _ = e.roster_stats(hero)
        dest = _dodge_bullet(pos, side, bullets)
        if dest is None:
            if mode == "gemGrab":
                ground = field.get("gems", {}).get("ground") or []
                dest = ground[0][:2] if ground else [e.WIDTH / 2, e.HEIGHT / 2]
            elif mode == "heist":
                dest = field["safes"]["B" if side == "A" else "A"]["pos"]
            elif mode == "brawlBall5V5":
                ball = field["ball"]
                dest = e.football_target(obs, side) if ball["carrier"] == uid else ball["pos"]
            elif mode == "brawlBall":
                ball = field["ball"]
                dest = ([e.WIDTH - 1.0, e.HEIGHT / 2] if side == "A" else [1.0, e.HEIGHT / 2]) if ball["carrier"] == uid else ball["pos"]
            elif mode == "hotZone" and obs["geometry"]["sites"]:
                dest = list(obs["geometry"]["sites"][int(uid[1]) % len(obs["geometry"]["sites"])])
            else:
                seat = int(uid[1])
                y = e.HEIGHT * (seat + .5) / 5 if obs.get("team_size") == 5 else 5.0 + 5.5 * seat
                dest = [e.WIDTH / 2 + (-2.0 if side == "A" else 2.0), y]
        if enemies:
            tid, rival = min(enemies, key=lambda pair: e.distance(pos, pair[1]["pos"]))
            dist = e.distance(pos, rival["pos"])
            vx, vy = rival.get("vel", (0.0, 0.0))
            t_fly = min(0.75, dist / max(4.0, p_spd))
            aim = [
                round(max(0.2, min(e.WIDTH - 0.2, rival["pos"][0] + vx * t_fly)), 3),
                round(max(0.2, min(e.HEIGHT - 0.2, rival["pos"][1] + vy * t_fly)), 3),
            ]
            actions[uid] = {"move_to": [round(dest[0], 3), round(dest[1], 3)], "aim_at": aim, "fire": dist <= reach * 1.05}
        elif mode == "heist":
            esafe = field["safes"]["B" if side == "A" else "A"]["pos"]
            actions[uid] = {"move_to": [round(dest[0], 3), round(dest[1], 3)], "aim_at": esafe, "fire": e.distance(pos, esafe) <= reach * 1.05}
        else:
            actions[uid] = {"move_to": [round(dest[0], 3), round(dest[1], 3)], "fire": False}
    return actions
