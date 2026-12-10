"""Authentic 111-hero mechanics, Star Powers (222), Gadgets (222), Hypercharges (111),
Exclusive Gears (16), and Buffies (33) for sim2d.py.

Zero third-party dependencies.
"""
import math
import random


def sp_idx(u):
    return int(u.get("star_power_idx", 0))


def gd_idx(u):
    return int(u.get("gadget_idx", 0))


def sp_name(sim, u):
    sps = sim.ROSTER[u["hero"]].get("star_powers", ())
    if not sps:
        return ""
    return sps[sp_idx(u) % len(sps)].get("name", "")


def gd_name(sim, u):
    gs = sim.ROSTER[u["hero"]].get("gadgets", ())
    if not gs:
        return ""
    return gs[gd_idx(u) % len(gs)].get("name", "")


def has_sp(sim, u, name):
    return sp_name(sim, u).lower() == name.lower()


def has_gear(u, gear):
    return gear in u.get("gears", ())


def active_buffie(sim, u):
    if not sim.hero_has_buffy(u["hero"]):
        return None
    return u.get("buffie", sim.ROSTER[u["hero"]].get("default_buffie", "hyper"))


def clamp_pos(sim, pos):
    return [
        round(max(sim.RADIUS, min(sim.WIDTH - sim.RADIUS, pos[0])), 3),
        round(max(sim.RADIUS, min(sim.HEIGHT - sim.RADIUS, pos[1])), 3),
    ]


def near_wall(sim, state, pos, dist=2.0):
    px, py = pos
    walls = state["geometry"]["walls"] + state["geometry"].get("indestructible_walls", [])
    for x, y, w, h in walls:
        nx = max(x, min(px, x + w))
        ny = max(y, min(py, y + h))
        if math.hypot(px - nx, py - ny) <= dist:
            return True
    return False


def in_water(state, pos):
    px, py = pos
    return any(x <= px <= x + w and y <= py <= y + h for x, y, w, h in state["geometry"].get("water", ()))


def apply_heal(sim, owner, target, amount, tick=0):
    """Apply healing respecting anti-heal debuffs (Crow poison -40%, Byron Malaise -75%, Wendy anti-heal)."""
    if amount <= 0 or target["hp"] <= 0:
        return 0
    mult = 1.0
    if target.get("malaise_until", 0) > tick:
        mult *= 0.25
    if target.get("antiheal_until", 0) > tick:
        mult *= 0.25
    if target.get("crow_poison_until", 0) > tick:
        mult *= 0.60
    eff = round(amount * mult)
    if eff <= 0:
        return 0
    cap = unit_max_hp(sim, target)
    restored = min(eff, max(0, cap - target["hp"]))
    target["hp"] += restored
    rates = {"doug": 12.6 / 1200, "berry": 6.175 / 660, "glowy": 1.35 / 900}
    if owner and owner["hero"] in rates and restored > 0:
        sim.add_charge(owner, restored * rates[owner["hero"]])
    if owner and owner["hero"] == "starrnova" and sp_idx(owner) == 1 and restored > 0:
        sim.add_charge(owner, restored * 0.02)
    return restored


def unit_max_hp(sim, u):
    hero = u["hero"]
    base = sim.ROSTER[hero]["stats"]["health"]
    if hero == "frank" and sp_idx(u) == 1:  # Sponge
        base += 1360
    if hero == "bonnie" and u.get("bonnie_form") == "human":
        base = round(base * 0.60)
    if hero == "meg" and u.get("meg_form") == "human":
        base = 4600
    base += u.get("bonus_max_hp", 0)
    return base


def unit_max_ammo(sim, hero, u=None):
    if u is not None:
        if hero == "brock" and sp_idx(u) == 1:  # Rocket No. 4
            return 4
        if hero == "bonnie" and u.get("bonnie_form") == "human":
            return 3
    if hero in sim.ROSTER and "ammo_max" in sim.ROSTER[hero]:
        return sim.ROSTER[hero]["ammo_max"]
    if hero == "max":
        return 4
    if hero in sim.SINGLE_AMMO_HEROES:
        return 1
    if hero in sim.DOUBLE_AMMO_HEROES:
        return 2
    return 3


def unit_reload_mult(sim, state, uid, u, tick):
    """Authentic per-hero Star Power, Gear, Hypercharge & debuff reload time multiplier (<1 = faster)."""
    hero = u["hero"]
    mult = 1.0
    sidx = sp_idx(u)
    if has_gear(u, "reload_speed"):
        mult *= 0.85
    if hero == "tick" and sidx == 1:  # Automa-Tick Reload (-9%)
        mult *= 0.91
    elif hero == "bull" and sidx == 0 and u["hp"] < unit_max_hp(sim, u) * 0.60:  # Berserker
        mult *= 0.50
    elif hero == "darryl" and sidx == 1 and u.get("rolling_reload_until", 0) > tick:
        mult *= 0.50
    elif hero == "max" and sidx == 1 and any(abs(v) > 0.01 for v in u.get("vel", (0, 0))):  # Run N Gun
        mult *= 0.85
    elif hero == "berry" and sidx == 0:  # Floor is Fine (standing on own ice cream)
        if any(z.get("owner") == uid and z["kind"] == "heal_damage" and sim.distance(u["pos"], z["pos"]) <= z["r"]
               for z in state.get("zones", ())):
            mult *= 0.667
    elif hero == "alli" and sidx == 1 and tick < u.get("enraged_until", 0):  # You Better Run
        mult *= 0.80
    elif hero == "ash" and sidx == 1:  # Mad as Heck (up to 40% faster by rage)
        mult *= max(0.60, 1.0 - 0.40 * (u.get("rage", 0) / 100.0))
    elif hero == "edgar" and u.get("outburst_until", 0) > tick:  # Edgar HC Outburst
        mult *= 0.67
    elif hero == "starrnova" and u.get("nova_hc_until", 0) > tick:
        mult *= 0.25
    elif hero == "cordelius" and sim.in_realm(u, tick):
        mult *= 0.80
    elif hero == "bonnie" and u.get("sugar_rush_until", 0) > tick:
        mult *= 0.77
    # Meeple Rule Bending ally reload buff inside Meeple super zone
    if any(z["kind"] == "meeple_zone" and z["side"] == uid[0] and z.get("rule_bending")
           and sim.distance(u["pos"], z["pos"]) <= z["r"] for z in state.get("zones", ())):
        mult *= 0.833
    # Chester Candy Beans reload buff
    if u.get("candy_buff") == "reload" and u.get("candy_until", 0) > tick:
        mult *= 0.40
    # Enemy reload slow debuffs (Willow Love is Blind / Finx Hieroglyph Halt)
    if u.get("reload_slow_until", 0) > tick:
        mult *= 1.35
    return mult


def unit_speed_mult(sim, state, uid, u, alive, tick):
    """Authentic per-hero Star Power, Gadget, Form & Buffie movement speed multiplier."""
    hero = u["hero"]
    sidx = sp_idx(u)
    mult = 1.0
    if hero == "colt" and sidx == 0:  # Slick Boots
        mult *= 1.13
    elif hero == "bibi" and sidx == 0 and u.get("homerun_ready"):  # Home Run
        mult *= 1.12
    elif hero == "rico" and sidx == 1 and u["hp"] < unit_max_hp(sim, u) * 0.40:  # Robo Retreat
        mult *= 1.25
    elif hero == "leon" and sidx == 0 and u.get("stealth_until", 0) > tick:  # Smoke Trails
        mult *= 1.30
    elif hero == "melodie" and sidx == 0:  # Fast Beats (+6% per orbiting note)
        notes = len(u.get("orbit_notes", ()))
        if notes:
            mult *= 1.0 + 0.06 * notes
    elif hero == "8bit" and sidx == 1:  # Plugged in (near Damage Booster)
        if any(sm["kind"] == "booster" and sm["owner"] == uid and sm["hp"] > 0
               and sim.distance(u["pos"], sm["pos"]) <= 5.5 for sm in state.get("summons", ())):
            mult *= 1.25
    elif hero == "lily" and sidx == 1:  # Vigilance (enemy in charge radius)
        if any(eid[0] != uid[0] and sim.in_realm(e, tick) == sim.in_realm(u, tick)
               and sim.distance(u["pos"], e["pos"]) <= 6.0 for eid, e in alive.items()):
            mult *= 1.15
    elif hero == "angelo" and sidx == 1 and in_water(state, u["pos"]):  # Flow
        mult *= 1.25
    elif hero == "grom" and sidx == 0 and u.get("super", 0) >= 100:  # Foot Patrol
        mult *= 1.15
    elif hero == "ollie" and sidx == 0 and near_wall(sim, state, u["pos"], 2.2):  # Kick, Push
        mult *= 1.20
    elif hero == "jaeyong" and sidx == 0:  # The Crowd Goes Mild (+15% per nearby teammate)
        cnt = sum(1 for oid, o in alive.items() if oid[0] == uid[0] and oid != uid
                  and sim.distance(u["pos"], o["pos"]) <= 4.5)
        if cnt:
            mult *= 1.0 + 0.15 * cnt
    elif hero == "hank" and sidx == 0 and u.get("pending_shot") is not None:  # It's Gonna Blow
        mult *= 1.10
    elif hero == "ash":
        rage = u.get("rage", 0)
        if rage > 0:
            mult *= 1.0 + 0.20 * (rage / 100.0)
    elif hero == "trunk":
        if any(z["kind"] == "ants" and z["side"] == uid[0] and sim.distance(u["pos"], z["pos"]) <= z["r"]
               for z in state.get("zones", ())):
            mult *= 1.20
    elif hero == "starrnova" and u.get("nova_form_until", 0) > tick:
        mult *= 1.25
    elif hero == "draco" and u.get("draco_until", 0) > tick:
        mult *= 1.20
    elif hero == "carl" and u.get("carl_spin_until", 0) > tick:
        mult *= 1.80
    elif hero == "shade" and u.get("shade_ghost_until", 0) > tick:
        mult *= 1.30
    elif hero == "janet" and u.get("fly_until", 0) > tick:
        mult *= 1.60
    elif hero == "bonnie" and u.get("bonnie_form") == "human":
        mult *= 1.25
    elif hero == "bonnie" and u.get("sugar_rush_until", 0) > tick:
        mult *= 1.30
    elif hero == "gigi" and u.get("gigi_spin_until", 0) > tick:
        mult *= 1.35
    elif hero == "moe" and u.get("moe_driller_until", 0) > tick:
        mult *= 1.25 if sidx == 1 else 1.12
    # Temporary speed buffs (Stu Speed Zone, Jae-yong trail, Sandy HC Swift Winds, Candy Beans, etc.)
    if any(z["kind"] in ("speed", "jaeyong_speed") and z["side"] == uid[0] and sim.distance(u["pos"], z["pos"]) <= z["r"]
           for z in state.get("zones", ())):
        mult *= 1.20
    if any(z["kind"] == "stealth" and z.get("swift_winds") and z["side"] == uid[0]
           and sim.distance(u["pos"], z["pos"]) <= z["r"] for z in state.get("zones", ())):
        mult *= 1.20
    if u.get("candy_buff") == "speed" and u.get("candy_until", 0) > tick:
        mult *= 1.25
    if u.get("hex_until", 0) > tick and u.get("hex_obsession"):
        mult *= 1.33
    return mult


def unit_bush_reveal_radius(sim, u):
    base = sim.BUSH_REVEAL_DIST
    if u["hero"] == "bo" and sp_idx(u) == 0:  # Circling Eagle (+150% -> 5.0 tiles)
        return base * 2.5
    if u["hero"] == "janet" and sp_idx(u) == 0 and u.get("fly_until", 0) > 0:
        return 6.0
    return base


def unit_super_charge_mult(sim, state, uid, u, tick):
    mult = 1.0
    if has_gear(u, "super_charge"):
        mult *= 1.10
    if u.get("charge_boost_until", 0) > tick:
        mult *= u.get("charge_boost_mult", 1.30)
    if u["hero"] == "edgar" and u.get("outburst_until", 0) > tick:
        mult *= 1.25
    # Bo Super Totem (+50% super charge rate)
    if any(sm["kind"] == "totem" and sm["side"] == uid[0] and sm["hp"] > 0
           and sim.distance(u["pos"], sm["pos"]) <= 3.5 for sm in state.get("summons", ())):
        mult *= 1.50
    return mult


def unit_damage_taken_mod(sim, state, uid, u, damage, tick, alive=None, hits=None):
    """Apply authentic Star Power / Gadget / Super shields & damage reductions (before HC shield)."""
    hero = u["hero"]
    sidx = sp_idx(u)
    if u.get("invuln_until", 0) > tick or u.get("dive_until", 0) > tick or u.get("time_freeze_until", 0) > tick:
        return 0
    # Trunk Worker Ants: heal from first damage source for 2s
    if u.get("worker_ants_until", 0) > tick:
        u["worker_ants_until"] = 0
        apply_heal(sim, u, u, damage, tick)
        return 0
    # Surge Power Shield: absorb 50% of next hit & reload 1 ammo
    if u.get("power_shield_until", 0) > tick:
        u["power_shield_until"] = 0
        u["ammo"] = min(unit_max_ammo(sim, hero, u), u["ammo"] + 1)
        damage = round(damage * 0.50)
    # Nani Return to Sender: reflect 80% of first hit
    if u.get("return_sender_until", 0) > tick:
        u["return_sender_until"] = 0
        refl = round(damage * 0.80)
        damage = round(damage * 0.20)
        if alive and hits is not None:
            enemies = [(sim.distance(u["pos"], e["pos"]), eid) for eid, e in alive.items() if eid[0] != uid[0]]
            if enemies:
                _, eid = min(enemies)
                hits[eid] = hits.get(eid, 0) + refl
    # Percentage reductions
    if hero == "rosa" and u.get("rosa_shield_until", 0) > tick:
        damage = round(damage * 0.30)  # 70% authentic Rosa Super shield
    elif hero == "bull" and u.get("jaws_steel_until", 0) > tick:
        damage = round(damage * 0.20)  # 80% HC Jaws of Steel
    elif hero == "draco" and u.get("draco_until", 0) > tick:
        damage = round(damage * 0.75)
    elif hero == "bolt" and u.get("bolt_overdrive_until", 0) > tick:
        damage = round(damage * 0.70)
    elif u.get("last_hurrah_until", 0) > tick:
        damage = round(damage * 0.50)
    # Star Power DRs
    if hero == "bull" and sidx == 1 and u["hp"] < unit_max_hp(sim, u) * 0.30:  # Tough Guy
        damage = round(damage * 0.70)
    elif hero == "bibi" and sidx == 1 and u.get("homerun_ready"):  # Batting Stance
        damage = round(damage * 0.80)
    elif hero == "jacky" and sidx == 1:  # Hardy Hard Hat (authentic 20% dmg reduction)
        damage = round(damage * 0.80)
    elif hero == "carl" and sidx == 1 and u.get("carl_spin_until", 0) > tick:  # Protective Pirouette
        damage = round(damage * 0.65)
    elif hero == "colette" and sidx == 1:  # Mass Tax
        if u.get("colette_return") is not None:
            damage = round(damage * 0.40)
        elif u.get("mass_tax_until", 0) > tick:
            damage = round(damage * 0.70)
    elif hero == "shade" and sidx == 1 and u.get("shade_ghost_until", 0) > tick:  # Hardened Hoodie
        damage = round(damage * 0.80)
    elif hero == "nani" and sidx == 1 and u.get("peep_until", 0) > tick:  # Tempered Steel
        damage = round(damage * 0.20)
    elif hero == "bea" and sidx == 1 and u.get("bea_charged"):  # Honeycomb
        damage = round(damage * 0.70)
    elif hero == "sprout" and sidx == 1 and sim.inside_cover(state, u["pos"]):  # Photosynthesis
        damage = round(damage * 0.70)
    elif hero == "hank" and sidx == 1 and near_wall(sim, state, u["pos"], 2.0):  # Take Cover!
        damage = round(damage * 0.80)
    elif hero == "rt" and sidx == 1 and u.get("split_origin") is not None:  # Recording
        damage = round(damage * 0.75)
    elif hero == "darryl" and sidx == 0 and u.get("steel_hoops_until", 0) > tick:  # Steel Hoops
        damage = round(damage * 0.75)
    elif hero == "buster" and sidx == 1 and u.get("buster_shield_until", 0) > tick:  # Kevlar Vest
        damage = round(damage * 0.90)
    elif hero == "belle" and sidx == 0 and u.get("belle_shield_until", 0) > tick:  # Positive Feedback
        damage = round(damage * 0.80)
    elif hero == "meg" and sidx == 0 and u.get("meg_shield_until", 0) > tick:  # Force Field
        damage = round(damage * 0.70)
    elif hero == "gray" and sidx == 0 and u["hp"] >= unit_max_hp(sim, u):  # Fake Injury
        damage = round(damage * 0.50)
    elif hero == "kenji" and sidx == 1 and tick - u.get("last_dmg_tick", -100) >= 25:  # Nigiri Nemesis
        damage = round(damage * 0.40)
    elif hero == "fang" and sidx == 1 and tick >= u.get("divine_soles_cd", 0):  # Divine Soles
        u["divine_soles_cd"] = tick + 15
        red = min(960, round(damage * 0.90))
        damage = max(0, damage - red)
    elif hero == "hank" and u.get("barricade_until", 0) > tick:
        damage = round(damage * 0.60)
    elif hero == "juju" and u.get("juju_earth_until", 0) > tick:
        damage = round(damage * 0.50)
    # Fear / Expose / Vulnerability marks
    if u.get("fear_amp_until", 0) > tick:
        damage = round(damage * 1.25)
    if u.get("expose_until", 0) > tick:
        damage = round(damage * 1.35)
    # Larry & Lawrie Protocol: Protect (transfer 30% to Lawrie)
    if hero == "larrylawrie" and sidx == 0:
        lawrie = next((sm for sm in state.get("summons", ()) if sm.get("owner") == uid and sm["kind"] == "lawrie"
                       and sm["hp"] > 0 and sim.distance(u["pos"], sm["pos"]) <= 12.0), None)
        if lawrie:
            xfer = round(damage * 0.30)
            lawrie["hp"] = max(0, lawrie["hp"] - xfer)
            damage -= xfer
    # Wendy Shield Generator (absorbs 50% or 90% with HC of ally damage)
    gen = next((sm for sm in state.get("summons", ()) if sm["kind"] == "shield_gen" and sm["side"] == uid[0]
                and sm["hp"] > 0 and sim.distance(u["pos"], sm["pos"]) <= 4.0), None)
    if gen and damage > 0:
        ratio = 0.90 if gen.get("hyper") else 0.50
        absorbed = min(gen["hp"], round(damage * ratio))
        gen["hp"] -= absorbed
        damage -= absorbed
    # Jacky Counter Crush (returns 30% dmg in 3.3 tiles)
    if hero == "jacky" and sidx == 0 and damage > 0 and alive and hits is not None:
        ret = round(damage * 0.30)
        for eid, enemy in alive.items():
            if eid[0] != uid[0] and sim.distance(u["pos"], enemy["pos"]) <= 3.33:
                hits[eid] = hits.get(eid, 0) + ret
    # Decaying flat shield (Edgar Hardcore, Gus Spooky, Ollie Renegade, Poco HC, Pam HC, Bolt Oil Change, Crow Instapoison, Pierce)
    if u.get("decay_shield", 0) > 0 and damage > 0:
        ab = min(u["decay_shield"], damage)
        u["decay_shield"] -= ab
        damage -= ab
    # Ash Rage gain on taking damage
    if hero == "ash" and damage > 0:
        u["rage"] = min(100.0, u.get("rage", 0.0) + min(45.0, damage / max(1, unit_max_hp(sim, u)) * 120.0))
        u["last_rage_tick"] = tick
    u["last_dmg_tick"] = tick
    # Track recent damage for Kenji Hosomaki Healing & Max Sneaky Sneakers
    hist = u.setdefault("dmg_hist", [])
    hist.append((tick, damage))
    u["dmg_hist"] = [(t, d) for t, d in hist if tick - t <= 15]
    return damage


def unit_outgoing_damage_mult(sim, state, uid, u, tick):
    """Authentic outgoing damage multipliers (debuffs on attacker + buffs on attacker)."""
    mult = 1.0
    # Crow Extra Toxic (-15% dmg while poisoned by Crow with SP0)
    if u.get("extra_toxic_until", 0) > tick:
        mult *= 0.85
    # Lou Hypothermia (up to -50% dmg based on freeze meter)
    if u.get("hypothermia") and u.get("freeze", 0) > 0:
        mult *= max(0.50, 1.0 - 0.50 * (u["freeze"] / 100.0))
    # Sandy Exhausting Storm gear (-20% dmg inside enemy sandstorm)
    if any(z["kind"] == "stealth" and z.get("exhausting") and z["side"] != uid[0]
           and sim.distance(u["pos"], z["pos"]) <= z["r"] for z in state.get("zones", ())):
        mult *= 0.80
    # Trunk New Insect Overlords (-15% dmg on enemy ants)
    if any(z["kind"] == "ants" and z.get("dmg_reduce") and z["side"] != uid[0]
           and sim.distance(u["pos"], z["pos"]) <= z["r"] for z in state.get("zones", ())):
        mult *= 0.85
    # Glowy Biotic Ecosystem debuff/buff
    if u.get("biotic_debuff_until", 0) > tick:
        mult *= 0.80
    if u.get("biotic_buff_until", 0) > tick:
        mult *= 1.20
    # Positive buffs
    if u.get("ruffs_buff"):
        mult *= 1.20
    if u.get("power_grab_until", 0) > tick:
        mult *= 1.15
    if u.get("spirit_animal_until", 0) > tick:
        mult *= 1.25
    if u.get("candy_buff") == "damage" and u.get("candy_until", 0) > tick:
        mult *= 1.25
    if u["hero"] == "ash":
        mult *= 1.0 + 0.50 * (u.get("rage", 0.0) / 100.0)
    if u["hero"] == "trunk":
        if any(z["kind"] == "ants" and z["side"] == uid[0] and sim.distance(u["pos"], z["pos"]) <= z["r"]
               for z in state.get("zones", ())):
            mult *= 1.20
    if u["hero"] == "starrnova" and u.get("nova_form_until", 0) > tick:
        mult *= 1.0 + 0.04 * min(5, u.get("nova_stacks", 0))
    if u["hero"] == "lola" and sp_idx(u) == 0 and u.get("ammo", 1) == 0:  # Improvise (last round)
        mult *= 1.30
    if u["hero"] == "buster" and sp_idx(u) == 0:  # Blockbuster (+20% per ally in charge area)
        allies_near = sum(1 for oid, o in state["units"].items()
                          if oid[0] == uid[0] and oid != uid and o["hp"] > 0
                          and sim.distance(u["pos"], o["pos"]) <= 2.83)
        mult *= 1.0 + 0.20 * allies_near
    if u["hero"] == "jaeyong" and u.get("weekend_until", 0) > tick:
        mult *= 1.25
    if u["hero"] == "ziggy" and u.get("ziggini_bonus", 0) > 0:
        mult *= 1.0 + 0.07 * u["ziggini_bonus"]
    return mult


def tick_hero_states(sim, state, alive, hits, bullets, tick):
    """Update all per-hero passive bars, orbiting notes, active supers, gadgets, and SP ticks."""
    # Expire temporary walls (Sprout hedge / Damian Wall of Sound)
    tw = state.get("temp_walls")
    if tw:
        keep_tw = []
        expired_rects = []
        for item in tw:
            if tick >= item["until"]:
                expired_rects.append(item["rect"])
            else:
                keep_tw.append(item)
                # Sprout HC Thorns: hedge damages nearby enemies
                if item.get("thorns") and tick % 5 == 0:
                    rx, ry, rw, rh = item["rect"]
                    cx, cy = rx + rw / 2, ry + rh / 2
                    for eid, e in alive.items():
                        if eid[0] != item["side"] and sim.distance((cx, cy), e["pos"]) <= 1.8:
                            hits[eid] = hits.get(eid, 0) + 700
        if expired_rects:
            state["geometry"]["walls"] = [w for w in state["geometry"]["walls"] if w not in expired_rects]
        state["temp_walls"] = keep_tw

    # Ground pickups (Gus spirits, Pierce shells, Vince caterpillars, Ruffs supply drop, Damian mic, Sam gauntlets, Cordelius mushrooms)
    pickups = state.get("pickups")
    if pickups:
        next_pickups = []
        for pk in pickups:
            if tick >= pk.get("until", 999999):
                continue
            kind = pk["kind"]
            consumed = False
            if kind == "spirit":
                for oid, ally in alive.items():
                    if oid[0] == pk["side"] and sim.distance(ally["pos"], pk["pos"]) <= 1.0:
                        heal = 2400 if pk.get("bonanza") else 1600
                        apply_heal(sim, alive.get(pk["owner"]), ally, heal, tick)
                        consumed = True
                        break
            elif kind == "shell":
                owner = alive.get(pk["owner"])
                if owner and sim.distance(owner["pos"], pk["pos"]) <= 1.2:
                    owner["ammo"] = min(unit_max_ammo(sim, "pierce", owner), owner["ammo"] + 1)
                    if sp_idx(owner) == 1:  # Slip 'N Snipe
                        owner["speed_until"] = max(owner.get("speed_until", 0), tick + 8)
                    # Auto-aimed piercing shot at nearest visible enemy
                    enemies = [(sim.distance(owner["pos"], e["pos"]), eid, e) for eid, e in alive.items()
                               if eid[0] != pk["side"] and sim.is_detected(state, eid, pk["side"])]
                    if enemies:
                        _, _, te = min(enemies)
                        d = max(0.03, sim.distance(owner["pos"], te["pos"]))
                        vec = [(te["pos"][i] - owner["pos"][i]) / d for i in range(2)]
                        bullets.append({"pos": owner["pos"][:], "origin": owner["pos"][:], "vec": vec,
                                        "left": 10.0, "reach": 10.0, "speed": 15.0, "damage": 1900,
                                        "side": pk["side"], "owner": pk["owner"], "hero": "pierce",
                                        "over_wall": False, "pierce": True, "bounces": 0, "hit": [],
                                        "is_super": False, "hyper": False})
                    consumed = True
            elif kind == "caterpillar":
                owner = alive.get(pk["owner"])
                if owner:
                    if sp_idx(owner) == 0:  # Come to Papa: crawl towards Vince
                        pk["pos"] = sim.advance(pk["pos"], owner["pos"], 1.5 * sim.DT)
                    if sim.distance(owner["pos"], pk["pos"]) <= 1.1:
                        owner["moths"] = min(10, owner.get("moths", 0) + 1)
                        if sp_idx(owner) == 1:  # Bug Bandage
                            apply_heal(sim, owner, owner, 1200, tick)
                        consumed = True
            elif kind == "ruffs_buff":
                for oid, ally in alive.items():
                    if oid[0] == pk["side"] and not ally.get("ruffs_buff") and sim.distance(ally["pos"], pk["pos"]) <= 1.0:
                        ally["ruffs_buff"] = True
                        ally["bonus_max_hp"] = ally.get("bonus_max_hp", 0) + 700
                        ally["hp"] += 700
                        if pk.get("hc"):
                            ally["hyper"] = 100
                        consumed = True
                        break
            elif kind == "damian_mic":
                for oid, ally in alive.items():
                    if oid[0] == pk["side"] and sim.distance(ally["pos"], pk["pos"]) <= 1.1:
                        apply_heal(sim, alive.get(pk["owner"]), ally, 3200, tick)
                        consumed = True
                        break
            elif kind == "knuckles":
                owner = alive.get(pk["owner"])
                if owner:
                    # Remote Recharge SP1: charge Sam's super if near enemies
                    if sp_idx(owner) == 1 and any(eid[0] != pk["side"] and sim.distance(e["pos"], pk["pos"]) <= 3.5
                                                  for eid, e in alive.items()):
                        sim.add_charge(owner, 10.0 * sim.DT)
                    if tick >= pk.get("ready", 0) and sim.distance(owner["pos"], pk["pos"]) <= 1.1:
                        owner["sam_has_knuckles"] = True
                        owner["super"] = 100
                        if sp_idx(owner) == 0:  # Hearty Recovery
                            missing = max(0, unit_max_hp(sim, owner) - owner["hp"])
                            apply_heal(sim, owner, owner, round(missing * 0.20), tick)
                        consumed = True
            elif kind == "shroom":
                for oid, unit in alive.items():
                    if sim.in_realm(unit, tick) and sim.distance(unit["pos"], pk["pos"]) <= 1.0:
                        if oid[0] == pk["side"]:
                            apply_heal(sim, alive.get(pk["owner"]), unit, 1440, tick)
                        else:
                            hits[oid] = hits.get(oid, 0) + 1440
                        consumed = True
                        break
            if not consumed:
                next_pickups.append(pk)
        state["pickups"] = next_pickups

    # Per-unit state updates
    for uid, u in alive.items():
        hero = u["hero"]
        sidx = sp_idx(u)
        side = uid[0]

        # Decay flat shield
        if u.get("decay_shield", 0) > 0:
            rate = u.get("decay_rate", 60)
            u["decay_shield"] = max(0, u["decay_shield"] - rate)

        # Position history for Finx Back to the Finxture (3s = 15 ticks)
        if hero == "finx":
            ph = u.setdefault("pos_hist", [])
            ph.append((tick, u["pos"][:], u["ammo"]))
            u["pos_hist"] = [x for x in ph if tick - x[0] <= 16]

        # Bibi Home Run bar (charges 2.0s = 10 ticks at full ammo)
        if hero == "bibi":
            if u["ammo"] >= unit_max_ammo(sim, "bibi", u):
                u["homerun_ticks"] = min(10, u.get("homerun_ticks", 0) + 1)
                if u["homerun_ticks"] >= 10:
                    u["homerun_ready"] = True
            else:
                u["homerun_ticks"] = 0
                u["homerun_ready"] = False

        # Mortis Coiled Snake long-dash bar (4.5s = 22 ticks, or 2.5s = 12 ticks with Coiled Snake)
        if hero == "mortis":
            req = 12 if sidx == 1 else 22
            if u["ammo"] >= unit_max_ammo(sim, "mortis", u):
                u["mortis_bar"] = min(req, u.get("mortis_bar", 0) + 1)
                if u["mortis_bar"] >= req:
                    u["mortis_long_ready"] = True
            else:
                u["mortis_bar"] = 0
                u["mortis_long_ready"] = False

        # Mandy Focus timer (stationary 0.4s = 2 ticks -> Focused)
        if hero == "my":
            moving = any(abs(v) > 0.05 for v in u.get("vel", (0, 0)))
            if moving:
                u["focus_ticks"] = 0
                u["focus_bonus_range"] = 0.0
            else:
                u["focus_ticks"] = min(10, u.get("focus_ticks", 0) + 1)

        # Ash Rage decay out of combat
        if hero == "ash" and u.get("rage", 0) > 0 and tick - u.get("last_rage_tick", 0) >= 15:
            u["rage"] = max(0.0, u["rage"] - 2.0)

        # Vince spawns a caterpillar nearby every 4s (20 ticks)
        if hero == "vince" and tick % 20 == 0:
            c_cnt = sum(1 for pk in state.get("pickups", ()) if pk["kind"] == "caterpillar" and pk["owner"] == uid)
            if c_cnt < 3:
                ang = (tick * 0.7) % (2 * math.pi)
                cp = clamp_pos(sim, [u["pos"][0] + math.cos(ang) * 2.5, u["pos"][1] + math.sin(ang) * 2.5])
                state.setdefault("pickups", []).append({
                    "kind": "caterpillar", "pos": cp, "side": side, "owner": uid, "until": tick + 60,
                })

        # Melodie orbiting notes & Amber Dancing Flames orbiting damage
        for key, dmg_default, radius_default in (("orbit_notes", 1840, 2.17), ("orbit_flames", 1900, 2.0)):
            orbs = u.get(key)
            if orbs:
                kept = []
                rad = radius_default * (1.7 if (key == "orbit_notes" and u.get("perfect_pitch_until", 0) > tick) else 1.0)
                for ob in orbs:
                    if tick >= ob["until"]:
                        continue
                    ob["ang"] = (ob["ang"] + (0.7 if key == "orbit_notes" else 0.9)) % (2 * math.pi)
                    ox = u["pos"][0] + math.cos(ob["ang"]) * rad
                    oy = u["pos"][1] + math.sin(ob["ang"]) * rad
                    hit_e = False
                    for eid, enemy in alive.items():
                        if eid[0] != side and sim.in_realm(enemy, tick) == sim.in_realm(u, tick):
                            if sim.distance((ox, oy), enemy["pos"]) <= 0.85 and tick >= ob.get("hit_cd", 0):
                                hits[eid] = hits.get(eid, 0) + ob.get("dmg", dmg_default)
                                ob["hit_cd"] = tick + 3
                                hit_e = True
                                break
                    if key == "orbit_flames" and hit_e:
                        continue  # Amber flame consumes on hit
                    kept.append(ob)
                u[key] = kept

        # Emz moving Super aura follows Emz
        if hero == "emz":
            for z in state.get("zones", ()):
                if z.get("owner") == uid and z.get("follow_owner"):
                    z["pos"] = [round(u["pos"][0], 2), round(u["pos"][1], 2)]
                    # Hype SP1: heals 624/s per enemy inside
                    if sidx == 1 and tick % 5 == 0:
                        cnt = sum(1 for eid, e in alive.items() if eid[0] != side
                                  and sim.distance(z["pos"], e["pos"]) <= z["r"])
                        if cnt:
                            apply_heal(sim, u, u, 624 * cnt, tick)

        # Angelo Hypercharge Super follows Angelo & Empower SP0 heals 620/s
        if hero == "angelo":
            for z in state.get("zones", ()):
                if z.get("owner") == uid and z["kind"] == "angelo_swamp":
                    if z.get("follow_owner"):
                        z["pos"] = [round(u["pos"][0], 2), round(u["pos"][1], 2)]
                    if sidx == 0 and tick % 5 == 0 and sim.distance(u["pos"], z["pos"]) <= z["r"]:
                        apply_heal(sim, u, u, 620, tick)

        # Finx HC Temporal Traveling follows Finx
        if hero == "finx":
            for z in state.get("zones", ()):
                if z.get("owner") == uid and z.get("follow_owner") and z["kind"] == "time_warp":
                    z["pos"] = [round(u["pos"][0], 2), round(u["pos"][1], 2)]

        # Carl spinning Super (high speed + continuous AoE damage + HC flame trail)
        if hero == "carl" and u.get("carl_spin_until", 0) > tick:
            if tick % 2 == 0:
                for eid, e in alive.items():
                    if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.4:
                        hits[eid] = hits.get(eid, 0) + 740
            if u.get("carl_hc_spin") and tick % 3 == 0:
                sim.add_zone(state, u["pos"], 1.2, side, "damage", tick + 10, 600, uid)

        # Bolt Overdrive rolling Super + damage trail
        if hero == "bolt" and u.get("bolt_overdrive_until", 0) > tick:
            if tick % 3 == 0:
                sim.add_zone(state, u["pos"], 1.3, side, "damage", tick + 12, 700, uid)
            if u.get("bolt_hc_wallbreak"):
                sim.break_terrain(state, u["pos"], 1.3)

        # Bolt passive rolling collision damage scaled by speed
        if hero == "bolt" and u.get("roll_distance", 0) > 1.5 and tick >= u.get("bolt_bump_cd", 0):
            spd_ratio = min(1.0, u["roll_distance"] / 8.0)
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 1.1:
                    hits[eid] = hits.get(eid, 0) + round(600 + 1200 * spd_ratio)
                    if sidx == 0 and spd_ratio >= 0.95:  # Toss Up
                        e["stun_until"] = max(e.get("stun_until", 0), tick + 3)
                    u["bolt_bump_cd"] = tick + 4
                    break

        # Janet flying Super: drops bombs every 3 ticks
        if hero == "janet" and u.get("fly_until", 0) > tick and tick % 3 == 0:
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.2:
                    hits[eid] = hits.get(eid, 0) + 1200

        # Shade HC The Frightener: heals 1000/s when inside a wall
        if hero == "shade" and u.get("shade_hc_until", 0) > tick and tick % 5 == 0:
            if near_wall(sim, state, u["pos"], 0.6):
                apply_heal(sim, u, u, 1000, tick)

        # Rosa HC Grasping Roots: slows nearby enemies during Super
        if hero == "rosa" and u.get("rosa_hc_until", 0) > tick:
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.5:
                    e["slow_until"] = max(e.get("slow_until", 0), tick + 4)

        # Gigi Super return timer
        if hero == "gigi" and u.get("gigi_return_at", 0) > 0 and tick >= u["gigi_return_at"]:
            ret_pos = u.pop("gigi_origin", None)
            u["gigi_return_at"] = 0
            if ret_pos:
                u["pos"] = clamp_pos(sim, ret_pos)
                if u.pop("gigi_hc_ret", False):
                    for eid, e in alive.items():
                        if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.4:
                            hits[eid] = hits.get(eid, 0) + 1600

        # Tick Last Hurrah burst on expiry
        if hero == "tick" and u.get("last_hurrah_until", 0) == tick:
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.8:
                    hits[eid] = hits.get(eid, 0) + 1360
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.0)

        # Max Sneaky Sneakers blink back after 2.0s
        if hero == "max" and u.get("sneaky_at", 0) == tick:
            sp_pos = u.pop("sneaky_pos", None)
            u["sneaky_at"] = 0
            if sp_pos:
                u["pos"] = clamp_pos(sim, sp_pos)
                dmg_taken = sum(d for t, d in u.get("dmg_hist", ()) if tick - t <= 10)
                if dmg_taken > 0:
                    apply_heal(sim, u, u, dmg_taken, tick)

        # Sandy Sleep Stimulator full heal after 1.5s
        if hero == "sy" and u.get("sleep_heal_at", 0) == tick:
            u["sleep_heal_at"] = 0
            u["hp"] = unit_max_hp(sim, u)

        # Ziggy Electric Shuffle gadget periodic strikes (within 8.5 tile attack range)
        if hero == "ziggy" and u.get("shuffle_until", 0) > tick and tick % 5 == 0:
            enemies = [(sim.distance(u["pos"], e["pos"]), eid, e) for eid, e in alive.items()
                       if eid[0] != side and sim.is_detected(state, eid, side) and sim.distance(u["pos"], e["pos"]) <= 8.5]
            if enemies:
                _, eid, _ = min(enemies)
                hits[eid] = hits.get(eid, 0) + 1400

        # Periodic Star Power heals & buffs
        if tick % 5 == 0:
            # Griff Business Resilience: every 2s (10 ticks) regain 15% missing HP
            if hero == "griff" and sidx == 1 and tick % 10 == 0:
                missing = max(0, unit_max_hp(sim, u) - u["hp"])
                apply_heal(sim, u, u, round(missing * 0.15), tick)
            # Rosa Plant Life: +540/s in bush
            if hero == "rosa" and sidx == 0 and sim.inside_cover(state, u["pos"]):
                apply_heal(sim, u, u, 540, tick)
            # Gene Magic Puffs: +608/s to nearby allies
            if hero == "gene" and sidx == 0:
                for oid, ally in alive.items():
                    if oid[0] == side and oid != uid and sim.distance(u["pos"], ally["pos"]) <= 3.67:
                        apply_heal(sim, u, ally, 608, tick)
            # Ruffs Field Promotion: +40 max HP/s to nearby allies
            if hero == "ruffs" and sidx == 1:
                for oid, ally in alive.items():
                    if oid[0] == side and oid != uid and sim.distance(u["pos"], ally["pos"]) <= 3.67:
                        ally["bonus_max_hp"] = min(2000, ally.get("bonus_max_hp", 0) + 40)
                        ally["hp"] += 40
            # Bibi Vitamin Booster / Byron Shot in the Arm / Meg Jolting Volts HoT
            if u.get("hot_until", 0) > tick and u.get("hot_hps", 0) > 0:
                apply_heal(sim, u, u, u["hot_hps"], tick)
            # Leon Invisiheal authentic 1320/s (replaces old 1000/s)
            if hero == "leon" and sidx == 1 and u.get("stealth_until", 0) > tick:
                apply_heal(sim, u, u, 1320, tick)
            # Kit Cardboard Box stationary super charge +100%
            if hero == "kit" and u.get("cardboard_until", 0) > tick and not any(abs(v) > 0.01 for v in u.get("vel", (0, 0))):
                sim.add_charge(u, 5.0)
            # Glowy active tether beams (infinite duration while within 7.5 tiles & clear LoS; break via wall/range)
            if hero == "glowy":
                t_e = u.get("tether_enemy")
                t_a = u.get("tether_ally")
                amp = 2.0 if u.get("lumens_until", 0) > tick else 1.0
                both = False
                if t_e and t_e in alive and sim.distance(u["pos"], alive[t_e]["pos"]) <= 7.5 and sim.line_of_fire(state, u["pos"], alive[t_e]["pos"]):
                    edmg = round(1000 * amp)
                    hits[t_e] = hits.get(t_e, 0) + edmg
                    if sidx == 1:  # Parasitism
                        apply_heal(sim, u, u, round(edmg * 0.50), tick)
                    both = True
                else:
                    u["tether_enemy"] = None
                if t_a and t_a in alive and sim.distance(u["pos"], alive[t_a]["pos"]) <= 7.5 and sim.line_of_fire(state, u["pos"], alive[t_a]["pos"]):
                    apply_heal(sim, u, alive[t_a], round(900 * amp), tick)
                    if both and sidx == 0:  # Biotic Ecosystem
                        alive[t_e]["biotic_debuff_until"] = tick + 6
                        alive[t_a]["biotic_buff_until"] = tick + 6
                else:
                    u["tether_ally"] = None


def on_unit_kill(sim, state, killer_uid, killer, victim_uid, victim, tick):
    """Trigger authentic on-kill Star Powers & traits."""
    if not killer:
        return
    hero = killer["hero"]
    sidx = sp_idx(killer)
    if hero == "mortis" and sidx == 0:  # Creepy Harvest (+20% max HP)
        apply_heal(sim, killer, killer, round(unit_max_hp(sim, killer) * 0.20), tick)
    elif hero == "frank" and sidx == 0:  # Power Grab (+15% dmg 12s)
        killer["power_grab_until"] = tick + 60
    elif hero == "clancy" and sidx == 1:  # Pumping Up (full reload)
        killer["ammo"] = unit_max_ammo(sim, "clancy", killer)
    elif hero == "fang" and sidx == 0 and killer.get("fang_super_tick", -10) >= tick - 5:  # Fresh Kicks
        killer["super"] = 100
    elif hero == "najia" and sidx == 0 and victim.get("poison_ticks", 0) > 0:  # Poisonous Protector
        state.setdefault("summons", []).append({
            "kind": "snake", "side": killer_uid[0], "owner": killer_uid, "pos": victim["pos"][:],
            "hp": 2200, "max_hp": 2200, "speed": 3.0, "range": 1.6, "dmg": 900,
            "cd": 4, "next_atk": tick + 2, "over_wall": False,
        })
    # Vince loses half his moths on death
    if victim["hero"] == "vince":
        victim["moths"] = victim.get("moths", 0) // 2


def execute_gadget(sim, state, uid, u, aim, alive, hits, bullets, tick):
    """Authentic execution for all 111 × 2 = 222 Gadgets."""
    hero = u["hero"]
    gidx = gd_idx(u)
    _, base_cd = sim.hero_gadget(hero, u)
    cd_mult = 0.85 if has_gear(u, "gadget_cd") else 1.0
    u["gadget_cd"] = tick + max(15, round(base_cd * cd_mult / sim.DT))
    u["last_combat_tick"] = tick
    max_hp = unit_max_hp(sim, u)
    side = uid[0]
    aim = aim or u["pos"]
    d = max(0.03, sim.distance(u["pos"], aim))
    direction = [(aim[i] - u["pos"][i]) / d for i in range(2)]

    def fire_bullet(dmg, reach=8.0, speed=14.0, pierce=False, over_wall=False, break_wall=False,
                    bounces=0, slow=0, stun=0, root=0, kb=0.0, pull=False, poison=0, aoe_r=0.0,
                    vec=None, spawn_zone=None, extra=None):
        v = vec or direction
        b = {
            "pos": u["pos"][:], "origin": u["pos"][:], "vec": v, "left": reach, "reach": reach,
            "speed": speed, "damage": dmg, "side": side, "owner": uid, "hero": hero,
            "over_wall": over_wall, "pierce": pierce, "bounces": bounces, "hit": [],
            "is_super": False, "hyper": False, "break_wall": break_wall,
            "super_slow": slow, "gadget_stun": stun, "gadget_root": root,
            "knockback": kb, "gadget_pull": pull, "gadget_poison": poison,
            "aoe_r": aoe_r, "spawn_zone": spawn_zone,
        }
        if extra:
            b.update(extra)
        bullets.append(b)

    def dash_to(length, ignore_wall=False):
        tp = clamp_pos(sim, [u["pos"][0] + direction[0] * length, u["pos"][1] + direction[1] * length])
        if ignore_wall or sim.can_move(state, u["pos"], tp, u):
            u["pos"] = tp
            return True
        return False

    # === Per-Hero Authentic 222 Gadgets ===
    if hero == "edgar":
        if gidx == 0:  # Let's Fly: grab closest brawler and jump behind them
            enemies = [(sim.distance(u["pos"], e["pos"]), eid, e) for eid, e in alive.items() if eid[0] != side]
            if enemies:
                _, eid, e = min(enemies)
                tp = clamp_pos(sim, sim.advance(u["pos"], e["pos"], min(5.5, sim.distance(u["pos"], e["pos"]) + 0.8)))
                if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
                    u["pos"] = tp
                if sp_idx(u) == 0:  # Hard Landing applies to Let's Fly!
                    hits[eid] = hits.get(eid, 0) + 1490
            else:
                dash_to(4.0, ignore_wall=True)
        else:  # Hardcore: 3700 decaying shield
            u["decay_shield"] = 3700
            u["decay_rate"] = 185
        return

    if hero == "colt":
        if gidx == 0:  # Speedloader: 2 quick slowing shots (640 dmg each)
            for bi in range(2):
                fire_bullet(640, reach=9.0, speed=15.0, slow=10, extra={"start_tick": tick + bi})
        else:  # Silver Bullet: pierces brawlers & breaks walls along path (1200 dmg, consumes ammo)
            if u["ammo"] > 0:
                u["ammo"] -= 1
            fire_bullet(1200, reach=9.0, speed=15.0, pierce=True, break_wall=True)
        return

    if hero == "thunderfrogs":
        if gidx == 0:  # Double Jumpers
            u["ammo"] = 0
            for off in (-0.25, 0.25):
                ang = math.atan2(direction[1], direction[0]) + off
                fire_bullet(1400, reach=8.67, speed=12.0, over_wall=True, aoe_r=1.4, vec=[math.cos(ang), math.sin(ang)])
        else:  # Soothing Shock: next triangle heals allies 3000
            u["next_triangle_heal"] = True
        return

    if hero == "brock":
        if gidx == 0:  # Rocket Laces: jump + knockback on takeoff & landing + minor dmg
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.6:
                    hits[eid] = hits.get(eid, 0) + 500
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.0)
            dash_to(3.8, ignore_wall=True)
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.2:
                    hits[eid] = hits.get(eid, 0) + 500
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 1.6)
        else:  # Rocket Fuel: large rocket that breaks walls and deals damage
            fire_bullet(2320, reach=9.0, speed=11.0, break_wall=True, aoe_r=2.0)
        return

    if hero == "mortis":
        if gidx == 0:  # Combo Spinner: 2000 AoE around Mortis
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.8:
                    hits[eid] = hits.get(eid, 0) + 2000
        else:  # Creature of the Night: bat travel to target location
            dash_to(4.5, ignore_wall=True)
        return

    if hero == "my":
        if gidx == 0:  # Caramelize: slowing candy (uses ammo)
            if u["ammo"] > 0:
                u["ammo"] -= 1
            fire_bullet(2400, reach=10.5, speed=13.5, slow=13)
        else:  # Cookie Crumbs: pierces enemies & walls (uses ammo)
            if u["ammo"] > 0:
                u["ammo"] -= 1
            fire_bullet(2400, reach=10.5, speed=13.5, pierce=True, over_wall=True)
        return

    if hero == "griff":
        if gidx == 0:  # Piggy Bank: delayed wall-breaking 1600 dmg bomb
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(5.0, d)))
            sim.add_zone(state, pt, 2.6, side, "piggy_bank", tick + 8, 1600, uid)
        else:  # Coin Shower: 600 dps zone
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(6.5, d)))
            sim.add_zone(state, pt, 2.5, side, "damage", tick + 20, 600, uid)
        return

    if hero == "surge":
        if gidx == 0:  # Power Surge: +30% super charge rate for 5s
            u["charge_boost_until"] = tick + 25
            u["charge_boost_mult"] = 1.30
        else:  # Power Shield: next hit in 2s -50% dmg & +1 ammo
            u["power_shield_until"] = tick + 10
        return

    if hero == "starrnova":
        if gidx == 0:  # Floaty Time: anti-gravity zone giving speed/water-walk
            sim.add_zone(state, u["pos"], 3.5, side, "speed", tick + 25, 0, uid)
        else:  # Shining Starr: energy ball dmg enemies & heal allies 1600
            fire_bullet(1600, reach=8.0, speed=12.0, extra={"heal_ally": 1600})
        return

    if hero == "rico":
        if gidx == 0:  # Multiball Launcher: 4000 HP vending machine
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(3.5, d)))
            state.setdefault("summons", []).append({
                "kind": "vending", "side": side, "owner": uid, "pos": pt,
                "hp": 4000, "max_hp": 4000, "speed": 0.0, "range": 0.0, "dmg": 0,
                "cd": 99, "next_atk": tick + 99, "over_wall": False,
            })
        else:  # Multiball: big bullet splitting into 3 on hit
            fire_bullet(1000, reach=9.0, speed=12.0, bounces=2, extra={"split_on_hit": 3})
        return

    if hero == "piper":
        if gidx == 0:  # Auto Aimer: shot at closest enemy, 180 dmg + knockback + slow
            enemies = [(sim.distance(u["pos"], e["pos"]), eid, e) for eid, e in alive.items() if eid[0] != side]
            if enemies:
                _, eid, e = min(enemies)
                if sim.distance(u["pos"], e["pos"]) <= 6.0:
                    hits[eid] = hits.get(eid, 0) + 180
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.2)
                    e["slow_until"] = max(e.get("slow_until", 0), tick + 8)
        else:  # Homemade Recipe: next main attack homes in & 11.67 range
            u["homemade_recipe"] = True
        return

    if hero == "emz":
        if gidx == 0:  # Friendzoner: pushback + 500 dmg
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.2:
                    hits[eid] = hits.get(eid, 0) + 500
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.5)
        else:  # Acid Spray: goes through walls, 1120 dmg
            fire_bullet(1120, reach=6.67, speed=10.0, pierce=True, over_wall=True)
        return

    if hero == "spike":
        if gidx == 0:  # Popping Pincushion: wave of needles (1000 dmg)
            base_ang = math.atan2(direction[1], direction[0])
            for k in range(5):
                ang = base_ang + (k - 2) * 0.22
                fire_bullet(1000, reach=7.0, speed=12.0, vec=[math.cos(ang), math.sin(ang)])
        else:  # Life Plant: 3500 HP cactus cover that heals 1800 on death
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(4.0, d)))
            state.setdefault("summons", []).append({
                "kind": "life_plant", "side": side, "owner": uid, "pos": pt,
                "hp": 3500, "max_hp": 3500, "speed": 0.0, "range": 0.0, "dmg": 0,
                "cd": 99, "next_atk": tick + 99, "over_wall": False, "death_heal": 1800,
            })
        return

    if hero == "chester":
        if gidx == 0:  # Prankster's Surprise: hidden jack-in-the-box mine
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(4.0, d)))
            sim.add_zone(state, pt, 2.0, side, "mine", tick + 50, 1600, uid)
        else:  # Candy Beans: random 5s buff (speed/reload/damage/heal)
            buff = ("speed", "reload", "damage", "heal")[(tick + state["seed"]) % 4]
            if buff == "heal":
                u["hot_hps"] = 700
                u["hot_until"] = tick + 25
            else:
                u["candy_buff"] = buff
                u["candy_until"] = tick + 25
        return

    if hero == "nori":
        if gidx == 0:  # Sushi Snack: eat up to 3 fish for 1000 HP each
            eat = min(3, max(1, u.get("fish", 1)))
            u["fish"] = max(0, u.get("fish", 0) - eat)
            apply_heal(sim, u, u, 1000 * eat, tick)
        else:  # Gonna Need a Bigger Net: root 1.25s + 800 dmg
            fire_bullet(800, reach=8.0, speed=13.0, root=7)
        return

    if hero == "vince":
        if gidx == 0:  # Hot Coffee: explosive cappuccino AoE
            fire_bullet(1600, reach=7.5, speed=11.0, over_wall=True, aoe_r=2.0)
        else:  # Metamothosis: convert all nearby caterpillars into 2 moths each
            kept = []
            for pk in state.get("pickups", ()):
                if pk["kind"] == "caterpillar" and pk["owner"] == uid and sim.distance(u["pos"], pk["pos"]) <= 7.0:
                    u["moths"] = min(10, u.get("moths", 0) + 2)
                    if sp_idx(u) == 1:
                        apply_heal(sim, u, u, 1200, tick)
                else:
                    kept.append(pk)
            state["pickups"] = kept
        return

    if hero == "colette":
        if gidx == 0:  # Na-Ah!: charm 0.5s (uses ammo)
            if u["ammo"] > 0:
                u["ammo"] -= 1
            fire_bullet(1600, reach=8.67, speed=14.0, stun=3)
        else:  # Gotcha!: heals 80% of damage done (uses ammo)
            if u["ammo"] > 0:
                u["ammo"] -= 1
            fire_bullet(1600, reach=8.67, speed=14.0, extra={"lifesteal_ratio": 0.80})
        return

    if hero == "bibi":
        if gidx == 0:  # Vitamin Booster: 1000 HP/s for 4s
            u["hot_hps"] = 1000
            u["hot_until"] = tick + 20
        else:  # Extra Sticky: slowing bubble gum zone
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(6.0, d)))
            sim.add_zone(state, pt, 2.5, side, "slow_damage", tick + 20, 100, uid)
        return

    if hero == "bo":
        if gidx == 0:  # Super Totem: +50% super charge rate
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(2.0, d)))
            state["summons"] = [sm for sm in state.get("summons", ()) if not (sm["kind"] == "totem" and sm["owner"] == uid)]
            state.setdefault("summons", []).append({
                "kind": "totem", "side": side, "owner": uid, "pos": pt,
                "hp": 2000, "max_hp": 2000, "speed": 0.0, "range": 3.5, "dmg": 0,
                "cd": 99, "next_atk": tick + 99, "over_wall": False, "decay_dps": 100,
            })
        else:  # Tripwire: detonate all Bo mines & 1440 dmg
            rem_z = []
            for z in state.get("zones", ()):
                if z.get("owner") == uid and z["kind"] == "bo_mine":
                    for eid, e in alive.items():
                        if eid[0] != side and sim.distance(z["pos"], e["pos"]) <= 2.4:
                            hits[eid] = hits.get(eid, 0) + z["dps"]
                            if sp_idx(u) == 1:
                                e["stun_until"] = max(e.get("stun_until", 0), tick + 10)
                else:
                    rem_z.append(z)
            state["zones"] = rem_z
            fire_bullet(1440, reach=7.0, speed=14.0)
        return

    if hero == "melodie":
        if gidx == 0:  # Perfect Pitch: wider & faster orbit for 5s
            u["perfect_pitch_until"] = tick + 25
        else:  # Interlude: 10% max HP shield per orbiting note
            notes = max(1, len(u.get("orbit_notes", ())))
            u["decay_shield"] = round(max_hp * 0.10 * notes)
            u["decay_rate"] = 100
        return

    if hero == "amber":
        if gidx == 0:  # Fire Starters: 2000 HP oil barrel spilling oil
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(4.0, d)))
            sim.add_zone(state, pt, 2.5, side, "amber_oil", tick + 60, 0, uid)
        else:  # Dancing Flames: 3 orbiting flames (1900 dmg each)
            u["orbit_flames"] = [{"ang": k * (2 * math.pi / 3), "until": tick + 25, "dmg": 1900} for k in range(3)]
        return

    if hero == "lou":
        if gidx == 0:  # Ice Block: invulnerable & rooted for 2s
            u["invuln_until"] = tick + 10
            u["root_until"] = tick + 10
        else:  # Avalanche: snowball 1000 dmg + 40% freeze
            fire_bullet(1000, reach=8.0, speed=11.0, over_wall=True, aoe_r=2.0, extra={"add_freeze": 40})
        return

    if hero == "stu":
        if gidx == 0:  # Speed Zone: turret granting speed aura
            sim.add_zone(state, u["pos"], 4.0, side, "speed", tick + 40, 0, uid)
        else:  # Breakthrough: next Super breaks walls & shoots debris
            u["stu_breakthrough"] = True
        return

    if hero == "squeak":
        if gidx == 0:  # Windup: next shot +50% dmg & +100% range
            u["squeak_windup"] = True
        else:  # Residue: next shot leaves 6s slow & bush-reveal zone
            u["squeak_residue"] = True
        return

    if hero == "fang":
        if gidx == 0:  # Corn-Fu: popcorn AoE around Fang (1088 dmg)
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.0:
                    hits[eid] = hits.get(eid, 0) + 1088
        else:  # Roundhouse Kick: stun nearby enemies 0.5s
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.6:
                    e["stun_until"] = max(e.get("stun_until", 0), tick + 3)
                    e["pending_shot"] = None
        return

    if hero == "gale":
        if gidx == 0:  # North Wind Wall: temporary projectile-blocking wall
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(4.0, d)))
            sim.add_zone(state, pt, 2.2, side, "wind_wall", tick + 15, 0, uid)
        else:  # Twister: local tornado pushing enemies away
            sim.add_zone(state, u["pos"], 2.0, side, "twister", tick + 35, 0, uid)
        return

    if hero == "gus":
        if gidx == 0:  # Kooky Popper: explode all uncollected spirits for 2160 dmg
            kept = []
            for pk in state.get("pickups", ()):
                if pk["kind"] == "spirit" and pk["owner"] == uid:
                    for eid, e in alive.items():
                        if eid[0] != side and sim.distance(pk["pos"], e["pos"]) <= 2.4:
                            hits[eid] = hits.get(eid, 0) + 2160
                else:
                    kept.append(pk)
            state["pickups"] = kept
        else:  # Knockback Spirit: throw spirit 520 dmg + knockback
            fire_bullet(520, reach=7.0, speed=13.0, kb=2.2)
        return

    if hero == "mina":
        if gidx == 0:  # Windmill: wind wall blocking projectiles for 1s
            sim.add_zone(state, u["pos"], 2.2, side, "wind_wall", tick + 5, 0, uid)
        else:  # Capo-What?: next Super recharges instantly if it hits
            u["mina_capo"] = True
        return

    if hero == "8bit":
        if gidx == 0:  # Cheat Cartridge: teleport to Damage Booster
            tur = next((sm for sm in state.get("summons", ()) if sm["kind"] == "booster" and sm["owner"] == uid and sm["hp"] > 0), None)
            if tur:
                u["pos"] = clamp_pos(sim, tur["pos"])
            else:
                dash_to(2.8)
        else:  # Extra Credits: 18 projectiles (consumes ammo)
            if u["ammo"] > 0:
                u["ammo"] -= 1
            for bi in range(18):
                fire_bullet(640, reach=10.0, speed=15.0, extra={"start_tick": tick + (bi // 6), "charge_gain": 3})
        return

    if hero == "tick":
        if gidx == 0:  # Mine Mania: next attack fires 6 mines
            u["tick_mine_mania"] = True
        else:  # Last Hurrah: 50% shield 1s then bursts 1360 dmg
            u["last_hurrah_until"] = tick + 5
        return

    if hero == "mrp":
        if gidx == 0:  # Service Bell: buff active porter (+228 dmg, +1480 HP)
            for sm in state.get("summons", ()):
                if sm.get("owner") == uid and sm["kind"] == "porter" and sm["hp"] > 0:
                    sm["dmg"] += 228
                    sm["max_hp"] += 1480
                    sm["hp"] += 1480
        else:  # Porter Reinforcements: 1520 dmg + spawn mini-porter
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(7.0, d)))
            fire_bullet(1520, reach=min(7.0, d), speed=11.0, over_wall=True, aoe_r=1.5, extra={"spawn_porter": True})
        return

    if hero == "pierce":
        if gidx == 0:  # Bottomless Mags: +1 ammo & drop shell
            u["ammo"] = min(unit_max_ammo(sim, "pierce", u), u["ammo"] + 1)
            state.setdefault("pickups", []).append({
                "kind": "shell", "pos": clamp_pos(sim, [u["pos"][0] + 0.9, u["pos"][1]]),
                "side": side, "owner": uid, "until": tick + 50,
            })
        else:  # You Only Brawl Twice: absorb shells -> 1200 shield each + pushback
            kept = []
            cnt = 0
            for pk in state.get("pickups", ()):
                if pk["kind"] == "shell" and pk["owner"] == uid:
                    cnt += 1
                else:
                    kept.append(pk)
            state["pickups"] = kept
            u["decay_shield"] = u.get("decay_shield", 0) + 1200 * max(1, cnt)
            u["decay_rate"] = 80
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.0:
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.2)
        return

    if hero == "shelly":
        if gidx == 0:  # Fast Forward: dash + full ammo reload
            dash_to(3.0)
            u["ammo"] = unit_max_ammo(sim, "shelly", u)
        else:  # Clay Pigeons: next 3 attacks narrow & 10-tile range
            u["clay_pigeons_shots"] = 3
        return

    if hero == "jessie":
        if gidx == 0:  # Spark Plug: shockwave from turret slowing enemies
            tur = next((sm for sm in state.get("summons", ()) if sm["kind"] == "turret" and sm["owner"] == uid and sm["hp"] > 0), None)
            center = tur["pos"] if tur else u["pos"]
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(center, e["pos"]) <= 4.0:
                    e["slow_until"] = max(e.get("slow_until", 0), tick + 20)
        else:  # Recoil Spring: double turret attack speed for 5s
            for sm in state.get("summons", ()):
                if sm["kind"] == "turret" and sm["owner"] == uid and sm["hp"] > 0:
                    sm["fast_until"] = tick + 25
        return

    if hero == "elprimo":
        if gidx == 0:  # Suplex Supplement: dash, grab hit enemy & throw behind
            dash_to(2.5)
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.2:
                    behind = clamp_pos(sim, [u["pos"][0] - direction[0] * 2.5, u["pos"][1] - direction[1] * 2.5])
                    if sim.wall_entry(state, behind, behind, sim.RADIUS, walk=True) > 1:
                        e["pos"] = behind
                    e["stun_until"] = max(e.get("stun_until", 0), tick + 3)
                    break
        else:  # Asteroid Belt: destroy incoming projectiles for 1s
            sim.add_zone(state, u["pos"], 2.0, side, "wind_wall", tick + 5, 0, uid)
        return

    if hero == "byron":
        if gidx == 0:  # Shot in the Arm: consumes 1 ammo, heals 1300/s for 3s
            if u["ammo"] > 0:
                u["ammo"] -= 1
            u["hot_hps"] = 1300
            u["hot_until"] = tick + 15
        else:  # Booster Shots: next attack shoots 3 darts
            u["byron_booster"] = True
        return

    if hero == "dynamike":
        if gidx == 0:  # Fidget Spinner: +20% speed + throws dynamite around (2800 dmg)
            u["speed_until"] = max(u.get("speed_until", 0), tick + 10)
            for k in range(4):
                ang = k * (math.pi / 2)
                fire_bullet(1400, reach=3.5, speed=8.0, over_wall=True, aoe_r=1.4, vec=[math.cos(ang), math.sin(ang)])
        else:  # Satchel Charge: next main attack stuns 1.5s
            u["dyna_satchel"] = True
        return

    if hero == "leon":
        if gidx == 0:  # Clone Projector: illusion summon chasing enemies
            state.setdefault("summons", []).append({
                "kind": "clone", "side": side, "owner": uid, "pos": clamp_pos(sim, [u["pos"][0] + 0.6, u["pos"][1]]),
                "hp": u["hp"], "max_hp": max_hp, "speed": 2.85, "range": 5.0, "dmg": 400,
                "cd": 5, "next_atk": tick + 3, "over_wall": False, "until": tick + 50,
            })
        else:  # Lollipop Drop: destructible stealth turret (3.4 tiles, decays HP)
            state.setdefault("summons", []).append({
                "kind": "lollipop", "side": side, "owner": uid, "pos": u["pos"][:],
                "hp": 1500, "max_hp": 1500, "speed": 0.0, "range": 3.4, "dmg": 0,
                "cd": 99, "next_atk": tick + 99, "over_wall": False, "decay_dps": 150,
            })
            sim.add_zone(state, u["pos"], 3.4, side, "stealth", tick + 40, 0, uid)
        return

    if hero == "crow":
        if gidx == 0:  # Instapoison: instantly deal remaining poison & gain 150% shield
            total = 0
            for eid, e in alive.items():
                if eid[0] != side and e.get("poison_ticks", 0) > 0:
                    rem = e["poison_ticks"] * e.get("poison_dmg", 160)
                    hits[eid] = hits.get(eid, 0) + rem
                    e["poison_ticks"] = 0
                    total += rem
            if total > 0:
                u["decay_shield"] = u.get("decay_shield", 0) + round(total * 1.5)
                u["decay_rate"] = 120
        else:  # Slowing Toxin: kunai that damages, slows & poisons 2s
            fire_bullet(640, reach=8.67, speed=13.0, slow=10, poison=200)
        return

    if hero == "bull":
        if gidx == 0:  # T-Bone Missile: 1600 dmg & heals 1600 on hit
            fire_bullet(1600, reach=7.0, speed=12.0, extra={"lifesteal_ratio": 1.0})
        else:  # Stomper: slow nearby enemies; if already slowed -> stun!
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.5:
                    if e.get("slow_until", 0) > tick:
                        e["stun_until"] = max(e.get("stun_until", 0), tick + 6)
                        e["pending_shot"] = None
                    else:
                        e["slow_until"] = max(e.get("slow_until", 0), tick + 15)
        return

    if hero == "max":
        if gidx == 0:  # Phase Shifter: dash + immune while dashing
            u["invuln_until"] = tick + 3
            dash_to(3.0)
        else:  # Sneaky Sneakers: blink back after 2s & heal damage taken
            u["sneaky_pos"] = u["pos"][:]
            u["sneaky_at"] = tick + 10
        return

    if hero == "frank":
        if gidx == 0:  # Active Noise Canceling: soundwave 1200 dmg + 3.5s CC immune
            u["cc_immune_until"] = tick + 18
            fire_bullet(1200, reach=6.0, speed=15.0, pierce=True)
        else:  # Irresistible Attraction: long-range pull 2480 dmg (consumes ammo)
            if u["ammo"] > 0:
                u["ammo"] -= 1
            fire_bullet(2480, reach=8.0, speed=14.0, pull=True)
        return

    if hero == "carl":
        if gidx == 0:  # Heat Ejector: next pickaxe drops burning trail (600 dps)
            u["carl_heat_ejector"] = True
        else:  # Flying Hook: next pickaxe pulls Carl to farthest point
            u["carl_flying_hook"] = True
        return

    if hero == "mico":
        if gidx == 0:  # Clipping Scream: 570 dmg + 2s slow toward nearest enemy
            fire_bullet(570, reach=7.0, speed=14.0, slow=10)
        else:  # Presto: next jump +34% range
            u["mico_presto"] = True
        return

    if hero == "gray":
        if gidx == 0:  # Walking Cane: next shot pulls enemy
            u["gray_cane"] = True
        else:  # Grand Piano: next shot drops piano AoE
            u["gray_piano"] = True
        return

    if hero == "kit":
        if gidx == 0:  # Cardboard Box: 3s invisible + 2x stationary super charge
            u["stealth_until"] = max(u.get("stealth_until", 0), tick + 15)
            u["cardboard_until"] = tick + 15
        else:  # Cheeseburger: heals self & attached ally 30%
            apply_heal(sim, u, u, round(max_hp * 0.30), tick)
            att = u.get("kit_attached")
            att_id = att.get("host") if isinstance(att, dict) else att
            if att_id and att_id in alive:
                apply_heal(sim, u, alive[att_id], round(unit_max_hp(sim, alive[att_id]) * 0.30), tick)
        return

    if hero == "kenji":
        if gidx == 0:  # Dashi Dash: basic attack only dashes for 3s
            u["kenji_dash_only_until"] = tick + 15
        else:  # Hosomaki Healing: heals 50% of damage taken in last 3s
            recent = sum(dmg for t, dmg in u.get("dmg_hist", ()) if tick - t <= 15)
            apply_heal(sim, u, u, round(recent * 0.50), tick)
        return

    if hero == "poco":
        if gidx == 0:  # Tuning Fork: heal Poco & nearby allies 1400 x 3
            for oid, ally in alive.items():
                if oid[0] == side and sim.distance(u["pos"], ally["pos"]) <= 4.5:
                    ally["hot_hps"] = 1400
                    ally["hot_until"] = tick + 15
        else:  # Protective Tunes: cleanse & 4s CC immunity zone
            for oid, ally in alive.items():
                if oid[0] == side and sim.distance(u["pos"], ally["pos"]) <= 4.5:
                    ally["slow_until"] = ally["stun_until"] = ally["mute_until"] = ally["poison_ticks"] = 0
                    ally["cc_immune_until"] = max(ally.get("cc_immune_until", 0), tick + 20)
        return

    if hero == "penny":
        if gidx == 0:  # Salty Barrel: cover barrel summon
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(2.0, d)))
            state.setdefault("summons", []).append({
                "kind": "barrel", "side": side, "owner": uid, "pos": pt,
                "hp": 3000, "max_hp": 3000, "speed": 0.0, "range": 0.0, "dmg": 0,
                "cd": 99, "next_atk": tick + 99, "over_wall": False,
            })
        else:  # Trusty Spyglass: cannon blasts every visible enemy in range
            mor = next((sm for sm in state.get("summons", ()) if sm["kind"] == "mortar" and sm["owner"] == uid and sm["hp"] > 0), None)
            if mor:
                for eid, e in alive.items():
                    if eid[0] != side and sim.is_detected(state, eid, side) and sim.distance(mor["pos"], e["pos"]) <= mor["range"]:
                        hits[eid] = hits.get(eid, 0) + mor["dmg"]
        return

    if hero == "bea":
        if gidx == 0:  # Honey Molasses: slowing beehive zone
            sim.add_zone(state, u["pos"], 3.5, side, "slow_damage", tick + 30, 50, uid)
        else:  # Rattled Hive: 4 angry bees circling out
            for k in range(4):
                ang = k * (math.pi / 2)
                fire_bullet(1200, reach=9.0, speed=9.0, over_wall=True, vec=[math.cos(ang), math.sin(ang)])
        return

    if hero == "otis":
        if gidx == 0:  # Dormant Star: next Super stays on ground if missed
            u["otis_dormant"] = True
        else:  # Phat Splatter: next attack leaves 1250 DoT puddle
            u["otis_splatter"] = True
        return

    if hero == "pearl":
        if gidx == 0:  # Overcooked: next attack burns for 1040 extra DoT
            u["pearl_overcooked"] = True
        else:  # Made with Love: next attack heals allies 2800
            u["pearl_love"] = True
        return

    if hero == "najia":
        if gidx == 0:  # Poison Puddles: poisoned enemies leave poison puddles
            for eid, e in alive.items():
                if eid[0] != side and e.get("poison_ticks", 0) > 0:
                    sim.add_zone(state, e["pos"], 2.0, side, "damage", tick + 15, 600, uid)
        else:  # Najia Jar: brief invuln + knockback nearby enemies
            u["invuln_until"] = tick + 4
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.8:
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.2)
        return

    if hero == "sirius":
        if gidx == 0:  # A Starr is Born: projectile slowing 20% 2s & summons shadow on hit
            fire_bullet(1200, reach=7.33, speed=12.0, slow=10, extra={"spawn_shadow": True})
        else:  # Master of Shadows: recall shadows & heal them 25%
            for sm in state.get("summons", ()):
                if sm.get("owner") == uid and sm["kind"] == "shadow" and sm["hp"] > 0:
                    sm["pos"] = clamp_pos(sim, [u["pos"][0] + 0.7, u["pos"][1]])
                    sm["hp"] = min(sm["max_hp"], sm["hp"] + round(sm["max_hp"] * 0.25))
        return

    if hero == "nita":
        bear = next((sm for sm in state.get("summons", ()) if sm["kind"] == "bear" and sm["owner"] == uid and sm["hp"] > 0), None)
        if gidx == 0:  # Bear Paws: bear slams ground stunning nearby enemies
            if bear:
                for eid, e in alive.items():
                    if eid[0] != side and sim.distance(bear["pos"], e["pos"]) <= 2.6:
                        e["stun_until"] = max(e.get("stun_until", 0), tick + 6)
                        e["pending_shot"] = None
        else:  # Faux Fur: bear gets 35% shield for 3s (NOT Nita!)
            if bear:
                bear["shield_until"] = tick + 15
        return

    if hero == "buzz":
        if gidx == 0:  # Reserve Buoy: fills Super, next Super won't stun
            u["super"] = 100
            u["buzz_no_stun"] = True
        else:  # X-Ray-Shades: see into bushes in Super charge area for 12s
            u["xray_until"] = tick + 60
        return

    if hero == "nani":
        if gidx == 0:  # Warpin' Time: teleport to Peep's location (or aim)
            pt = u.pop("peep_pos", None) or sim.advance(u["pos"], aim, min(6.0, d))
            tp = clamp_pos(sim, pt)
            if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
                u["pos"] = tp
            u["peep_until"] = 0
        else:  # Return to Sender: 2s reflect 80% of first hit
            u["return_sender_until"] = tick + 10
        return

    if hero == "gigi":
        if gidx == 0:  # Longer Strings: bigger super charging area for 5s
            u["gigi_big_ring_until"] = tick + 25
        else:  # Disappearing Act: 3s team stealth area
            sim.add_zone(state, u["pos"], 3.2, side, "stealth", tick + 15, 0, uid)
        return

    if hero == "shade":
        if gidx == 0:  # Longarms: next main attack +50% range
            u["shade_longarms"] = True
        else:  # Jump Scare: short jump + fear 1s on landing
            dash_to(3.0, ignore_wall=True)
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.5:
                    e["fear_until"] = max(e.get("fear_until", 0), tick + 5)
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.0)
        return

    if hero == "belle":
        if gidx == 0:  # Nest Egg: ground trap 684 dmg + 3s slow
            sim.add_zone(state, u["pos"], 1.8, side, "belle_trap", tick + 100, 684, uid)
        else:  # Reverse Polarity: next Electro-Bolt bounces off walls
            u["belle_bounce"] = True
        return

    if hero == "lily":
        if gidx == 0:  # Vanish: enter Shadow Realm for 3s
            u["realm_until"] = tick + 15
        else:  # Repot: next Super is thrown & teleports to destination
            u["lily_repot"] = True
        return

    if hero == "kaze":
        u["kaze_form"] = "ninja" if u.get("kaze_form", "geisha") == "geisha" else "geisha"
        if gidx == 0:  # Gracious Host: +30% speed 2.5s
            u["speed_until"] = max(u.get("speed_until", 0), tick + 13)
        else:  # Hensojutsu: short invisibility
            u["stealth_until"] = max(u.get("stealth_until", 0), tick + 10)
        return

    if hero == "alli":
        if gidx == 0:  # Feed the Gators: next attack heals 100% of dmg dealt
            u["alli_lifesteal"] = True
        else:  # Cold-Blooded: enraged for 4s if enemy visible
            if any(eid[0] != side and sim.is_detected(state, eid, side) for eid in alive):
                u["enraged_until"] = max(u.get("enraged_until", 0), tick + 20)
                u["tracked_enemies"] = [eid for eid in alive if eid[0] != side]
        return

    if hero == "angelo":
        if gidx == 0:  # Stinging Flight: jump + drain 660 HP from nearby enemies
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.6:
                    hits[eid] = hits.get(eid, 0) + 660
                    apply_heal(sim, u, u, 660, tick)
            dash_to(4.0, ignore_wall=True)
        else:  # Master Fletcher: next arrow pierces enemies & walls
            u["angelo_pierce"] = True
        return

    if hero == "cordelius":
        if gidx == 0:  # Replanting: jump over terrain
            dash_to(3.0, ignore_wall=True)
        else:  # Poison Mushroom: next attack mutes 1s
            u["cord_mute_shot"] = True
        return

    if hero == "darryl":
        if gidx == 0:  # Recoiling Rotator: radial shots 600 dmg + 25% super on hit
            for k in range(8):
                ang = k * (math.pi / 4)
                fire_bullet(600, reach=6.0, speed=13.0, vec=[math.cos(ang), math.sin(ang)], extra={"charge_gain": 25})
        else:  # Tar Barrel: 5s slowing area around Darryl
            sim.add_zone(state, u["pos"], 2.8, side, "slow_damage", tick + 25, 0, uid)
        return

    if hero == "doug":
        if gidx == 0:  # Double Sausage: next attack only heals allies x2
            u["doug_gadget"] = "heal2"
        else:  # Extra Mustard: next attack only damages enemies x2
            u["doug_gadget"] = "dmg2"
        return

    if hero == "berry":
        if gidx == 0:  # Friendship is Great: knockback enemies & heal nearby allies 1040
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.0:
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.2)
            for oid, ally in alive.items():
                if oid[0] == side and sim.distance(u["pos"], ally["pos"]) <= 3.5:
                    apply_heal(sim, u, ally, 1040, tick)
        else:  # Secret Formula: extra scoop longer puddle (uses ammo)
            if u["ammo"] > 0:
                u["ammo"] -= 1
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(6.33, d)))
            sim.add_zone(state, pt, 2.2, side, "heal_damage", tick + 40, 850, uid)
        return

    if hero == "janet":
        if gidx == 0:  # Drop the Bass: speaker dealing 220 dps until destroyed
            sim.add_zone(state, u["pos"], 4.5, side, "damage", tick + 40, 220, uid)
        else:  # Backstage Pass: next attack pushes Janet back over walls
            u["janet_backstage"] = True
        return

    if hero == "clancy":
        if gidx == 0:  # Snappy Shooting: double tokens for 5s
            u["clancy_double_tokens_until"] = tick + 25
        else:  # Tactical Retreat: dash & reload 1 ammo
            dash_to(3.0)
            u["ammo"] = min(unit_max_ammo(sim, "clancy", u), u["ammo"] + 1)
        return

    if hero == "tara":
        if gidx == 0:  # Psychic Enhancer: reveal all enemies in bushes for 4s
            state.setdefault("team_reveal_until", {})[side] = tick + 20
        else:  # Support from Beyond: 3 weak shadows for 6s
            for off in (-0.7, 0.0, 0.7):
                state.setdefault("summons", []).append({
                    "kind": "tara_shadow", "side": side, "owner": uid,
                    "pos": clamp_pos(sim, [u["pos"][0] + off, u["pos"][1]]),
                    "hp": 1000, "max_hp": 1000, "speed": 3.0, "range": 1.4, "dmg": 600,
                    "cd": 4, "next_atk": tick + 2, "over_wall": False, "until": tick + 30,
                })
        return

    if hero == "lumi":
        stars = u.get("morning_stars", [])
        pts = stars if stars else [u["pos"]]
        if gidx == 0:  # Hit the Lights: ignite morning stars 360 dps for 3.9s
            for pt in pts:
                sim.add_zone(state, pt, 2.2, side, "damage", tick + 20, 360, uid)
        else:  # Grim and Frostbitten: freezing winds 3s
            for pt in pts:
                sim.add_zone(state, pt, 2.5, side, "slow_damage", tick + 15, 100, uid)
        return

    if hero == "cosmo":
        if gidx == 0:  # Planetary Pushback: knock enemies back from targeted area
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(6.0, d)))
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(pt, e["pos"]) <= 3.0:
                    sim.knockback(state, e, [e["pos"][i] - pt[i] for i in range(2)], 2.5)
        else:  # Telescope Trap: 6s reveal + root/anti-mobility zone
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(7.0, d)))
            sim.add_zone(state, pt, 3.2, side, "reveal_root", tick + 30, 0, uid)
        return

    if hero == "sprout":
        if gidx == 0:  # Garden Mulcher: consume nearby bush to restore 1920 HP
            if sim.inside_cover(state, u["pos"]) or state["geometry"]["cover"]:
                apply_heal(sim, u, u, 1920, tick)
        else:  # Transplant: destroy current Hedge & instantly fill Super
            tw = state.get("temp_walls", [])
            removed = [item["rect"] for item in tw if item.get("owner") == uid]
            if removed:
                state["geometry"]["walls"] = [w for w in state["geometry"]["walls"] if w not in removed]
                state["temp_walls"] = [item for item in tw if item.get("owner") != uid]
            u["super"] = 100
        return

    if hero == "maisie":
        if gidx == 0:  # Disengage!: blast ground stunning 0.5s + dash forward
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.6:
                    e["stun_until"] = max(e.get("stun_until", 0), tick + 3)
            dash_to(3.0)
        else:  # Finish Them!: +1 ammo & next rocket +30% target missing HP
            u["ammo"] = min(unit_max_ammo(sim, "maisie", u), u["ammo"] + 1)
            u["maisie_finish"] = True
        return

    if hero == "glowy":
        if gidx == 0:  # Slippery Savior: dash & heal self+allies 2500 on arrival
            dash_to(3.2)
            for oid, ally in alive.items():
                if oid[0] == side and sim.distance(u["pos"], ally["pos"]) <= 3.0:
                    apply_heal(sim, u, ally, 2500, tick)
        else:  # More Lumens!: double tether dmg/heal for 2.5s
            u["lumens_until"] = tick + 13
        return

    if hero == "draco":
        if gidx == 0:  # Upper Cut: next Lance Stab tosses enemy up (stun)
            u["draco_uppercut"] = True
        else:  # Last Stand: cannot fall below 1 HP for 2s
            u["last_stand_until"] = tick + 10
        return

    if hero == "bolt":
        if gidx == 0:  # Oil Change: 2000-4000 shield based on speed
            spd_ratio = min(1.0, u.get("roll_distance", 0) / 8.0)
            u["decay_shield"] = round(2000 + 2000 * spd_ratio)
            u["decay_rate"] = 120
        else:  # Bouncy Ball: jump + AoE + break terrain + lose speed
            dash_to(4.0, ignore_wall=True)
            sim.break_terrain(state, u["pos"], 2.0)
            u["roll_distance"] = 0
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.4:
                    hits[eid] = hits.get(eid, 0) + 1400
        return

    if hero == "chuck":
        if gidx == 0:  # Rerouting: remove nearest post & +50% Super
            posts = u.get("chuck_posts", [])
            if posts:
                posts.pop()
            sim.add_charge(u, 50)
        else:  # Ghost Train: next Super goes through walls
            u["chuck_ghost_until"] = tick + 40
        return

    if hero == "bonnie":
        if gidx == 0:  # Sugar Rush: +30% speed & reload for 5s
            u["sugar_rush_until"] = tick + 25
        else:  # Crash Test: dash + knockback + 2320 dmg
            start = u["pos"][:]
            dash_to(3.0)
            for eid, e in alive.items():
                if eid[0] != side and sim.circle_t(start, u["pos"], e["pos"], radius=1.2) is not None:
                    hits[eid] = hits.get(eid, 0) + 2320
                    sim.knockback(state, e, direction, 2.0)
        return

    if hero == "meeple":
        if gidx == 0:  # Mansions of Meeple: next attack creates dice tower walls & 1000 dmg
            u["meeple_mansion"] = True
        else:  # Ragequit: stun & knockback nearby enemies (stronger at low HP)
            hp_miss = 1.0 - u["hp"] / max(1, max_hp)
            st = round(3 + 5 * hp_miss)
            kb = 1.8 + 1.5 * hp_miss
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.0:
                    e["stun_until"] = max(e.get("stun_until", 0), tick + st)
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], kb)
        return

    if hero == "barley":
        if gidx == 0:  # Sticky Syrup Mixer: slowing puddle around Barley
            sim.add_zone(state, u["pos"], 2.8, side, "slow_damage", tick + 20, 100, uid)
        else:  # Herbal Tonic: healing zone 810/s
            sim.add_zone(state, u["pos"], 2.8, side, "heal", tick + 25, 810, uid)
        return

    if hero == "willow":
        if gidx == 0:  # Spellbound: next attack +600 dmg & instant
            u["willow_spellbound"] = True
        else:  # Dive: untargetable for 2s (firing cancels dive early)
            u["dive_until"] = tick + 10
        return

    if hero == "moe":
        if gidx == 0:  # Dodgy Digging: +50% Super charge rate for 5s
            u["charge_boost_until"] = tick + 25
            u["charge_boost_mult"] = 1.50
        else:  # Rat Race: dash breaking walls & knocking back
            start = u["pos"][:]
            dash_to(3.5, ignore_wall=True)
            sim.break_terrain(state, u["pos"], 1.8)
            for eid, e in alive.items():
                if eid[0] != side and sim.circle_t(start, u["pos"], e["pos"], radius=1.2) is not None:
                    sim.knockback(state, e, direction, 2.0)
        return

    if hero == "grom":
        if gidx == 0:  # Watchtower: bush-sight zone
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(5.0, d)))
            sim.add_zone(state, pt, 5.5, side, "watchtower", tick + 50, 0, uid)
        else:  # Radio Check: next attack fires 3 Buds in succession
            u["grom_radio"] = True
        return

    if hero == "meg":
        if gidx == 0:  # Jolting Volts: heal 518/s for 5s
            u["hot_hps"] = 518
            u["hot_until"] = tick + 25
        else:  # Repurpose: eject mecha forward 1600 dmg + charge super
            fire_bullet(1600, reach=7.0, speed=12.0, pierce=True)
            sim.add_charge(u, 45)
        return

    if hero == "rt":
        if gidx == 0:  # Out of Line: instantly charges Super
            u["super"] = 100
        else:  # Hacks!: trigger all active R-T marks
            for eid, e in alive.items():
                if eid[0] != side and "rt" in e.get("marks", {}):
                    e["marks"].pop("rt", None)
                    hits[eid] = hits.get(eid, 0) + 1400
        return

    if hero == "ruffs":
        if gidx == 0:  # Take Cover: 3 sandbag cover summons
            for off in (-0.8, 0.0, 0.8):
                state.setdefault("summons", []).append({
                    "kind": "sandbag", "side": side, "owner": uid,
                    "pos": clamp_pos(sim, [u["pos"][0] + direction[0] * 1.4, u["pos"][1] + off]),
                    "hp": round(max_hp * 0.40), "max_hp": round(max_hp * 0.40),
                    "speed": 0.0, "range": 0.0, "dmg": 0, "cd": 99, "next_atk": tick + 99, "over_wall": False,
                })
        else:  # Air Support: barrage around nearest enemy (1200 dmg)
            enemies = [(sim.distance(u["pos"], e["pos"]), eid, e) for eid, e in alive.items() if eid[0] != side]
            if enemies:
                _, eid, e = min(enemies)
                sim.add_zone(state, e["pos"], 2.4, side, "damage", tick + 15, 1200, uid)
        return

    if hero == "gene":
        if gidx == 0:  # Lamp Blowout: push back close enemies & heal 10% if hit
            hit_any = False
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.2:
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.5)
                    hit_any = True
            if hit_any:
                apply_heal(sim, u, u, round(max_hp * 0.10), tick)
        else:  # Vengeful Spirits: homing missiles at visible enemies (up to 1600)
            for eid, e in alive.items():
                if eid[0] != side and sim.is_detected(state, eid, side) and sim.distance(u["pos"], e["pos"]) <= 12.0:
                    dist_e = sim.distance(u["pos"], e["pos"])
                    dmg = round(min(1600, 400 + 120 * dist_e))
                    ed = max(0.03, dist_e)
                    fire_bullet(dmg, reach=12.0, speed=14.0, over_wall=True,
                                vec=[(e["pos"][i] - u["pos"][i]) / ed for i in range(2)], extra={"homing": True})
        return

    if hero == "sy":
        if gidx == 0:  # Sleep Stimulator: immobile sleep 1.5s & full heal (firing wakes early)
            u["root_until"] = max(u.get("root_until", 0), tick + 8)
            u["sleep_heal_at"] = tick + 8
        else:  # Sweet Dreams: next attack puts enemy to sleep 1s
            u["sandy_sleep_shot"] = True
        return

    if hero == "finx":
        if gidx == 0:  # Back to the Finxture: return to pos & ammo from 3s ago
            ph = u.get("pos_hist", [])
            if ph:
                _, old_pos, old_ammo = ph[0]
                u["pos"] = clamp_pos(sim, old_pos)
                u["ammo"] = min(unit_max_ammo(sim, "finx", u), old_ammo)
        else:  # No Escape: next attack time-freezes enemy 2s (stun+invuln)
            u["finx_freeze_shot"] = True
        return

    if hero == "damian":
        if gidx == 0:  # Spiritual Healing: throw mic, teammate picks up for 3200 HP
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(6.0, d)))
            state.setdefault("pickups", []).append({
                "kind": "damian_mic", "pos": pt, "side": side, "owner": uid, "until": tick + 60,
            })
        else:  # Wall of Sound: temporary wall of amps
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(4.0, d)))
            rect = [round(pt[0] - 0.5, 2), round(pt[1] - 1.0, 2), 1.0, 2.0]
            if sim.place_wall(state, rect):
                state.setdefault("temp_walls", []).append({"rect": rect, "until": tick + 25, "owner": uid, "side": side})
        return

    if hero == "ash":
        if gidx == 0:  # Chill Pill: consume rage to heal up to 3540
            ratio = u.get("rage", 0.0) / 100.0
            u["rage"] = 0.0
            apply_heal(sim, u, u, round(3540 * max(0.2, ratio)), tick)
        else:  # Rotten Banana: lose 5% HP & gain 40% rage
            u["hp"] = max(1, u["hp"] - round(max_hp * 0.05))
            u["rage"] = min(100.0, u.get("rage", 0.0) + 40.0)
            u["last_rage_tick"] = tick
        return

    if hero == "juju":
        if gidx == 0:  # Voodoo Chile: next attack has all 3 elements
            u["juju_all_elements"] = True
        else:  # Elementalist: buff by current terrain
            if sim.inside_cover(state, u["pos"]):
                u["stealth_until"] = max(u.get("stealth_until", 0), tick + 15)
            elif in_water(state, u["pos"]):
                u["speed_until"] = max(u.get("speed_until", 0), tick + 15)
            else:
                u["juju_earth_until"] = tick + 15
        return

    if hero == "eve":
        if gidx == 0:  # Gotta Go!: jump away & leave hatchling
            dash_to(3.5, ignore_wall=True)
            state.setdefault("summons", []).append({
                "kind": "hatchling", "side": side, "owner": uid, "pos": u["pos"][:],
                "hp": 2200, "max_hp": 2200, "speed": 3.0, "range": 1.4, "dmg": 900,
                "cd": 4, "next_atk": tick + 2, "over_wall": False,
            })
        else:  # Motherly Love: hatchlings heal allies instead
            for sm in state.get("summons", ()):
                if sm.get("owner") == uid and sm["kind"] == "hatchling" and sm["hp"] > 0:
                    sm["heal_allies"] = True
            apply_heal(sim, u, u, 1200, tick)
        return

    if hero == "larrylawrie":
        lawrie = next((sm for sm in state.get("summons", ()) if sm.get("owner") == uid and sm["kind"] == "lawrie" and sm["hp"] > 0), None)
        if gidx == 0:  # Order: Swap weapons
            u["larry_swapped"] = not u.get("larry_swapped", False)
        else:  # Order: Fall Back: dash toward Lawrie & heal both 25%
            if lawrie:
                mid = [(u["pos"][0] + lawrie["pos"][0]) / 2, (u["pos"][1] + lawrie["pos"][1]) / 2]
                u["pos"] = clamp_pos(sim, mid)
                lawrie["pos"] = clamp_pos(sim, mid)
                lawrie["hp"] = min(lawrie["max_hp"], lawrie["hp"] + round(lawrie["max_hp"] * 0.25))
            apply_heal(sim, u, u, round(max_hp * 0.25), tick)
        return

    if hero == "hank":
        if gidx == 0:  # Water Balloons: next Balloon Blast slows 3s
            u["hank_slow_shot"] = True
        else:  # Barricade: 40% DR for 3s
            u["barricade_until"] = tick + 15
        return

    if hero == "lola":
        ego = next((sm for sm in state.get("summons", ()) if sm.get("owner") == uid and sm["kind"] == "ego" and sm["hp"] > 0), None)
        if gidx == 0:  # Freeze Frame: Ego stops & 50% shield 4s
            if ego:
                ego["freeze_until"] = tick + 20
                ego["shield_until"] = tick + 20
        else:  # Stunt Double: swap positions with Ego & heal 1600
            if ego:
                u["pos"], ego["pos"] = ego["pos"][:], u["pos"][:]
            apply_heal(sim, u, u, 1600, tick)
        return

    if hero == "trunk":
        if gidx == 0:  # For the Queen!: spread ants in large area
            sim.add_zone(state, u["pos"], 4.0, side, "ants", tick + 50, 0, uid)
            state["zones"][-1]["dmg_reduce"] = (sp_idx(u) == 0)
            state["zones"][-1]["scout"] = (sp_idx(u) == 1)
        else:  # Worker Ants: heal from first damage taken in 2s
            u["worker_ants_until"] = tick + 10
        return

    if hero == "charlie":
        if gidx == 0:  # Spiders: 3 seeking spiders
            for off in (-0.7, 0.0, 0.7):
                state.setdefault("summons", []).append({
                    "kind": "spider", "side": side, "owner": uid,
                    "pos": clamp_pos(sim, [u["pos"][0] + off, u["pos"][1]]),
                    "hp": 1400, "max_hp": 1400, "speed": 3.1, "range": 1.3, "dmg": 700,
                    "cd": 4, "next_atk": tick + 2, "over_wall": False, "until": tick + 50,
                })
        else:  # Personal Space: cocoon self & heal 50%
            u["invuln_until"] = tick + 10
            u["root_until"] = tick + 10
            apply_heal(sim, u, u, round(max_hp * 0.50), tick)
        return

    if hero == "rosa":
        if gidx == 0:  # Grow Light: grow 3x3 bush patch around Rosa
            rx = max(0.5, min(sim.WIDTH - 3.5, u["pos"][0] - 1.5))
            ry = max(0.5, min(sim.HEIGHT - 3.5, u["pos"][1] - 1.5))
            state["geometry"]["cover"].append([round(rx, 2), round(ry, 2), 3.0, 3.0])
        else:  # Unfriendly Bushes: all enemies in bushes take 300 dmg & 3s slow
            for eid, e in alive.items():
                if eid[0] != side and sim.inside_cover(state, e["pos"]):
                    hits[eid] = hits.get(eid, 0) + 300
                    e["slow_until"] = max(e.get("slow_until", 0), tick + 15)
        return

    if hero == "ziggy":
        if gidx == 0:  # Electric Shuffle: lightning strikes every 1s for 5s
            u["shuffle_until"] = tick + 25
        else:  # Now You See Me...: next lightning teleports Ziggy
            u["ziggy_tp"] = True
        return

    if hero == "buster":
        if gidx == 0:  # Utility Belt: heal 1200 per ally in charge area
            allies_near = [ally for oid, ally in alive.items() if oid[0] == side and sim.distance(u["pos"], ally["pos"]) <= 3.5]
            heal_amt = 1200 * max(1, len(allies_near) - 1)
            for ally in allies_near:
                apply_heal(sim, u, ally, heal_amt, tick)
        else:  # Slo-Mo Replay: next Lens Flare pulls enemies
            u["buster_pull"] = True
        return

    if hero == "jacky":
        if gidx == 0:  # Pneumatic Booster: +25% speed for 4s
            u["speed_until"] = max(u.get("speed_until", 0), tick + 20)
        else:  # Rebuild: rebuild small wall cover nearby
            rect = [round(u["pos"][0] + 1.0, 2), round(u["pos"][1] - 0.5, 2), 1.0, 1.0]
            sim.place_wall(state, rect)
        return

    if hero == "ollie":
        if gidx == 0:  # Regulate: jump + hypnotize 1s on landing
            dash_to(3.0, ignore_wall=True)
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.6:
                    e["stun_until"] = max(e.get("stun_until", 0), tick + 5)
                    sim.knockback(state, e, [u["pos"][i] - e["pos"][i] for i in range(2)], 1.2)
        else:  # All Eyez on Me: next attack hypnotizes 1s
            u["ollie_hypno"] = True
        return

    if hero == "pam":
        if gidx == 0:  # Pulse Modulator: turret heals allies inside for 2000
            tur = next((sm for sm in state.get("summons", ()) if sm["kind"] == "pam_turret" and sm["owner"] == uid and sm["hp"] > 0), None)
            center = tur["pos"] if tur else u["pos"]
            for oid, ally in alive.items():
                if oid[0] == side and sim.distance(center, ally["pos"]) <= 3.5:
                    apply_heal(sim, u, ally, 2000, tick)
        else:  # Scrapsucker: next attack steals enemy ammo
            u["pam_scrapsucker"] = True
        return

    if hero == "wendy":
        if gidx == 0:  # Wind-Powered: short jump
            dash_to(3.2, ignore_wall=True)
        else:  # Green Grenade: slow & anti-heal grenade
            fire_bullet(800, reach=7.0, speed=11.0, over_wall=True, aoe_r=2.0, slow=12, extra={"antiheal": 15})
        return

    if hero == "sam":
        kn = next((pk for pk in state.get("pickups", ()) if pk["kind"] == "knuckles" and pk["owner"] == uid), None)
        if gidx == 0:  # Magnetic Field: pull nearby enemies toward knuckles
            center = kn["pos"] if kn else u["pos"]
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(center, e["pos"]) <= 3.5:
                    sim.knockback(state, e, [center[i] - e["pos"][i] for i in range(2)], 2.0)
        else:  # Pulse Repellent: next deployed knuckles knocks back enemies
            u["sam_repellent"] = True
        return

    if hero == "jaeyong":
        if gidx == 0:  # Weekend Warrior: AoE dmg & +25% main attack dmg 5s
            u["weekend_until"] = tick + 25
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.0:
                    hits[eid] = hits.get(eid, 0) + 1200
        else:  # Time for a Slow Song: slow around & slowing trails 5s
            u["jaeyong_slow_until"] = tick + 25
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.5:
                    e["slow_until"] = max(e.get("slow_until", 0), tick + 10)
        return

    if hero == "rey":
        if gidx == 0:  # Queen's Gambit: 5-fan knockback
            base_ang = math.atan2(direction[1], direction[0])
            for k in range(5):
                ang = base_ang + (k - 2) * 0.18
                fire_bullet(900, reach=8.0, speed=15.0, kb=1.5, vec=[math.cos(ang), math.sin(ang)])
        else:  # Rey Lopez: throw mark & slow
            fire_bullet(1000, reach=8.5, speed=13.0, over_wall=True, slow=10, aoe_r=1.8)
        return

    if hero == "ruby":
        if gidx == 0:  # Shuffle and Cut: split projectile healing allies & % dmg enemies
            fire_bullet(1200, reach=8.0, speed=13.0, extra={"ruby_pct": 0.12, "heal_ally": 1000, "split_on_hit": 2})
        else:  # Stack the Deck: 4 bouncing knockback cards
            base_ang = math.atan2(direction[1], direction[0])
            for k in range(4):
                ang = base_ang + (k - 1.5) * 0.20
                fire_bullet(800, reach=8.0, speed=14.0, bounces=1, kb=1.4, vec=[math.cos(ang), math.sin(ang)])
        return


def _hit_non_heroes(sim, state, side, center, radius, dmg, tick):
    """Apply melee/AoE basic attack damage to enemy summons and Heist safe."""
    hit = False
    for sm in state.get("summons", []):
        if sm["side"] != side and sm["hp"] > 0 and sim.distance(center, sm["pos"]) <= radius + 0.4:
            sm["hp"] = max(0, sm["hp"] - round(dmg))
            hit = True
    if state["mode"] == "heist":
        esafe = state["heist_state"]["safes"][sim.other(side)]
        if sim.distance(center, esafe["pos"]) <= radius + 0.85:
            if sim.damage_safe(state, sim.other(side), round(dmg), tick) > 0:
                hit = True
    return hit


def _hit_non_heroes_seg(sim, state, side, p0, p1, radius, dmg, tick):
    """Apply dash-attack damage along segment p0->p1 to enemy summons and Heist safe."""
    hit = False
    for sm in state.get("summons", []):
        if sm["side"] != side and sm["hp"] > 0 and sim.circle_t(p0, p1, sm["pos"], radius=radius) is not None:
            sm["hp"] = max(0, sm["hp"] - round(dmg))
            hit = True
    if state["mode"] == "heist":
        esafe = state["heist_state"]["safes"][sim.other(side)]
        if sim.circle_t(p0, p1, esafe["pos"], radius=radius + 0.55) is not None:
            if sim.damage_safe(state, sim.other(side), round(dmg), tick) > 0:
                hit = True
    return hit


def execute_attack(sim, state, uid, u, aim, alive, bullets, tick, hits, full_ammo_shot, reach, damage, speed, is_hyper):
    """Authentic per-hero main attack patterns for all 111 heroes.
    Returns True if handled specifically, False to use the standard single-projectile path.
    """
    hero = u["hero"]
    sidx = sp_idx(u)
    side = uid[0]
    mechs = sim.hero_mechs(hero)
    d = sim.distance(u["pos"], aim)
    if d < 0.03:
        return True
    direction = [(aim[i] - u["pos"][i]) / d for i in range(2)]
    base_ang = math.atan2(direction[1], direction[0])
    base_dmg = max(1, sim.roster_stats(hero)[3])
    scale = damage / base_dmg

    # Apply outgoing damage multipliers (Ash rage, Crow Extra Toxic, Lou Hypothermia, etc.)
    out_mult = unit_outgoing_damage_mult(sim, state, uid, u, tick)
    damage = round(damage * out_mult)
    scale = damage / base_dmg

    def mk_b(dmg, vec=None, left=None, spd=None, pierce=None, over_wall=None, bounces=0,
             start_tick=0, aoe_r=0.0, spawn_zone=None, kb=0.0, cg=20, extra=None):
        b = {
            "pos": u["pos"][:], "origin": u["pos"][:], "vec": vec or direction,
            "left": reach if left is None else left, "reach": reach,
            "speed": speed if spd is None else spd, "damage": round(dmg),
            "side": side, "owner": uid, "hero": hero,
            "over_wall": ("over_wall" in mechs) if over_wall is None else over_wall,
            "pierce": ("pierce" in mechs) if pierce is None else pierce,
            "bounces": bounces, "hit": [], "is_super": False, "hyper": is_hyper,
            "aoe_r": aoe_r, "spawn_zone": spawn_zone, "knockback": kb, "charge_gain": cg,
            "start_tick": start_tick,
        }
        if extra:
            b.update(extra)
        bullets.append(b)

    # --- Edgar: 2 separate punches with lifesteal (+30% with Fisticuffs) ---
    if hero == "edgar":
        ls = 0.455 if sidx == 1 else 0.35
        for bi in range(2):
            mk_b(1080 * scale, start_tick=tick + bi, cg=14, extra={"lifesteal_ratio": ls})
        return True

    # --- Colt: 6-bullet sequential burst (+11% range & bullet speed with Magnum Special) ---
    if hero == "colt":
        r = reach * (1.11 if sidx == 1 else 1.0)
        sp = speed * (1.11 if sidx == 1 else 1.0)
        for bi in range(6):
            mk_b(720 * scale, left=r, spd=sp, start_tick=tick + (bi // 2), cg=6)
        return True

    # --- Shelly: 5-pellet fan (narrow & 10-tile range with Clay Pigeons) ---
    if hero == "shelly":
        cp = u.get("clay_pigeons_shots", 0) > 0
        if cp:
            u["clay_pigeons_shots"] -= 1
        r = 10.0 if cp else reach
        spread = 0.10 if cp else 0.42
        for pi in range(5):
            ang = base_ang + (pi - 2) * (spread / 4.0)
            mk_b(600 * scale, vec=[math.cos(ang), math.sin(ang)], left=r, cg=6)
        return True

    # --- Bull: 5-pellet fan ---
    if hero == "bull":
        for pi in range(5):
            ang = base_ang + (pi - 2) * (0.48 / 4.0)
            mk_b(880 * scale, vec=[math.cos(ang), math.sin(ang)], cg=6)
        return True

    # --- Crow: 3-dagger poison fan ---
    if hero == "crow":
        for pi in range(3):
            ang = base_ang + (pi - 1) * 0.15
            mk_b(640 * scale, vec=[math.cos(ang), math.sin(ang)], cg=9, over_wall=False,
                 extra={"crow_poison": True, "extra_toxic": (sidx == 0), "carrion": (sidx == 1)})
        return True

    # --- Leon: 4-blade sequential fan ---
    if hero == "leon":
        for pi in range(4):
            ang = base_ang + (pi - 1.5) * 0.075
            mk_b(960 * scale, vec=[math.cos(ang), math.sin(ang)], start_tick=tick + (pi // 2), cg=7)
        return True

    # --- Griff: authentic 3 waves x 3 coins = 9 coins (560 each = 5040 max; Keep the Change speeds up volley) ---
    if hero == "griff":
        spread = 0.30
        for r_i in range(3):
            st = tick if (sidx == 0 and r_i < 2) else tick + (r_i // 2)
            for c_i in range(3):
                ang = base_ang + (c_i - 1) * (spread / 2.0)
                mk_b(560 * scale, vec=[math.cos(ang), math.sin(ang)], start_tick=st, cg=4)
        return True

    # --- Rico: 5 bouncing bullets (Super Bouncy +240 after first bounce) ---
    if hero == "rico":
        for bi in range(5):
            mk_b(640 * scale, bounces=2, start_tick=tick + (bi // 2), cg=6,
                 extra={"super_bouncy": (sidx == 0)})
        return True

    # --- 8-Bit: 6 sequential lasers ---
    if hero == "8bit":
        for bi in range(6):
            mk_b(640 * scale, start_tick=tick + (bi // 2), cg=6)
        return True

    # --- Max: 4 sequential bolts ---
    if hero == "max":
        for bi in range(4):
            mk_b(640 * scale, start_tick=tick + (bi // 2), cg=7, extra={"max_extend": (sidx == 0)})
        return True

    # --- Bo: 3 sequential arrows ---
    if hero == "bo":
        for bi in range(3):
            ang = base_ang + (bi - 1) * 0.07
            mk_b(1400 * scale, vec=[math.cos(ang), math.sin(ang)], start_tick=tick + bi, aoe_r=0.9, cg=10)
        return True

    # --- Gale: 6 parallel snowballs ---
    if hero == "gale":
        perp = [-direction[1], direction[0]]
        for bi in range(6):
            off = (bi - 2.5) * 0.35
            b = {
                "pos": [u["pos"][0] + perp[0] * off, u["pos"][1] + perp[1] * off],
                "origin": u["pos"][:], "vec": direction, "left": reach, "reach": reach,
                "speed": speed, "damage": round(560 * scale), "side": side, "owner": uid, "hero": hero,
                "over_wall": False, "pierce": False, "bounces": 0, "hit": [], "is_super": False, "hyper": is_hyper,
                "charge_gain": 5, "super_slow": 3 if sidx == 1 else 0,
            }
            bullets.append(b)
        return True

    # --- Otis: 3 ink drops (4 with Ink Refills); Phat Splatter puddle ---
    if hero == "otis":
        if u.pop("otis_splatter", False):
            mk_b(1250 * scale, aoe_r=1.6, spawn_zone=("damage", 1.8, 19, 330), cg=16)
            return True
        n = 4 if sidx == 1 else 3
        for bi in range(n):
            mk_b(920 * scale, start_tick=tick + (bi // 2), cg=9)
        return True

    # --- Lola: 6 star projectiles (synced with Ego if present) ---
    if hero == "lola":
        for bi in range(6):
            mk_b(560 * scale, start_tick=tick + (bi // 2), cg=5)
        ego = next((sm for sm in state.get("summons", ()) if sm.get("owner") == uid and sm["kind"] == "ego" and sm["hp"] > 0), None)
        if ego:
            close_mult = 0.50 if sim.distance(u["pos"], ego["pos"]) <= 3.5 else 1.0
            for bi in range(6):
                bullets.append({
                    "pos": ego["pos"][:], "origin": ego["pos"][:], "vec": direction,
                    "left": reach, "reach": reach, "speed": speed, "damage": round(560 * scale * close_mult),
                    "side": side, "owner": uid, "hero": "lola", "over_wall": False, "pierce": False,
                    "bounces": 0, "hit": [], "is_super": False, "hyper": is_hyper, "start_tick": tick + (bi // 2),
                    "heal_ally": 224 if sidx == 1 else 0, "charge_gain": 3,
                })
        return True

    # --- Pam: 9 scrap pellets in fan ---
    if hero == "pam":
        steal = u.pop("pam_scrapsucker", False)
        for bi in range(9):
            ang = base_ang + ((bi % 3) - 1) * 0.14
            mk_b(520 * scale, vec=[math.cos(ang), math.sin(ang)], start_tick=tick + (bi // 3), cg=4,
                 extra={"pam_hug": (sidx == 0), "steal_ammo": steal})
        return True

    # --- Tara: 3 piercing cards ---
    if hero == "tara":
        for pi in range(3):
            ang = base_ang + (pi - 1) * 0.14
            mk_b(960 * scale, vec=[math.cos(ang), math.sin(ang)], pierce=True, cg=9)
        return True

    # --- El Primo: 4 sequential punches ---
    if hero == "elprimo":
        for bi in range(4):
            mk_b(760 * scale, pierce=True, start_tick=tick + (bi // 2), cg=7)
        return True

    # --- Rosa: 3 piercing punches (+300 during Super with Thorny Gloves) ---
    if hero == "rosa":
        bonus = 300 if (sidx == 1 and u.get("rosa_shield_until", 0) > tick) else 0
        for bi in range(3):
            mk_b((920 + bonus) * scale, pierce=True, start_tick=tick + (bi // 2), cg=9)
        return True

    # --- Buzz: 5 short whistles ---
    if hero == "buzz":
        for bi in range(5):
            ang = base_ang + (bi - 2) * 0.10
            mk_b(840 * scale, vec=[math.cos(ang), math.sin(ang)], pierce=True, start_tick=tick + (bi // 2), cg=6)
        return True

    # --- Darryl: 2 shotgun volleys of 5 pellets ---
    if hero == "darryl":
        for wave in range(2):
            for pi in range(5):
                ang = base_ang + (pi - 2) * 0.09
                mk_b(480 * scale, vec=[math.cos(ang), math.sin(ang)], start_tick=tick + wave, cg=4)
        return True

    # --- Lou: 3 sequential snowcones ---
    if hero == "lou":
        for bi in range(3):
            mk_b(880 * scale, start_tick=tick + bi, cg=9, extra={"lou_cone": True, "cold_snap": (sidx == 0), "hypo": (sidx == 1)})
        return True

    # --- Cordelius: 2 sequential mushrooms (Comboshrooms +20% on 2nd hit) ---
    if hero == "cordelius":
        mute = u.pop("cord_mute_shot", False)
        for bi in range(2):
            mk_b(1400 * scale, start_tick=tick + bi, cg=13,
                 extra={"combo_shroom": (bi == 1 and sidx == 0), "mute_ticks": 5 if mute else 0})
        return True

    # --- Starr Nova: 2 bolts normal / sword slash while transformed ---
    if hero == "starrnova":
        heal_a = 384 if sidx == 1 else 0
        if u.get("nova_form_until", 0) > tick:
            mk_b(2200 * scale, left=3.5, pierce=True, cg=18, extra={"lifesteal_ratio": 0.30, "nova_hit": True, "heal_ally": heal_a})
        else:
            for bi in range(2):
                mk_b(1100 * scale, start_tick=tick + bi, cg=11, extra={"heal_ally": heal_a})
        return True

    # --- Ruffs: 2 bouncing lasers ---
    if hero == "ruffs":
        for off in (-0.06, 0.06):
            ang = base_ang + off
            mk_b(1200 * scale, vec=[math.cos(ang), math.sin(ang)], bounces=2, cg=11)
        return True

    # --- Eve: 3 eggs of increasing size (reversed with Unnatural Order) ---
    if hero == "eve":
        dmgs = [1100, 900, 740] if sidx == 0 else [740, 900, 1100]
        big_i = 0 if sidx == 0 else 2
        for bi, ed in enumerate(dmgs):
            mk_b(ed * scale, start_tick=tick + bi, cg=9,
                 extra={"eve_big": (bi == big_i and sidx == 1)})
        return True

    # --- Finx: 3 bolts (center highest) ---
    if hero == "finx":
        frz = u.pop("finx_freeze_shot", False)
        for pi, (off, d0) in enumerate(((-0.18, 900), (0.0, 1800), (0.18, 900))):
            ang = base_ang + off
            mk_b(d0 * scale, vec=[math.cos(ang), math.sin(ang)], cg=9,
                 extra={"finx_halt": (sidx == 0), "finx_freeze": frz})
        return True

    # --- Buster: wide fan beam (close-range scaled, pulls with Slo-Mo Replay) ---
    if hero == "buster":
        pull = u.pop("buster_pull", False)
        hg = []
        for pi in range(3):
            ang = base_ang + (pi - 1) * 0.22
            mk_b(damage, vec=[math.cos(ang), math.sin(ang)], pierce=True, cg=14,
                 extra={"gadget_pull": pull, "hit_group": hg})
        return True

    # --- Poco: wide piercing soundwave (heals allies 800 with Da Capo!) ---
    if hero == "poco":
        hg = []
        for pi in range(3):
            ang = base_ang + (pi - 1) * 0.22
            mk_b(damage, vec=[math.cos(ang), math.sin(ang)], pierce=True, cg=16,
                 extra={"heal_ally": 800 if sidx == 0 else 0, "hit_group": hg})
        return True

    # --- Sandy: wide piercing gravel cone ---
    if hero == "sy":
        slp = u.pop("sandy_sleep_shot", False)
        hg = []
        for pi in range(3):
            ang = base_ang + (pi - 1) * 0.20
            mk_b(damage, vec=[math.cos(ang), math.sin(ang)], pierce=True, cg=16,
                 extra={"gadget_stun": 5 if slp else 0, "hit_group": hg})
        return True

    # --- Frank: wide frontal hammer cone ---
    if hero == "frank":
        hg = []
        for pi in range(3):
            ang = base_ang + (pi - 1) * 0.22
            mk_b(damage, vec=[math.cos(ang), math.sin(ang)], pierce=True, cg=20,
                 extra={"hit_group": hg})
        return True

    # --- Carl / Charlie: boomerang return (ammo returns on catch; wall hit returns early!) ---
    if hero in ("carl", "charlie"):
        spd = speed * (1.10 if (hero == "carl" and sidx == 0) else 1.0)
        heat_trail = u.pop("carl_heat_ejector", False)
        hook = u.pop("carl_flying_hook", False)
        mk_b(damage, spd=spd, pierce=True, cg=20,
             extra={"boomerang": True, "returning": False, "heat_trail": heat_trail, "flying_hook": hook})
        return True

    # --- Spike: cactus bomb exploding into 6 radial spikes ---
    if hero == "spike":
        mk_b(damage * 0.55, over_wall=False, cg=15,
             extra={"spike_burst": 6, "curveball": (sidx == 1)})
        return True

    # --- Gene: smoke ball splitting into 6-fan at max range ---
    if hero == "gene":
        mk_b(damage, left=5.67, cg=20, extra={"gene_split": 6})
        return True

    # --- Grom: thrown bomb splitting in 4-way cross ---
    if hero == "grom":
        cnt = 3 if u.pop("grom_radio", False) else 1
        fdist = min(reach, d)
        for bi in range(cnt):
            mk_b(damage * (0.75 if cnt > 1 else 1.0), left=fdist, over_wall=True, start_tick=tick + bi, cg=18,
                 extra={"grom_cross": True, "x_factor": (sidx == 1)})
        return True

    # --- Moe: stone splitting into 4 rocks at impact ---
    if hero == "moe":
        if u.get("moe_driller_until", 0) > tick:
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.4:
                    hits[eid] = hits.get(eid, 0) + round(1400 * scale)
            sim.add_charge(u, 18)
            return True
        mk_b(damage * 0.60, left=min(reach, d), bounces=1 if sidx == 0 else 0, cg=16, extra={"moe_split": 4})
        return True

    # --- Mr. P: suitcase bouncing over target/wall & exploding behind ---
    if hero == "mrp":
        hwc = (sidx == 0 and tick - u.get("mrp_hwc_tick", -100) >= 20)
        if hwc:
            u["mrp_hwc_tick"] = tick
        mk_b(damage, left=7.0, cg=16, extra={"mrp_bounce": True, "mrp_hwc": hwc})
        return True

    # --- Dynamike: 2 sticks of dynamite with 1.0s fuse delay (Satchel Charge stuns 1.5s) ---
    if hero == "dynamike":
        st = 8 if u.pop("dyna_satchel", False) else 0
        fdist = min(reach, d)
        for off in (-0.10, 0.10):
            ang = base_ang + off
            mk_b(damage * 0.50, vec=[math.cos(ang), math.sin(ang)], left=fdist, over_wall=True, aoe_r=0.0, cg=14,
                 extra={"fuse_delay": 5, "fuse_r": 1.5, "gadget_stun": st})
        return True

    # --- Larry & Lawrie: ticket exploding twice ---
    if hero == "larrylawrie":
        fdist = min(reach, d)
        mk_b(damage * 0.65, left=fdist, over_wall=True, aoe_r=1.5, cg=16, extra={"double_blast": True})
        return True

    # --- Emz: lingering hairspray cloud (multi-tick hits, Bad Karma +25% per hit) ---
    if hero == "emz":
        pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, max(2.5, d))))
        sim.add_zone(state, pt, 2.0, side, "emz_spray", tick + 6, round(1040 * scale), uid)
        state["zones"][-1]["bad_karma"] = (sidx == 0)
        return True

    # --- Squeak: sticky blomb attaching & exploding after delay ---
    if hero == "squeak":
        wu = u.pop("squeak_windup", False)
        res = u.pop("squeak_residue", False)
        r = reach * (2.0 if wu else 1.0)
        dm = damage * (1.5 if wu else 1.0)
        mk_b(dm, left=min(r, d) if d < r else r, cg=18,
             extra={"sticky": True, "chain_react": (sidx == 0), "residue": res})
        return True

    # --- Maisie: accelerating pressure rocket ---
    if hero == "maisie":
        fin = u.pop("maisie_finish", False)
        mk_b(damage, spd=6.0, cg=22, extra={"accel": 16.0, "pinpoint": (sidx == 0), "finish_them": fin})
        return True

    # --- Meeple: slight homing + Do Not Pass Go (+600 through walls) ---
    if hero == "meeple":
        mans = u.pop("meeple_mansion", False)
        mk_b(damage, cg=20, extra={"homing": True, "meeple_mansion": mans, "pass_go": (sidx == 0)})
        return True

    # --- Cosmo: 3 orbiting expanding projectiles ---
    if hero == "cosmo":
        for bi in range(3):
            ang = base_ang + (bi - 1) * 0.14
            mk_b(damage * 0.45, vec=[math.cos(ang), math.sin(ang)], start_tick=tick + (bi // 2), cg=9,
                 extra={"grow_dmg": 1.35})
        return True

    # --- Sprout: bouncing seed bomb (Overgrowth larger radius every 5s) ---
    if hero == "sprout":
        og = (sidx == 0 and tick - u.get("sprout_og_tick", -100) >= 25)
        if og:
            u["sprout_og_tick"] = tick
        mk_b(damage, left=min(reach, d), over_wall=True, aoe_r=2.3 if og else 1.6, bounces=1, cg=20)
        return True

    # --- Belle: electro-bolt ping-pong bouncing up to 3 times (50% dmg, 3.33 tiles, 0.4s delay) ---
    if hero == "belle":
        wb = 2 if u.pop("belle_bounce", False) else 0
        mk_b(damage, bounces=wb, cg=20, extra={"belle_bounces": 3, "belle_bounce_dmg": round(damage * 0.50), "belle_sp0": (sidx == 0)})
        return True

    # --- Nani: 3 converging light orbs ---
    if hero == "nani":
        for off in (-0.20, 0.0, 0.20):
            ang = base_ang + off
            mk_b(1480 * scale, vec=[math.cos(ang), math.sin(ang)], cg=10)
        return True

    # --- Fang: close kick (2.67 tiles) + flying shoe (9.33 tiles) ---
    if hero == "fang":
        hit_close = False
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.67:
                hits[eid] = hits.get(eid, 0) + round(2720 * scale)
                hit_close = True
        if hit_close:
            sim.add_charge(u, 25)
        else:
            mk_b(680 * scale, left=9.33, spd=14.0, cg=25)
        return True

    # --- Piper: Ambush (+1260 in bush), Snappy Sniping (+0.4 ammo on hit), Homemade Recipe (homing 11.67) ---
    if hero == "piper":
        hr = u.pop("homemade_recipe", False)
        amb = 1260 if (sidx == 0 and sim.inside_cover(state, u["pos"])) else 0
        mk_b(damage + amb, left=11.67 if hr else reach, cg=22,
             extra={"homing": hr, "snappy": (sidx == 1)})
        return True

    # --- Mandy: Focus bonus (+3 tiles to 12.0 + In My Sights +1 per hit while focused) ---
    if hero == "my":
        focused = u.get("focus_ticks", 0) >= 2
        r = (12.0 + u.get("focus_bonus_range", 0.0)) if focused else 9.0
        mk_b(damage, left=r, cg=22, extra={"mandy_focused": focused, "in_my_sights": (sidx == 0)})
        return True

    # --- Mortis: shovel dash (4.67 with Coiled Snake bar ready, else 2.67) ---
    if hero == "mortis":
        dash_r = 4.67 if u.pop("mortis_long_ready", False) else 2.67
        u["mortis_bar"] = 0
        start_pos = u["pos"][:]
        dash_end = clamp_pos(sim, sim.advance(start_pos, aim, dash_r))
        wt = sim.wall_entry(state, start_pos, dash_end, sim.RADIUS, walk=True)
        if wt <= 1.0:
            dash_end = [round(start_pos[i] + (dash_end[i] - start_pos[i]) * max(0.0, wt - 0.05), 3) for i in range(2)]
        u["pos"] = dash_end
        hit_any = False
        for eid, enemy in alive.items():
            if eid[0] != side and sim.circle_t(start_pos, dash_end, enemy["pos"], radius=sim.RADIUS + 0.55) is not None:
                hits[eid] = hits.get(eid, 0) + round(damage)
                hit_any = True
        if _hit_non_heroes_seg(sim, state, side, start_pos, dash_end, sim.RADIUS + 0.55, damage, tick):
            hit_any = True
        if hit_any:
            sim.add_charge(u, 22)
        return True

    # --- Mico: jump attack over obstacles + landing AoE (+34% with Presto) ---
    if hero == "mico":
        jump_r = reach * (1.34 if u.pop("mico_presto", False) else 1.0)
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, min(jump_r, d)))
        if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
            u["pos"] = tp
        hit_any = False
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 1.9:
                hits[eid] = hits.get(eid, 0) + round(damage)
                hit_any = True
                if sidx == 0 and tick - u.get("mico_steal_tick", 0) >= 25:  # Monkey Business (5s charge bar)
                    u["mico_steal_tick"] = tick
                    if e["ammo"] > 0:
                        e["ammo"] -= 1
                        u["ammo"] = min(unit_max_ammo(sim, "mico", u), u["ammo"] + 1)
        if state["mode"] == "heist":
            esafe = state["heist_state"]["safes"][sim.other(side)]
            if sim.distance(u["pos"], esafe["pos"]) <= 2.2:
                sim.damage_safe(state, sim.other(side), round(damage * (2.0 if sidx == 1 else 1.0)), tick)
        if hit_any:
            sim.add_charge(u, 25)
        return True

    # --- Bibi: delayed bat swing (knockback only when Home Run bar ready!) ---
    if hero == "bibi":
        kb = 2.0 if u.pop("homerun_ready", False) else 0.0
        u["homerun_ticks"] = 0
        hg = []
        for pi in range(3):
            ang = base_ang + (pi - 1) * 0.30
            mk_b(damage, vec=[math.cos(ang), math.sin(ang)], pierce=True, kb=kb, cg=20,
                 extra={"hit_group": hg})
        return True

    # --- Kenji: alternating Dash & Slash (with 35% lifesteal) ---
    if hero == "kenji":
        is_dash = (u.get("kenji_dash_only_until", 0) > tick) or (u.get("kenji_step", 0) == 0)
        u["kenji_step"] = 1 - u.get("kenji_step", 0)
        if is_dash:
            start = u["pos"][:]
            end = clamp_pos(sim, sim.advance(start, aim, 2.67))
            if sim.can_move(state, start, end, u):
                u["pos"] = end
            for eid, e in alive.items():
                if eid[0] != side and sim.circle_t(start, u["pos"], e["pos"], radius=1.0) is not None:
                    hits[eid] = hits.get(eid, 0) + round(1500 * scale)
                    apply_heal(sim, u, u, round(1500 * scale * 0.35), tick)
                    sim.add_charge(u, 20)
            _hit_non_heroes_seg(sim, state, side, start, u["pos"], 1.0, 1500 * scale, tick)
        else:
            hg = []
            for pi in range(3):
                ang = base_ang + (pi - 1) * 0.35
                mk_b(2000 * scale, vec=[math.cos(ang), math.sin(ang)], left=3.67, pierce=True, cg=20,
                     extra={"lifesteal_ratio": 0.35, "hit_group": hg})
        return True

    # --- Mina: 3-stage combo (8.0 narrow -> 6.0 med -> 4.67 wide, resets after 2.4s) ---
    if hero == "mina":
        if tick - u.get("mina_last_tick", -100) > 12:
            u["mina_combo"] = 0
        step_i = u.get("mina_combo", 0)
        u["mina_combo"] = (step_i + 1) % 3
        u["mina_last_tick"] = tick
        if step_i == 0:
            mk_b(1600 * scale, left=8.0, cg=18)
        elif step_i == 1:
            for off in (-0.12, 0.12):
                ang = base_ang + off
                mk_b(1100 * scale, vec=[math.cos(ang), math.sin(ang)], left=6.0, pierce=True, cg=10)
        else:
            ls = 0.50 if sidx == 0 else 0.0
            for pi in range(3):
                ang = base_ang + (pi - 1) * 0.28
                mk_b(1000 * scale, vec=[math.cos(ang), math.sin(ang)], left=4.67, pierce=True, cg=10,
                     extra={"lifesteal_ratio": ls})
        return True

    # --- Damian: 2 punches + 3rd explosive knockback kick with fire spread ---
    if hero == "damian":
        st = u.get("damian_combo", 0)
        u["damian_combo"] = (st + 1) % 3
        if st < 2:
            mk_b(1600 * scale, left=3.0, pierce=True, cg=18)
        else:
            mk_b(2200 * scale, left=3.5, pierce=True, kb=2.2, aoe_r=1.8, spawn_zone=("damage", 1.8, 10, 600), cg=22,
                 extra={"crowdkill": (sidx == 0)})
        return True

    # --- Alli: ground dash vs bush/water leap ---
    if hero == "alli":
        ls = 1.0 if u.pop("alli_lifesteal", False) else 0.0
        hp_bonus = u.pop("alli_super_bonus", False)
        in_bw = sim.inside_cover(state, u["pos"]) or in_water(state, u["pos"])
        step_r = 3.67 if in_bw else 2.67
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, step_r))
        if in_bw:
            if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True, ignore_water=True) > 1:
                u["pos"] = tp
        elif sim.can_move(state, u["pos"], tp, u):
            u["pos"] = tp
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 1.8:
                ed = round(damage + (e["hp"] * 0.20 if hp_bonus else 0))
                hits[eid] = hits.get(eid, 0) + ed
                if ls > 0:
                    apply_heal(sim, u, u, round(ed * ls), tick)
                sim.add_charge(u, 22)
        _hit_non_heroes(sim, state, side, u["pos"], 1.8, damage, tick)
        return True

    # --- Gigi: spinning AoE + speed burst ---
    if hero == "gigi":
        u["gigi_spin_until"] = tick + 4
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= reach:
                hits[eid] = hits.get(eid, 0) + round(damage)
                sim.add_charge(u, 12)
        _hit_non_heroes(sim, state, side, u["pos"], reach, damage, tick)
        return True

    # --- Shade: over-wall melee cone with center crit ---
    if hero == "shade":
        r = reach * (1.5 if u.pop("shade_longarms", False) else 1.0)
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= r:
                ed = max(0.03, sim.distance(u["pos"], e["pos"]))
                dot = ((e["pos"][0] - u["pos"][0]) * direction[0] + (e["pos"][1] - u["pos"][1]) * direction[1]) / ed
                if dot >= 0.45:
                    crit = dot >= 0.90
                    hits[eid] = hits.get(eid, 0) + round(damage * (1.5 if crit else 1.0))
                    if crit and sidx == 0:  # Spooky Speedster
                        u["speed_until"] = max(u.get("speed_until", 0), tick + 6)
                    sim.add_charge(u, 22)
        _hit_non_heroes(sim, state, side, sim.advance(u["pos"], aim, r * 0.5), r * 0.65, damage, tick)
        return True

    # --- Trunk: spinning AoE (outer ring crit) + spawns ants ---
    if hero == "trunk":
        sim.add_zone(state, u["pos"], 2.4, side, "ants", tick + 45, 0, uid)
        state["zones"][-1]["dmg_reduce"] = (sidx == 0)
        state["zones"][-1]["scout"] = (sidx == 1)
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= reach:
                dist_e = sim.distance(u["pos"], e["pos"])
                mult = 1.40 if dist_e >= reach * 0.55 else 1.0
                hits[eid] = hits.get(eid, 0) + round(damage * mult)
                sim.add_charge(u, 20)
        _hit_non_heroes(sim, state, side, u["pos"], reach, damage, tick)
        return True

    # --- Lumi: throw 1st star, throw 2nd star, 3rd recalls both damaging on return ---
    if hero == "lumi":
        stars = u.setdefault("morning_stars", [])
        if len(stars) < 2:
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
            stars.append(pt)
            mk_b(damage * 0.85, left=min(reach, d), pierce=True, cg=14)
        else:
            for pt in stars:
                for eid, e in alive.items():
                    if eid[0] != side and sim.circle_t(pt, u["pos"], e["pos"], radius=1.0) is not None:
                        hits[eid] = hits.get(eid, 0) + round(damage * 1.15)
                        if sidx == 1:  # Half-Time
                            e["slow_until"] = max(e.get("slow_until", 0), tick + 5)
                        sim.add_charge(u, 15)
            u["morning_stars"] = []
        return True

    # --- Thunder Frogs: 2 frog landings -> 3rd triggers delayed electric triangle (true triangle geometry) ---
    if hero == "thunderfrogs":
        frogs = u.setdefault("frogs", [])
        pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        mk_b(damage * 0.70, left=min(reach, d), over_wall=True, aoe_r=1.2, cg=14)
        frogs.append(pt)
        if len(frogs) >= 3:
            cx = sum(p[0] for p in frogs) / 3.0
            cy = sum(p[1] for p in frogs) / 3.0
            sim.add_zone(state, [round(cx, 2), round(cy, 2)], 1.5, side, "delayed_triangle", tick + 3, round(damage), uid)
            state["zones"][-1]["verts"] = [p[:] for p in frogs[:3]]
            state["zones"][-1]["heal_ally"] = bool(u.pop("next_triangle_heal", False))
            state["zones"][-1]["slow_edge"] = (sidx == 1)
            u["frogs"] = []
        return True

    # --- Melodie: hit spawns orbiting note (max 3) ---
    if hero == "melodie":
        mk_b(damage, cg=20, extra={"spawn_note": True, "ext_mix": (sidx == 1)})
        return True

    # --- Gus: every 4th shot drops healing spirit ---
    if hero == "gus":
        u["gus_bar"] = u.get("gus_bar", 0) + 1
        sp_drop = u["gus_bar"] >= 4
        if sp_drop:
            u["gus_bar"] = 0
        mk_b(damage, cg=22, extra={"drop_spirit": sp_drop, "bonanza": (sidx == 0)})
        return True

    # --- Pierce: drops shells on hit, last ammo deals +30% (and slows 25% with SP0) ---
    if hero == "pierce":
        last = (u["ammo"] == 0)
        mk_b(damage * (1.30 if last else 1.0), pierce=True, cg=20,
             extra={"drop_shell": True, "super_slow": 8 if (last and sidx == 0) else 0})
        return True

    # --- Sirius: dual shot (single + AoE) & collects shadows ---
    if hero == "sirius":
        mk_b(damage * 0.55, cg=10, extra={"sirius_hit": 2 if sidx == 1 else 1})
        mk_b(damage * 0.55, aoe_r=1.6, start_tick=tick + 1, cg=10, extra={"sirius_hit": 2 if sidx == 1 else 1})
        return True

    # --- Sam: heavy double punch with knuckles vs light punch without ---
    if hero == "sam":
        has_k = u.get("sam_has_knuckles", True)
        if has_k:
            for bi in range(2):
                mk_b(1600 * scale, left=2.67, pierce=True, start_tick=tick + bi, cg=10)
        else:
            for bi in range(2):
                mk_b(800 * scale, left=2.33, pierce=True, start_tick=tick + bi, cg=8)
        return True

    # --- Jae-yong: Work mode speed trail vs Party mode ally-healing piercing shot ---
    if hero == "jaeyong":
        party = u.get("jaeyong_mode") == "party"
        slow_trail = u.get("jaeyong_slow_until", 0) > tick
        if not party:
            mid = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach * 0.5, d)))
            sim.add_zone(state, mid, 2.0, side, "jaeyong_speed", tick + 15, 0, uid)
        if slow_trail:
            mid = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach * 0.5, d)))
            sim.add_zone(state, mid, 2.0, side, "slow_damage", tick + 15, 0, uid)
        mk_b(damage, pierce=True, cg=0, extra={"heal_ally": 1200 if party else 0, "jaeyong_pierce_amp": (sidx == 1)})
        return True

    # --- Wendy: damages enemy (builds shield) & shields allies along path ---
    if hero == "wendy":
        mk_b(damage, cg=20, extra={"wendy_ally_shield": 1000})
        return True

    # --- Rey & Ruby: authentic projectile hit on partner (Rey heals Ruby 800; Ruby crosses 2 cards & heals Rey 400) ---
    if hero == "rey":
        mk_b(damage, cg=22, extra={"partner_heal": ("ruby", 800), "en_passant": (sidx == 1)})
        return True
    if hero == "ruby":
        # Authentic crossing cards converging toward aim point (never diverging past center!)
        perp_x, perp_y = -direction[1], direction[0]
        tgt_pt = sim.advance(u["pos"], aim, min(reach, max(2.0, d)))
        for sgn in (-1.0, 1.0):
            start_pt = [u["pos"][0] + perp_x * 0.35 * sgn, u["pos"][1] + perp_y * 0.35 * sgn]
            cd = max(0.05, sim.distance(start_pt, tgt_pt))
            cvec = [(tgt_pt[0] - start_pt[0]) / cd, (tgt_pt[1] - start_pt[1]) / cd]
            mk_b(damage * 0.50, vec=cvec, cg=11,
                 extra={"pos": start_pt, "origin": start_pt[:], "partner_heal": ("rey", 400), "ruby_pair": tick, "ruby_sp1": (sidx == 1)})
        return True

    # --- Byron: projectile hits ally for HoT heal & enemy for DoT; Booster Shots 3 darts; Injection pierce ---
    if hero == "byron":
        boost = u.pop("byron_booster", False)
        inj = (sidx == 1 and tick - u.get("byron_inj_tick", -100) >= 18)
        if inj:
            u["byron_inj_tick"] = tick
        if boost:
            for pi in range(3):
                ang = base_ang + (pi - 1) * 0.16
                mk_b(damage * 0.80, vec=[math.cos(ang), math.sin(ang)], pierce=inj, cg=10,
                     extra={"byron_heal_ally": round(damage * 0.80), "pure_dot": 3})
        else:
            mk_b(damage, pierce=inj, cg=22, extra={"byron_heal_ally": round(damage), "pure_dot": 3})
        return True

    # --- Glowy: tethers beam to enemy or ally ---
    if hero == "glowy":
        # Pick enemy or ally closest to aim ray
        best_e = None
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= reach and sim.line_of_fire(state, u["pos"], e["pos"]):
                sc = sim.distance(aim, e["pos"])
                if best_e is None or sc < best_e[0]:
                    best_e = (sc, eid)
        best_a = None
        for oid, a in alive.items():
            if oid[0] == side and oid != uid and sim.distance(u["pos"], a["pos"]) <= reach and sim.line_of_fire(state, u["pos"], a["pos"]):
                sc = sim.distance(aim, a["pos"])
                if best_a is None or sc < best_a[0]:
                    best_a = (sc, oid)
        if best_e and (best_a is None or best_e[0] <= best_a[0]):
            u["tether_enemy"] = best_e[1]
            hits[best_e[1]] = hits.get(best_e[1], 0) + round(damage * 0.5)
            sim.add_charge(u, 15)
        elif best_a:
            u["tether_ally"] = best_a[1]
            apply_heal(sim, u, alive[best_a[1]], 900, tick)
        else:
            mk_b(damage, cg=18)
        return True

    # --- Draco: dragon flame breath while mounted; lance stab with Expose/Uppercut ---
    if hero == "draco":
        if u.get("draco_until", 0) > tick:
            r = 5.5 if u.get("draco_hc") else 4.5
            for pi in range(3):
                ang = base_ang + (pi - 1) * 0.20
                mk_b(640 * scale, vec=[math.cos(ang), math.sin(ang)], left=r, pierce=True, cg=6)
            return True
        uc = u.pop("draco_uppercut", False)
        exp = (sidx == 0 and tick - u.get("draco_exp_tick", -100) >= 25)
        if exp:
            u["draco_exp_tick"] = tick
        mk_b(damage, pierce=True, cg=22, extra={"gadget_stun": 4 if uc else 0, "expose": exp})
        return True

    # --- Bonnie: cannon single tooth (Wisdom Tooth shatter) vs human 3-grenade burst ---
    if hero == "bonnie":
        if u.get("bonnie_form") == "human":
            for bi in range(3):
                ang = base_ang + (bi - 1) * 0.14
                mk_b(1160 * scale, vec=[math.cos(ang), math.sin(ang)], left=5.67, cg=10)
            return True
        mk_b(damage, cg=25, extra={"aoe_r": 1.6 if sidx == 1 else 0.0})
        return True

    # --- Meg: Mecha 8-bolt burst vs Human 2-bolt ---
    if hero == "meg":
        if u.get("meg_form") == "human":
            for bi in range(2):
                mk_b(600 * scale, left=8.33, start_tick=tick + bi, cg=12)
        else:
            for bi in range(6):
                ang = base_ang + ((bi % 2) - 0.5) * 0.12
                mk_b(460 * scale, vec=[math.cos(ang), math.sin(ang)], left=6.67, start_tick=tick + (bi // 3), cg=5)
        return True

    # --- Kaze: Geisha short dash + strike spot vs Ninja dual shuriken ---
    if hero == "kaze":
        if u.get("kaze_form", "geisha") == "geisha":
            tp = clamp_pos(sim, sim.advance(u["pos"], aim, 2.67))
            if sim.can_move(state, u["pos"], tp, u):
                u["pos"] = tp
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.0:
                    hits[eid] = hits.get(eid, 0) + round(damage * 1.2)
                    if sidx == 0:
                        e["slow_until"] = max(e.get("slow_until", 0), tick + 13)
                    sim.add_charge(u, 22)
            _hit_non_heroes(sim, state, side, u["pos"], 2.0, damage * 1.2, tick)
        else:
            for bi in range(2):
                mk_b(1200 * scale, left=7.0, start_tick=tick + bi, cg=11)
        return True

    # --- Kit: attached yarn balls (7.33 or 10.0 HC) vs melee claw ---
    if hero == "kit":
        att = u.get("kit_attached")
        att_id = att.get("host") if isinstance(att, dict) else att
        if att_id and att_id in alive:
            r = 10.0 if (u.get("kit_hc_yarn") or (isinstance(att, dict) and att.get("is_hc"))) else 7.33
            mk_b(3200 * scale, left=min(r, d), over_wall=True, aoe_r=1.8, cg=0)
            return True
        return False

    # --- Doug: Self Service SP1 (+480 self heal) & Double Sausage / Extra Mustard gadgets ---
    if hero == "doug":
        gd = u.pop("doug_gadget", None)
        if sidx == 1:
            apply_heal(sim, u, u, 480, tick)
        if gd != "dmg2":
            h_amt = 2400 if gd == "heal2" else 1200
            for oid, ally in alive.items():
                if oid[0] == side and oid != uid and sim.distance(u["pos"], ally["pos"]) <= reach:
                    apply_heal(sim, u, ally, h_amt, tick)
        if gd != "heal2":
            d_amt = damage * (2.0 if gd == "dmg2" else 1.0)
            hit_any = False
            for eid, enemy in alive.items():
                if eid[0] != side and sim.distance(u["pos"], enemy["pos"]) <= reach:
                    hits[eid] = hits.get(eid, 0) + round(d_amt)
                    hit_any = True
            if _hit_non_heroes(sim, state, side, u["pos"], reach, d_amt, tick):
                hit_any = True
            if hit_any:
                sim.add_charge(u, 26)
        return True

    # --- Hank: max range 3.33, Water Balloons slow ---
    if hero == "hank":
        sl = 15 if u.pop("hank_slow_shot", False) else 0
        hit_any = False
        for eid, enemy in alive.items():
            if eid[0] != side and sim.distance(u["pos"], enemy["pos"]) <= reach:
                hits[eid] = hits.get(eid, 0) + round(damage)
                if sl:
                    enemy["slow_until"] = max(enemy.get("slow_until", 0), tick + sl)
                hit_any = True
        if _hit_non_heroes(sim, state, side, u["pos"], reach, damage, tick):
            hit_any = True
        if hit_any:
            sim.add_charge(u, 26)
        return True

    # --- Amber: authentic continuous flame stream (2 flames x 360 = 720 per 0.2s tick = 3600 DPS) ---
    if hero == "amber":
        flame_dmg = round(360 * scale)
        for fi in range(2):
            off = (-0.04 if fi == 0 else 0.04)
            ang = base_ang + off
            mk_b(flame_dmg, vec=[math.cos(ang), math.sin(ang)], cg=4,
                 extra={"ignite_oil": True, "amber_siphon": (sidx == 1)})
        return True

    # --- Angelo: arrow empowered by swamp poison + Master Fletcher pierce ---
    if hero == "angelo":
        pr = u.pop("angelo_pierce", False)
        in_swamp = any(z["kind"] == "angelo_swamp" and z.get("owner") == uid
                       and sim.distance(u["pos"], z["pos"]) <= z["r"] for z in state.get("zones", ()))
        mk_b(damage, pierce=pr, over_wall=pr, cg=28, extra={"gadget_poison": 600 if in_swamp else 0})
        return True

    # --- Willow: authentic 3-tick pure DoT (800 x 3 = 2400; Spellbound +600 instant) & Love is Blind reload slow ---
    if hero == "willow":
        sb = u.pop("willow_spellbound", False)
        mk_b(damage, left=min(reach, d), over_wall=True, aoe_r=1.5, cg=20,
             extra={"willow_love": (sidx == 0), "pure_dot": 3, "pure_dot_bonus": 600 if sb else 0})
        return True

    # --- Barley: Medical Use (+540), Extra Noxious (+200/tick), authentic 2-tick puddle (1600/1800 x 2) ---
    if hero == "barley":
        if sidx == 0:
            apply_heal(sim, u, u, 540, tick)
        per_tick = round((1600 + (200 if sidx == 1 else 0)) * scale)
        mk_b(per_tick, left=min(reach, d), over_wall=True, aoe_r=1.6, spawn_zone=("damage", 1.6, 6, per_tick), cg=20)
        return True

    # --- Nori: slash/hook gaining fish on hit ---
    if hero == "nori":
        mk_b(damage, over_wall=True, cg=20, extra={"nori_fish": True, "nori_speed": (sidx == 1)})
        return True

    # --- Gray: Walking Cane / Grand Piano ---
    if hero == "gray":
        cane = u.pop("gray_cane", False)
        piano = u.pop("gray_piano", False)
        mk_b(damage, cg=22, extra={"gadget_pull": cane, "grand_piano": piano})
        return True

    # --- Tick: Mine Mania (6 mines instead of 3) ---
    if hero == "tick" and u.pop("tick_mine_mania", False):
        target_pt = sim.advance(u["pos"], aim, min(reach, d))
        for mi in range(6):
            ang = mi * (2 * math.pi / 6.0)
            pt = clamp_pos(sim, [target_pt[0] + math.cos(ang) * 1.3, target_pt[1] + math.sin(ang) * 1.3])
            md = max(0.03, sim.distance(u["pos"], pt))
            mvec = [(pt[i] - u["pos"][i]) / md for i in range(2)]
            mk_b(damage * 0.46, vec=mvec, left=md, over_wall=True, spawn_zone=("mine", 1.2, 10, round(damage * 0.46)), cg=7)
        return True

    # --- Janet: Backstage Pass pushes Janet back ---
    if hero == "janet" and u.pop("janet_backstage", False):
        bp = clamp_pos(sim, [u["pos"][0] - direction[0] * 3.2, u["pos"][1] - direction[1] * 3.2])
        if sim.wall_entry(state, bp, bp, sim.RADIUS, walk=True) > 1:
            u["pos"] = bp
        mk_b(damage, pierce=True, cg=20)
        return True

    # --- Ziggy: delayed ground lightning (0.8s telegraph, dodgeable!) + Now You See Me teleport ---
    if hero == "ziggy":
        tp = u.pop("ziggy_tp", False)
        pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        if tp and sim.wall_entry(state, pt, pt, sim.RADIUS, walk=True) > 1:
            u["pos"] = pt
        sim.add_zone(state, pt, 1.8, side, "delayed_blast", tick + 2, round(damage), uid)
        state["zones"][-1]["cg"] = 22
        state["zones"][-1]["ziggy_sp1"] = (sidx == 1)
        return True

    # --- Ollie: All Eyez on Me hypnotize ---
    if hero == "ollie" and u.pop("ollie_hypno", False):
        mk_b(damage, pierce=True, cg=20, extra={"gadget_stun": 5})
        return True

    # --- Surge: To the Max! bounces off walls + Stage 3 independent split projectiles ---
    if hero == "surge":
        mk_b(damage, bounces=1 if sidx == 0 else 0, cg=22,
             extra={"surge_split": 6 if u.get("surge_stage", 0) >= 3 else 2})
        return True

    # --- Pearl: Overcooked / Made with Love ---
    if hero == "pearl" and (u.get("pearl_overcooked") or u.get("pearl_love")):
        ov = u.pop("pearl_overcooked", False)
        lv = u.pop("pearl_love", False)
        for pi in range(6):
            ang = base_ang + (pi - 2.5) * (math.radians(18) / 5.0)
            mk_b(0 if lv else round((560 + 420 * u.get("heat", 0)) * scale),
                 vec=[math.cos(ang), math.sin(ang)], cg=6,
                 extra={"gadget_poison": 260 if ov else 0, "heal_ally": 460 if lv else 0})
        return True

    # --- Lily: Spiky (+1060 on next attack after teleport) ---
    if hero == "lily" and u.pop("lily_spiky", False):
        mk_b(damage + 1060, cg=22)
        return True

    # --- Juju: Voodoo Chile (all 3 elements) ---
    if hero == "juju" and u.pop("juju_all_elements", False):
        mk_b(damage * 1.20, left=min(reach + 2.5, d), over_wall=True, aoe_r=1.5, cg=20, extra={"super_slow": 8})
        return True

    # --- Ash: First Bash (+200% rage at full ammo) ---
    if hero == "ash":
        mk_b(damage, pierce=True, cg=20, extra={"ash_rage": 30 if (sidx == 0 and full_ammo_shot) else 15})
        return True

    return False


def execute_super(sim, state, uid, u, aim, alive, hits, bullets, tick):
    """Authentic per-hero Super & Hypercharge Super execution for all 111 heroes.
    Returns True if handled, False to fall back to sim2d.py's existing specialized handlers.
    """
    hero = u["hero"]
    sidx = sp_idx(u)
    side = uid[0]
    is_hc = u.get("hyper_until", 0) > tick
    max_hp, _, reach, damage, speed, _ = sim.roster_stats(hero)
    max_hp = unit_max_hp(sim, u)
    aim = aim or u["pos"]
    d = max(0.03, sim.distance(u["pos"], aim))
    direction = [(aim[i] - u["pos"][i]) / d for i in range(2)]
    base_ang = math.atan2(direction[1], direction[0])

    # Consume super; continuous/multi-cast supers use dedicated flags so u['super'] drops cleanly
    u["super"] = 0
    if hero == "stu" and is_hc:
        u["free_super_until"] = max(u.get("free_super_until", 0), u.get("hyper_until", 0))

    # --- Edgar: leap + landing speed boost + Hard Landing SP0 + HC Outburst ---
    if hero == "edgar":
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, min(6.67, d)))
        if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
            u["pos"] = tp
        u["speed_until"] = max(u.get("speed_until", 0), tick + 13)  # 2.5s post-Super speed!
        if is_hc:
            u["outburst_until"] = tick + 25
        if sidx == 0:  # Hard Landing
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.4:
                    hits[eid] = hits.get(eid, 0) + (2980 if sim.distance(u["pos"], e["pos"]) <= 1.0 else 1490)
        return True

    # --- Colt: 12-bullet Super (Dual Wielding HC wider) ---
    if hero == "colt":
        offsets = (-0.08, 0.0, 0.08) if is_hc else (0.0,)
        for bi in range(12):
            ang = base_ang + offsets[bi % len(offsets)]
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": reach * 1.3, "reach": reach * 1.3, "speed": max(18, speed * 1.3),
                            "damage": 640, "side": side, "owner": uid, "hero": "colt",
                            "over_wall": False, "pierce": True, "bounces": 0, "hit": [],
                            "is_super": True, "hyper": is_hc, "start_tick": tick + (bi // 3), "break_wall": True})
        return True

    # --- Shelly: 9-pellet Super (Shell Shock SP0 slows 2s; HC Double Barrel +33% spread/range) ---
    if hero == "shelly":
        r = 7.5 * (1.33 if is_hc else 1.0)
        sim.break_terrain(state, sim.advance(u["pos"], aim, min(4.5, d)), 2.2 * (1.33 if is_hc else 1.0))
        for pi in range(9):
            ang = base_ang + (pi - 4) * (0.58 / 8.0)
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": r, "reach": r, "speed": 14.0, "damage": 640, "side": side, "owner": uid,
                            "hero": "shelly", "over_wall": False, "pierce": False, "bounces": 0, "hit": [],
                            "is_super": True, "hyper": is_hc, "knockback": 2.5,
                            "super_slow": 10 if sidx == 0 else 0})
        return True

    # --- Brock: sequential rocket rain (+44% rockets with More Rockets!; HC cluster bombs) ---
    if hero == "brock":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        sim.break_terrain(state, impact, 2.8)
        n_rockets = 13 if sidx == 0 else 9
        for ri in range(n_rockets):
            ang = ri * (2 * math.pi / n_rockets)
            pt = clamp_pos(sim, [impact[0] + math.cos(ang) * 1.4, impact[1] + math.sin(ang) * 1.4])
            md = max(0.03, sim.distance(u["pos"], pt))
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:],
                            "vec": [(pt[i] - u["pos"][i]) / md for i in range(2)],
                            "left": md, "reach": reach, "speed": 12.0, "damage": 1600 if is_hc else 1200,
                            "side": side, "owner": uid, "hero": "brock", "over_wall": True, "pierce": False,
                            "bounces": 0, "hit": [], "is_super": True, "hyper": is_hc,
                            "aoe_r": 1.6 if is_hc else 1.2, "start_tick": tick + (ri // 3)})
        return True

    # --- Piper: jump away & leave 4 bombs at takeoff (+more bombs & land wallbreak with HC) ---
    if hero == "piper":
        origin = u["pos"][:]
        tp = clamp_pos(sim, sim.advance(origin, aim, min(7.0, d)))
        if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
            u["pos"] = tp
        sim.break_terrain(state, origin, 2.5)
        n_bombs = 6 if is_hc else 4
        for bi in range(n_bombs):
            ang = bi * (2 * math.pi / n_bombs)
            bp = clamp_pos(sim, [origin[0] + math.cos(ang) * 1.2, origin[1] + math.sin(ang) * 1.2])
            sim.add_zone(state, bp, 1.8, side, "mine", tick + 5, 1800, uid)
        if is_hc:
            sim.break_terrain(state, u["pos"], 2.2)
        return True

    # --- Emz: moving aura following Emz (+HC Overhyped Haze pushback & spray) ---
    if hero == "emz":
        sim.add_zone(state, u["pos"], 3.8, side, "slow_damage", tick + 25, 750, uid)
        state["zones"][-1]["follow_owner"] = True
        if is_hc:
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.8:
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.5)
                    hits[eid] = hits.get(eid, 0) + 1200
        return True

    # --- Griff: 5 banknotes fanning out & returning (HC Tax Rebate multiplies & pierces walls) ---
    if hero == "griff":
        n = 7 if is_hc else 5
        for pi in range(n):
            ang = base_ang + (pi - (n - 1) / 2.0) * 0.18
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": 8.33, "reach": 8.33, "speed": 13.0, "damage": 1440, "side": side,
                            "owner": uid, "hero": "griff", "over_wall": is_hc, "pierce": True, "bounces": 0,
                            "hit": [], "is_super": True, "hyper": is_hc, "boomerang": True, "returning": False})
        return True

    # --- Rico: 12 bouncing piercing super bullets (HC Trick Shot King extra bounces & range) ---
    if hero == "rico":
        for bi in range(12):
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                            "left": 14.0 if is_hc else 11.0, "reach": 14.0 if is_hc else 11.0,
                            "speed": 15.0, "damage": 640, "side": side, "owner": uid, "hero": "rico",
                            "over_wall": False, "pierce": True, "bounces": 4 if is_hc else 2, "hit": [],
                            "is_super": True, "hyper": is_hc, "start_tick": tick + (bi // 3),
                            "super_bouncy": (sidx == 0)})
        return True

    # --- Bibi: bouncing piercing bubble (HC Out of Bounds splits on hit) ---
    if hero == "bibi":
        bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                        "left": 24.0, "reach": 24.0, "speed": 11.0, "damage": 1800, "side": side,
                        "owner": uid, "hero": "bibi", "over_wall": False, "pierce": True, "bounces": 5,
                        "hit": [], "is_super": True, "hyper": is_hc, "bibi_hc_split": is_hc})
        return True

    # --- Bo: 3 delayed mines (5 with HC Catch a Bear; Snare a Bear stuns 2s) ---
    if hero == "bo":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        n = 5 if is_hc else 3
        if not is_hc:
            state["zones"] = [z for z in state.get("zones", ()) if not (z.get("owner") == uid and z["kind"] == "bo_mine")]
        for mi in range(n):
            ang = mi * (2 * math.pi / n)
            pt = clamp_pos(sim, [impact[0] + math.cos(ang) * 1.1, impact[1] + math.sin(ang) * 1.1])
            sim.add_zone(state, pt, 1.5, side, "bo_mine", tick + 200, 2880, uid)
            state["zones"][-1]["snare"] = (sidx == 1)
        return True

    # --- Mortis: piercing bat swarm (HC Blood Boomerang returns for double dmg & heal) ---
    if hero == "mortis":
        bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                        "left": 9.5, "reach": 9.5, "speed": 14.0, "damage": 1800, "side": side,
                        "owner": uid, "hero": "mortis", "over_wall": True, "pierce": True, "bounces": 0,
                        "hit": [], "is_super": True, "hyper": is_hc, "lifesteal_ratio": 1.25,
                        "boomerang": is_hc, "returning": False})
        return True

    # --- Mandy: ultra-long 40-tile piercing beam (Gobstopper +20% width; HC Sugar for All 3 directions) ---
    if hero == "my":
        angs = (-0.30, 0.0, 0.30) if is_hc else (0.0,)
        for off in angs:
            ang = base_ang + off
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": 40.0, "reach": 40.0, "speed": 22.0, "damage": 5000, "side": side,
                            "owner": uid, "hero": "my", "over_wall": True, "pierce": True, "bounces": 0,
                            "hit": [], "is_super": True, "hyper": is_hc,
                            "extra_radius": 0.35 if sidx == 1 else 0.0})
        return True

    # --- Chester: 5 random supers rerolling after use (HC combines 3!) ---
    if hero == "chester":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        if is_hc:
            sim.break_terrain(state, impact, 2.4)
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(impact, e["pos"]) <= 2.6:
                    hits[eid] = hits.get(eid, 0) + 3200
            sim.add_zone(state, impact, 3.0, side, "slow_damage", tick + 25, 900, uid)
            return True
        kind = u.get("chester_super", (state["seed"] + tick) % 5)
        u["chester_super"] = (kind + 1 + (tick % 3)) % 5
        if kind == 0:  # Candy Popper (explosive wallbreak)
            sim.break_terrain(state, impact, 2.4)
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(impact, e["pos"]) <= 2.6:
                    hits[eid] = hits.get(eid, 0) + 3200
                    sim.knockback(state, e, [e["pos"][i] - impact[i] for i in range(2)], 2.0)
        elif kind == 1:  # Jawbreaker (stun projectile)
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                            "left": 9.0, "reach": 9.0, "speed": 14.0, "damage": 1200, "side": side,
                            "owner": uid, "hero": "chester", "over_wall": False, "pierce": False, "bounces": 0,
                            "hit": [], "is_super": True, "hyper": False, "gadget_stun": 8})
        elif kind == 2:  # Salmiakki (poison spray cone)
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 5.5:
                    e["poison_ticks"] = 7
                    e["poison_dmg"] = 600
        elif kind == 3:  # Pop Rocks (slowing damage area around Chester)
            sim.add_zone(state, u["pos"], 3.5, side, "slow_damage", tick + 35, 600, uid)
        else:  # Strong Mint (self heal)
            u["hot_hps"] = 1400
            u["hot_until"] = tick + 15
        return True

    # --- Melodie: 3-dash Super (adds 3 HC notes on HC) ---
    if hero == "melodie":
        rem = u.get("melodie_dashes", 0)
        if rem <= 0:
            rem = 3
        rem -= 1
        u["melodie_dashes"] = rem
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, 4.0))
        if sim.can_move(state, u["pos"], tp, u):
            u["pos"] = tp
        if is_hc:
            notes = u.setdefault("orbit_notes", [])
            if len(notes) < 6:
                notes.append({"ang": len(notes) * 1.0, "until": tick + 40, "dmg": 504})
        return True

    # --- Amber: oil puddle that ignites when Amber shoots it ---
    if hero == "amber":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        sim.add_zone(state, impact, 3.6 if is_hc else 2.8, side, "amber_oil", tick + 100, 0, uid)
        state["zones"][-1]["hc_burn"] = is_hc
        return True

    # --- Lou: ice zone (HC Slushie Storm instantly freezes enemies inside!) ---
    if hero == "lou":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach * 1.05, d)))
        sim.add_zone(state, impact, 3.2, side, "slow_damage", tick + 30, 500, uid)
        if is_hc:
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(impact, e["pos"]) <= 3.2:
                    e["freeze"] = 0
                    e["stun_until"] = max(e.get("stun_until", 0), tick + 8)
                    e["pending_shot"] = None
        return True

    # --- Stu: Zero Drag (+71% dash), Gaso-Heal (+560 HP), Breakthrough (wallbreak+debris) ---
    if hero == "stu":
        start_pos = u["pos"][:]
        dash_len = 2.8 * (1.71 if sidx == 0 else 1.0)
        bt = u.pop("stu_breakthrough", False)
        tp = clamp_pos(sim, sim.advance(start_pos, aim, dash_len))
        if bt:
            sim.break_terrain(state, tp, 2.0)
            u["pos"] = tp
            for off in (-0.20, 0.0, 0.20):
                ang = base_ang + off
                bullets.append({"pos": tp[:], "origin": tp[:], "vec": [math.cos(ang), math.sin(ang)],
                                "left": 5.0, "reach": 5.0, "speed": 14.0, "damage": 216, "side": side,
                                "owner": uid, "hero": "stu", "over_wall": False, "pierce": False, "bounces": 0,
                                "hit": [], "is_super": True, "hyper": is_hc})
        elif sim.can_move(state, start_pos, tp, u):
            u["pos"] = tp
        if sidx == 1:  # Gaso-Heal
            apply_heal(sim, u, u, 560, tick)
        mid = [(start_pos[0] + u["pos"][0]) / 2, (start_pos[1] + u["pos"][1]) / 2]
        sim.add_zone(state, mid, 1.6, side, "damage", tick + 15, 600, uid)
        return True

    # --- Squeak: big blomb splitting into 6 secondary sticky blombs ---
    if hero == "squeak":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        n = 8 if is_hc else 6
        for k in range(n):
            ang = k * (2 * math.pi / n)
            bullets.append({"pos": impact[:], "origin": impact[:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": 3.5, "reach": 3.5, "speed": 10.0, "damage": 2000, "side": side,
                            "owner": uid, "hero": "squeak", "over_wall": False, "pierce": False,
                            "bounces": 1 if is_hc else 0, "hit": [], "is_super": True, "hyper": is_hc,
                            "sticky": True, "super_slow": 20 if sidx == 1 else 0})
        return True

    # --- Fang: chain kick up to 4 enemies (HC Dragon Kick through walls + popcorn) ---
    if hero == "fang":
        u["fang_super_tick"] = tick
        hit_set = set()
        cur = u["pos"][:]
        target_pt = sim.advance(cur, aim, min(8.0, d))
        for _ in range(4):
            cands = [(sim.distance(cur, e["pos"]), eid, e) for eid, e in alive.items()
                     if eid[0] != side and eid not in hit_set and sim.distance(cur, e["pos"]) <= 6.5]
            if not cands:
                break
            _, eid, e = min(cands)
            hit_set.add(eid)
            if is_hc:
                sim.add_zone(state, cur, 1.4, side, "damage", tick + 8, 1088, uid)
            cur = e["pos"][:]
            hits[eid] = hits.get(eid, 0) + 2400
        tp = clamp_pos(sim, cur if hit_set else target_pt)
        if is_hc or sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
            u["pos"] = tp
        return True

    # --- Gale: wide wind wave pushing enemies (Blustery Blow wall-stun; HC fires twice) ---
    if hero == "gale":
        waves = 2 if is_hc else 1
        for w in range(waves):
            for pi in range(5):
                ang = base_ang + (pi - 2) * 0.14
                bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                                "left": 8.0, "reach": 8.0, "speed": 16.0, "damage": 840, "side": side,
                                "owner": uid, "hero": "gale", "over_wall": True, "pierce": True, "bounces": 0,
                                "hit": [], "is_super": True, "hyper": is_hc, "knockback": 3.5,
                                "blustery": (sidx == 0), "start_tick": tick + w * 2})
        return True

    # --- Gus: shield self or aimed ally with 5200 decaying shield (+Spirit Animal +25% dmg) ---
    if hero == "gus":
        cands = [(sim.distance(aim, ally["pos"]), oid, ally) for oid, ally in alive.items()
                 if oid[0] == side and sim.distance(u["pos"], ally["pos"]) <= 7.0]
        target = min(cands)[2] if cands else u
        target["decay_shield"] = 5200
        target["decay_rate"] = 100
        if sidx == 1:  # Spirit Animal
            target["spirit_animal_until"] = tick + 25
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(target["pos"], e["pos"]) <= 2.5:
                sim.knockback(state, e, [e["pos"][i] - target["pos"][i] for i in range(2)], 2.0)
        if is_hc:
            for k in range(6):
                ang = k * (math.pi / 3)
                sp_pt = clamp_pos(sim, [target["pos"][0] + math.cos(ang) * 2.5, target["pos"][1] + math.sin(ang) * 2.5])
                state.setdefault("pickups", []).append({
                    "kind": "spirit", "pos": sp_pt, "side": side, "owner": uid,
                    "bonanza": (sidx == 0), "until": tick + 60,
                })
        return True

    # --- Mina: frontal hurricane knocking up (HC 3 hurricanes; SP1 roots; Capo-What recharges on hit) ---
    if hero == "mina":
        capo = u.pop("mina_capo", False)
        angs = (-0.28, 0.0, 0.28) if is_hc else (0.0,)
        for off in angs:
            ang = base_ang + off
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": 7.5, "reach": 7.5, "speed": 13.0, "damage": 2000, "side": side,
                            "owner": uid, "hero": "mina", "over_wall": False, "pierce": True,
                            "bounces": 1 if is_hc else 0, "hit": [], "is_super": True, "hyper": is_hc,
                            "gadget_stun": 4, "gadget_root": 8 if sidx == 1 else 0, "mina_capo": capo})
        return True

    # --- 8-Bit: aimable destructible Damage Booster turret (+Boosted Booster SP0; HC Aimbot laser) ---
    if hero == "8bit":
        pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(5.0, d)))
        state["summons"] = [sm for sm in state.get("summons", ()) if not (sm["kind"] == "booster" and sm["owner"] == uid)]
        r = 3.2 * (1.5 if sidx == 0 else 1.0)
        state.setdefault("summons", []).append({
            "kind": "booster", "side": side, "owner": uid, "pos": pt,
            "hp": 5600, "max_hp": 5600, "speed": 0.0, "range": 7.0 if is_hc else 0.0,
            "dmg": 230 if is_hc else 0, "cd": 2, "next_atk": tick + 2, "over_wall": False,
            "buff_r": r, "buff_mult": 1.50 if sidx == 0 else 1.35,
        })
        return True

    # --- Pam: aimable destructible Healing Station (+Mama's Squeeze SP1 dmg; Super Turret gear +20%; HC overheal shield) ---
    if hero == "pam":
        pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(5.0, d)))
        state["summons"] = [sm for sm in state.get("summons", ()) if not (sm["kind"] == "pam_turret" and sm["owner"] == uid)]
        heal = round(960 * (1.20 if has_gear(u, "super_turret") else 1.0))
        state.setdefault("summons", []).append({
            "kind": "pam_turret", "side": side, "owner": uid, "pos": pt,
            "hp": 5600, "max_hp": 5600, "speed": 0.0, "range": 2.8, "dmg": 1000 if sidx == 1 else 0,
            "heal": heal, "cd": 5, "next_atk": tick + 5, "over_wall": False, "hyper": is_hc,
        })
        if is_hc:
            for oid, ally in alive.items():
                if oid[0] == side and sim.distance(pt, ally["pos"]) <= 2.8:
                    apply_heal(sim, u, ally, heal, tick)
        return True

    # --- Mr. P: destructible Home Base spawning porters (SP1 Revolving Door +20% HP +30% dmg; HC 2 Super Porters) ---
    if hero == "mrp":
        pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(6.0, d)))
        state["summons"] = [sm for sm in state.get("summons", ()) if not (sm["kind"] == "mrp_base" and sm["owner"] == uid)]
        state.setdefault("summons", []).append({
            "kind": "mrp_base", "side": side, "owner": uid, "pos": pt,
            "hp": 4400, "max_hp": 4400, "speed": 0.0, "range": 0.0, "dmg": 0,
            "cd": 20, "next_atk": tick + 2, "over_wall": False,
            "rev_door": (sidx == 1), "hyper": is_hc,
        })
        return True

    # --- El Primo: leap + knockback + wallbreak + El Fuego SP0 burn + Meteor Rush SP1 speed + HC Gravity Leap pull ---
    if hero == "elprimo":
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, min(7.0, d)))
        if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
            u["pos"] = tp
        sim.break_terrain(state, u["pos"], 2.4)
        if sidx == 1:  # Meteor Rush
            u["speed_until"] = max(u.get("speed_until", 0), tick + 15)
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.0:
                hits[eid] = hits.get(eid, 0) + 1920
                if is_hc:  # Gravity Leap pulls enemies to center!
                    sim.knockback(state, e, [u["pos"][i] - e["pos"][i] for i in range(2)], 2.2)
                else:
                    sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.2)
                if sidx == 0:  # El Fuego burn 1800 over 4s
                    e["poison_ticks"] = 4
                    e["poison_dmg"] = 450
        return True

    # --- Byron: thrown flask damaging enemies & healing allies (Malaise SP0 -75% heal 9s; HC radial darts) ---
    if hero == "byron":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        for oid, ally in alive.items():
            if oid[0] == side and sim.distance(impact, ally["pos"]) <= 3.0:
                apply_heal(sim, u, ally, 3000, tick)
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(impact, e["pos"]) <= 3.0:
                hits[eid] = hits.get(eid, 0) + 3000
                if sidx == 0:  # Malaise
                    e["malaise_until"] = tick + 45
        if is_hc:
            for k in range(8):
                ang = k * (math.pi / 4)
                bullets.append({"pos": impact[:], "origin": impact[:], "vec": [math.cos(ang), math.sin(ang)],
                                "left": 8.0, "reach": 8.0, "speed": 13.0, "damage": 1200, "side": side,
                                "owner": uid, "hero": "byron", "over_wall": False, "pierce": False, "bounces": 0,
                                "hit": [], "is_super": True, "hyper": True, "byron_heal_ally": 1200})
        return True

    # --- Dynamike: thrown big bomb + wallbreak + knockback (+1600 Demolition SP1; HC spawns smaller bombs) ---
    if hero == "dynamike":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        dm = 4400 + (1600 if sidx == 1 else 0)
        sim.break_terrain(state, impact, 2.8)
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(impact, e["pos"]) <= 2.8:
                hits[eid] = hits.get(eid, 0) + dm
                sim.knockback(state, e, [e["pos"][i] - impact[i] for i in range(2)], 2.5)
        if is_hc:
            for k in range(4):
                ang = k * (math.pi / 2)
                bp = clamp_pos(sim, [impact[0] + math.cos(ang) * 2.0, impact[1] + math.sin(ang) * 2.0])
                sim.add_zone(state, bp, 1.6, side, "mine", tick + 6, 2000, uid)
        return True

    # --- Crow: jump + radial daggers on takeoff AND landing (HC Utility Knives pierce & return) ---
    if hero == "crow":
        origin = u["pos"][:]
        tp = clamp_pos(sim, sim.advance(origin, aim, min(8.67, d)))
        if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
            u["pos"] = tp
        for pt in (origin, u["pos"]):
            for k in range(10):
                ang = k * (2 * math.pi / 10)
                bullets.append({"pos": pt[:], "origin": pt[:], "vec": [math.cos(ang), math.sin(ang)],
                                "left": 6.5, "reach": 6.5, "speed": 13.0, "damage": 640, "side": side,
                                "owner": uid, "hero": "crow", "over_wall": False, "pierce": is_hc,
                                "bounces": 0, "hit": [], "is_super": True, "hyper": is_hc,
                                "boomerang": is_hc, "returning": False, "crow_poison": True,
                                "extra_toxic": (sidx == 0), "carrion": (sidx == 1)})
        return True

    # --- Bull: long wall-breaking charge pushing enemies (HC Jaws of Steel 80% DR) ---
    if hero == "bull":
        if is_hc:
            u["jaws_steel_until"] = tick + 12
        start = u["pos"][:]
        tp = clamp_pos(sim, sim.advance(start, aim, min(11.0, max(5.0, d))))
        # Break walls along path
        steps = 6
        for i in range(1, steps + 1):
            px = start[0] + (tp[0] - start[0]) * i / steps
            py = start[1] + (tp[1] - start[1]) * i / steps
            sim.break_terrain(state, (px, py), 1.4)
        u["pos"] = tp
        for eid, e in alive.items():
            if eid[0] != side and sim.circle_t(start, tp, e["pos"], radius=1.2) is not None:
                hits[eid] = hits.get(eid, 0) + 1920
                sim.knockback(state, e, direction, 2.5)
        return True

    # --- Frank: frontal cone stun + wallbreak (HC Seismic Smash 360 circle!) ---
    if hero == "frank":
        sim.break_terrain(state, u["pos"] if is_hc else sim.advance(u["pos"], aim, 3.0), 3.5 if is_hc else 2.8)
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= (5.5 if is_hc else 6.0):
                if not is_hc:
                    ed = max(0.03, sim.distance(u["pos"], e["pos"]))
                    dot = ((e["pos"][0] - u["pos"][0]) * direction[0] + (e["pos"][1] - u["pos"][1]) * direction[1]) / ed
                    if dot < 0.50:
                        continue
                hits[eid] = hits.get(eid, 0) + 2480
                e["stun_until"] = max(e.get("stun_until", 0), tick + 10)
                e["pending_shot"] = None
        return True

    # --- Carl: moving spinning Super (3s) + HC Flamespin ---
    if hero == "carl":
        u["carl_spin_until"] = tick + 15
        u["carl_hc_spin"] = is_hc
        return True

    # --- Mico: airborne slam at aim (+HC Sound Check 1.5s stun) ---
    if hero == "mico":
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, min(9.0, d)))
        if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
            u["pos"] = tp
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.0:
                hits[eid] = hits.get(eid, 0) + 2400
                if is_hc:
                    e["stun_until"] = max(e.get("stun_until", 0), tick + 8)
                    e["pending_shot"] = None
        return True

    # --- Kit: jump on enemy (stun 2s) OR attach to ally (heal & yarn balls) ---
    if hero == "kit":
        near_a = [(sim.distance(aim, a["pos"]), oid, a) for oid, a in alive.items()
                  if oid[0] == side and oid != uid and sim.distance(u["pos"], a["pos"]) <= 6.5]
        near_e = [(sim.distance(aim, e["pos"]), eid, e) for eid, e in alive.items()
                  if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 6.5]
        if near_a and (not near_e or near_a[0][0] < near_e[0][0]):
            _, oid, a = min(near_a)
            u["kit_attached"] = {"host": oid, "until": tick + 30, "is_hc": is_hc}
            u["kit_hc_yarn"] = is_hc
            u["pos"] = a["pos"][:]
            apply_heal(sim, u, a, 2000 if is_hc else 1200, tick)
        elif near_e:
            _, eid, e = min(near_e)
            u["pos"] = e["pos"][:]
            hits[eid] = hits.get(eid, 0) + 1600
            e["stun_until"] = max(e.get("stun_until", 0), tick + 10)
            e["pending_shot"] = None
            if not is_hc:
                u["root_until"] = max(u.get("root_until", 0), tick + 8)
        return True

    # --- Kenji: cross-slash + invuln + return to origin (HC pulls to center) ---
    if hero == "kenji":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(6.0, d)))
        u["invuln_until"] = tick + 4
        r = 3.2 * (1.30 if sidx == 0 else 1.0)
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(impact, e["pos"]) <= r:
                if is_hc:
                    sim.knockback(state, e, [impact[i] - e["pos"][i] for i in range(2)], 2.0)
                hits[eid] = hits.get(eid, 0) + 2600
                apply_heal(sim, u, u, 910, tick)
        return True

    # --- Poco: aimed healing wave (Screeching Solo SP1 1520 dmg; HC Medic's Melody overheal shield) ---
    if hero == "poco":
        for oid, ally in alive.items():
            if oid[0] == side and sim.distance(u["pos"], ally["pos"]) <= 9.0:
                cap = unit_max_hp(sim, ally)
                before = ally["hp"]
                apply_heal(sim, u, ally, 4200, tick)
                if is_hc:
                    over = max(0, (before + 4200) - cap)
                    if over > 0:
                        ally["decay_shield"] = ally.get("decay_shield", 0) + over
                        ally["decay_rate"] = round(over / 25) + 1
        if sidx == 1:  # Screeching Solo
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 9.0:
                    hits[eid] = hits.get(eid, 0) + 1520
        return True

    # --- Bea: 7-bee slowing fan (HC Protect the Queen splits at max dist) ---
    if hero == "bea":
        for pi in range(7):
            ang = base_ang + (pi - 3) * 0.14
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": 8.0, "reach": 8.0, "speed": 11.0, "damage": 400, "side": side,
                            "owner": uid, "hero": "bea", "over_wall": False, "pierce": False, "bounces": 0,
                            "hit": [], "is_super": True, "hyper": is_hc, "super_slow": 15, "split_on_hit": 2 if is_hc else 0})
        return True

    # --- Buzz: hook buoy -> wall/enemy -> distance-scaled stun (SP0 +0.5s; HC wall reset) ---
    if hero == "buzz":
        no_stun = u.pop("buzz_no_stun", False)
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, min(9.5, d)))
        travel = sim.distance(u["pos"], tp)
        u["pos"] = tp
        if not no_stun:
            st = round(3 + 5 * min(1.0, travel / 9.5)) + (3 if sidx == 0 else 0)
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.4:
                    e["stun_until"] = max(e.get("stun_until", 0), tick + st)
                    e["pending_shot"] = None
        if is_hc and near_wall(sim, state, u["pos"], 1.2):
            u["free_super_until"] = max(u.get("free_super_until", 0), tick + 15)
        return True

    # --- Nani: Peep guided bomb (+Autofocus up to 2000 dmg by distance) ---
    if hero == "nani":
        u["peep_until"] = tick + 15
        dist_p = min(14.0, max(3.0, d))
        pt = clamp_pos(sim, sim.advance(u["pos"], aim, dist_p))
        u["peep_pos"] = pt
        bonus = round(2000 * min(1.0, dist_p / 14.0)) if sidx == 0 else 0
        sim.break_terrain(state, pt, 2.0)
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(pt, e["pos"]) <= (2.8 if is_hc else 2.2):
                hits[eid] = hits.get(eid, 0) + 3600 + bonus
        return True

    # --- Gigi: teleport to target & timed return (SP1 A Helping Hand +2400 heal) ---
    if hero == "gigi":
        if sidx == 1:
            apply_heal(sim, u, u, 2400, tick)
        u["gigi_origin"] = u["pos"][:]
        u["gigi_return_at"] = tick + 12
        u["gigi_hc_ret"] = is_hc
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, min(7.0, d)))
        if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
            u["pos"] = tp
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.4:
                hits[eid] = hits.get(eid, 0) + 1800
        return True

    # --- Shade: short dash + incorporeal wall-passing form (5s) ---
    if hero == "shade":
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, 3.0))
        u["pos"] = tp
        u["shade_ghost_until"] = tick + 25
        if is_hc:
            u["shade_hc_until"] = tick + 25
        return True

    # --- Lily: seed projectile that teleports behind enemy on hit (Repot throws; HC Shadow Realm) ---
    if hero == "lily":
        if u.pop("lily_repot", False):
            tp = clamp_pos(sim, sim.advance(u["pos"], aim, min(7.0, d)))
            if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
                u["pos"] = tp
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.0:
                    hits[eid] = hits.get(eid, 0) + 2000
            if sidx == 0:
                u["lily_spiky"] = True
            return True
        bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                        "left": 7.5, "reach": 7.5, "speed": 18.0, "damage": 2000, "side": side,
                        "owner": uid, "hero": "lily", "over_wall": False, "pierce": False,
                        "bounces": 2 if is_hc else 0, "hit": [], "is_super": True, "hyper": is_hc,
                        "lily_tp": True, "lily_hc_realm": is_hc})
        return True

    # --- Kaze: Geisha vision-blocking fan storm vs Ninja dash + delayed mark ---
    if hero == "kaze":
        if u.get("kaze_form", "geisha") == "geisha":
            impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(6.0, d)))
            sim.add_zone(state, impact, 3.6, side, "damage" if is_hc else "slow_damage", tick + 20, 900 if is_hc else 400, uid)
            if sidx == 1:  # Gratuity Included
                for eid, e in alive.items():
                    if eid[0] != side and sim.distance(impact, e["pos"]) <= 3.6:
                        e["ammo"] = max(0, e["ammo"] - 1)
        else:
            start = u["pos"][:]
            tp = clamp_pos(sim, sim.advance(start, aim, 6.0))
            if sim.can_move(state, start, tp, u):
                u["pos"] = tp
            for eid, e in alive.items():
                if eid[0] != side and sim.circle_t(start, u["pos"], e["pos"], radius=1.2) is not None:
                    e.setdefault("marks", {})["kaze"] = {"by": uid, "explode_at": tick + 10, "dmg": 2600}
        return True

    # --- Alli: stealth + next attack max-HP bonus (HC 25% max HP & 20% heal) ---
    if hero == "alli":
        u["stealth_until"] = max(u.get("stealth_until", 0), tick + 30)
        u["alli_super_bonus"] = True
        if is_hc:
            u["alli_lifesteal"] = True
        return True

    # --- Angelo: poison swamp empowering arrows (HC follows Angelo) ---
    if hero == "angelo":
        sim.add_zone(state, u["pos"], 3.5, side, "angelo_swamp", tick + 40, 1000, uid)
        state["zones"][-1]["follow_owner"] = is_hc
        return True

    # --- Berry: dash leaving ice cream puddles along path (HC double scoops) ---
    if hero == "berry":
        start = u["pos"][:]
        tp = clamp_pos(sim, sim.advance(start, aim, min(6.5, max(3.5, d))))
        if sim.can_move(state, start, tp, u):
            u["pos"] = tp
        n_scoops = 6 if is_hc else 3
        for i in range(n_scoops):
            t = i / max(1, n_scoops - 1)
            pt = [start[0] + (u["pos"][0] - start[0]) * t, start[1] + (u["pos"][1] - start[1]) * t]
            sim.add_zone(state, pt, 1.8, side, "heal_damage", tick + 25, 850, uid)
        return True

    # --- Janet: fly in air for 4s dropping bombs ---
    if hero == "janet":
        u["fly_until"] = tick + 20
        u["invuln_until"] = tick + 20
        return True

    # --- Clancy: dense stage-scaled bullet storm (HC Recall of Duty returns) ---
    if hero == "clancy":
        stage = 3 if u.get("tokens", 0) >= 29 else (2 if u.get("tokens", 0) >= 5 else 1)
        per = 900 + 350 * stage
        for bi in range(10):
            ang = base_ang + ((bi % 5) - 2) * 0.12
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": 7.5, "reach": 7.5, "speed": 14.0, "damage": per, "side": side,
                            "owner": uid, "hero": "clancy", "over_wall": False, "pierce": is_hc, "bounces": 0,
                            "hit": [], "is_super": True, "hyper": is_hc, "start_tick": tick + (bi // 5),
                            "boomerang": is_hc, "returning": False})
        return True

    # --- Tara: gravity pull + explosion + Black Portal / Healing Shade summon ---
    if hero == "tara":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        r = 3.6 if is_hc else 3.0
        sim.break_terrain(state, impact, r * 0.8)
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(impact, e["pos"]) <= r:
                de = sim.distance(e["pos"], impact)
                if de > 0.05:
                    sim.knockback(state, e, [(impact[i] - e["pos"][i]) / de for i in range(2)], de * 0.85)
                hits[eid] = hits.get(eid, 0) + 1600
                e["stun_until"] = max(e.get("stun_until", 0), tick + 4)
        pm = 1.25 if has_gear(u, "pet_power") else 1.0
        state["summons"] = [s for s in state.get("summons", [])
                            if not (s.get("owner") == uid and s["kind"] in ("tara_shadow", "tara_healer"))]
        if sidx == 0:  # Black Portal
            state.setdefault("summons", []).append({
                "kind": "tara_shadow", "side": side, "owner": uid, "pos": impact,
                "hp": 3000, "max_hp": 3000, "speed": 3.0, "range": 1.4, "dmg": round(800 * pm),
                "cd": 4, "next_atk": tick + 2, "over_wall": False,
            })
        else:  # Healing Shade
            state.setdefault("summons", []).append({
                "kind": "tara_healer", "side": side, "owner": uid, "pos": impact,
                "hp": 2400, "max_hp": 2400, "speed": 2.6, "range": 3.0, "dmg": 0,
                "heal": round(400 * pm), "cd": 4, "next_atk": tick + 2, "over_wall": False,
            })
        return True

    # --- Lumi: 3 sequential forward blasts (3rd roots; SP0 fire; HC extra side blasts) ---
    if hero == "lumi":
        for i, (dist_i, r_i, dm_i) in enumerate(((2.5, 1.4, 1400), (4.8, 1.8, 1800), (7.2, 2.3, 2200))):
            pt = clamp_pos(sim, [u["pos"][0] + direction[0] * dist_i, u["pos"][1] + direction[1] * dist_i])
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(pt, e["pos"]) <= r_i:
                    hits[eid] = hits.get(eid, 0) + dm_i
                    if i == 2:
                        e["root_until"] = max(e.get("root_until", 0), tick + 10)
            if sidx == 0:  # 42% Burnt
                sim.add_zone(state, pt, r_i, side, "damage", tick + 20, 560, uid)
        if is_hc:
            for side_sign in (-1, 1):
                perp = [-direction[1] * side_sign, direction[0] * side_sign]
                pt = clamp_pos(sim, [u["pos"][0] + direction[0] * 7.2 + perp[0] * 2.4,
                                     u["pos"][1] + direction[1] * 7.2 + perp[1] * 2.4])
                for eid, e in alive.items():
                    if eid[0] != side and sim.distance(pt, e["pos"]) <= 2.2:
                        hits[eid] = hits.get(eid, 0) + 2200
        return True

    # --- Sprout: temporary vine hedge via place_wall (HC Thorns damages nearby enemies) ---
    if hero == "sprout":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        for off_x, off_y in ((0, -1), (0, 0), (0, 1)):
            rect = [round(impact[0] + off_x - 0.5, 2), round(impact[1] + off_y - 0.5, 2), 1.0, 1.0]
            if sim.place_wall(state, rect):
                state.setdefault("temp_walls", []).append({
                    "rect": rect, "until": tick + 50, "owner": uid, "side": side, "thorns": is_hc,
                })
        return True

    # --- Maisie: self-centered shockwave knockback (+Tremors SP1 slow; HC radial rockets) ---
    if hero == "maisie":
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.6:
                hits[eid] = hits.get(eid, 0) + 2480
                sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.8)
                if sidx == 1:  # Tremors
                    e["slow_until"] = max(e.get("slow_until", 0), tick + 10)
        if is_hc:
            for k in range(6):
                ang = k * (math.pi / 3)
                bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                                "left": 8.67, "reach": 8.67, "speed": 10.0, "damage": 2560, "side": side,
                                "owner": uid, "hero": "maisie", "over_wall": False, "pierce": False, "bounces": 0,
                                "hit": [], "is_super": True, "hyper": True, "accel": 14.0})
        return True

    # --- Glowy: fear enemies facing Glowy (+HC surrounds & +25% dmg amp) + slowing shot ---
    if hero == "glowy":
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 5.5:
                hits[eid] = hits.get(eid, 0) + 1400
                e["fear_until"] = max(e.get("fear_until", 0), tick + 10)
                e["slow_until"] = max(e.get("slow_until", 0), tick + 10)
                sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.4)
                if is_hc:
                    e["fear_amp_until"] = tick + 15
        return True

    # --- Draco: dragon mount (10s flame breath + speed + DR; Shredding SP1 heals 2800) ---
    if hero == "draco":
        u["draco_until"] = tick + 50
        u["draco_hc"] = is_hc
        if sidx == 1:  # Shredding
            apply_heal(sim, u, u, 2800, tick)
        return True

    # --- Bolt: overdrive rolling + DR + damage trail (+Unstoppaball CC immune; HC wallbreak) ---
    if hero == "bolt":
        u["bolt_overdrive_until"] = tick + 25
        u["bolt_hc_wallbreak"] = is_hc
        u["roll_distance"] = 8.0
        if sidx == 1:
            u["cc_immune_until"] = tick + 5
        return True

    # --- Chuck: place station post or dash along posts ---
    if hero == "chuck":
        posts = u.setdefault("chuck_posts", [])
        if len(posts) >= 2 and d > 4.5:
            ghost = u.pop("chuck_ghost_until", 0) > tick
            for pt in posts:
                start = u["pos"][:]
                if ghost or sim.wall_entry(state, start, pt, sim.RADIUS, walk=True) > 1:
                    u["pos"] = pt[:]
                for eid, e in alive.items():
                    if eid[0] != side and sim.circle_t(start, u["pos"], e["pos"], radius=1.2) is not None:
                        hits[eid] = hits.get(eid, 0) + 3500
                        if sidx == 1:  # Tickets Please! steal ammo
                            e["ammo"] = max(0, e["ammo"] - 1)
        else:
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(6.0, d)))
            if len(posts) >= 4:
                posts.pop(0)
            posts.append(pt)
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(pt, e["pos"]) <= 2.0:
                    hits[eid] = hits.get(eid, 0) + (1600 if is_hc else 1000)
                    if sidx == 0:  # Pit Stop
                        e["slow_until"] = max(e.get("slow_until", 0), tick + 10)
        return True

    # --- Bonnie: cannon <-> human form switch (+Black Powder +36% range; HC stun & teeth) ---
    if hero == "bonnie":
        if u.get("bonnie_form", "cannon") == "cannon":
            r = 8.0 * (1.36 if sidx == 0 else 1.0)
            if is_hc:
                for eid, e in alive.items():
                    if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.4:
                        e["stun_until"] = max(e.get("stun_until", 0), tick + 5)
            tp = clamp_pos(sim, sim.advance(u["pos"], aim, min(r, d)))
            if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
                u["pos"] = tp
            u["bonnie_form"] = "human"
            u["ammo"] = 3
            u["hp"] = min(u["hp"], unit_max_hp(sim, u))
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.4:
                    hits[eid] = hits.get(eid, 0) + 2000
                    if is_hc:
                        e["stun_until"] = max(e.get("stun_until", 0), tick + 5)
        else:
            u["bonnie_form"] = "cannon"
            u["ammo"] = 1
            u["hp"] = min(unit_max_hp(sim, u), u["hp"] + 2000)
        return True

    # --- Meeple: wall-piercing zone for friendly projectiles (HC bigger & walk through walls) ---
    if hero == "meeple":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        sim.add_zone(state, impact, 4.5 if is_hc else 3.5, side, "meeple_zone", tick + 50, 0, uid)
        state["zones"][-1]["rule_bending"] = (sidx == 1)
        state["zones"][-1]["hc_walk"] = is_hc
        return True

    # --- Willow: mind-control Hex (HC invuln shield; Obsession +33% speed) ---
    if hero == "willow":
        bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                        "left": 8.0, "reach": 8.0, "speed": 15.0, "damage": 400, "side": side,
                        "owner": uid, "hero": "willow", "over_wall": False, "pierce": False, "bounces": 0,
                        "hit": [], "is_super": True, "hyper": is_hc, "willow_hex": True,
                        "hex_obsession": (sidx == 1), "hex_hc": is_hc})
        return True

    # --- Moe: underground drill + emerge + driller melee form ---
    if hero == "moe":
        r = 9.0 if is_hc else 7.0
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, min(r, d)))
        if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
            u["pos"] = tp
        sim.break_terrain(state, u["pos"], 1.8)
        u["moe_driller_until"] = tick + (35 if is_hc else 25)
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 2.4:
                hits[eid] = hits.get(eid, 0) + 1600
                sim.knockback(state, e, [e["pos"][i] - u["pos"][i] for i in range(2)], 2.0)
        return True

    # --- Grom: giant cross bomb + knockback + wallbreak (HC secondary X explosion) ---
    if hero == "grom":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        sim.break_terrain(state, impact, 2.5)
        for ang in (0.0, math.pi / 2, math.pi, 3 * math.pi / 2):
            bullets.append({"pos": impact[:], "origin": impact[:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": 5.5, "reach": 5.5, "speed": 14.0, "damage": 3200, "side": side,
                            "owner": uid, "hero": "grom", "over_wall": False, "pierce": True, "bounces": 0,
                            "hit": [], "is_super": True, "hyper": is_hc, "break_wall": True, "knockback": 2.4})
        if is_hc:
            for ang in (math.pi / 4, 3 * math.pi / 4, 5 * math.pi / 4, 7 * math.pi / 4):
                bullets.append({"pos": impact[:], "origin": impact[:], "vec": [math.cos(ang), math.sin(ang)],
                                "left": 5.5, "reach": 5.5, "speed": 14.0, "damage": 2400, "side": side,
                                "owner": uid, "hero": "grom", "over_wall": False, "pierce": True, "bounces": 0,
                                "hit": [], "is_super": True, "hyper": True, "break_wall": True,
                                "knockback": 2.0, "start_tick": tick + 3})
        return True

    # --- Meg: Mecha slash (+Heavy Metal 1200 heal/hit) vs Human recall Mecha ---
    if hero == "meg":
        if u.get("meg_form") == "human":
            u["meg_form"] = "mecha"
            u["hp"] = unit_max_hp(sim, u)
            if is_hc:
                for eid, e in alive.items():
                    if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.0:
                        e["slow_until"] = max(e.get("slow_until", 0), tick + 5)
        else:
            r = 5.0 if is_hc else 3.8
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= r:
                    hits[eid] = hits.get(eid, 0) + 3400
                    if sidx == 1:  # Heavy Metal
                        apply_heal(sim, u, u, 1200, tick)
        return True

    # --- Ruffs: supply drop dmg (+Air Superiority +72% & wallbreak) + pickup buff (HC fills Hyper) ---
    if hero == "ruffs":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        dm = round(2000 * (1.72 if sidx == 0 else 1.0) * (1.25 if is_hc else 1.0))
        if sidx == 0:
            sim.break_terrain(state, impact, 2.2)
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(impact, e["pos"]) <= 2.2:
                hits[eid] = hits.get(eid, 0) + dm
        state.setdefault("pickups", []).append({
            "kind": "ruffs_buff", "pos": impact, "side": side, "owner": uid, "hc": is_hc, "until": tick + 150,
        })
        return True

    # --- Gene: Magic Hand (+Talk To The Hand +1 tile; Spirit Slap 2000 dmg; HC 3 hands!) ---
    if hero == "gene":
        r = reach + (1.0 if has_gear(u, "talk_to_the_hand") else 0.0)
        angs = (-0.28, 0.0, 0.28) if is_hc else (0.0,)
        dm = 2000 if sidx == 1 else 0
        for off in angs:
            ang = base_ang + off
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": r, "reach": r, "speed": 17.0, "damage": dm, "side": side,
                            "owner": uid, "hero": "gene", "over_wall": True, "pierce": False, "bounces": 0,
                            "hit": [], "is_super": True, "hyper": is_hc, "super_cc": "gene"})
        return True

    # --- Sandy: Sandstorm (+Rude Sands / Healing Winds / Exhausting Storm / HC Swift Winds) ---
    if hero == "sy":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        sim.add_zone(state, impact, 4.5, side, "stealth", tick + 45, 0, uid)
        z = state["zones"][-1]
        z["rude_sands"] = (sidx == 0)
        z["healing_winds"] = (sidx == 1)
        z["exhausting"] = has_gear(u, "exhausting_storm")
        z["swift_winds"] = is_hc
        if is_hc:
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(impact, e["pos"]) <= 4.5:
                    e["mute_until"] = max(e.get("mute_until", 0), tick + 3)
        return True

    # --- Finx: Time Warp zone (slows enemy bullets, speeds friendly bullets; HC follows Finx) ---
    if hero == "finx":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        sim.add_zone(state, impact, 3.8, side, "time_warp", tick + 35, 0, uid)
        if is_hc:
            sim.add_zone(state, u["pos"], 3.8, side, "time_warp", tick + 35, 0, uid)
            state["zones"][-1]["follow_owner"] = True
        return True

    # --- Damian: leap & amp ring knocking enemies back (+HC fire) ---
    if hero == "damian":
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, min(6.0, d)))
        if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
            u["pos"] = tp
        sim.add_zone(state, u["pos"], 3.6, side, "damian_ring", tick + 30, 1200 if is_hc else 600, uid)
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.2:
                hits[eid] = hits.get(eid, 0) + 1800
                if sidx == 1:
                    e["poison_ticks"] = 3
                    e["poison_dmg"] = 400
        return True

    # --- Ash: swarm of 5 seeking exploding rats (10 with HC Rat King!) ---
    if hero == "ash":
        n = 10 if is_hc else 5
        for k in range(n):
            ang = k * (2 * math.pi / n)
            pt = clamp_pos(sim, [u["pos"][0] + math.cos(ang) * 1.1, u["pos"][1] + math.sin(ang) * 1.1])
            state.setdefault("summons", []).append({
                "kind": "rat", "side": side, "owner": uid, "pos": pt,
                "hp": 600, "max_hp": 600, "speed": 3.4, "range": 1.2, "dmg": 600,
                "cd": 1, "next_atk": tick + 1, "over_wall": False,
            })
        return True

    # --- Eve: deploy egg hatching into 3 hatchlings (4 with Quadruplets gear) ---
    if hero == "eve":
        pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        cnt = 4 if has_gear(u, "quadruplets") else 3
        state.setdefault("summons", []).append({
            "kind": "eve_egg", "side": side, "owner": uid, "pos": pt,
            "hp": 4800, "max_hp": 4800, "speed": 0.0, "range": 0.0, "dmg": 0,
            "cd": 15, "next_atk": tick + 15, "over_wall": False,
            "hatch_count": cnt, "hyper": is_hc,
        })
        return True

    # --- Larry & Lawrie: summon autonomous Lawrie (+extra prototype with HC) ---
    if hero == "larrylawrie":
        pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        state["summons"] = [sm for sm in state.get("summons", ()) if not (sm["owner"] == uid and sm["kind"] == "lawrie")]
        state.setdefault("summons", []).append({
            "kind": "lawrie", "side": side, "owner": uid, "pos": pt,
            "hp": 6800, "max_hp": 6800, "speed": 2.6, "range": 6.5, "dmg": 1200,
            "cd": 5, "next_atk": tick + 2, "over_wall": False,
        })
        if is_hc:
            state.setdefault("summons", []).append({
                "kind": "lawrie_hc", "side": side, "owner": uid, "pos": clamp_pos(sim, [pt[0] + 0.8, pt[1]]),
                "hp": 8000, "max_hp": 8000, "speed": 2.6, "range": 6.5, "dmg": 1200,
                "cd": 5, "next_atk": tick + 2, "over_wall": False,
            })
        return True

    # --- Rosa: 70% self shield for 3s (NOT team shield!) ---
    if hero == "rosa":
        u["rosa_shield_until"] = tick + 15
        if is_hc:
            u["rosa_hc_until"] = tick + 15
        return True

    # --- Ziggy: moving electric storm slowing on enemy contact (HC returns to Ziggy) ---
    if hero == "ziggy":
        bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                        "left": 18.0, "reach": 18.0, "speed": 5.5, "damage": 1200, "side": side,
                        "owner": uid, "hero": "ziggy", "over_wall": True, "pierce": True, "bounces": 0,
                        "hit": [], "is_super": True, "hyper": is_hc, "ziggy_storm": True,
                        "boomerang": is_hc, "returning": False, "super_slow": 5 if sidx == 0 else 0})
        return True

    # --- Buster: directional reflecting shield (360° with HC Plot Armor!) ---
    if hero == "buster":
        u["buster_shield_until"] = tick + 15
        u["buster_shield_dir"] = direction
        u["buster_shield_360"] = is_hc
        if sidx == 1:  # Kevlar Vest CC immune
            u["cc_immune_until"] = tick + 15
        return True

    # --- Jacky: pull all nearby enemies toward Jacky (blocked by walls, interrupts pending shot, HC slows 1.5s) ---
    if hero == "jacky":
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 4.5:
                dist_e = sim.distance(e["pos"], u["pos"])
                pull_d = max(0.0, dist_e - 1.1)
                if dist_e > 0.05 and pull_d > 0:
                    sim.knockback(state, e, [(u["pos"][i] - e["pos"][i]) / dist_e for i in range(2)], pull_d)
                e["pending_shot"] = None
                if is_hc:
                    e["slow_until"] = max(e.get("slow_until", 0), tick + 8)
        return True

    # --- Ollie: dash + 1.5s delayed hypnotic blast (consumes half ammo & blocks fire during 1.5s charge unless HC; 2.5s hypno) ---
    if hero == "ollie":
        if not is_hc:
            u["ammo"] = max(0, u["ammo"] - max(1, (u["ammo"] + 1) // 2))
            u["next_fire"] = max(u.get("next_fire", 0), tick + 8)
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, 5.5 if is_hc else 4.2))
        if sim.can_move(state, u["pos"], tp, u):
            u["pos"] = tp
        if sidx == 1:  # Renegade
            u["decay_shield"] = 3000
            u["decay_rate"] = 150
        sim.add_zone(state, u["pos"], 4.2 if is_hc else 3.2, side, "delayed_blast", tick + 8, 1600, uid)
        state["zones"][-1]["attach"] = uid
        state["zones"][-1]["stun"] = 13
        return True

    # --- Wendy: destructible Shield Generator (+Solar Shield +1200 HP; Slowing Shield slows enemies) ---
    if hero == "wendy":
        pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(5.0, d)))
        hp = (5200 + (1200 if sidx == 1 else 0)) * (1.3 if is_hc else 1.0)
        state["summons"] = [sm for sm in state.get("summons", ()) if not (sm["kind"] == "shield_gen" and sm["owner"] == uid)]
        state.setdefault("summons", []).append({
            "kind": "shield_gen", "side": side, "owner": uid, "pos": pt,
            "hp": round(hp), "max_hp": round(hp), "speed": 0.0, "range": 4.0, "dmg": 0,
            "cd": 5, "next_atk": tick + 5, "over_wall": False, "hyper": is_hc,
            "slow_enemies": (sidx == 0),
        })
        return True

    # --- Sam: throw Knuckle Busters (stays on ground) or recall them ---
    if hero == "sam":
        if u.get("sam_has_knuckles", True):
            u["sam_has_knuckles"] = False
            rep = u.pop("sam_repellent", False)
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(7.0, d)))
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                            "left": min(7.0, d), "reach": 7.0, "speed": 20.0 if is_hc else 14.0,
                            "damage": 2400, "side": side, "owner": uid, "hero": "sam",
                            "over_wall": False, "pierce": True, "bounces": 0, "hit": [],
                            "is_super": True, "hyper": is_hc, "drop_knuckles": True,
                            "sam_repellent": rep, "sam_hc_recharge": is_hc})
        else:
            # Recall knuckles from ground
            state["pickups"] = [pk for pk in state.get("pickups", ()) if not (pk["kind"] == "knuckles" and pk["owner"] == uid)]
            u["sam_has_knuckles"] = True
            if sidx == 0:  # Hearty Recovery
                missing = max(0, max_hp - u["hp"])
                apply_heal(sim, u, u, round(missing * 0.20), tick)
        return True

    # --- Jae-yong: toggle Work (speed) <-> Party (heal) ---
    if hero == "jaeyong":
        cur = u.get("jaeyong_mode", "work")
        nxt = "party" if cur == "work" else "work"
        u["jaeyong_mode"] = nxt
        for oid, ally in alive.items():
            if oid[0] == side and sim.distance(u["pos"], ally["pos"]) <= 4.8:
                if nxt == "work":
                    ally["speed_until"] = max(ally.get("speed_until", 0), tick + (25 if is_hc else 18))
                else:
                    apply_heal(sim, u, ally, 2400 if is_hc else 1600, tick)
        if is_hc:
            u["super"] = 40  # Reduced cooldown during HC
        return True

    # --- Starr Nova: dash & transform into sword mode ---
    if hero == "starrnova":
        if is_hc:
            u["invuln_until"] = tick + 4
            u["nova_hc_until"] = tick + 25
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, 4.5))
        if sim.can_move(state, u["pos"], tp, u):
            u["pos"] = tp
        u["nova_form_until"] = tick + 35
        u["nova_stacks"] = 0
        return True

    # --- Thunder Frogs: 3-jump fusion (+Leech Landing 50% heal; HC triangle dmg) ---
    if hero == "thunderfrogs":
        pts = [u["pos"][:]]
        for ji in range(3):
            tp = clamp_pos(sim, sim.advance(u["pos"], aim, 3.0))
            if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
                u["pos"] = tp
            pts.append(u["pos"][:])
            r = 2.6 if ji == 2 else 1.8
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= r:
                    dm = 2200 if sim.distance(u["pos"], e["pos"]) <= 1.0 else 1400
                    hits[eid] = hits.get(eid, 0) + dm
                    if sidx == 0:
                        apply_heal(sim, u, u, round(dm * 0.50), tick)
            _hit_non_heroes(sim, state, side, u["pos"], r, 1400, tick)
        if is_hc:
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.5:
                    hits[eid] = hits.get(eid, 0) + 2100
            _hit_non_heroes(sim, state, side, u["pos"], 3.5, 2100, tick)
        return True

    # --- Nori: dive & emerge consuming fish to scale radius & damage (+Big Haul +3 fish; HC pulls) ---
    if hero == "nori":
        fish = u.get("fish", 0)
        u["fish"] = 0
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, min(6.0, d)))
        if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
            u["pos"] = tp
        r = 2.4 + 0.35 * min(6, fish)
        dm = 2200 + 300 * min(6, fish)
        hit_any = False
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= r:
                if is_hc:
                    sim.knockback(state, e, [u["pos"][i] - e["pos"][i] for i in range(2)], 2.0)
                hits[eid] = hits.get(eid, 0) + dm
                hit_any = True
        if hit_any and sidx == 0:  # Big Haul
            u["fish"] = min(10, u.get("fish", 0) + 3)
        return True

    # --- Vince: moth-scaled super (scatter/bounce/slow/ammo; HC always max power + 4 caterpillars) ---
    if hero == "vince":
        moths = 10 if is_hc else u.get("moths", 0)
        n_shots = 3 if moths >= 3 else 1
        bounces = 1 if moths >= 6 else 0
        for pi in range(n_shots):
            ang = base_ang + (0.0 if n_shots == 1 else (pi - 1) * 0.22)
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": reach * 1.25, "reach": reach * 1.25, "speed": 16.0, "damage": 1600,
                            "side": side, "owner": uid, "hero": "vince", "over_wall": False, "pierce": False,
                            "bounces": bounces, "hit": [], "is_super": True, "hyper": is_hc,
                            "apply_mark": "vince", "super_slow": 8 if moths >= 2 else 0})
        if is_hc:
            for k in range(4):
                ang = k * (math.pi / 2)
                cp = clamp_pos(sim, [u["pos"][0] + math.cos(ang) * 2.0, u["pos"][1] + math.sin(ang) * 2.0])
                state.setdefault("pickups", []).append({
                    "kind": "caterpillar", "pos": cp, "side": side, "owner": uid, "until": tick + 60,
                })
        return True

    # --- Pierce: mark zone & shoot each enemy inside dropping shells (HC 2 waves piercing) ---
    if hero == "pierce":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach, d)))
        waves = 2 if is_hc else 1
        for w in range(waves):
            mult = 0.5 if w == 1 else 1.0
            for eid, e in alive.items():
                if eid[0] != side and sim.distance(impact, e["pos"]) <= 4.0:
                    ed = max(0.03, sim.distance(u["pos"], e["pos"]))
                    bullets.append({"pos": u["pos"][:], "origin": u["pos"][:],
                                    "vec": [(e["pos"][i] - u["pos"][i]) / ed for i in range(2)],
                                    "left": 12.0, "reach": 12.0, "speed": 18.0, "damage": round(2400 * mult),
                                    "side": side, "owner": uid, "hero": "pierce", "over_wall": False,
                                    "pierce": is_hc, "bounces": 0, "hit": [], "is_super": True, "hyper": is_hc,
                                    "drop_shell": True, "start_tick": tick + w * 2})
        return True

    # --- Najia: 3 snakes (6 with HC Twin Snakes leaving poison trail) ---
    if hero == "najia":
        n = 6 if is_hc else 3
        for pi in range(n):
            ang = base_ang + (pi - (n - 1) / 2.0) * 0.20
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": 7.5, "reach": 7.5, "speed": 11.0, "damage": 1200, "side": side,
                            "owner": uid, "hero": "najia", "over_wall": False, "pierce": False, "bounces": 0,
                            "hit": [], "is_super": True, "hyper": is_hc, "aoe_r": 1.6,
                            "gadget_poison": 500, "spawn_zone": ("damage", 1.4, 10, 400) if is_hc else None})
        return True

    # --- Max: speed boost (+HC Unlimited Energy +25% super charge to allies) ---
    if hero == "max":
        for oid, ally in alive.items():
            if oid[0] == side and sim.distance(u["pos"], ally["pos"]) <= 5.0:
                ally["speed_until"] = max(ally.get("speed_until", 0), tick + 20)
                if is_hc:
                    sim.add_charge(ally, 25)
        return True

    # --- Spike: cactus zone (+20% with HC; Fertilize SP0 heals 75% of dmg dealt) ---
    if hero == "spike":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach * 1.05, d)))
        sim.add_zone(state, impact, 3.6 if is_hc else 3.0, side, "slow_damage", tick + 22, 800, uid)
        state["zones"][-1]["fertilize"] = (sidx == 0)
        return True

    # --- Otis: silence starfish (+Stencil Glue 33% longer; HC 1.5s stun) ---
    if hero == "otis":
        dorm = u.pop("otis_dormant", False)
        bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                        "left": reach * 1.15, "reach": reach * 1.15, "speed": 16.0,
                        "damage": 1200, "side": side, "owner": uid, "hero": "otis",
                        "over_wall": False, "pierce": False, "bounces": 0, "hit": [],
                        "is_super": True, "hyper": is_hc, "super_cc": "otis",
                        "otis_mute_ticks": 20 if sidx == 0 else 15,
                        "gadget_stun": 8 if is_hc else 0, "otis_dormant": dorm})
        return True

    # --- Tick: chasing Tick Head (+Thicc Head gear +1000 HP; HC faster & drops 6 mines) ---
    if hero == "tick":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(3.5, d)))
        state["summons"] = [sm for sm in state.get("summons", ()) if sm.get("owner") != uid]
        hp = 4400 + (1000 if has_gear(u, "thicc_head") else 0)
        state.setdefault("summons", []).append({
            "kind": "tick_head", "side": side, "owner": uid, "pos": impact,
            "hp": hp, "max_hp": hp, "speed": 4.4 if is_hc else 3.5, "range": 1.5,
            "dmg": 4000, "cd": 1, "next_atk": tick + 1, "over_wall": False, "hyper": is_hc,
        })
        return True

    # --- Nita / Jessie / Penny / Sirius / Juju / Lola summons with authentic SP/Gear/HC ---
    if hero in ("nita", "jessie", "penny", "sirius", "juju", "lola"):
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(reach * 0.95, d)))
        state["summons"] = [sm for sm in state.get("summons", ()) if sm.get("owner") != uid]
        pm = 1.25 if has_gear(u, "pet_power") else 1.0
        if hero == "nita":
            cd = 1 if sidx == 1 else 3  # Hyper Bear -60% swipe interval
            state.setdefault("summons", []).append({
                "kind": "bear", "side": side, "owner": uid, "pos": impact,
                "hp": round(8000 * (1.20 if is_hc else 1.0)),
                "max_hp": round(8000 * (1.20 if is_hc else 1.0)),
                "speed": 2.4 * (1.15 if is_hc else 1.0), "range": 1.5,
                "dmg": round(800 * pm), "cd": cd, "next_atk": tick + 2, "over_wall": False,
            })
        elif hero == "jessie":
            state.setdefault("summons", []).append({
                "kind": "turret", "side": side, "owner": uid, "pos": impact,
                "hp": round(6600 * (1.50 if is_hc else 1.0)),
                "max_hp": round(6600 * (1.50 if is_hc else 1.0)),
                "speed": 0.0, "range": 8.0,
                "dmg": round(520 * pm * (1.20 if is_hc else 1.0)),
                "cd": 2, "next_atk": tick + 2, "over_wall": False, "shocky": (sidx == 1),
            })
        elif hero == "penny":
            if sidx == 1:  # Master Blaster landing dmg & knockback
                for eid, e in alive.items():
                    if eid[0] != side and sim.distance(impact, e["pos"]) <= 2.6:
                        hits[eid] = hits.get(eid, 0) + 1372
                        sim.knockback(state, e, [e["pos"][i] - impact[i] for i in range(2)], 2.0)
            state.setdefault("summons", []).append({
                "kind": "mortar", "side": side, "owner": uid, "pos": impact,
                "hp": 5600, "max_hp": 5600, "speed": 0.0, "range": 11.0,
                "dmg": round(2400 * pm), "cd": 12, "next_atk": tick + 5, "over_wall": True,
                "hyper": is_hc, "fire_zone": True,
            })
        elif hero == "sirius":
            # Authentic Sirius: auto-charges Super, but MUST collect shadows via basic attacks to spawn any!
            cnt = min(3, u.get("sirius_shadows", 0))
            u["sirius_shadows"] = 0
            for si in range(cnt):
                state.setdefault("summons", []).append({
                    "kind": "shadow", "side": side, "owner": uid,
                    "pos": clamp_pos(sim, [impact[0] + (si - 1) * 0.6, impact[1]]),
                    "hp": round(5000 * (1.25 if is_hc else 1.0)),
                    "max_hp": round(5000 * (1.25 if is_hc else 1.0)),
                    "speed": 2.5 * (1.15 if sidx == 0 else 1.0), "range": 5.0,
                    "dmg": round(1100 * (1.25 if is_hc else 1.0)), "cd": 5, "next_atk": tick + 2, "over_wall": False,
                })
        elif hero == "juju":
            state.setdefault("summons", []).append({
                "kind": "doll", "side": side, "owner": uid, "pos": impact,
                "hp": round(6400 * (1.20 if is_hc else 1.0)),
                "max_hp": round(6400 * (1.20 if is_hc else 1.0)),
                "speed": 2.3 * (1.25 if is_hc else 1.0), "range": 4.5,
                "dmg": round(1200 * (1.20 if is_hc else 1.0)), "cd": 5, "next_atk": tick + 2,
                "over_wall": False, "shield_until": tick + 20 if sidx == 0 else 0, "slow_hit": (sidx == 1),
            })
        else:  # lola ego
            state.setdefault("summons", []).append({
                "kind": "ego", "side": side, "owner": uid, "pos": impact,
                "hp": round(4800 * (1.35 if is_hc else 1.0)),
                "max_hp": round(4800 * (1.35 if is_hc else 1.0)),
                "speed": 2.2, "range": 7.5, "dmg": round(1400 * (1.25 if is_hc else 1.0)),
                "cd": 5, "next_atk": tick + 2, "over_wall": False,
            })
        return True

    # --- Trunk: rush (keeps test_sim2d_movement compatibility!) + spawns ants along path ---
    if hero == "trunk":
        if not sim.start_rush(u, aim, min(4.6, d), damage, 1.0):
            sim.resolve_rush_landing(state, uid, u, alive, hits, damage, 1.0, tick)
        else:
            u["rush"]["trunk_ants"] = True
            u["rush"]["trunk_hc"] = is_hc
        return True

    # --- Darryl: rolling rush (keeps test_sim2d_movement compatibility!) + Steel Hoops / Rolling Reload / HC bullets ---
    if hero == "darryl":
        if sim.start_rush(u, aim, 6.5, damage, 1.0, rolling=True):
            u["shield_until"] = max(u.get("shield_until", 0), tick + 7)
            if sidx == 0:
                u["steel_hoops_until"] = tick + 15
            if sidx == 1:
                u["rolling_reload_until"] = tick + 25
            if is_hc:
                u["rush"]["darryl_hc"] = True
        return True

    # --- Cordelius / Charlie / Colette / Hank / Gray / Surge / Leon / Pearl / R-T / Belle / Cosmo / Rey / Ruby / Doug / Barley ---
    # Let sim2d.py handle these with enhanced HC/SP hooks!
    u["super"] = 100  # Restore so sim2d.py's activate_super consumes it cleanly
    return False
