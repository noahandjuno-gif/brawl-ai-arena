"""Authentic 111-hero mechanics, Star Powers (222), Gadgets (222), Hypercharges (111),
Exclusive Gears (16), and Buffies (33) for sim2d.py.

Zero third-party dependencies.
"""
import math
import random


SHADE_CENTER_HALF_ANGLE = math.acos(.90)
BONNIE_SUGAR_RUSH_RATE = 1.30
MANDY_FOCUSED_SUPER_CAST_FACTOR = .70


def record_hit(hits, target, damage, owner):
    """Queue one attributed hit. Direct ability callers may request totals in a dict."""
    if isinstance(hits, dict):
        hits[target] = hits.get(target, 0) + damage
    elif damage > 0:
        hits.append((target, damage, owner))


def sp_idx(u):
    return int(u.get("star_power_idx", 0))


def is_grounded(u, tick):
    """Both fields block voluntary movement skills. Each expires independently."""
    return u.get("ruby_ground_until", 0) > tick or u.get("cosmo_ground_until", 0) > tick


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
    """Legacy single-category selection for units using the older loadout."""
    if not sim.hero_has_buffy(u["hero"]):
        return None
    return u.get("buffie", sim.ROSTER[u["hero"]].get("default_buffie", "hyper"))


def active_buffies(sim, u):
    """Return the equipped categories, falling back to the legacy selection."""
    if "active_buffies" in u:
        return tuple(u["active_buffies"] or ())
    legacy = active_buffie(sim, u)
    return (legacy,) if legacy else ()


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


def healing_multiplier(target, tick):
    if target.get("wendy_no_heal_until",0)>tick:
        return 0.0
    mult = 1.0
    if target.get("gas_heal_until",0)>tick:mult*=.5
    if target.get("malaise_until", 0) > tick:
        mult *= 0.25
    if target.get("antiheal_until", 0) > tick:
        mult *= 0.25
    if target.get("crow_antiheal_until", target.get("crow_poison_until",0)) > tick:
        mult *= 0.50
    if target.get("angelo_antiheal_until",0)>tick:
        mult *= .60
    return mult


def apply_heal(sim, owner, target, amount, tick=0):
    """Apply healing respecting anti-heal debuffs (Crow poison -50%, Byron Malaise -75%, Wendy anti-heal)."""
    if amount <= 0 or target["hp"] <= 0:
        return 0
    if target.get("cocoon_hp",0)>0 and not target.get("najia_vase"):
        return 0
    eff = round(amount * healing_multiplier(target,tick))
    if eff <= 0:
        return 0
    cap = unit_max_hp(sim, target)
    restored = min(eff, max(0, cap - target["hp"]))
    target["hp"] += restored
    if restored and target["hp"] == cap and "shield" in target.get("gears", ()):
        target["gear_shield_next"] = tick + round(1/sim.DT)
    rates = {"doug": 12.6 / 1200}
    if owner and owner["hero"] in rates and restored > 0:
        sim.add_charge(owner, restored * rates[owner["hero"]])
    return restored


def unit_max_hp(sim, u):
    hero = u["hero"]
    base = sim.ROSTER[hero]["stats"]["health"]
    if hero == "frank" and sp_idx(u) == 1:  # Sponge
        base += 1360
    if hero == "bonnie" and u.get("bonnie_form") == "human":
        base = 6200
    if hero == "meg":
        base = 7400 if meg_is_mecha(u) else 4800
    if hero=="moe" and u.get("moe_driller_until"):
        base=7000
    if hero=="mortis":
        base+=u.get("mortis_harvest_hp",0)
    base += u.get("bonus_max_hp",0)+u.get("arena_hp",0)+u.get("ruffs_promotion",0)
    if u.get("ruffs_buff"):
        base+=700
    if u.get("power_level")==9:base=round(base*.9)
    if u.get("power_cubes"):base+=sim.CUBE_HP*u["power_cubes"]
    if u.get("ko_losses"):
        return round(base*sim.FIVE_KO_PERCENT[u["ko_losses"]]/100)
    return base


def meg_is_mecha(u):
    return u.get("meg_form","mecha")!="human"


def unit_max_ammo(sim, hero, u=None):
    if u is not None:
        if hero=="moe" and u.get("moe_driller_until"):
            return 40
        if hero=="draco" and u.get("draco_until"):
            return 40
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


# Factors multiply the remaining time for the same fraction of one ammunition bar.
TIMED_RELOAD_FACTORS = {"poco_reload_until": .75, "nita_reload_until": .75,
                        "charge_boost_until": .7, "outburst_until": 1/1.5}


def timed_reload_factor(sim, unit, field):
    if field == "charge_boost_until" and (unit["hero"] != "surge" or "gadget" not in active_buffies(sim,unit)):
        return 1.
    return TIMED_RELOAD_FACTORS[field]


def set_reload_window(sim, unit, field, end, tick):
    was_active = unit.get(field,0) > tick
    if was_active != (end > tick):
        factor = timed_reload_factor(sim,unit,field)
        sim.rescale_reload(unit,tick,1/factor if was_active else factor)
    unit[field] = end


def expire_reload_windows(sim, unit, tick):
    for field in TIMED_RELOAD_FACTORS:
        end = unit.get(field,0)
        if tick-1 < end <= tick:
            sim.rescale_reload(unit,tick,1/timed_reload_factor(sim,unit,field))


def tuning_fork_pulse(sim, uid, owner, alive, tick, buffed):
    side=sim.combat_side(uid,owner)
    realm=sim.in_realm(owner,tick)
    for aid,ally in alive.items():
        if (sim.combat_side(aid,ally)==side and sim.in_realm(ally,tick)==realm
                and not sim.is_untargetable(ally,tick) and not ally.get("cocoon_hp")
                and sim.distance(owner["pos"],ally["pos"])<=10/3):
            apply_heal(sim,owner,ally,1400,tick)
            if buffed:
                set_reload_window(sim,ally,"poco_reload_until",tick+round(2/sim.DT),tick)


def berry_reload_mult(sim,state,uid,u,tick):
    side=sim.combat_side(uid,u) if uid else None
    realm=sim.in_realm(u,tick)
    rate=1.
    for zone in state.get("zones",()):
        if (zone["kind"]!="berry_ice" or zone["until"]<=tick or zone["side"]!=side
                or zone["realm"]!=realm or sim.distance(u["pos"],zone["pos"])>zone["r"]):
            continue
        if zone["owner"]==uid:
            if u["hero"]=="berry" and sp_idx(u)==0:
                return 2/3
            continue
        source=state.get("units",{}).get(zone["owner"])
        if (source and source["hero"]=="berry" and sp_idx(source)==0
                and "star" in active_buffies(sim,source)):
            rate=1/1.20
    return rate


def nova_reload_factor(unit, tick):
    if unit.get("nova_form_until",0)<=tick:
        return 1.
    return (.7/1.6)*(.10 if unit.get("nova_hc_until",0)>tick else 1.)


def unit_reload_mult(sim, state, uid, u, tick):
    """Authentic per-hero Star Power, Gear, Hypercharge & debuff reload time multiplier (<1 = faster)."""
    hero = u["hero"]
    mult = 1.0
    sidx = sp_idx(u)
    if has_gear(u, "reload_speed"):
        mult *= 0.85
    if hero=="surge" and u.get("charge_boost_until",0)>tick and "gadget" in active_buffies(sim, u):
        mult *= TIMED_RELOAD_FACTORS["charge_boost_until"]
    if hero == "tick" and sidx == 1:  # Automa-Tick Reload (-9%)
        mult *= 2180/2400
    elif hero == "bull" and sidx == 0 and u["hp"] < unit_max_hp(sim, u) * 0.60:  # Berserker
        mult *= 0.50
    elif hero == "darryl" and sidx == 1 and u.get("rolling_reload_until", 0) > tick:
        mult *= 0.50
    elif hero=="max" and sidx==1 and any(abs(v)>.01 for v in u.get("vel",())):
        mult *= 1.1/1.3
    elif hero=="nita" and u.get("nita_reload_until",0)>tick:
        mult *= TIMED_RELOAD_FACTORS["nita_reload_until"]
    elif hero == "alli":
        mult *= sim.alli_reload_factor(state,u,tick)
    elif hero == "ash" and sidx == 1:
        mult /= 1.0 + .40*u.get("rage",0)/100
    elif hero == "edgar" and u.get("outburst_until", 0) > tick:  # +50% reload speed
        mult *= TIMED_RELOAD_FACTORS["outburst_until"]
    elif hero == "starrnova":
        mult *= nova_reload_factor(u,tick)
    elif hero == "cordelius" and sim.in_realm(u,tick):
        mult *= 0.80
    elif hero == "bonnie" and u.get("sugar_rush_until", 0) > tick:
        mult /= BONNIE_SUGAR_RUSH_RATE
    mult *= sim.meeple_reload_rate(state, uid, u, tick)
    mult *= berry_reload_mult(sim,state,uid,u,tick)
    if u.get("poco_reload_until",0)>tick:
        mult *= TIMED_RELOAD_FACTORS["poco_reload_until"]
    # Chester Candy Beans reload buff
    if u.get("candy_buff") == "reload" and u.get("candy_until", 0) > tick:
        mult *= 0.40
    return mult


def clancy_stage(unit):
    tokens=unit.get("tokens",0)
    return 3 if tokens>=24 else 2 if tokens>=5 else 1


def drop_pierce_shell(sim,state,uid,owner,direction,tick):
    serial=owner.get("pierce_shell_serial",0)
    owner["pierce_shell_serial"]=serial+1
    sign=1 if serial%2==0 else -1
    dx,dy=direction
    if abs(dx)+abs(dy)<1e-8:dx=1.
    offsets=[(-dy*sign,dx*sign),(dy*sign,-dx*sign),(-dx,-dy),(dx,dy)]
    pos=owner["pos"][:]
    for ox,oy in offsets:
        candidate=clamp_pos(sim,[pos[0]+1.5*ox,pos[1]+1.5*oy])
        if sim.distance(pos,candidate)>1 and sim.can_move(state,candidate,candidate,owner):
            pos=candidate
            break
    ready=tick+math.ceil(sim.distance(owner["pos"],pos)/(2000/300)/sim.DT)
    state.setdefault("pickups",[]).append({"kind":"shell","pos":pos,"side":uid[0],"owner":uid,
                                         "ready":ready,"until":ready+round(8/sim.DT),
                                         "realm":sim.in_realm(owner,tick)})


def unit_speed_mult(sim, state, uid, u, alive, tick):
    """Authentic per-hero Star Power, Gadget, Form & Buffie movement speed multiplier."""
    hero = u["hero"]
    sidx = sp_idx(u)
    mult = 1.0
    if u.get("gale_twister_speed_until",0)>tick:
        mult*=1.20
    if hero=="brock" and u.get("brock_laces_speed_until",0)>tick:
        mult*=1.30
    if hero=="brock" and sidx==0 and u.get("rocket_rain") and "star" in active_buffies(sim, u):
        mult *= 1.2
    elif hero=="shelly" and u.get("shelly_band_aid_speed_until",0)>tick:
        mult*=1.15
    elif hero=="nori" and u.get("nori_speed_until",0)>tick:
        mult*=1.20
    elif hero=="berry" and u.get("berry_sticky_speed_until",0)>tick:
        mult*=1.10
    elif hero=="amber":
        if u.get("amber_contact_until",0)>tick:
            mult*=1.20
        if sidx==0 and "star" in active_buffies(sim, u) and any(
            zone["kind"]=="amber_oil" and zone["owner"]==uid and zone["until"]>tick
            and bool(zone.get("realm"))==sim.in_realm(u,tick)
            and any(sim.distance(u["pos"],point)<=radius for point,radius in sim.amber_oil_parts(zone))
            for zone in state.get("zones",())
        ):
            mult*=1.10
    elif hero=="buster" and u.get("buster_shield_until",0)>tick:
        mult *= 620/800
    elif hero=="sam" and u.get("sam_throw_speed_until",0)>tick:
        mult*=1.25
    elif hero=="dynamike" and u.get("dyna_spin_speed_until",0)>tick:
        mult*=1.20
    elif hero=="colt" and sidx==0:
        mult *= 1.13
        if u.get("colt_speed_until",0)>tick:
            mult *= 1.20
    elif hero == "bibi" and sidx == 0 and u.get("homerun_ready"):  # Home Run
        mult *= 1.12
    elif hero == "rico" and sidx == 1:
        ratio=u["hp"]/unit_max_hp(sim,u)
        if ratio<.40:
            mult*=1.40 if ratio<.10 and "star" in active_buffies(sim,u) else 1.25
    elif hero == "leon" and sidx == 0 and u.get("leon_super_until", 0) > tick:  # Smoke Trails
        mult *= 1.30
    elif hero=="pierce" and sidx==1:
        mult *= 1+.15*sum(until>tick for until in u.get("pierce_shell_speed",()))
    elif hero=="clancy" and clancy_stage(u)==3:
        mult *= 1.13
    elif hero == "melodie" and sidx == 0:  # Fast Beats (+6% per orbiting note)
        notes = len(u.get("orbit_notes", ()))
        if notes:
            mult *= 1.0 + 0.06 * notes
    elif hero == "lily" and sidx == 1:  # Vigilance (enemy in charge radius)
        if any(sim.combat_side(eid,e)!=sim.combat_side(uid,u) and sim.in_realm(e,tick)==sim.in_realm(u,tick)
               and sim.shadow_realm_token(e)==sim.shadow_realm_token(u)
               and sim.distance(u["pos"], e["pos"]) <= 6.0 for eid, e in alive.items()):
            mult *= 1.15
    elif hero == "angelo" and sidx == 1 and u.get("angelo_flow_until",0)>tick:  # Flow
        mult *= 1.25
    elif hero == "grom" and sidx == 0 and u.get("super", 0) >= 100:  # Foot Patrol
        mult *= 1.15
    elif hero == "ollie" and sidx == 0 and near_wall(sim, state, u["pos"], 2.2):  # Kick, Push
        mult *= 1.20
    elif hero == "jaeyong" and sidx == 0:  # The Crowd Goes Mild (+15% per nearby teammate)
        cnt=sum(1 for oid,ally in alive.items() if oid!=uid and sim.combat_side(oid,ally)==sim.combat_side(uid,u)
                and not ally.get("cocoon_hp") and sim.shadow_realm_token(ally)==sim.shadow_realm_token(u)
                and sim.in_realm(ally,tick)==sim.in_realm(u,tick) and sim.distance(u["pos"],ally["pos"])<=25/6)
        if cnt:
            mult *= 1.0 + 0.15 * cnt
    elif hero == "hank" and sidx == 0 and u.get("charge_shot"):  # It's Gonna Blow
        if (tick-u["charge_shot"]["start_tick"])*sim.DT > .8*sim.CHARGE_ATTACK["hank"][0]+1e-9:
            mult *= 1.10
    elif hero == "ash":
        mult*=(750+50*ash_rage_stage(u))/750
    elif hero=="damian" and u.get("damian_speed_until",0)>tick:
        mult*=1.30
    elif hero=="trunk" and sim.trunk_ants_at(state,u,sim.combat_side(uid,u),tick):
        mult*=1.30
    elif hero == "starrnova" and u.get("nova_form_until", 0) > tick:
        mult *= 1.25
    elif hero == "draco" and u.get("draco_until", 0) > tick:
        mult *= 1.20
    elif hero == "carl" and u.get("carl_spin_until", 0) > tick:
        mult *= 1440/750
    elif hero == "shade":
        if u.get("shade_ghost_until", 0) > tick:
            mult *= 1.30
        if u.get("shade_speed_until", 0) > tick:
            # An older save contains only the expiry of its one speed boost.
            expiries = u.get("shade_speed_stacks", (u["shade_speed_until"],))
            mult *= 1. + .20 * sum(until > tick for until in expiries)
    elif hero == "janet" and u.get("fly_until", 0) > tick:
        mult *= 1400/750
    elif hero == "bonnie" and u.get("bonnie_form") == "human":
        mult *= 855/630
    elif hero == "bonnie" and u.get("sugar_rush_until", 0) > tick:
        mult *= 1.30
    elif hero == "gigi" and u.get("gigi_spin_until", 0) > tick:
        mult *= 1.35
    elif hero == "moe" and u.get("moe_driller_until", 0) > tick:
        firing=u.get("moe_speed_firing",False)
        native=(1400 if firing else 1200) if sidx==1 else (1080 if firing else 1000)
        mult*=native/800*(1.2 if u.get("moe_form_hyper") and u.get("hyper_until",0)<=tick else 1.)
    if hero=="max" and u.get("max_run_hit_until",0)>tick:
        mult*=1.20
    if sim.eightbit_aura_active(u,"eightbit_plugged_self_until",tick):
        mult*=1.25
    if sim.eightbit_aura_active(u,"eightbit_plugged_team_until",tick):
        mult*=1.10
    # Temporary speed buffs (Stu Speed Zone, Jae-yong trail, Sandy HC Swift Winds, Candy Beans, etc.)
    if any(z["kind"]=="speed" and z["side"] == uid[0] and sim.distance(u["pos"], z["pos"]) <= z["r"]
           for z in state.get("zones", ())):
        mult *= 1.20
    if ((u.get("sandy_speed_until",0)>tick and u.get("sandy_speed_realm")==sim.in_realm(u,tick))
            or any(z["kind"]=="stealth" and z.get("swift_winds") and z["side"]==sim.combat_side(uid,u)
                   and tick<z["until"] and z.get("realm",False)==sim.in_realm(u,tick)
                   and sim.distance(u["pos"],z["pos"])<=z["r"] for z in state.get("zones",()))):
        mult *= 1.20
    if u.get("hex_until", 0) > tick and u.get("hex_obsession"):
        mult *= 1.33
    if hero=="bull" and u.get("bull_stomp_speed_until",0)>tick:
        mult*=1.30
    if (u.get("leon_candy_speed_until",0)>tick and
            not (hero=="leon" and sidx==0 and u.get("leon_super_until",0)>tick)):
        mult*=1.15
    if u.get("gus_spirit_speed_until",0)>tick:
        mult*=1.15
    return mult


def unit_bush_reveal_radius(sim, u, tick=0):
    base = sim.BUSH_REVEAL_DIST
    if u["hero"] == "bo" and sp_idx(u) == 0:  # Circling Eagle (+150% -> 5.0 tiles)
        return base * 2.5
    if u["hero"] == "janet" and sp_idx(u) == 0 and u.get("fly_until", 0) > tick:
        return max(base, 12/3)
    return base


def unit_super_charge_mult(sim, state, uid, u, tick):
    mult = 1.0
    if has_gear(u, "super_charge"):
        mult *= 1.10
    if u["hero"]=="gigi" and sp_idx(u)==0 and tick-u.get("gigi_damage_tick",-999)>=round(2/sim.DT):
        mult*=1.30
    if u.get("charge_boost_until", 0) > tick:
        mult *= u.get("charge_boost_mult", 1.30)
    if u["hero"] == "edgar" and u.get("outburst_until", 0) > tick:
        mult *= 2.5
    # Bo Super Totem (+50% super charge rate)
    if uid and any(sm["kind"] == "totem" and sm["side"] == sim.combat_side(uid,u) and sm["hp"] > 0
                   and bool(sm.get("realm")) == sim.in_realm(u,tick)
                   and sim.distance(u["pos"], sm["pos"]) <= sm.get("range",1600/300)
                   for sm in state.get("summons", ())):
        mult *= 1.50
    return mult


def unit_damage_taken_mod(sim, state, uid, u, damage, tick, alive=None, hits=None, attacker=None):
    """Apply authentic Star Power / Gadget / Super shields & damage reductions (before HC shield)."""
    if u.get("rey_aim_until",0)>tick:
        progress=min(1.,max(0.,(tick-u.get("rey_aim_start",tick))/15))
        damage=round(damage*(1.-.30*progress))
    hero = u["hero"]
    sidx = sp_idx(u)
    if sim.damage_immune(u, tick):
        return 0
    # Trunk Worker Ants: heal from first damage source for 2s
    if u.get("worker_ants_until", 0) > tick:
        u["worker_ants_until"] = 0
        apply_heal(sim, u, u, damage, tick)
        return 0
    # Surge Power Shield: absorb 50% of next hit & reload 1 ammo
    if u.get("power_shield_until", 0) > tick:
        u["power_shield_until"] = 0
        if hero=="surge" and "gadget" in active_buffies(sim, u):
            base=sim.hero_gadget(hero,u)[1]*(.85 if has_gear(u,"gadget_cd") else 1.)
            u["gadget_cd"]=max(tick,u["gadget_cd"]-round(.30*base/sim.DT))
        u["ammo"] = min(unit_max_ammo(sim, hero, u), u["ammo"] + 1)
        damage = round(damage * 0.50)
    # Percentage reductions
    if u.get("max_team_shield_until",0)>tick:
        damage=round(damage*.75)
    if hero=="chuck":
        if u.get("chuck_rail") or u.get("chuck_rail_tick")==tick:
            damage=round(damage*.65)
        elif u.get("chuck_shield_until",0)>tick:
            damage=round(damage*.80)
    if hero == "rosa" and u.get("rosa_shield_until", 0) > tick:
        damage = round(damage * 0.30)  # 70% authentic Rosa Super shield
    elif hero=="trunk" and u.get("trunk_rush_shield_until",0)>tick:
        damage=round(damage*.5)
    elif hero=="bull" and (u.get("rush") or {}).get("bull_hyper"):
        damage=round(damage*.20)
    elif hero == "draco" and u.get("draco_until", 0) > tick:
        damage = round(damage * 0.75)
    elif hero == "bolt" and u.get("bolt_overdrive_until", 0) > tick:
        damage = round(damage * 0.70)
    elif hero=="darryl" and u.get("darryl_roll_shield_until",0)>tick:
        damage=round(damage*.50)
    elif u.get("last_hurrah_until", 0) > tick:
        damage = round(damage * 0.50)
    # Star Power DRs
    if hero == "bull" and sidx == 1 and u["hp"] < unit_max_hp(sim, u) * 0.30:  # Tough Guy
        damage = round(damage * 0.70)
    elif hero=="bibi" and sidx==1 and (u.get("homerun_ready") or u.get("bibi_bubble_shield",0)>tick):
        damage = round(damage * 0.80)
    elif hero == "jacky" and sidx == 1:  # Hardy Hard Hat
        damage = round(damage * 0.75)
    elif hero == "carl" and sidx == 1 and u.get("carl_spin_until", 0) > tick:  # Protective Pirouette
        damage = round(damage * 0.65)
    elif hero == "colette" and sidx == 1:  # Mass Tax
        if u.get("stun_until",0)>tick:
            sim.interrupt_colette_dash(u)
        elif u.get("colette_return") is not None:
            damage = round(damage * 0.40)
        elif u.get("mass_tax_until", 0) > tick:
            damage = round(damage * 0.70)
    elif (hero=="mortis" and sidx==1 and "star" in active_buffies(sim, u)
          and u.get("mortis_long_step_tick")==tick):
        damage=round(damage*.65)
    elif hero == "shade" and sidx == 1 and u.get("shade_ghost_until", 0) > tick:  # Hardened Hoodie
        damage = round(damage * 0.80)
    elif hero == "nani" and sidx == 1 and u.get("peep_until", 0) > tick:  # Tempered Steel
        damage = round(damage * 0.20)
    elif hero == "bea" and sidx == 1 and u.get("bea_charged"):  # Honeycomb
        damage = round(damage * 0.70)
    elif hero == "sprout" and sidx == 1 and (sim.inside_cover(state,u["pos"]) or tick<u.get("sprout_shield_until",0)):  # Photosynthesis
        damage = round(damage * 0.70)
    elif hero == "hank" and sidx == 1 and near_wall(sim, state, u["pos"], 2.0):  # Take Cover!
        damage = round(damage * 0.80)
    elif hero == "rt" and sidx == 1 and u.get("split_origin") is not None:  # Recording
        damage = round(damage * 0.75)
    elif hero == "darryl" and sidx == 0 and u.get("steel_hoops_until", 0) > tick:  # Steel Hoops
        if u.get("darryl_roll_shield_until",0)<=tick:
            damage = round(damage * 0.75)
    elif hero == "buster" and sidx == 1 and u.get("buster_shield_until", 0) > tick:  # Kevlar Vest
        damage = round(damage * 0.90)
    elif hero == "belle" and sidx == 0 and u.get("belle_shield_until", 0) > tick:  # Positive Feedback
        damage = round(damage * 0.80)
    elif hero == "meg" and sidx == 0 and u.get("meg_shield_until", 0) > tick:  # Force Field
        damage = round(damage * 0.70)
    elif hero == "gray" and sidx == 0 and u["hp"] >= unit_max_hp(sim, u):  # Fake Injury
        damage = round(damage * 0.50)
    elif (hero == "kenji" and sidx == 1 and damage > 0
          and attacker and attacker[0] != sim.combat_side(uid, u)
          and tick - u.get("last_dmg_tick", -100) >= round(5/sim.DT)):  # Nigiri Nemesis
        damage = round(damage * 0.40)
    elif hero == "fang" and sidx == 1 and damage > 0 and tick >= u.get("divine_soles_cd", 0):  # Divine Soles
        u["divine_soles_cd"] = tick + round(3 / sim.DT)
        red = min(round(unit_max_hp(sim, u) * .10), math.floor(damage * .90))
        damage -= red
    elif hero == "hank" and u.get("barricade_until", 0) > tick:
        damage = round(damage * 0.60)
    elif hero == "juju" and u.get("juju_earth_until", 0) > tick:
        damage = round(damage * 0.70)
    if (hero=="nani" and u.get("return_sender_until",0)>tick and damage>0
            and attacker in (alive or {}) and sim.combat_side(attacker,alive[attacker])!=sim.combat_side(uid,u)):
        u.pop("return_sender_until",None)
        reflected=round(damage*.80)
        damage-=reflected
        sim.launch_nani_reflection(state,uid,u,attacker,alive[attacker],reflected,tick)
    # Fear / Expose / Vulnerability marks
    if u.get("fear_amp_until", 0) > tick:
        damage = round(damage * 1.25)
    if u.get("expose_until", 0) > tick:
        damage = round(damage * 1.35)
    if hero == "larrylawrie" and sidx == 0 and damage > 0 and not sim.in_realm(u,tick):
        lawrie = sim.larrylawrie_original(state,uid)
        if lawrie and sim.distance(u["pos"],lawrie["pos"]) <= 8.:
            transferred = round(damage*.30)
            sim.damage_summon(lawrie,transferred,tick)
            damage -= transferred
    # Planet Protector redirects hero damage while both are on the normal field.
    if damage>0 and not sim.in_realm(u,tick):
        gen=next((sm for sm in state.get("summons",()) if sm["kind"]=="shield_gen"
                  and sm["side"]==sim.combat_side(uid,u) and sm["hp"]>0
                  and sim.distance(u["pos"],sm["pos"])<=20/3),None)
        if gen:
            absorbed=min(gen["hp"],round(damage*(.90 if gen.get("hyper") else .60)))
            gen["hp"]-=absorbed
            damage-=absorbed
    if u.get("wendy_ally_shield",0)>0 and damage>0:
        absorbed=min(u["wendy_ally_shield"],damage)
        u["wendy_ally_shield"]-=absorbed
        damage-=absorbed
    # Decaying flat shield (Edgar Hardcore, Gus Spooky, Ollie Renegade, Poco HC, Pam HC, Bolt Oil Change, Crow Instapoison, Pierce)
    if u.get("bell_until"):
        sim.decay_mrp_bell_shield(u,tick)
    if u.get("bell_shield",0)>0:
        absorbed=min(damage,u["bell_shield"])
        damage-=absorbed
        u["bell_shield"]-=absorbed
    if u.get("decay_shield", 0) > 0 and damage > 0:
        ab = min(u["decay_shield"], damage)
        u["decay_shield"] -= ab
        damage -= ab
    if u.get("pam_overheal",0)>0 and damage>0:
        absorbed=min(u["pam_overheal"],damage)
        u["pam_overheal"]-=absorbed
        damage-=absorbed
    if u.get("ollie_renegade",0)>0 and damage>0:
        absorbed=min(u["ollie_renegade"],damage)
        u["ollie_renegade"]-=absorbed
        damage-=absorbed
    u["last_dmg_tick"] = tick
    # Track recent damage for Max Sneaky Sneakers.
    hist = u.setdefault("dmg_hist", [])
    hist.append((tick, damage))
    u["dmg_hist"] = [(t, d) for t, d in hist if tick - t <= 15]
    return damage


def unit_outgoing_damage_mult(sim, state, uid, u, tick):
    """Authentic outgoing damage multipliers (debuffs on attacker + buffs on attacker)."""
    mult = 1.0
    if u.get("emz_weak_until",0)>tick:
        mult*=.85
    # Crow Extra Toxic (-15% dmg while poisoned by Crow with SP0)
    if u.get("extra_toxic_until", 0) > tick:
        mult *= 0.85
    # Lou Hypothermia (up to -50% dmg based on freeze meter)
    if u.get("hypothermia") and u.get("freeze", 0) > 0:
        mult *= max(0.50, 1.0 - 0.50 * (u["freeze"] / 100.0))
    # Sandy Exhausting Storm gear (-20% dmg inside enemy sandstorm)
    if any(z["kind"] == "stealth" and z.get("exhausting") and z["side"] != sim.combat_side(uid,u)
           and tick<z["until"] and z.get("realm",False)==sim.in_realm(u,tick) and sim.distance(u["pos"], z["pos"]) <= z["r"] for z in state.get("zones", ())):
        mult *= 0.80
    if any(sim.trunk_ants_at(state,u,rival,tick,effect="dmg_reduce")
           for rival in sim.participant_sides(state) if rival!=sim.combat_side(uid,u)):
        mult*=.85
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
        mult *= 1.20
    if u["hero"]=="trunk" and sim.trunk_ants_at(state,u,sim.combat_side(uid,u),tick):
        mult*=1.30
    if u["hero"] == "starrnova" and sp_idx(u)==0 and u.get("nova_form_until", 0) > tick:
        mult *= 1.0 + 0.04 * min(5, u.get("nova_stacks", 0))
    if u["hero"] == "lola" and sp_idx(u) == 0 and u.get("ammo", 1) == 0:  # Improvise (last round)
        mult *= 1.30
    if u["hero"] == "buster" and sp_idx(u) == 0:  # Blockbuster (+20% per ally in charge area)
        allies_near = len(sim.buster_near_allies(uid,u,state["units"],tick))
        mult *= 1.0 + 0.20 * allies_near
    return mult


def tick_hero_states(sim, state, alive, hits, bullets, tick):
    """Update all per-hero passive bars, orbiting notes, active supers, gadgets, and SP ticks."""
    # Expire temporary walls (Sprout hedge / Damian Wall of Sound)
    tw = state.get("temp_walls")
    if tw:
        keep_tw = []
        expired_rects = []
        expired_hard_amps = []
        for item in tw:
            if tick >= item["until"]:
                destination=expired_hard_amps if item.get("damian_hard_amp") else expired_rects
                destination.append(item["rect"])
            else:
                keep_tw.append(item)
        if expired_rects:
            state["geometry"]["walls"] = [w for w in state["geometry"]["walls"] if w not in expired_rects]
        if expired_hard_amps:
            state["geometry"]["indestructible_walls"]=[rect for rect in state["geometry"]["indestructible_walls"]
                                                     if rect not in expired_hard_amps]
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
                friends=[(sim.distance(ally["pos"],pk["pos"]),oid,ally) for oid,ally in alive.items()
                         if sim.combat_side(oid,ally)==pk["side"] and not sim.in_realm(ally,tick)
                         and not sim.is_untargetable(ally,tick) and not ally.get("cocoon_hp")]
                if friends:
                    gap,_,ally=min(friends)
                    if pk.get("gus_homing") and gap>1.:
                        pk["pos"]=sim.advance(pk["pos"],ally["pos"],(20*20/300)*sim.DT)
                        gap=sim.distance(ally["pos"],pk["pos"])
                    if gap<=1.:
                        heal=2400 if pk.get("bonanza") else 1600
                        apply_heal(sim,state["units"].get(pk["owner"]),ally,heal,tick)
                        consumed=True
            elif kind == "shell":
                owner = alive.get(pk["owner"])
                if (owner and owner["hero"]=="pierce" and not sim.is_untargetable(owner,tick)
                        and not owner.get("cocoon_hp",0) and sim.in_realm(owner,tick)==pk.get("realm",False)
                        and tick>=pk.get("ready",0) and sim.distance(owner["pos"],pk["pos"])<=1.):
                    owner["ammo"] = min(unit_max_ammo(sim, "pierce", owner), owner["ammo"] + 1)
                    owner.pop("pierce_reloading",None)
                    if owner["ammo"]>=unit_max_ammo(sim,"pierce",owner):
                        owner.pop("pierce_ammo_fraction",None)
                    if sp_idx(owner)==1:
                        stamps=[t for t in owner.get("pierce_shell_speed",()) if t>tick]
                        owner["pierce_shell_speed"]=[*stamps,tick+round(1/sim.DT)]
                    enemies = [(sim.distance(owner["pos"], e["pos"]), eid, e) for eid, e in alive.items()
                               if sim.combat_side(eid,e)!=sim.combat_side(pk["owner"],owner)
                               and sim.in_realm(e,tick)==sim.in_realm(owner,tick)
                               and not sim.is_untargetable(e,tick) and sim.is_detected(state,eid,pk["side"])]
                    if enemies:
                        _, _, te = min(enemies)
                        d = max(0.03, sim.distance(owner["pos"], te["pos"]))
                        vec = [(te["pos"][i] - owner["pos"][i]) / d for i in range(2)]
                        bullets.append({"pos": owner["pos"][:], "origin": owner["pos"][:], "vec": vec,
                                        "left":10.,"reach":10.,"speed":4000/300,"damage":1200,
                                        "side": pk["side"], "owner": pk["owner"], "hero": "pierce",
                                        "over_wall":True,"pierce":False,"bounces":0,"hit":[],
                                        "is_super":False,"hyper":False,"realm":sim.in_realm(owner,tick),
                                        "charge_gain":9.,"extra_radius":100/300})
                    consumed = True
            elif kind == "caterpillar":
                consumed=sim.tick_vince_caterpillar(state,pk,alive,tick)
            elif kind=="eightbit_ammo":
                consumed=sim.pick_up_eightbit_ammo(state,pk,alive,tick)
            elif kind == "ruffs_buff":
                candidates=[(sim.distance(ally["pos"],pk["pos"]),oid) for oid,ally in alive.items()
                            if sim.combat_side(oid,ally)==pk["side"] and not ally.get("ruffs_buff")
                            and not sim.in_realm(ally,tick) and not sim.is_untargetable(ally,tick)
                            and not ally.get("cocoon_hp") and sim.distance(ally["pos"],pk["pos"])<=4/3]
                if candidates:
                    ally=alive[min(candidates)[1]]
                    ally["ruffs_buff"]=True
                    ally["hp"]=min(unit_max_hp(sim,ally),ally["hp"]+700)
                    if pk.get("hc"):
                        ally["hyper"]=100
                    consumed=True
            elif kind=="damian_mic":
                allies=[(sim.distance(ally["pos"],pk["pos"]),aid,ally)
                        for aid,ally in alive.items() if sim.combat_side(aid,ally)==pk["side"]
                        and sim.in_realm(ally,tick)==pk.get("realm",False)
                        and not sim.is_untargetable(ally,tick) and not ally.get("cocoon_hp")
                        and sim.distance(ally["pos"],pk["pos"])<=.8]
                if allies and tick>=pk.get("ready",0):
                    _,_,ally=min(allies)
                    apply_heal(sim,alive.get(pk["owner"]),ally,3200,tick)
                    consumed=True
            elif kind == "knuckles":
                owner = alive.get(pk["owner"])
                if owner and not owner.get("sam_has_knuckles",True) and not sim.in_realm(owner,tick):
                    # Only the physical pickup requires a grounded, free owner.
                    # The thrown item's remote charge is independent of that contact.
                    if (tick>=pk.get("ready",0) and not owner.get("cocoon_hp")
                            and not sim.is_untargetable(owner,tick)
                            and sim.distance(owner["pos"],pk["pos"])<=1.):
                        sim.collect_sam_knuckles(owner,tick)
                        consumed = True
                    elif sp_idx(owner)==1 and tick>=pk.get("charge_from",0) and any(
                        sim.combat_side(eid,e)!=pk["side"] and not sim.in_realm(e,tick)
                        and sim.distance(e["pos"],pk["pos"])<=650/300 for eid,e in alive.items()
                    ):
                        owner["super"]=min(100.,owner["super"]+10.*sim.DT)
            elif kind == "shroom":
                eligible=[(sim.distance(unit["pos"],pk["pos"]),oid,unit)
                          for oid,unit in alive.items()
                          if sim.in_realm(unit,tick) and not sim.is_untargetable(unit,tick)
                          and sim.distance(unit["pos"],pk["pos"])<=4/3]
                if eligible:
                    _,oid,unit=min(eligible)
                    healing=sim.combat_side(oid,unit)==pk["side"]
                    effect={"owner":pk["owner"],"heal":healing,"next":tick+round(1/sim.DT),"remaining":2}
                    sim.cordelius_mushroom_pulse(state,oid,unit,effect,hits,tick)
                    unit.setdefault("cordelius_shrooms",[]).append(effect)
                    consumed=True
            if not consumed:
                next_pickups.append(pk)
        state["pickups"] = next_pickups

    # Per-unit state updates
    for uid, u in alive.items():
        hero = u["hero"]
        sidx = sp_idx(u)
        if hero=="sprout" and sidx==1 and sim.inside_cover(state,u["pos"]):
            u["sprout_shield_until"]=tick+round(3/sim.DT)
        if hero=="chester":
            if u.get("candy_buff")=="reload" and tick>=u["candy_until"]:
                end=u["candy_until"]
                if u["ammo"]<unit_max_ammo(sim,hero,u) and u["reload_tick"]>end:
                    u["reload_tick"]=end+(u["reload_tick"]-end)/.40
                u.pop("candy_buff")
            for key,amount in (("chester_mint",1600),("chester_candy_heal",420)):
                recovery=u.get(key)
                if recovery and tick>=recovery["next"]:
                    apply_heal(sim,u,u,amount,tick)
                    recovery["remaining"]-=1
                    recovery["next"]+=round(1/sim.DT)
                    if not recovery["remaining"]:u.pop(key)
        if hero=="leon" and u.get("leon_super_until"):
            if sidx==1 and u.get("leon_heal_at")==tick and tick<=u["leon_super_until"]:
                apply_heal(sim,u,u,1320,tick)
                u["leon_heal_at"]+=round(1/sim.DT)
            if tick>=u["leon_super_until"]:
                u.pop("leon_super_until",None)
                u.pop("leon_hc_stealth_until",None)
                u.pop("leon_heal_at",None)
        side = uid[0]

        waves=u.get("tuning_fork")
        if waves and tick>=waves["next"]:
            tuning_fork_pulse(sim,uid,u,alive,tick,waves["buffed"])
            waves["left"]-=1
            if waves["left"]:
                waves["next"]+=round(2/sim.DT)
            else:
                u.pop("tuning_fork")

        # Decay flat shield
        if hero=="mrp" and u.get("bell_until"):
            sim.decay_mrp_bell_shield(u,tick)
        if u.get("wendy_ally_shield",0) and tick-u["wendy_shield_tick"]>=round(1/sim.DT):
            u["wendy_ally_shield"]=max(0,u["wendy_ally_shield"]-152)
            u["wendy_shield_tick"]=tick
        if u.get("decay_shield", 0) > 0:
            rate = u.get("decay_rate", 60)
            if not u.get("edgar_guard") or tick>=u["edgar_guard"]:
                u["decay_shield"] = max(0, u["decay_shield"] - rate)
                if u.get("edgar_guard"):
                    u["edgar_guard"]+=.35/sim.DT
        if u.get("pam_overheal",0)>0 and tick>u["pam_overheal_decay_from"]:
            u["pam_overheal"]=max(0,u["pam_overheal"]-round(6000*sim.DT/7.5))
        if u.get("edgar_guard") and not u.get("decay_shield"):
            u.pop("edgar_guard")
        if hero=="ollie" and u.get("ollie_renegade",0)>0:
            u["ollie_renegade"]=max(0,u["ollie_renegade"]-round(3000*sim.DT/4))

        # Position history for Finx Back to the Finxture (3s = 15 ticks)
        if hero == "finx":
            ph = u.setdefault("pos_hist", [])
            ph.append((tick, u["pos"][:], u["ammo"]))
            u["pos_hist"] = [x for x in ph if tick - x[0] <= 16]

        # Home Run charges independently of ammunition.
        if hero == "bibi":
            if not u.get("pending_shot"):
                u["homerun_ticks"] = min(10, u.get("homerun_ticks", 0) + 1)
                if u["homerun_ticks"] >= 10:
                    u["homerun_ready"] = True
            heal=u.get("bibi_vitamin")
            if heal and tick>=heal["next"]:
                apply_heal(sim,u,u,round(unit_max_hp(sim,u)*.10),tick)
                heal["remaining"]-=1
                heal["next"]+=round(1/sim.DT)
                if not heal["remaining"]:
                    u.pop("bibi_vitamin")

        if hero == "mortis":
            req=math.ceil((2.5 if sidx==1 else 4.5)/sim.DT)
            u["mortis_bar"]=min(req,u.get("mortis_bar",0)+1)
            if u["mortis_bar"]>=req:
                u["mortis_long_ready"]=True

        if hero == "ash" and u.get("rage", 0) > 0 and tick - u.get("last_rage_tick", 0) >= 15:
            u["rage"]=max(0.,u["rage"]-100.*sim.DT/12.)

        if hero=="vince":
            sim.tick_vince_spawn(state,uid,u,tick)

        if hero=="amber":
            orbs=[orb for orb in u.get("orbit_flames",()) if tick<orb["until"]]
            for orb in orbs:
                orb["ang"]=(orb["ang"]+560/800*sim.DT)%math.tau
            if "orbit_flames" in u:
                u["orbit_flames"]=orbs
            contact=u.get("amber_contact_until",0)>tick
            if orbs or contact:
                for eid,enemy in alive.items():
                    if (sim.combat_side(eid,enemy)==side or sim.in_realm(enemy,tick)!=sim.in_realm(u,tick)
                        or sim.is_untargetable(enemy,tick) or sim.damage_immune(enemy,tick)):
                        continue
                    if orbs and tick>=u["amber_orbit_hits"].get(eid,0) and any(
                        sim.distance(enemy["pos"],[u["pos"][0]+800/300*math.cos(orb["ang"]),
                                                   u["pos"][1]+800/300*math.sin(orb["ang"])])<=sim.RADIUS+200/300
                        for orb in orbs
                    ):
                        record_hit(hits,eid,1900,uid)
                        u["amber_orbit_hits"][eid]=tick+math.ceil(.5/sim.DT)
                    if (contact and tick>=u["amber_contact_hits"].get(eid,0)
                        and sim.distance(u["pos"],enemy["pos"])<=2*sim.RADIUS+.05):
                        record_hit(hits,eid,400,uid)
                        u["amber_contact_hits"][eid]=tick+round(1/sim.DT)

        # Melodie orbiting notes
        for key, dmg_default, radius_default in (("orbit_notes", 2000, 2.17),):
            orbs = u.get(key)
            if orbs:
                kept = []
                boosted = key == "orbit_notes" and u.get("perfect_pitch_until", 0) > tick
                rad = 3.47 if boosted else radius_default
                angular_step = (3.87 if boosted else 2.87) * sim.DT / rad if key == "orbit_notes" else 0.9
                for ob in orbs:
                    if tick >= ob["until"]:
                        continue
                    ob["ang"] = (ob["ang"] + angular_step) % (2 * math.pi)
                    ox = u["pos"][0] + math.cos(ob["ang"]) * rad
                    oy = u["pos"][1] + math.sin(ob["ang"]) * rad
                    for eid, enemy in alive.items():
                        if eid[0] != side and sim.in_realm(enemy, tick) == sim.in_realm(u, tick):
                            if sim.distance((ox, oy), enemy["pos"]) <= 0.85 and tick >= ob.get("hit_cd", 0):
                                record_hit(hits, eid, ob.get("dmg", dmg_default), uid)
                                ob["hit_cd"] = tick + 3
                                break
                    kept.append(ob)
                u[key] = kept

        if hero=="carl" and u.get("carl_spin_until",0)>=tick:
            if u.get("stun_until",0)>tick or u.get("cocoon_hp"):
                sim.stop_carl_spin(u)
            else:
                next_swing=u.setdefault("carl_spin_next",tick)
                if tick>=next_swing:
                    damage=u.get("carl_spin_damage",1050 if u.get("carl_hc_spin") else 1000)
                    # Safe shield pushback can synchronously cancel the spin during
                    # area damage. Schedule first so interruption clears every field.
                    u["carl_spin_next"]=next_swing+.25/sim.DT
                    sim.apply_area_hit(state,alive,hits,
                                       {"owner":uid,"side":side,"damage":damage,
                                        "realm":sim.in_realm(u,tick)},
                                       u["pos"],7/3,7.5,tick)
                if u.get("carl_hc_spin") and tick<u.get("carl_spin_until",0):
                    end=u["pos"]
                    sim.add_carl_trail(state,u.get("carl_spin_last",end),end,uid,side,"hyper",sim.in_realm(u,tick),tick)
                    u["carl_spin_last"]=end[:]
                if "carl_spin_until" in u and tick>=u["carl_spin_until"]:
                    sim.stop_carl_spin(u)

        if hero == "janet":
            sim.tick_janet_flight(state, uid, u, alive, hits, tick)

        if hero == "shade" and u.get("shade_hc_until", 0) > tick:
            if sim.wall_entry(state, u["pos"], u["pos"]) <= 1.:
                u["shade_wall_ticks"] = u.get("shade_wall_ticks", 0) + 1
                if u["shade_wall_ticks"] >= round(1 / sim.DT):
                    u["shade_wall_ticks"] = 0
                    apply_heal(sim, u, u, 1000, tick)

        # Rosa HC Grasping Roots: slows nearby enemies during Super
        if hero == "rosa" and u.get("rosa_hc_until", 0) > tick:
            for eid, e in alive.items():
                if (sim.combat_side(eid, e) != sim.combat_side(uid, u)
                        and sim.in_realm(e, tick) == sim.in_realm(u, tick)
                        and not sim.is_untargetable(e, tick)
                        and not sim.in_poco_cleanse(state, eid, e, tick)
                        and sim.distance(u["pos"], e["pos"]) <= 1300 / 300):
                    e["rosa_slow_until"] = max(e.get("rosa_slow_until", 0), tick + 1)

        # Tick Last Hurrah burst on expiry
        if hero == "tick" and u.get("last_hurrah_until", 0) == tick:
            source={"side":sim.combat_side(uid,u),"owner":uid,"dmg":1360,"realm":sim.in_realm(u,tick)}
            sim.tick_blast(state,source,u["pos"],800/300,alive,hits,tick,knock=1.5)

        if hero=="max":
            sim.expire_max_gadget(state,uid,u,alive,tick)

        # Sandy Sleep Stimulator full heal after 1.5s
        if hero == "sy" and u.get("sleep_heal_at"):
            if (u.get("stun_until",0)>tick or u.get("gene_grapple") or u.get("jacky_pull")
                    or u.get("cocoon_hp",0)>0):
                u.pop("sleep_heal_at")
            elif tick>=u["sleep_heal_at"]:
                u.pop("sleep_heal_at")
                apply_heal(sim,u,u,unit_max_hp(sim,u),tick)

        if hero=="ziggy" and u.get("shuffle_next")==tick:
            target=sim.ziggy_shuffle_target(state,uid,u,alive,tick)
            if target:
                strength=round(2100*sim.damage_gear_mult(u)*unit_outgoing_damage_mult(sim,state,uid,u,tick))
                if u.get("hyper_until",0)>tick:
                    strength=round(strength*1.05)
                sim.queue_ziggy_lightning(state,uid,u,target["pos"],tick,strength,automatic=True)
            if tick<u["shuffle_until"]:
                u["shuffle_next"]+=round(1/sim.DT)
            else:
                u.pop("shuffle_next",None)

        # Periodic Star Power heals & buffs
        if tick % 5 == 0:
            # Griff Business Resilience: every 2s (10 ticks) regain 15% missing HP
            if hero == "griff" and sidx == 1 and tick % 10 == 0:
                missing = max(0, unit_max_hp(sim, u) - u["hp"])
                apply_heal(sim, u, u, round(missing * 0.15), tick)
            # Rosa Plant Life: +540/s in bush
            if hero == "rosa" and sidx == 0 and sim.inside_cover(state, u["pos"]):
                apply_heal(sim, u, u, 540, tick)
            # Gene Magic Puffs: 8% of Gene's maximum health per second.
            if hero == "gene" and sidx == 0:
                for oid, ally in alive.items():
                    if (oid[0]==side and oid!=uid and sim.in_realm(ally,tick)==sim.in_realm(u,tick)
                            and not sim.is_untargetable(ally,tick) and sim.distance(u["pos"],ally["pos"])<=4.):
                        apply_heal(sim,u,ally,round(.08*unit_max_hp(sim,u)),tick)
            # Ruffs Field Promotion: +40 max HP/s to nearby allies
            if hero == "ruffs" and sidx == 1:
                for oid, ally in alive.items():
                    if (oid!=uid and sim.combat_side(oid,ally)==side and sim.in_realm(ally,tick)==sim.in_realm(u,tick)
                            and sim.shadow_realm_token(ally)==sim.shadow_realm_token(u)
                            and not ally.get("cocoon_hp") and sim.distance(u["pos"],ally["pos"])<=10/3):
                        ally["ruffs_promotion"]=ally.get("ruffs_promotion",0)+40
                        ally["hp"]=min(unit_max_hp(sim,ally),ally["hp"]+40)
            # Bibi Vitamin Booster / Meg Jolting Volts HoT
            if u.get("hot_until", 0) > tick and u.get("hot_hps", 0) > 0:
                apply_heal(sim, u, u, u["hot_hps"], tick)
            # Kit Cardboard Box stationary super charge +100%
            if hero == "kit" and u.get("cardboard_until", 0) > tick and not any(abs(v) > 0.01 for v in u.get("vel", (0, 0))):
                sim.add_charge(u, 5.0)


def chester_gadget_kill_refund(sim, killer, tick):
    if (killer["hero"]!="chester" or gd_idx(killer)!=1
            or "gadget" not in active_buffies(sim,killer) or killer.get("gadget_cd",0)<=tick):
        return
    _, base_cd=sim.hero_gadget("chester",killer)
    cd_mult=.85 if has_gear(killer,"gadget_cd") else 1.
    full_cd=max(15,round(base_cd*cd_mult/sim.DT))
    killer["gadget_cd"]=max(tick,killer["gadget_cd"]-math.ceil(full_cd/2))


def on_unit_kill(sim, state, killer_uid, killer, victim_uid, victim, tick):
    """Trigger authentic on-kill Star Powers & traits."""
    if not killer:
        return
    hero = killer["hero"]
    sidx = sp_idx(killer)
    if hero=="edgar" and sidx==1 and "star" in active_buffies(sim, killer):
        apply_heal(sim,killer,killer,round(unit_max_hp(sim,killer)*.20),tick)
    elif hero == "mortis" and sidx == 0 and killer["hp"]>0:
        apply_heal(sim, killer, killer, round(unit_max_hp(sim, killer) * 0.20), tick)
        if "star" in active_buffies(sim, killer):
            killer["mortis_harvest_hp"]=killer.get("mortis_harvest_hp",0)+500
            killer["hp"]+=500
    elif hero == "frank" and sidx == 0:  # Power Grab (+15% dmg 12s)
        killer["power_grab_until"] = tick + round(12/sim.DT)
        if "star" in active_buffies(sim,killer):
            apply_heal(sim,killer,killer,1120,tick)
            pulse=round(1/sim.DT)
            killer.setdefault("frank_power_heals",[]).extend((tick+pulse,tick+2*pulse))
    elif hero=="chester":
        chester_gadget_kill_refund(sim,killer,tick)
    elif hero == "clancy" and sidx == 1:  # Pumping Up (full reload)
        killer["ammo"] = unit_max_ammo(sim, "clancy", killer)


# Per-ability target requirements from accessories.RequirePetDistance.
_GADGET_PETS = {
    ("8bit",0):("booster",12), ("jessie",0):("turret",12), ("jessie",1):("turret",12),
    ("mrp",0):("porter",99999), ("penny",1):("mortar",14), ("nita",0):("bear",12),
    ("nita",1):("bear",12), ("eve",1):("eve_egg",12), ("lola",0):("ego",12),
    ("lola",1):("ego",12), ("pam",0):("pam_turret",12),
}


def colt_hyper_buffie(sim, unit, tick):
    return unit.get("hyper_until",0)>tick and "hyper" in active_buffies(sim,unit)


def colt_volley(sim, state, uid, unit, bullets, direction, tick, count, spacing,
                damage, reach, speed, radius, charge, kind, *, wall_radius=0.,
                muzzle_offset=50/300, **extra):
    # Native TwoGuns offsets alternate. Hypercharge widens the parallel Super lanes.
    for index in range(count):
        due=tick+(spacing/sim.DT)*index
        offset=muzzle_offset*(-1 if index%2 else 1)
        packet={"pos":unit["pos"][:],"origin":unit["pos"][:],"vec":direction[:],
                "left":reach,"reach":reach,"speed":speed,"damage":round(damage),
                "hero":"colt","owner":uid,"side":sim.combat_side(uid,unit),
                "realm":sim.in_realm(unit,tick),"cordelius_token":sim.shadow_realm_token(unit),
                "hit":[],"is_super":kind=="super",
                "hyper":unit.get("hyper_until",0)>tick,"pierce":kind in ("silver","super"),
                "break_wall":bool(wall_radius),"over_wall":False,"bounces":0,
                "start_tick":due,"colt_muzzle":offset,"colt_kind":kind,
                "charge_gain":charge,"extra_radius":radius,"colt_wall_radius":wall_radius}
        if kind in ("basic","super"):
            packet["colt_volley_id"]=unit.get("colt_volley_id",0)
        packet.update(extra)
        bullets.append(packet)


def eightbit_infinite(sim, unit, tick):
    return unit.get("hyper_until",0)>tick and "hyper" in active_buffies(sim,unit)


def eightbit_volley(sim,state,uid,unit,aim,bullets,tick,damage,*,gadget=False,delay=0.):
    dx,dy=[b-a for a,b in zip(unit["pos"],aim)]
    angle=math.atan2(dy,dx)
    count=18 if gadget else 6
    chain=2 if gadget and "gadget" in active_buffies(sim,unit) else 0
    for index in range(count):
        theta=angle+math.radians(8.1)*((index%3)/2-.5)
        bullets.append({"owner":uid,"side":sim.combat_side(uid,unit),"hero":"8bit",
                        "pos":unit["pos"][:],"origin":unit["pos"][:],"vec":[math.cos(theta),math.sin(theta)],
                        "damage":round(damage),"left":10.,"reach":10.,"speed":15.,
                        "is_super":False,"hyper":unit.get("hyper_until",0)>tick,
                        "over_wall":False,"pierce":False,"hit":[],"bounces":0,"extra_radius":50/300,
                        "realm":sim.in_realm(unit,tick),"charge_gain":6.67,
                        "start_tick":tick+(delay+index*.1)/sim.DT,"eightbit_muzzle":True,
                        "eightbit_main":not gadget,"eightbit_chain":chain,"eightbit_chain_hit":[]})
        if gadget:
            bullets[-1]["eightbit_forward"]=5/3


def mrp_suitcase(sim,u,tick,is_hyper):
    buffies=active_buffies(sim,u)
    hwc=sp_idx(u)==0 and tick>=u.get("mrp_hwc_tick",-100)+round(4/sim.DT)
    if hwc:
        u["mrp_hwc_tick"]=tick
    return {"mrp_bounce":True,"mrp_hwc":hwc,"extra_radius":200/300,
            "mrp_extra_blast":hwc and "star" in buffies,
            "mrp_heal_porter":sp_idx(u)==1 and "star" in buffies,
            "mrp_return_bounces":3 if "hyper" in buffies and is_hyper else 0,
            "mrp_launch":u["pos"][:],"hero_hyper_base":3.75/.30}


def execute_gadget(sim, state, uid, u, aim, alive, hits, bullets, tick):
    """Authentic execution for all 111 × 2 = 222 Gadgets."""
    hero = u["hero"]
    gidx = gd_idx(u)
    if hero=="max" and (u.get("max_dash") or max(u.get("root_until",0),u.get("time_freeze_until",0))>tick
            or (gidx==1 and u.get("max_rewind") and is_grounded(u,tick))):
        return
    if hero=="8bit":
        if gidx==0 and is_grounded(u,tick):
            return
        if gidx==1 and (not u["ammo"] or aim is None or sim.distance(u["pos"],aim)<.03):
            return
    if hero=="bull" and gidx==0 and (aim is None or sim.distance(u["pos"],aim)<.03):
        return
    if hero=="colt" and ((gidx==1 and not u["ammo"]) or aim is None or sim.distance(u["pos"],aim)<.03):
        return
    # A loaded, single-use effect cannot stack, even if its cooldown has elapsed.
    if ((hero=="finx" and gidx==1 and u.get("finx_freeze_shot"))
            or (hero=="willow" and gidx==0 and u.get("willow_spellbound"))
            or (hero=="cordelius" and gidx==1 and u.get("cord_mute_shot"))
            or (hero=="draco" and gidx==0 and u.get("draco_uppercut"))
            or (hero=="mico" and gidx==1 and u.get("mico_presto"))
            or (hero=="carl" and u.get("carl_flying_hook" if gidx else "carl_heat_ejector"))
            or (hero=="thunderfrogs" and gidx==1 and u.get("next_triangle_heal"))):
        return
    if hero=="hank" and gidx==0 and u.get("hank_slow_shot"):
        return
    if hero=="angelo" and gidx==1 and u.get("angelo_pierce"):
        return
    if hero=="janet" and (u.get("fly_until",0)>tick or (gidx==1 and u.get("janet_backstage"))):
        return
    if hero=="maisie" and gidx==1 and u.get("maisie_finish"):
        return
    if hero=="ziggy":
        if gidx==0 and sim.ziggy_shuffle_target(state,uid,u,alive,tick) is None:
            return
        if gidx==1 and u.get("ziggy_tp"):
            return
    if hero=="piper":
        if gidx==0:
            piper_target=sim.piper_auto_target(state,uid,u,alive,tick)
            if piper_target is None:
                return
        elif u.get("homemade_recipe"):
            return
    if hero=="ruffs" and gidx==1:
        target=sim.ruffs_air_target(state,uid,u,alive,tick)
        if target is None:return
    if hero=="pearl" and (u.get("pearl_overcooked") or u.get("pearl_love")):
        return
    if hero == "juju" and gidx == 0 and u.get("juju_all_elements"):
        return
    if hero == "shade" and gidx == 0 and u.get("shade_longarms"):
        return
    if hero == "ollie" and gidx == 1 and u.get("ollie_hypno"):
        return
    if hero == "my" and (u["ammo"]<1 or aim is None or sim.distance(u["pos"],aim)<.03):
        return
    if hero=="najia" and gidx==0 and not any(sim.najia_poisoned(enemy,uid,tick) for enemy in alive.values()):
        return
    if hero=="najia" and gidx==1 and u.get("cocoon_hp"):
        return
    if hero == "alli":
        if gidx == 0 and u.get("alli_lifesteal"):
            return
        if gidx == 1 and not sim.alli_targets(state,uid,u,alive,tick):
            return
    if hero=="stu" and gidx==1 and u.get("stu_breakthrough"):
        return
    if hero=="emz" and gidx==1 and u["ammo"]<1:
        return
    if hero in ("lou","wendy") and gidx==1 and u["ammo"]<1:
        return
    if hero=="ash" and ((gidx==0 and u.get("rage",0)<=0) or (gidx==1 and u["hp"]<2)):
        return
    if hero == "larrylawrie" and (sim.larrylawrie_original(state,uid) is None
            or (gidx==1 and (u.get("root_until",0)>tick or is_grounded(u,tick)))):
        return
    if hero=="glowy" and gidx==0 and max(u.get(k,0) for k in
            ("root_until","cosmo_ground_until","ruby_ground_until"))>tick:
        return
    if hero == "lumi" and not u.get("morning_stars"):
        return
    if hero=="vince" and gidx==0 and u["ammo"]<1:
        return
    if hero == "meeple" and gidx == 0 and u.get("meeple_mansion"):
        return
    if hero=="mrp" and gidx==1 and not u["ammo"]:
        return
    if hero=="mina" and gidx==1 and (u.get("super",0)<100 or u.get("mina_capo")):
        return
    if hero=="moe":
        drills=u.get("moe_driller_until",0)>tick
        if u.get("moe_travel") or u.get("moe_rat_race") or (gidx==1)!=drills:
            return
    if hero=="buzz" and gidx==0 and u["super"]>=100:
        return
    if hero=="nani" and gidx==0 and (not u.get("nani_peep") or is_grounded(u,tick)):
        return
    if hero=="squeak" and (u.get("squeak_windup") or u.get("squeak_residue")):
        return
    if hero=="dynamike" and (u.get("dyna_satchel") or u.get("dyna_spin")):
        return
    if hero=="gene" and gidx==1:
        gene_targets=[(eid,enemy) for eid,enemy in alive.items()
                      if sim.combat_side(eid,enemy)!=uid[0] and sim.in_realm(enemy,tick)==sim.in_realm(u,tick)
                      and not sim.is_untargetable(enemy,tick) and sim.is_detected(state,eid,uid[0])
                      and sim.distance(u["pos"],enemy["pos"])<=11.]
        if not gene_targets:
            return
    if hero=="sirius" and gidx==1 and not sim.sirius_shadows(state,uid):
        return
    if hero == "bo" and gidx == 1:
        mines = [z for z in state["zones"] if z["kind"] == "bo_mine" and z["owner"] == uid
                 and bool(z.get("realm"))==sim.in_realm(u,tick)
                 and not z.get("tripwire") and tick >= z.get("land_at", 0)]
        if not mines:
            return
    if hero=="grom" and gidx==1 and u.get("grom_radio"):
        return
    if hero=="gray" and (u.get("gray_cane") or u.get("gray_piano")):
        return
    if hero=="doug" and u.get("doug_gadget"):
        return
    if hero=="belle" and gidx==1 and u.get("belle_bounce"):
        return
    if hero=="byron" and ((gidx==0 and u["ammo"]<1) or (gidx==1 and u.get("byron_booster"))):
        return
    if hero=="berry" and gidx==1 and u["ammo"]<1:
        return
    if hero=="pam" and gidx==1 and u.get("pam_scrapsucker"):
        return
    if hero=="meg" and not meg_is_mecha(u):
        return
    if hero=="charlie" and u.get("cocoon_hp",0)>0:
        return
    if hero=="bonnie":
        if gidx==1 and (aim is None or sim.distance(u["pos"],aim)<.03):
            return
        human=u.get("bonnie_form")=="human"
        if human!=(gidx==1) or u.get("bonnie_dash") or (not human and u.get("sugar_rush_until",0)>tick):
            return
    if hero=="tick" and gidx==0 and u.get("tick_mine_mania"):
        return
    # Gotcha can interrupt a basic shot's recovery. Its own three-use
    # cadence is still enforced by gadget_cd and available ammunition.
    if hero=="colette" and (u["ammo"]<1 or (gidx!=1 and tick<u["next_fire"])
                            or aim is None or sim.distance(u["pos"],aim)<.03):
        return
    if hero=="edgar" and gidx==1 and u.get("edgar_guard") and u.get("decay_shield",0)>0:
        return
    if hero=="clancy" and gidx==0 and clancy_stage(u)==3:
        return
    if hero=="mico" and gidx==0:
        side=sim.combat_side(uid,u)
        targets=((sim.distance(u["pos"],enemy["pos"]),eid,enemy["pos"])
                 for eid,enemy in alive.items() if sim.combat_side(eid,enemy)!=side
                 and sim.in_realm(enemy,tick)==sim.in_realm(u,tick)
                 and not sim.is_untargetable(enemy,tick) and sim.is_detected(state,eid,side))
        nearest=min(targets,default=None)
        if nearest is None or nearest[0]>9.:
            return
        aim=nearest[2]
    if hero=="thunderfrogs" and (u.get("frog_fusion") or (gidx==0 and (u["ammo"]<unit_max_ammo(sim,hero,u) or u.get("frog_pair") or u.get("frog_recall_until",0)>tick))):
        return
    required = _GADGET_PETS.get((hero,gidx))
    pet = None
    if required:
        kind, radius = required
        pets = (v for v in state.get("summons",()) if v.get("owner")==uid and v["kind"]==kind and v["hp"]>0
                and sim.distance(v["pos"],u["pos"])<=radius)
        if hero in ("nita","mrp","eve"):
            pets=(v for v in pets if bool(v.get("realm"))==sim.in_realm(u,tick))
        pet = (min(pets,key=lambda v:v.get("eve_born",0),default=None) if hero=="eve"
               else min(pets,key=lambda v:sim.distance(v["pos"],u["pos"]),default=None))
        if pet is None and not (hero=="mrp" and gidx==0 and "gadget" in active_buffies(sim, u)):
            return
        if hero=="mrp" and pet is not None and pet.get("mrp_promoted"):
            return
        if hero in ("8bit","pam") and pet.get("realm",False)!=sim.in_realm(u,tick):
            return
        if hero=="penny":
            penny_targets=sim.penny_mortar_targets(state,pet,alive,tick)
            if not penny_targets:
                return
    if hero=="sprout" and gidx==1 and not any(w.get("owner")==uid for w in state.get("temp_walls",())):
        return
    if hero=="jacky" and gidx==1 and not sim.restore_nearby_terrain(state,u["pos"]):
        return
    bush = None
    if hero == "sprout" and gidx == 0:
        bush = sim.nearby_bush_cell(state, u["pos"])
        if bush is None:
            return
    if hero=="chuck":
        if gidx==0 and (not state.get("chuck_posts",{}).get(uid) or u["super"]>=100):
            return
        if gidx==1 and u["super"]<100:
            return
    if hero=="sam":
        knuckles=sim.sam_ground_knuckles(state,uid,tick)
        if gidx==0 and (not knuckles or sim.distance(knuckles["pos"],u["pos"])>14/3):
            return
        if gidx==1 and (not u.get("sam_has_knuckles",True) or u["super"]<100 or u.get("sam_repellent")):
            return
    if hero=="gus" and gidx==0:
        spirits=[pk for pk in state.get("pickups",())
                 if pk["kind"]=="spirit" and pk["owner"]==uid and pk.get("until",tick+1)>tick]
        if not any(sim.distance(pk["pos"],u["pos"])<=14/3 for pk in spirits):
            return
    if hero=="lily" and (sim.in_realm(u,tick) or (gidx==1 and (u["super"]<100 or u.get("lily_repot")))):
        return
    if hero=="buster":
        if gidx==0 and not sim.buster_near_allies(uid,u,alive,tick):
            return
        if gidx==1 and u.get("buster_pull"):
            return
    if hero=="nori" and (not u.get("fish") if gidx==0 else aim is None or sim.distance(u["pos"],aim)<.03):
        return
    if hero=="sy" and ((gidx==0 and u["hp"]>=unit_max_hp(sim,u)) or (gidx==1 and u.get("sandy_sleep_shot"))):
        return
    if hero=="otis" and gidx==0 and (u["super"]<100 or u.get("otis_dormant")):
        return
    if hero=="otis" and gidx==1 and u.get("otis_splatter"):
        return
    if hero=="elprimo" and gidx==0 and any(
            b.get("elprimo_punch") and b["owner"]==uid and b.get("start_tick",0)>=tick
            for b in bullets):
        return
    if hero=="frank" and (u.get("pending_shot") or u.get("frank_super_cast")
            or u.get("frank_attraction_cast") or u.get("frank_wave_fired_at")==tick
            or (gidx==1 and u["ammo"]<1)):
        return
    if hero=="shelly" and gidx==0 and (u.get("shelly_dash")
            or max(u.get("root_until",0),u.get("time_freeze_until",0))>tick):
        return
    if hero=="leon" and gidx==0 and any(
            sm["kind"]=="clone" and sm["owner"]==uid and sm["hp"]>0 and sm["until"]>tick
            for sm in state.get("summons",())):
        return
    if hero=="draco" and gidx==0 and u.get("draco_until",0)>tick:
        return
    _, base_cd = sim.hero_gadget(hero, u)
    if hero=="frank":
        base_cd=16 if gidx==0 else 20
    if hero=="gale":
        base_cd=26 if gidx==0 else 21
    if hero=="shelly" and gidx==1:
        return sim.fire_shelly_clay(state,uid,u,aim,alive,hits,bullets,tick,base_cd)
    cd_mult = 0.85 if has_gear(u, "gadget_cd") else 1.0
    u.pop("spawn_protection_until", None)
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
            "is_super": False, "hyper": False, "realm":sim.in_realm(u,tick), "break_wall": break_wall,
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
        if gidx == 0:
            if sim.distance(u["pos"],aim)<.03:
                enemies=[(sim.distance(u["pos"],e["pos"]),eid,e["pos"]) for eid,e in alive.items()
                         if sim.combat_side(eid,e)!=side and not sim.is_untargetable(e,tick)
                         and sim.in_realm(e,tick)==sim.in_realm(u,tick) and sim.is_detected(state,eid,side)]
                point=min(enemies)[2] if enemies else [u["pos"][0]+(1 if side=="A" else -1),u["pos"][1]]
                angle=math.atan2(point[1]-u["pos"][1],point[0]-u["pos"][0])
                direction=[math.cos(angle),math.sin(angle)]
            fire_bullet(0,reach=20/3,speed=4000/300,vec=direction,
                        extra={"edgar_scarf":True,"charge_gain":0.,"extra_radius":.5})
        else:  # Hardcore: 3700 decaying shield
            u["decay_shield"] = 3700
            u["edgar_guard"]=tick+.35/sim.DT
            u["decay_rate"]=185
            if "gadget" in active_buffies(sim, u):
                u["cc_immune_until"]=max(u.get("cc_immune_until",0),tick+round(1/sim.DT))
        return

    if hero=="colt":
        empowered="gadget" in active_buffies(sim,u)
        if gidx==0:
            colt_volley(sim,state,uid,u,bullets,direction,tick,2,.1,640,11.,4891/300,101/300,0.,
                        "speedloader",colt_steal=empowered)
        else:
            if u["ammo"]==sim.max_ammo(hero,u):
                u["reload_tick"]=tick+sim.reload_ticks(hero,u.get("gears",()),u,state,uid,tick)
            u["ammo"]-=1
            radius=(120 if empowered else 101)/300
            colt_volley(sim,state,uid,u,bullets,direction,tick,1,0.,2000 if empowered else 1200,
                        11.,3804/300,radius,25. if empowered else 15.,"silver",wall_radius=radius)
        u["next_fire"]=max(u["next_fire"],tick+math.ceil((.27 if gidx==0 else .20)/sim.DT))
        return

    if hero == "thunderfrogs":
        if gidx==0:
            u["ammo"]=0
            u["reload_tick"]=tick+sim.reload_ticks(hero,u.get("gears",()),u,state,uid,tick)
            for offset in (-.25,.25):
                angle=math.atan2(direction[1],direction[0])+offset
                gap=min(8.67,d)
                end=clamp_pos(sim,[u["pos"][0]+gap*math.cos(angle),u["pos"][1]+gap*math.sin(angle)])
                sim.launch_frog(uid,u,end,bullets,tick,1.)
        else:
            u["next_triangle_heal"]=True
        return

    if hero == "brock":
        if gidx == 0:
            end=clamp_pos(sim,sim.advance(u["pos"],aim,4.))
            # Shorten an obstructed landing while allowing the airborne path to clear walls.
            length=sim.distance(u["pos"],end)
            while length>0 and not sim.can_move(state,end,end,u):
                length=max(0.,length-.2)
                end=clamp_pos(sim,sim.advance(u["pos"],aim,length))
            sim.brock_jump_blast(state,uid,u,alive,hits,tick)
            u.pop("spawn_protection_until",None)
            duration=max(1,math.ceil(length/(4000/300)/sim.DT))
            u["airborne"]={"hero":"brock","start":list(u["pos"]),"end":end,"start_tick":tick,"until":tick+duration}
        else:  # Rocket Fuel: large rocket that breaks walls and deals damage
            fire_bullet(2000,reach=9.,speed=9.,extra={"brock_splash":True,"mega_rocket":True,
                        "extra_radius":.5,"split_rocket":"gadget" in active_buffies(sim, u)})
        return

    if hero == "mortis":
        buffie="gadget" in active_buffies(sim, u)
        if gidx == 0:
            fire_bullet(2000,reach=min(8/3,sim.distance(u["pos"],aim)),speed=5000/300,pierce=True,
                        extra={"mortis_combo":True,"mortis_low_hp_bonus":buffie,"flight_only":True,"charge_gain":0})
        else:
            end=clamp_pos(sim,sim.advance(u["pos"],aim,min(5.,sim.distance(u["pos"],aim))))
            if not sim.can_move(state,end,end,u):
                end=sim.nearest_walkable_pos(state,end)
            sim.cleanse_negative_effects(state,u)
            u.update(mortis_travel={"end":end,"hit":[],"buffie":buffie},pending_shot=None)
        return

    if hero == "my":
        if u["ammo"]==sim.max_ammo(hero,u):
            u["reload_tick"]=tick+sim.reload_ticks(hero,u.get("gears",()),u,state,uid,tick)
        u["ammo"]-=1
        is_hyper=u.get("hyper_until",0)>tick
        reach,speed=sim.mandy_attack_profile(u,tick)
        damage=round(2800*sim.damage_gear_mult(u)*(1.05 if is_hyper else 1.))
        fire_bullet(damage,reach=reach,speed=speed,pierce=gidx==1,over_wall=gidx==1,
                    extra={"extra_radius":100/300,"charge_gain":35.,"hero_hyper_base":35.,
                           "mandy_gadget":gidx,"mandy_gadget_buffed":"gadget" in active_buffies(sim, u),
                           "mandy_gadget_refund":round(.30*(u["gadget_cd"]-tick)),"hyper":is_hyper})
        return

    if hero == "griff":
        point=clamp_pos(sim,sim.advance(u["pos"],aim,min(22/3,d)))
        speed=(1700 if gidx==0 else 2500)/300
        flight=max(1,math.ceil(sim.distance(u["pos"],point)/speed/sim.DT))
        sim.add_zone(state,point,0.,side,"griff_gadget_drop",tick+flight,owner=uid)
        state["zones"][-1].update(gadget=gidx,buffed="gadget" in active_buffies(sim,u),
                                  hyper=u.get("hyper_until",0)>tick,
                                  realm=sim.in_realm(u,tick))
        return

    if hero == "surge":
        if gidx == 0:  # Power Surge: +30% super charge rate for 5s
            set_reload_window(sim,u,"charge_boost_until",tick+25,tick)
            u["charge_boost_mult"] = 1.30
        else:  # Power Shield: next hit in 2s -50% dmg & +1 ammo
            u["power_shield_until"] = tick + 10
        return

    if hero == "starrnova":
        if gidx == 0:
            end=clamp_pos(sim,sim.advance(u["pos"],aim,min(22/3,d)))
            fire_bullet(0, reach=22/3, speed=2500/300, over_wall=True,
                        extra={"nova_float_target":end})
        else:
            cast=u.pop("nova_orb_cast",None)
            orb=next((packet for packet in bullets if packet.get("owner")==uid
                      and packet.get("nova_orb_cast")==cast and packet.get("nova_blink")),None)
            if orb is not None:
                orb["nova_blink"]=False
                end=orb["pos"][:]
                if not sim.can_move(state,end,end,u):
                    end=sim.nearest_walkable_pos(state,end,u)
                u["pos"]=end
            else:
                cd=u["gadget_cd"]-tick
                u["gadget_cd"]=tick
                fire_bullet(1600,reach=22/3,speed=700/300,pierce=True,
                            extra={"heal_ally":1600,"charge_gain":0,"extra_radius":.65,
                                   "nova_blink":True,"nova_orb_cd":cd,"nova_orb_cast":tick,"hit_group":[]})
                u["nova_orb_cast"]=tick
        return

    if hero == "rico":
        buffed="gadget" in active_buffies(sim,u)
        if gidx==0:
            reach=min(22/3,d)
            end=clamp_pos(sim,sim.advance(u["pos"],aim,reach))
            fire_bullet(0,reach=reach,speed=3500/300,over_wall=True,
                        extra={"rico_container_target":end,"rico_loaded":buffed,"flight_only":True})
        else:
            fire_bullet(1800,reach=29/3,speed=3400/300,
                        extra={"rico_splitter":True,"rico_slow":buffed,"charge_gain":0,"extra_radius":150/300})
        return

    if hero == "piper":
        if gidx == 0:
            gap=max(.03,sim.distance(u["pos"],piper_target["pos"]))
            vec=[(a-b)/gap for a,b in zip(piper_target["pos"],u["pos"])]
            fire_bullet(180,reach=7.,speed=4000/300,vec=vec,kb=70/30,
                        extra={"piper_auto_aimer":True,"extra_radius":50/300,
                               "charge_gain":0,"snappy":sp_idx(u)==1})
        else:
            u["homemade_recipe"] = True
            u["gadget_cd"] = tick
        return

    if hero=="emz":
        buffie="gadget" in active_buffies(sim, u)
        scale=sim.damage_gear_mult(u)*unit_outgoing_damage_mult(sim,state,uid,u,tick)
        if u.get("hyper_until",0)>tick:
            scale*=1.05
        if gidx==0:
            fire_bullet(round(500*scale),reach=4.,speed=50/3,pierce=True,kb=3.2 if buffie else 2.6,
                        extra={"extra_radius":.80,"emz_wall_stun":buffie,"charge_gain":0})
        else:
            if u["ammo"]==unit_max_ammo(sim,"emz",u):
                u["reload_tick"]=tick+sim.reload_ticks("emz",u.get("gears",()),u,state,uid,tick)
            u["ammo"]-=1
            sim.fire_emz_spray(bullets,uid,u,aim,tick,"acid",scale)
        return

    if hero == "spike":
        buddy="gadget" in active_buffies(sim, u)
        if gidx == 0:
            base_ang = math.atan2(direction[1], direction[0])
            for k in range(5):
                ang = base_ang + math.radians((k-2)*7.5)
                fire_bullet(1000,reach=23/3,speed=2500/300,vec=[math.cos(ang),math.sin(ang)],
                            extra={"charge_gain":0.,"extra_radius":50/300,"spike_needle":True,
                                   "spike_root_cast":tick if buddy else None})
        else:
            spike_lob(sim,state,bullets,u,uid,aim,tick,22/3,2500/300,0,"spike_plant",buddy=buddy)
        return

    if hero == "chester":
        roll=u.get("chester_gadget_roll",0)+1
        u["chester_gadget_roll"]=roll
        choice=sim.seed_for(state["seed"],f"{uid}:chester-gadget",roll)
        if gidx==0:
            end=clamp_pos(sim,sim.advance(u["pos"],aim,4.))
            buffed="gadget" in active_buffies(sim,u)
            # The two visible throws spend the cast tick in flight. The real
            # trap cannot absorb shots or attract auto-targeting at its future landing site.
            boxes=state.setdefault("chester_boxes_in_flight",[]) if buffed else state["summons"]
            boxes.append({"kind":"chester_box","side":side,"owner":uid,"pos":end,
                                     "hp":3600,"max_hp":3600,"realm":sim.in_realm(u,tick),
                                     "effect":("fear","slow","damage")[choice%3],
                                     "armed_at":tick+(1 if buffed else 2)})
            if buffed:
                origin=u["pos"]
                reach=sim.distance(origin,end)
                angle=math.atan2(end[1]-origin[1],end[0]-origin[0]) if reach else math.atan2(direction[1],direction[0])
                rng=random.Random(sim.seed_for(state["seed"],f"{uid}:chester-box-decoy",roll))
                offset=rng.gauss(0,22.5)
                while not 20<=abs(offset)<=45:
                    offset=rng.gauss(0,22.5)
                decoy=angle+math.radians(offset)
                decoy_vec=[math.cos(decoy),math.sin(decoy)]
                # Shorten the decoy along its ray at a map edge, preserving its deflection.
                decoy_reach=reach
                for start,axis,bound in zip(origin,decoy_vec,(sim.WIDTH,sim.HEIGHT)):
                    if abs(axis)>1e-9:
                        edge=bound if axis>0 else 0.
                        decoy_reach=min(decoy_reach,(edge-start)/axis)
                fake=[start+axis*decoy_reach for start,axis in zip(origin,decoy_vec)]
                # Geometric ordering prevents the opponent from identifying the real throw by list position.
                for target in sorted((end,fake)):
                    travel=sim.distance(origin,target)
                    vec=[(target[i]-origin[i])/travel for i in range(2)] if travel else [math.cos(angle),math.sin(angle)]
                    fire_bullet(0,reach=travel,speed=travel/(2*sim.DT),over_wall=True,vec=vec,
                                extra={"chester_box_throw":True,"flight_only":True,"charge_gain":0.,
                                       "chester_box_lands":tick+1})
        else:
            buff=("speed","reload","damage","heal")[choice%4]
            if u["ammo"]<unit_max_ammo(sim,hero,u) and u["reload_tick"]>tick:
                old_reload=u.get("candy_buff")=="reload" and u.get("candy_until",0)>tick
                new_reload=buff=="reload"
                if old_reload!=new_reload:
                    u["reload_tick"]=tick+(u["reload_tick"]-tick)*(.40 if new_reload else 2.50)
            u["candy_buff"]=buff
            u["candy_until"]=tick+round(5/sim.DT)
            if buff=="heal":
                u["chester_candy_heal"]={"next":tick+round(1/sim.DT),"remaining":5}
        return

    if hero == "nori":
        if gidx == 0:  # Sushi Snack: eat up to 3 fish for 1000 HP each
            eat = min(3, u["fish"])
            u["fish"] = max(0, u.get("fish", 0) - eat)
            apply_heal(sim, u, u, 1000 * eat, tick)
        else:  # Gonna Need a Bigger Net: root 1.25s + 800 dmg
            fire_bullet(800, reach=22/3, speed=4000/300, root=1.25/sim.DT,
                        extra={"charge_gain":0,"extra_radius":.4,"nori_net":True})
        return

    if hero == "vince":
        if gidx==0:
            sim.cast_vince_coffee(state,uid,u,aim,bullets,tick)
        else:
            sim.vince_metamothosis(state,uid,u,tick)
        return

    if hero == "colette":
        if u["ammo"]==sim.max_ammo(hero,u):
            u["reload_tick"]=tick+sim.reload_ticks(hero,u.get("gears",()),u,state,uid,tick)
        u["ammo"]-=1
        u["next_fire"]=tick+math.ceil(.25/sim.DT)
        buffie="gadget" in active_buffies(sim, u)
        if gidx==0:
            fire_bullet(0,reach=25/3,speed=4000/300,pierce=buffie,over_wall=buffie,
                        extra={"colette_charm":True,"charge_gain":0,"extra_radius":.5})
        else:
            used=u.get("colette_gotcha_uses",0)+1
            if used<3:
                u["gadget_cd"]=u["next_fire"]
            u["colette_gotcha_uses"]=used%3
            mult=sim.damage_gear_mult(u)*unit_outgoing_damage_mult(sim,state,uid,u,tick)
            if u.get("hyper_until",0)>tick:
                mult*=1+sim.hero_hc(hero)["damage"]/100
            floor=round(1000*mult)
            fire_bullet(floor,reach=25/3,speed=4000/300,
                        extra={"colette_gotcha":True,"colette_overheal":buffie,
                               "colette_pct":.39,"colette_floor":floor,"charge_gain":25,"extra_radius":.5})
        return

    if hero == "bibi":
        buddy="gadget" in active_buffies(sim, u)
        if gidx==0:
            u["bibi_vitamin"]={"next":tick+round(1/sim.DT),"remaining":4}
            if buddy:
                u.update(homerun_ticks=10,homerun_ready=True,bibi_vitamin_swing=True)
        else:
            pt=clamp_pos(sim,sim.advance(u["pos"],aim,min(17/3,d)))
            fire_bullet(0,reach=sim.distance(u["pos"],pt),speed=2500/300,over_wall=True,
                        extra={"bibi_gum":True,"bibi_gum_buddy":buddy,"flight_only":True})
        return

    if hero == "bo":
        if gidx == 0:  # Super Totem: +50% super charge rate
            pt = clamp_pos(sim, sim.advance(u["pos"], aim, min(22/3, d)))
            fire_bullet(0, reach=sim.distance(u["pos"],pt), speed=2500/300, over_wall=True,
                        extra={"bo_totem_land":pt, "bo_totem_range":7. if "gadget" in active_buffies(sim, u) else 1600/300})
        else:
            for mine in mines:
                delta = [v - origin for v, origin in zip(mine["pos"], u["pos"])]
                length = math.hypot(*delta)
                if length:
                    fire_bullet(1440, reach=length, speed=10000/300, pierce=True,
                                over_wall=True, kb=1.4, vec=[v/length for v in delta],
                                extra={"charge_gain":0,"extra_radius":70/300,"bo_tripwire":True})
                end = tick + math.ceil(1.5/sim.DT)
                mine.update(tripwire=True, armed_at=min(mine.get("armed_at", end), end),
                            blast_radius=4. if "gadget" in active_buffies(sim, u) else 2.)
        return

    if hero == "melodie":
        if gidx == 0:  # Perfect Pitch: wider & faster orbit for 5s
            u["perfect_pitch_until"] = tick + 25
        else:  # Interlude: 10% max HP shield per orbiting note
            notes = sum(note["until"] > tick for note in u.get("orbit_notes", ()))
            u["decay_shield"] = round(max_hp * 0.10 * notes)
            u["decay_rate"] = 100
        return

    if hero == "amber":
        buffed="gadget" in active_buffies(sim, u)
        if gidx == 0:
            target=clamp_pos(sim,sim.advance(u["pos"],aim,min(5.,d)))
            gap=sim.distance(u["pos"],target)
            if gap<=.03:
                sim.land_amber_barrel(state,uid,side,target,2 if buffed else 1,tick,
                                      realm=sim.in_realm(u,tick))
            else:
                bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],
                                "vec":[(target[i]-u["pos"][i])/gap for i in range(2)],
                                "left":gap,"reach":5.,"speed":2500/300,"damage":0,
                                "side":side,"owner":uid,"hero":hero,"over_wall":True,"flight_only":True,
                                "pierce":False,"bounces":0,"hit":[],"is_super":False,
                                "amber_barrel_cap":2 if buffed else 1,"realm":sim.in_realm(u,tick)})
        else:
            u["orbit_flames"] = [{"ang": k * (2 * math.pi / 3), "until": tick + 25, "dmg": 1900} for k in range(3)]
            u["amber_orbit_hits"]={}
            if buffed:
                u["amber_contact_until"]=tick+25
                u["amber_contact_hits"]={}
        return

    if hero == "lou":
        buddy="gadget" in active_buffies(sim, u)
        if gidx==0:
            u.update(lou_block_until=tick+round(2/sim.DT),pending_shot=None,vel=[0.,0.])
            if buddy:
                cold_snap=sp_idx(u)==0
                packet={"realm":sim.in_realm(u,tick),"cordelius_token":sim.shadow_realm_token(u),
                        "hypo":not cold_snap,"cold_snap":cold_snap,
                        "lou_cold_buddy":cold_snap and "star" in active_buffies(sim,u)}
                sim.add_lou_ice(state,u["pos"],uid,side,tick,2.,2.,600,10.,follow_block=True,packet=packet)
        else:
            if u["ammo"]==unit_max_ammo(sim,hero,u):
                u["reload_tick"]=tick+sim.reload_ticks(hero,u.get("gears",()),u,state,uid,tick)
            u["ammo"]-=1
            impact=clamp_pos(sim,sim.advance(u["pos"],aim,min(22/3,d)))
            fire_bullet(1000,reach=sim.distance(u["pos"],impact),speed=1739/300,over_wall=True,
                        extra={"lou_avalanche":True,"flight_only":True,"hypo":sp_idx(u)==1,"cold_snap":sp_idx(u)==0,
                               "lou_cold_buddy":sp_idx(u)==0 and "star" in active_buffies(sim, u),
                               "lou_avalanche_ice":buddy})
        return

    if hero=="stu":
        if gidx==0:
            state["summons"]=[sm for sm in state["summons"]
                              if (sm["kind"],sm.get("owner"))!=("stu_booster",uid)]
            state["summons"].append({"kind":"stu_booster","owner":uid,"side":side,"pos":u["pos"][:],
                                     "hp":1000,"max_hp":1000,"dmg":0,"range":20/3,"speed":0.,
                                     "realm":sim.in_realm(u,tick),"deployed":tick})
        else:
            u["stu_breakthrough"]=True
        return

    if hero == "squeak":
        if gidx == 0:  # Windup: next shot +50% dmg & +100% range
            u["squeak_windup"] = True
        else:  # Residue: next shot leaves 6s slow & bush-reveal zone
            u["squeak_residue"] = True
        return

    if hero == "fang":
        sim.cast_fang_gadget(state, uid, u, alive, tick, gidx)
        return

    if hero=="gale":
        buffed="gadget" in active_buffies(sim,u)
        side=sim.combat_side(uid,u)
        if gidx==0:
            gap=sim.distance(u["pos"],aim)
            normal=[(p-q)/gap for p,q in zip(aim,u["pos"])] if gap else [1. if side=="A" else -1.,0.]
            center=clamp_pos(sim,sim.advance(u["pos"],aim,min(22/3,gap)))
            fire_bullet(0,reach=sim.distance(u["pos"],center),speed=4500/300,over_wall=True,
                        vec=normal,extra={"side":side,"gale_wind_landing":center,"flight_only":True,
                                          "gale_wind_buffed":buffed,"gale_wind_id":f"{uid}:{tick}"})
        else:
            sim.add_zone(state,u["pos"],2.,side,"twister",tick+round(5/sim.DT),0,uid)
            state["zones"][-1].update(gale_speed=buffed,realm=sim.in_realm(u,tick))
        return

    if hero == "gus":
        buffed="gadget" in active_buffies(sim, u)
        if gidx == 0:
            for spirit in spirits:
                state["pickups"].remove(spirit)
                sim.apply_area_hit(state,alive,hits,dict(spirit,damage=2160),spirit["pos"],2.,0,tick)
                if buffed:
                    for eid,enemy in alive.items():
                        if (sim.combat_side(eid,enemy)!=side and sim.distance(enemy["pos"],spirit["pos"])<=2.
                            and not sim.in_realm(enemy,tick) and not sim.is_untargetable(enemy,tick)
                            and not sim.damage_immune(enemy,tick) and enemy["ammo"]>0):
                            if enemy["ammo"]>=sim.max_ammo(enemy["hero"],enemy):
                                enemy["reload_tick"]=tick+sim.reload_ticks(enemy["hero"],enemy.get("gears",()),enemy,state,eid,tick)
                            enemy["ammo"]-=1
        else:
            fire_bullet(520,reach=20/3,speed=4000/300,pierce=True,kb=1.4,
                        vec=direction if any(direction) else (1. if side=="A" else -1.,0.),
                        extra={"gus_gadget":True,"gus_soul_on_hit":buffed,"extra_radius":200/300,
                               "charge_gain":5.83625,"bonanza":sp_idx(u)==0})
        return

    if hero == "mina":
        if gidx==0:
            sim.add_mina_windmill(state,uid,u,tick)
        else:
            u["mina_capo"]=True
            u["gadget_cd"]=tick
        return

    if hero=="8bit":
        if gidx==0:
            u["pos"]=pet["pos"][:]
            u["vel"]=[0.,0.]
            u["pending_shot"]=None
            u.pop("eightbit_attack_until",None)
            sim.cancel_eightbit_volley(uid,bullets,tick)
            if "gadget" in active_buffies(sim,u):
                apply_heal(sim,u,u,3600,tick)
                pet["hp"]=pet["max_hp"]
        else:
            if u["ammo"]==sim.max_ammo(hero,u):
                u["reload_tick"]=tick+sim.reload_ticks(hero,u.get("gears",()),u,state,uid,tick)
            u["ammo"]-=1
            scale=sim.damage_gear_mult(u)*sim.eightbit_damage_mult(state,uid,u,tick)
            if u.get("hyper_until",0)>tick:
                scale*=1.05
            eightbit_volley(sim,state,uid,u,aim,bullets,tick,680*scale,gadget=True)
        return

    if hero == "tick":
        if gidx == 0:  # Mine Mania: next attack fires 6 mines
            u["tick_mine_mania"] = True
        else:  # Last Hurrah: 50% shield 1s then bursts 1360 dmg
            u["last_hurrah_until"] = tick + 5
        return

    if hero == "mrp":
        if gidx == 0:  # Service Bell: buff active porter (+228 dmg, +1480 HP)
            if pet is not None:
                pet["dmg"] += 228
                pet["max_hp"] += 1480
                pet["hp"] += 1480
                pet["mrp_promoted"] = True
            if "gadget" in active_buffies(sim, u):
                sim.start_mrp_bell_shield(u,tick)
                if pet is not None:
                    sim.start_mrp_bell_shield(pet,tick)
        else:
            if u["ammo"]==unit_max_ammo(sim,hero,u):
                u["reload_tick"]=tick+sim.reload_ticks(hero,u.get("gears",()),u,state,uid,tick)
            u["ammo"]-=1
            # Bonus skill uses the same normal, heated and overcharged flight chains.
            boosted=u.get("hyper_until",0)>tick
            meta=mrp_suitcase(sim,u,tick,boosted)
            meta.update(hyper=boosted,charge_gain=12.525,mrp_spawn=1,
                        mrp_bonus="gadget" in active_buffies(sim,u))
            vec=direction if any(direction) else [1. if side=="A" else -1.,0.]
            fire_bullet(round(1520*sim.damage_gear_mult(u)*(1.05 if boosted else 1.)),
                        reach=7.,speed=10.,vec=vec,extra=meta)
        return

    if hero == "pierce":
        if gidx == 0:
            u["ammo"] = min(unit_max_ammo(sim, "pierce", u), u["ammo"] + 1)
            u.pop("pierce_reloading",None)
            if u["ammo"]>=unit_max_ammo(sim,"pierce",u):
                u.pop("pierce_ammo_fraction",None)
            drop_pierce_shell(sim,state,uid,u,direction,tick)
        else:
            kept = []
            cnt = 0
            for pk in state.get("pickups", ()):
                if pk["kind"]=="shell" and pk["owner"]==uid and pk.get("ready",0)<=tick<pk["until"]:
                    cnt += 1
                else:
                    kept.append(pk)
            state["pickups"] = kept
            if cnt:
                u["decay_shield"]=u.get("decay_shield",0)+1200*cnt
                u["decay_rate"]=80
            for eid, e in alive.items():
                if (sim.combat_side(eid,e)!=side and sim.in_realm(e,tick)==sim.in_realm(u,tick)
                        and not sim.is_untargetable(e,tick) and not sim.damage_immune(e,tick)
                        and sim.distance(u["pos"],e["pos"])<=4.):
                    sim.knockback(state,e,[e["pos"][i]-u["pos"][i] for i in range(2)],100/300)
        return

    if hero == "shelly":
        if gidx == 0:  # Fast Forward: dash + full ammo reload
            heading = direction if any(direction) else u.get("vel", [0., 0.])
            length = math.hypot(*heading)
            heading = [x / length for x in heading] if length else [1. if side == "A" else -1., 0.]
            u["shelly_dash"] = {"direction": heading, "left": 8/3, "shield": "gadget" in active_buffies(sim,u)}
            u["ammo"] = unit_max_ammo(sim, "shelly", u)
        return

    if hero == "jessie":
        if gidx == 0:  # Spark Plug: shockwave from turret slowing enemies
            center = pet["pos"]
            sim.add_zone(state,center,13/3,side,"scrappy_slow",tick+5,owner=uid)
        else:  # Recoil Spring: double turret attack speed for 5s
            pet["fast_until"] = tick + 25
        return

    if hero=="elprimo":
        side=sim.combat_side(uid,u)
        buffed="gadget" in active_buffies(sim,u)
        if gidx==0:
            length=math.hypot(*direction)
            heading=[v/length for v in direction] if length else [1. if side=="A" else -1.,0.]
            u["elprimo_suplex"]={"heading":heading,"left":8/3,"caught":[],"buffed":buffed}
        else:
            sim.add_zone(state,u["pos"],4/3,side,"elprimo_asteroid",tick+round(1/sim.DT),0,uid)
            state["zones"][-1].update(realm=sim.in_realm(u,tick),buffed=buffed,r=4/3)
        return

    if hero == "byron":
        if gidx == 0:  # Shot in the Arm: consumes 1 ammo, heals 1300/s for 3s
            if u["ammo"]==unit_max_ammo(sim,hero,u):
                u["reload_tick"]=tick+sim.reload_ticks(hero,u.get("gears",()),u,state,uid,tick)
            u["ammo"] -= 1
            u.setdefault("byron_heals", []).append(
                {"owner": uid, "amount": 1300, "next": tick+round(1/sim.DT), "remaining": 3})
        else:  # Booster Shots: next attack shoots 3 darts
            u["byron_booster"] = True
        return

    if hero == "dynamike":
        if gidx == 0:
            u["dyna_spin"]={"start":tick,"fired":0}
            u["dyna_spin_speed_until"]=tick+round(2/sim.DT)
        else:
            u["dyna_satchel"] = True
        return

    if hero == "leon":
        buffed="gadget" in active_buffies(sim,u)
        if gidx==0:
            cooldown=u["gadget_cd"]-tick
            u["gadget_cd"]=tick
            state["summons"].append({
                "kind":"clone","side":side,"owner":uid,"pos":u["pos"][:],
                "hp":u["hp"],"max_hp":max_hp,"speed":855/300,"range":25/3,"dmg":800,
                "cd":2,"next_atk":tick+2,"over_wall":False,"until":tick+round(10/sim.DT),
                "leon_can_swap":buffed,"leon_clone_cooldown":cooldown})
        else:
            point=clamp_pos(sim,sim.advance(u["pos"],aim,min(d,22/3)))
            land=tick+max(1,math.ceil(sim.distance(u["pos"],point)/(2500/300)/sim.DT))
            sim.add_zone(state,point,0.,side,"leon_candy_drop",land,owner=uid)
            state["zones"][-1]["buffed"]=buffed
        return

    if hero == "crow":
        buffed="gadget" in active_buffies(sim,u)
        if gidx==0:
            sim.crow_instapoison(state,uid,u,alive,hits,tick,buffed)
        else:
            scale=sim.damage_gear_mult(u)*(1.05 if u.get("hyper_until",0)>tick else 1.)
            fire_bullet(round(1200*scale),reach=25/3,speed=3261/300,
                        extra={"crow_gadget_poison":True,"crow_chain":buffed,"charge_gain":0,
                               "extra_radius":100/300,"crow_dot_damage":round(200*scale),
                               "crow_antiheal":True,"extra_toxic":sp_idx(u)==0})
        return

    if hero=="bull":
        empowered="gadget" in active_buffies(sim,u)
        if gidx==0:
            fire_bullet(1600,reach=6.,speed=3150/300,
                        extra={"bull_missile":True,"bull_mark":empowered,"charge_gain":20.,"extra_radius":250/300})
        else:
            sim.bull_stomp(state,uid,u,alive,tick,empowered)
        return

    if hero=="max":
        buffie="gadget" in active_buffies(sim,u)
        if gidx==0:
            sim.start_max_dash(state,uid,u,aim,tick,buffie)
        elif u.get("max_rewind"):
            sim.resolve_max_rewind(state,uid,u,alive,tick)
        else:
            sim.mark_max_rewind(state,uid,u,aim,tick,buffie)
        return

    if hero == "frank":
        equipped=active_buffies(sim,u)
        if not any(direction):
            direction=[1. if side=="A" else -1.,0.]
        if gidx==0:
            u["frank_noise_tick"]=tick
            u["cc_immune_until"]=max(u.get("cc_immune_until",0),tick+math.ceil(3.5/sim.DT))
            fire_bullet(1200,reach=6.,speed=5000/300,pierce=True,
                        extra={"extra_radius":.5,"charge_gain":0.,"hero_hyper_base":0.,
                               "frank_noise_wave":True,"frank_noise":"gadget" in equipped})
        else:
            if u["ammo"]==unit_max_ammo(sim,hero,u):
                u["reload_tick"]=tick+sim.reload_ticks(hero,u.get("gears",()),u,state,uid,tick)
            u["ammo"]-=1
            windup=sim.hero_windup(hero,u["hp"],max_hp)[0]
            u["root_until"]=max(u.get("root_until",0),tick+windup)
            u["next_fire"]=max(u.get("next_fire",0),tick+windup+1)
            fire_bullet(2480,reach=22/3,speed=5000/300,pierce=True,extra={
                "extra_radius":.5,"charge_gain":31.,"hero_hyper_base":31.,
                "frank_attraction":True,"frank_slow":"gadget" in equipped})
            u["frank_attraction_cast"]={"until":tick+windup,"packet":bullets.pop()}
        return

    if hero == "carl":
        if gidx == 0:  # Heat Ejector: next pickaxe drops burning trail (600 dps)
            u["carl_heat_ejector"] = True
        else:  # Flying Hook: next pickaxe pulls Carl to farthest point
            u["carl_flying_hook"] = True
        return

    if hero == "mico":
        if gidx == 0:
            facing=math.atan2(direction[1],direction[0])
            for offset in (-5,0,5):  # Small fan; exact native pellet angles are unverified.
                angle=facing+math.radians(offset)
                fire_bullet(570,reach=7.,speed=3600/300,vec=[math.cos(angle),math.sin(angle)],
                            extra={"mico_scream":True,"charge_gain":0.})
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
            u["kenji_dash_only_until"] = tick + round(3/sim.DT)
        else:  # Hosomaki Healing: heals 50% of damage taken in last 3s
            recent = sum(dmg for t, dmg in u.get("kenji_injuries", ()) if tick - t <= round(3/sim.DT))
            apply_heal(sim, u, u, round(recent * 0.50), tick)
        return

    if hero == "poco":
        if gidx == 0:
            buffed="gadget" in active_buffies(sim, u)
            tuning_fork_pulse(sim,uid,u,alive,tick,buffed)
            u["tuning_fork"]={"left":2,"next":tick+round(2/sim.DT),"buffed":buffed}
        else:
            buffed = "gadget" in active_buffies(sim, u)
            end = clamp_pos(sim, sim.advance(u["pos"], aim, 5.0))
            u["gadget_cd"] += round(4/sim.DT)
            fire_bullet(0, reach=sim.distance(u["pos"],end), speed=2500/300, over_wall=True,
                        extra={"poco_cleanse_end":end,"zone_radius":4.0 if buffed else 1000/300,
                               "zone_ticks":round((6 if buffed else 4)/sim.DT)})
        return

    if hero == "penny":
        if gidx == 0:  # Salty Barrel: cover barrel summon
            barrel_hp=round(max_hp*.35)
            state["summons"] = [sm for sm in state.get("summons",())
                                if not (sm["kind"]=="barrel" and sm["owner"]==uid)]
            state.setdefault("summons", []).append({
                "kind": "barrel", "side": side, "owner": uid, "pos": u["pos"][:],
                "hp": barrel_hp, "max_hp": barrel_hp, "speed": 0.0, "range": 0.0, "dmg": 0,
                "cd": 99, "next_atk": tick + 99, "over_wall": False,
            })
        else:  # Trusty Spyglass: cannon blasts every visible enemy in range
            for _,enemy in penny_targets:
                sim.launch_penny_mortar(pet,enemy["pos"],bullets,tick)
        return

    if hero == "bea":
        if gidx == 0:
            state.setdefault("summons",[]).append(
                {"kind":"bea_honey_pot","side":side,"owner":uid,"pos":u["pos"][:],
                 "hp":1000,"max_hp":1000,"range":4.,"realm":sim.in_realm(u,tick)})
        else:
            for k in range(4):
                angle=k*math.tau/4
                fire_bullet(1200,reach=(560/300)*(97/20),speed=560/300,over_wall=True,
                            vec=[math.cos(angle),math.sin(angle)],
                            extra={"bea_hive_angle":angle,"bea_hive_elapsed":0.})
        return

    if hero == "otis":
        if gidx == 0:  # Dormant Star: next Super stays on ground if missed
            u["otis_dormant"] = True
            u["otis_dormant_cd"] = round(11*cd_mult/sim.DT)
            u["gadget_cd"] = tick
        else:  # Phat Splatter starts its cooldown when the loaded shot fires.
            u["otis_splatter"] = True
            u["otis_splatter_cd"] = max(15,round(17*cd_mult/sim.DT))
            u["gadget_cd"] = tick
        return

    if hero == "pearl":
        if gidx == 0:  # Overcooked: next attack burns for 1040 extra DoT
            u["pearl_overcooked"] = True
        else:  # Made with Love: next attack heals allies 2800
            u["pearl_love"] = True
        return

    if hero == "najia":
        if gidx == 0:
            for enemy in alive.values():
                if sim.najia_poisoned(enemy,uid,tick):
                    enemy.setdefault("najia_puddles",{})[uid]={"until":tick+round(2/sim.DT), "next":tick}
        else:
            u.update(najia_vase=True,cocoon_hp=6000,cocoon_until=tick+round(4/sim.DT),
                     charlie_cocoon_mode="self",charlie_cocoon_break_side="rivals" if "participants" in state else sim.other(side),
                     pending_shot=None)
        return

    if hero == "sirius":
        if gidx == 0:  # A Starr is Born: projectile slowing 20% 2s & summons shadow on hit
            fire_bullet(0,reach=9.,speed=3800/300,extra={"sirius_clone":True,"extra_radius":70/300})
        else:  # Master of Shadows: recall shadows & heal them 25%
            sim.recall_sirius_shadows(state,uid,u)
        return

    if hero == "nita":
        bear = pet
        if gidx==0:
            bear.update(nita_slam_at=tick+round(1/sim.DT), nita_slam_buffie="gadget" in active_buffies(sim, u))
        else:
            bear["shield_until"] = tick+round(3/sim.DT)
            if "gadget" in active_buffies(sim, u):
                bear["nita_invuln_until"] = tick+math.ceil(.5/sim.DT)
                u["nita_invuln_until"] = bear["nita_invuln_until"]
        return

    if hero == "buzz":
        if gidx == 0:  # Reserve Buoy: fills Super, next Super won't stun
            u["super"] = 100
            u["buzz_no_stun"] = True
        else:  # X-Ray-Shades: see into bushes in Super charge area for 12s
            u["xray_until"] = tick + 60
        return

    if hero == "nani":
        if gidx==0:
            u["pos"]=sim.nearest_walkable_pos(state,u["nani_peep"]["pos"])
            sim.end_nani_peep(u)
        else:
            u["return_sender_until"]=tick+round(2/sim.DT)
        return

    if hero == "gigi":
        if gidx == 0:
            u["gigi_big_ring_until"]=tick+round(4/sim.DT)
        else:
            sim.add_zone(state,u["pos"],2.,sim.combat_side(uid,u),"gigi_smoke",
                         tick+round(3/sim.DT),owner=uid)
        return

    if hero == "shade":
        if gidx == 0:  # Longarms: next main attack +50% range
            u["shade_longarms"] = True
        else:  # Jump Scare: short jump + fear 1s on landing
            destination = clamp_pos(sim, sim.advance(u["pos"], aim, min(d, 11/3)))
            duration = max(1, math.ceil(sim.distance(u["pos"], destination) / (5200/300 * sim.DT)))
            u["airborne"] = {"hero":hero, "start":u["pos"][:], "end":destination,
                             "start_tick":tick, "until":tick + duration}
            if "gadget" in active_buffies(sim, u):
                u["shade_jump_shield"] = 800
                u["shade_jump_shield_until"] = tick + round(10 / sim.DT)
        return

    if hero == "belle":
        if gidx == 0:
            sim.add_zone(state,u["pos"],2.,side,"belle_trap",tick+100000,684,uid)
            state["zones"][-1]["realm"]=sim.in_realm(u,tick)
        else:  # Reverse Polarity: next Electro-Bolt bounces off walls
            u["belle_bounce"] = True
        return

    if hero == "lily":
        if gidx == 0:
            until=tick+round(3/sim.DT)
            u.update(realm_until=until,lily_vanish_until=until,pending_shot=None,vel=[0.,0.])
            u.pop("rush",None)
        else:
            u["lily_repot"] = True
        return

    if hero == "kaze":
        sim.switch_kaze_form(state,uid,u,aim,tick,gidx)
        return

    if hero == "alli":
        if gidx == 0:  # Feed the Gators: next attack heals 100% of dmg dealt
            u["alli_lifesteal"] = True
        else:  # Cold-Blooded: enraged for 4s if enemy visible
            u["alli_cold_until"] = tick + round(4/sim.DT)
            sim.adjust_alli_reload(state,u,tick)
        return

    if hero == "angelo":
        if gidx == 0:
            sim.start_angelo_flight(state,uid,u,direction,alive,hits,tick)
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
        if gidx == 0:
            heading = math.atan2(direction[1],direction[0])
            u["pending_shot"]=None
            u["next_fire"]=max(u["next_fire"],tick+math.ceil(.75/sim.DT))
            for index in range(15):
                elapsed=index*.05/sim.DT
                offset=math.floor(elapsed+1e-9)
                angle=heading+index*math.tau/15
                fire_bullet(600,reach=2500/300,speed=3044/300,vec=[math.cos(angle),math.sin(angle)],
                            extra={"charge_gain":25,"extra_radius":100/300,"darryl_rotator":True,
                                   "start_tick":tick+offset,"first_travel_scale":1-(elapsed-offset)})
        else:
            sim.add_zone(state,u["pos"],700/300,sim.combat_side(uid,u),"darryl_tar",tick+round(5/sim.DT),0,uid)
            state["zones"][-1].update(r=700/300,realm=sim.in_realm(u,tick))
        return

    if hero == "doug":
        if gidx == 0:  # Double Sausage: next attack only heals allies x2
            u["doug_gadget"] = "heal2"
        else:  # Extra Mustard: next attack only damages enemies x2
            u["doug_gadget"] = "dmg2"
        return

    if hero == "berry":
        if gidx==0:
            sim.berry_friendship(state,uid,u,alive,tick)
        else:
            if u["ammo"]==unit_max_ammo(sim,hero,u):
                u["reload_tick"]=tick+sim.reload_ticks(hero,u.get("gears",()),u,state,uid,tick)
            u["ammo"]-=1
            hyper = u.get("hyper_until",0)>tick
            mult = sim.damage_gear_mult(u)*unit_outgoing_damage_mult(sim,state,uid,u,tick)*(1.05 if hyper else 1.)
            berry_lob(sim,bullets,u,uid,aim,tick,round(1320*mult),hyper,secret=True)
        return

    if hero == "janet":
        if gidx == 0:
            state["summons"].append({"kind":"janet_speaker","owner":uid,"side":side,
                                     "pos":u["pos"][:],"hp":1000,"max_hp":1000,
                                     "next_pulse":tick+round(1/sim.DT),"range":8.,
                                     "realm":sim.in_realm(u,tick),"speed":0.})
        else:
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
        else:
            damage=round(665*(1.25 if has_gear(u,"pet_power") else 1.))
            for off in (-0.7, 0.0, 0.7):
                state.setdefault("summons", []).append({
                    "kind": "tara_shadow", "side": side, "owner": uid,
                    "pos": clamp_pos(sim, [u["pos"][0] + off, u["pos"][1]]),
                    "hp":1080,"max_hp":1080,"speed":870/300,"range":5/3,"dmg":damage,
                    "cd":3,"next_atk":tick+3,"over_wall":False,"until":tick+30,
                    "tara_source":"gadget","realm":sim.in_realm(u,tick),
                })
        return

    if hero == "lumi":
        sim.cast_lumi_gadget(state,uid,u,tick,gidx)
        return

    if hero == "cosmo":
        pt=clamp_pos(sim,sim.advance(u["pos"],aim,min(22/3,d)))
        gap=sim.distance(u["pos"],pt)
        vec=[(p-q)/gap for p,q in zip(pt,u["pos"])] if gap else [0.,0.]
        fire_bullet(0,reach=gap,speed=(2500 if gidx==0 else 2000)/300,over_wall=True,vec=vec,
                    extra={"cosmo_gadget":gidx,"flight_only":True,"charge_gain":0})
        return

    if hero == "sprout":
        if gidx == 0:  # Garden Mulcher: consume nearby bush to restore 1920 HP
            sim.cut_terrain_layer(state, "cover", lambda rect: sim.distance_to_rect((bush[0]+bush[2]/2, bush[1]+bush[3]/2), rect)==0, lambda cell: cell==bush)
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
        if gidx == 0:
            for eid,enemy in alive.items():
                if (sim.combat_side(eid,enemy)==side or sim.in_realm(enemy,tick)!=sim.in_realm(u,tick)
                    or sim.distance(u["pos"],enemy["pos"])>7/3 or sim.is_untargetable(enemy,tick)
                    or sim.damage_immune(enemy,tick) or enemy.get("cc_immune_until",0)>tick
                    or enemy.get("cocoon_hp") or sim.in_poco_cleanse(state,eid,enemy,tick)):
                    continue
                enemy["stun_until"]=max(enemy.get("stun_until",0),tick+math.ceil(.5/sim.DT))
                enemy["pending_shot"]=None
                sim.drop_football_on_control(state,enemy,enemy["pos"][:],side)
            u["maisie_dash"]={"dir":direction[:],"left":8/3}
            sim.maisie_dash_step(state,u)
        else:  # Finish Them!: +1 ammo & next rocket +30% target missing HP
            u["ammo"] = min(unit_max_ammo(sim, "maisie", u), u["ammo"] + 1)
            u["maisie_finish"] = True
        return

    if hero == "glowy":
        if gidx == 0:
            sim.start_glowy_dash(u,aim,tick)
        else:
            u["lumens_until"]=tick+math.ceil(2.5/sim.DT)
        return

    if hero == "draco":
        if gidx == 0:  # Upper Cut: next Lance Stab tosses enemy up (stun)
            u["draco_uppercut"] = True
        else:  # Last Stand: cannot fall below 1 HP for 2s
            u["last_stand_until"] = tick + round(2/sim.DT)
            if state["mode"] in sim.FOOTBALL_MODES and state["ball_state"]["carrier"]==uid:
                sim.drop_dodge_ball(state["ball_state"],u,tick,last_touch=sim.combat_side(uid,u))
        return

    if hero == "bolt":
        if gidx == 0:
            u["decay_shield"]=round(2000+2000*sim.bolt_roll_ratio(u))
            u["decay_rate"]=120
        else:
            sim.start_bolt_jump(u,aim,tick)
        return

    if hero == "chuck":
        if gidx == 0:  # Rerouting: remove nearest post & +50% Super
            posts = state["chuck_posts"][uid]
            posts.remove(min(posts, key=lambda post: sim.distance(post, u["pos"])))
            sim.add_charge(u,50,state,uid,tick,hyper_gain=0)
            if "gadget" in active_buffies(sim,u):
                u["chuck_shield_until"]=tick+round(5/sim.DT)
        else:
            u["chuck_ghost_until"]=tick+round(8/sim.DT)
            u["chuck_fire_ready"]="gadget" in active_buffies(sim,u)
            u["gadget_cd"]+=round(8/sim.DT)
        return

    if hero == "bonnie":
        if gidx == 0:
            u["sugar_rush_until"] = tick + round(5/sim.DT)
            if u["ammo"]<1 and u["reload_tick"]>tick:
                u["reload_tick"]=tick+(u["reload_tick"]-tick)/BONNIE_SUGAR_RUSH_RATE
        else:
            u["pending_shot"]=None
            u["bonnie_dash"]={"direction":direction,"left":2.,"hit":[]}
        return

    if hero == "meeple":
        if gidx == 0:
            before = sim.reload_ticks(hero, u.get("gears", ()), u, state, uid, tick)
            u["meeple_mansion"] = True
            after = sim.reload_ticks(hero, u.get("gears", ()), u, state, uid, tick)
            sim.rescale_reload(u, tick, after/before)
        else:
            sim.meeple_ragequit(state, uid, u, alive, tick)
        return

    if hero == "barley":
        side = sim.combat_side(uid,u)
        if gidx == 0:
            sim.add_zone(state,u["pos"],1000/300,side,"barley_syrup",tick+round(4/sim.DT),0,uid)
            state["zones"][-1]["realm"] = sim.in_realm(u,tick)
        else:
            allies = sorted((0 if aid==uid else 1, ally["pos"]) for aid,ally in alive.items()
                            if sim.combat_side(aid,ally)==side
                            and sim.in_realm(ally,tick)==sim.in_realm(u,tick)
                            and not sim.is_untargetable(ally,tick)
                            and not ally.get("cocoon_hp",0)
                            and sim.distance(u["pos"],ally["pos"])<=10.)
            for index, (_, point) in enumerate(allies):
                barley_lob(sim,bullets,u,uid,point,tick+index,1000/300,0,"barley_tonic",side)
        return

    if hero == "willow":
        if gidx == 0:  # Spellbound: next attack +600 dmg & instant
            u["willow_spellbound"] = True
        else:  # Dive: untargetable for 2s (firing cancels dive early)
            u["dive_until"] = tick + 10
        return

    if hero == "moe":
        if gidx==0:
            u["charge_boost_until"]=tick+round(5/sim.DT)
            u["charge_boost_mult"]=1.50
            u["gadget_cd"]+=round(5/sim.DT)
        else:
            sim.start_moe_rat_race(uid,u,direction)
            u["gadget_cd"]+=math.ceil(.5/sim.DT)
        return

    if hero == "grom":
        if gidx == 0:  # Watchtower: bush-sight zone
            state["summons"]=[sm for sm in state["summons"]
                              if (sm["kind"],sm.get("owner"))!=("watchtower",uid)]
            state["summons"].append({"kind":"watchtower","owner":uid,"side":side,"pos":u["pos"][:],
                                     "hp":1500,"max_hp":1500,"dmg":0,"range":10.,"speed":0.,
                                     "realm":sim.in_realm(u,tick),"deployed":tick})
        else:  # Radio Check: next attack fires 3 Buds in succession
            u["grom_radio"] = True
        return

    if hero == "meg":
        buddy = "gadget" in active_buffies(sim, u)
        if gidx==0:
            if buddy:
                u["meg_repair"]={"until":tick+round(6/sim.DT),"contacts":{}}
                sim.apply_meg_repair_aura(u,uid,alive,tick)
            else:
                u["meg_repair"]={"next":tick+round(1/sim.DT),"remaining":5,"buddy":False}
        else:
            sim.launch_meg_shell(state,uid,u,direction,bullets,tick,buddy)
        return

    if hero == "rt":
        if gidx == 0:
            u["super"] = 100
        else:
            for eid, e in alive.items():
                mark=e.get("marks",{}).get("rt")
                if (mark and mark.get("by")==uid and mark["until"]>tick and sim.combat_side(eid,e)!=side
                        and sim.in_realm(u,tick)==sim.in_realm(e,tick) and not sim.damage_immune(e,tick)
                        and not e.get("cocoon_hp")):
                    e["marks"].pop("rt")
                    record_hit(hits,eid,1400,uid)
        return

    if hero == "ruffs":
        if gidx==0:
            sim.spawn_ruffs_sandbags(state,uid,u,tick)
        else:
            sim.call_ruffs_air_support(state,uid,u,target["pos"],tick)
        return

    if hero == "gene":
        if gidx == 0:
            hit_any = False
            for eid, enemy in alive.items():
                if (sim.combat_side(eid,enemy)==side or sim.in_realm(enemy,tick)!=sim.in_realm(u,tick)
                        or sim.is_untargetable(enemy,tick) or sim.damage_immune(enemy,tick)
                        or enemy.get("cocoon_hp") or sim.distance(u["pos"],enemy["pos"])>800/300):
                    continue
                start=enemy["pos"][:]
                sim.knockback(state,enemy,[a-b for a,b in zip(start,u["pos"])],2.5)
                if enemy["pos"]!=start:
                    hit_any=True
                    sim.release_gene_grapple(state,enemy)
                    for actor in alive.values():
                        if actor.get("gene_grapple",{}).get("owner")==eid:
                            sim.release_gene_grapple(state,actor)
            if hit_any:
                apply_heal(sim, u, u, round(max_hp * 0.10), tick)
        else:
            for eid,enemy in gene_targets:
                gap=max(.03,sim.distance(u["pos"],enemy["pos"]))
                fire_bullet(1600,reach=17.,speed=2500/300,
                            vec=[(a-b)/gap for a,b in zip(enemy["pos"],u["pos"])],
                            extra={"gene_spirit_target":eid,"gene_spirit_steer_start":tick+1,
                                   "gene_spirit_steer_end":tick+round(2/sim.DT),
                                   "charge_gain":0,"extra_radius":50/300})
        return

    if hero == "sy":
        if gidx == 0:
            u["sleep_heal_at"] = tick + math.ceil(1.5/sim.DT)
        else:
            u["sandy_sleep_shot"] = True
            u["sandy_dream_cd"] = round(18*cd_mult/sim.DT)
            u["gadget_cd"] = tick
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

    if hero=="damian":
        sim.throw_damian_gadget(state,uid,u,aim,bullets,tick,gidx==1)
        return

    if hero == "ash":
        if gidx == 0:  # Chill Pill: consume rage to heal up to 3540
            ratio = u.get("rage", 0.0) / 100.0
            u["rage"] = 0.0
            apply_heal(sim,u,u,round(max_hp*.30*ratio),tick)
        else:  # Rotten Banana: lose 5% of current HP & gain 40% rage
            u["hp"]=max(1,u["hp"]-max(1,round(u["hp"]*.05)))
            add_ash_rage(u,40.,tick)
        return

    if hero == "juju":
        if gidx == 0:  # Voodoo Chile: next attack has all 3 elements
            u["juju_all_elements"] = True
        else:  # Elementalist: buff by current terrain
            if sim.inside_cover(state, u["pos"]):
                u["stealth_until"] = max(u.get("stealth_until", 0), tick + 15)
            elif in_water(state, u["pos"]):
                u["juju_water_until"] = tick + round(3 / sim.DT)
            else:
                u["juju_earth_until"] = tick + 15
        return

    if hero == "eve":
        if gidx==0:
            sim.jump_eve(state,uid,u,aim,tick)
        else:
            pet["heal_allies"]=True
            u["gadget_cd"]+=round(1/sim.DT)
        return

    if hero == "larrylawrie":
        sim.larrylawrie_order(state,uid,u,tick,gidx)
        return

    if hero == "hank":
        if gidx == 0:  # Water Balloons: next Balloon Blast slows 3s
            u["hank_slow_shot"] = True
        else:  # Barricade: 40% DR for 3s
            u["barricade_until"] = tick + 15
        return

    if hero == "lola":
        ego = pet
        if gidx == 0:  # Freeze Frame: Ego stops & 50% shield 4s
            ego["freeze_until"] = tick + round(4/sim.DT)
            ego["shield_until"] = ego["freeze_until"]
        else:  # Stunt Double: swap positions with Ego & heal 1600
            u["pos"], ego["pos"] = ego["pos"][:], u["pos"][:]
            u["vel"]=[0.,0.]
            u["pending_shot"]=None
            u["root_until"]=max(u.get("root_until",0),tick+math.ceil(.5/sim.DT))
            u["next_fire"]=max(u["next_fire"],u["root_until"])
            apply_heal(sim, u, u, 1600, tick)
            ego["hp"]=min(ego["max_hp"],ego["hp"]+1600)
        return

    if hero == "trunk":
        if gidx==0:
            sim.add_trunk_ants(state,uid,u,u["pos"],tick,wide=True)
        else:
            u["worker_ants_until"]=tick+round(2/sim.DT)
        return

    if hero == "charlie":
        if gidx == 0:
            sim.spawn_charlie_spiders(state,uid,sim.combat_side(uid,u),u["pos"],sim.in_realm(u,tick),tick)
        else:
            apply_heal(sim,u,u,round(max_hp*.50),tick)
            sim.charlie_apply_cocoon(state,uid,u,tick,self_cocoon=True)
        return

    if hero == "rosa":
        if gidx == 0:  # Grow Light
            geo = state["geometry"]
            grid = sim.MAPS[state["map"]].get("grid")
            cols, rows = (len(grid), len(grid[0])) if grid else (sim.WIDTH, sim.HEIGHT)
            width, height = sim.WIDTH / cols, sim.HEIGHT / rows
            x, y = int(u["pos"][0] / width), int(u["pos"][1] / height)
            blocked = [rect for layer in ("walls", "indestructible_walls", "rope_fences", "water")
                       for rect in geo.get(layer, ())]
            for col in range(max(0, x - 1), min(cols, x + 2)):
                for row in range(max(0, y - 1), min(rows, y + 2)):
                    center = [(col + .5) * width, (row + .5) * height]
                    if any(sim.distance_to_rect(center,rect)<=0 for rect in blocked):
                        continue
                    if state["mode"] in ("knockout","knockout5V5","tagTeam"):
                        # Track ownership even when replacing an original bush.
                        planted=state.setdefault("rosa_planted",[])
                        if center not in planted:
                            planted.append(center)
                    if not sim.inside_cover(state,center):
                        geo["cover"].append([col * width, row * height, width, height])
        else:  # Unfriendly Bushes
            for eid, e in alive.items():
                if (sim.combat_side(eid, e) != sim.combat_side(uid, u) and not sim.in_realm(e, tick)
                        and not sim.is_untargetable(e, tick) and sim.inside_cover(state, e["pos"])):
                    record_hit(hits, eid, 300, uid)
                    if not sim.in_poco_cleanse(state, eid, e, tick):
                        e["rosa_slow_until"] = max(e.get("rosa_slow_until", 0), tick + round(3 / sim.DT))
        return

    if hero == "ziggy":
        if gidx == 0:  # Electric Shuffle: lightning strikes every 1s for 5s
            u.update(shuffle_until=tick+25,shuffle_next=tick+5)
            u["gadget_cd"]+=25
        else:  # Now You See Me...: next lightning teleports Ziggy
            u["ziggy_tp"] = u["gadget_cd"]-tick
        return

    if hero == "buster":
        if gidx == 0:  # Utility Belt: heal 12% of Buster's maximum health per nearby teammate
            allies_near = sim.buster_near_allies(uid,u,alive,tick)
            heal_amt = round(unit_max_hp(sim,u)*.12*len(allies_near))
            for ally in [u,*allies_near]:
                apply_heal(sim, u, ally, heal_amt, tick)
        else:  # Slo-Mo Replay: next Lens Flare pulls enemies
            u["buster_pull"] = True
        return

    if hero == "jacky":
        if gidx == 0:  # Pneumatic Booster
            u["jacky_booster_until"]=tick+round(4/sim.DT)
        return

    if hero == "ollie":
        if gidx == 0:  # Regulate: jump + hypnotize 1s on landing
            destination = clamp_pos(sim, sim.advance(u["pos"], aim, min(d, 11/3)))
            duration = max(1, math.ceil(sim.distance(u["pos"], destination)/(3500/300*sim.DT)))
            u["airborne"] = {"hero":hero, "start":u["pos"][:], "end":destination,
                             "start_tick":tick, "until":tick+duration}
        else:  # All Eyez on Me: next attack hypnotizes 1s
            u["ollie_hypno"] = True
        return

    if hero == "pam":
        if gidx==0:
            sim.pam_station_heal(pet,u,alive,tick,2000)
        else:
            u["pam_scrapsucker"]=True
            u["pam_scrapsucker_cd"]=round(17*cd_mult/sim.DT)
            u["gadget_cd"]=tick
        return

    if hero == "wendy":
        if gidx==0:
            length=10/3
            end=clamp_pos(sim,[x+v*length for x,v in zip(u["pos"],direction)])
            u["airborne"]={"hero":"wendy","start":u["pos"][:],"end":end,"start_tick":tick,
                           "until":tick+max(1,math.ceil(sim.distance(u["pos"],end)/(3500/300)/sim.DT))}
            u["pending_shot"]=None
        else:
            if u["ammo"]==unit_max_ammo(sim,hero,u):
                u["reload_tick"]=tick+sim.reload_ticks(hero,u.get("gears",()),u,state,uid,tick)
            u["ammo"]-=1
            sim.queue_wendy_lob(state,uid,u,aim,tick,"wendy_grenade")
        return

    if hero == "sam":
        if gidx == 0:
            center = knuckles["pos"]
            for eid, e in alive.items():
                gap=sim.distance(center,e["pos"])
                if (sim.combat_side(eid,e)!=side and not sim.in_realm(e,tick)
                    and not sim.is_untargetable(e,tick) and not sim.damage_immune(e,tick) and gap<=700/300):
                    sim.knockback(state,e,[center[i]-e["pos"][i] for i in range(2)],min(gap,2.))
        else:
            u["sam_repellent"] = True
        return

    if hero == "jaeyong":
        u["jaeyong_override"]="weekend" if gidx==0 else "slow"
        u["jaeyong_override_until"]=tick+round(5/sim.DT)
        if gidx==0:
            damage=round(1300*sim.damage_gear_mult(u)*unit_outgoing_damage_mult(sim,state,uid,u,tick)
                         *(1.05 if u.get("hyper_until",0)>tick else 1.))
            sim.apply_area_hit(state,alive,hits,{"owner":uid,"side":side,"damage":damage},u["pos"],25/6,0.,tick)
        else:
            for eid,enemy in alive.items():
                if (sim.combat_side(eid,enemy)!=side and not sim.in_realm(enemy,tick)
                    and not sim.is_untargetable(enemy,tick) and not sim.blocks_hit_effects(enemy,tick)
                    and not enemy.get("cocoon_hp") and not sim.in_poco_cleanse(state,eid,enemy,tick)
                    and enemy.get("cc_immune_until",0)<=tick and sim.distance(u["pos"],enemy["pos"])<=25/6+1e-9):
                    enemy["jaeyong_debuff"]=tick+round(2/sim.DT)
        return

    if hero == "rey":
        if d<=.03:
            direction=[1. if side=="A" else -1.,0.]
        if gidx==0:
            angle=math.atan2(direction[1],direction[0])
            group=[]
            for index in range(-2,3):
                heading=angle+math.radians(13.5*index)
                fire_bullet(500,reach=6.,speed=4000/300,pierce=True,kb=.5,
                            vec=[math.cos(heading),math.sin(heading)],
                            extra={"rey_queen":True,"hit_group":group,"extra_radius":.5,
                                   "charge_gain":250*.65/40})
        else:
            fire_bullet(0,reach=min(d,22/3),speed=3500/300,over_wall=True,vec=direction,
                        extra={"flight_only":True,"rey_knight":True,"charge_gain":0.})
        return

    if hero == "ruby":
        if d<=.03:
            direction=[1. if side=="A" else -1.,0.]
        if gidx==0:
            fire_bullet(2400,reach=9.,speed=11.,vec=direction,
                        extra={"ruby_heart":True,"heal_ally":800,"extra_radius":.4,"charge_gain":0.})
        else:
            for delay in range(4):
                fire_bullet(200,reach=9.,speed=11.,bounces=6,kb=70/300,vec=direction[:],
                            extra={"ruby_spade":True,"extra_radius":101/300,"start_tick":tick+delay,
                                   "ruby_muzzle":True,"charge_gain":0.})
            u["next_fire"]=max(u["next_fire"],tick+4)
        return


def _hit_non_heroes(sim, state, side, center, radius, dmg, tick, owner=None, *, realm=False):
    """Apply melee/AoE damage to destructible scenery and non-hero targets."""
    if not realm and dmg>0 and state["geometry"].get("fragile_walls"):
        sim.break_fragile(state,lambda r:sim.distance_to_rect(center,r)<=radius)
    hit = False
    for sm in state.get("summons", []):
        if (sm["side"] != side and sm["hp"] > 0 and bool(sm.get("realm"))==realm
                and sim.distance(center, sm["pos"]) <= radius + 0.4):
            sim.damage_summon(sm, dmg, tick, state, owner or side)
            hit = True
    if not realm and state["mode"] == "heist":
        esafe = state["heist_state"]["safes"][sim.other(side)]
        if sim.distance(center, esafe["pos"]) <= radius + 0.85:
            if sim.damage_safe(state, sim.other(side), round(dmg), tick) > 0:
                hit = True
    return hit


def _hit_non_heroes_seg(sim, state, side, p0, p1, radius, dmg, tick, owner=None):
    """Apply dash-attack damage along segment p0->p1 to enemy summons and Heist safe."""
    if dmg>0 and state["geometry"].get("fragile_walls"):
        sim.break_fragile(state,lambda r:sim.box_t(p0,p1,r,radius) is not None)
    hit = False
    for sm in state.get("summons", []):
        if sm["side"] != side and sm["hp"] > 0 and sim.circle_t(p0, p1, sm["pos"], radius=radius) is not None:
            sim.damage_summon(sm, dmg, tick, state, owner or side)
            hit = True
    if state["mode"] == "heist":
        esafe = state["heist_state"]["safes"][sim.other(side)]
        if sim.circle_t(p0, p1, esafe["pos"], radius=radius + 0.55) is not None:
            if sim.damage_safe(state, sim.other(side), round(dmg), tick) > 0:
                hit = True
    return hit


def advance_pearl_heat(sim,u,tick):
    previous=u.get("pearl_heat_tick",tick-1)
    u["heat"]=min(1.,u.get("heat",0.)+max(0.,tick-previous)*sim.DT/9.)
    u["pearl_heat_tick"]=tick


def emit_pearl_burst(sim,uid,u,bullets,tick):
    burst=u["pearl_burst"]
    owner=burst.get("owner",uid)
    while burst["index"]<6:
        index=burst["index"]
        due=burst["start"]+index*.1/sim.DT
        if due>=tick+1-1e-9:
            break
        advance_pearl_heat(sim,u,due)
        heat=u["heat"]
        factor=1.+.75*heat
        angle=burst["angle"]+math.radians((index-2.5)*18/5.)
        bullets.append({"hero":"pearl","owner":owner,"side":owner[0],"pos":u["pos"][:],"origin":u["pos"][:],
                        "vec":[math.cos(angle),math.sin(angle)],"left":9.,"reach":9.,"speed":4000/300,
                        "damage":0 if burst["love"] else round(560*burst["scale"]*factor),
                        "pearl_burn":round(260*burst["scale"]*factor) if burst["burn"] else 0,
                        "pearl_heal":burst["love"],"charge_gain":0 if burst["love"] else 6.5,
                        "flight_only":burst["love"],
                        "start_tick":due,"muzzle_launched":True,
                        "first_travel_scale":min(1.,tick+1-due),"extra_radius":100/300,
                        "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":False,
                        "hyper":burst["hyper"],"realm":sim.in_realm(u,tick)})
        if owner!=uid:
            bullets[-1]["muzzle_uid"]=uid
            bullets[-1]["hit"].append(uid)
        u["heat"]=max(0.,heat-.38/9.)
        burst["index"]+=1
    advance_pearl_heat(sim,u,max(tick,u["pearl_heat_tick"]))
    if burst["index"]==6:
        u.pop("pearl_burst")


def ash_rage_stage(unit):
    rage=unit.get("rage",0)
    return 2 if rage>=200/3 else 1 if rage>=100/3 else 0


def add_ash_rage(unit,amount,tick):
    if amount>0:
        unit["rage"]=min(100.,unit.get("rage",0.)+amount)
        unit["last_rage_tick"]=tick


def dyna_packet(sim,uid,u,origin,landing,tick,damage,kind,*,satchel=False):
    barrel=kind=="barrel"
    fuse=1.3 if barrel else 1.
    distance=sim.distance(origin,landing)
    vector=[(b-a)/distance for a,b in zip(origin,landing)] if distance else [0.,0.]
    return {"dyna_bomb":kind,"dyna_origin":origin[:],"dyna_landing":landing[:],"dyna_fired":tick,
            "dyna_due":tick+math.ceil(fuse/sim.DT),"dyna_satchel":satchel,
            "pos":origin[:],"origin":origin[:],"vec":vector,"left":distance,"reach":22/3,
            "speed":(1600 if barrel else 1900)/300,"damage":damage,"side":uid[0],"owner":uid,"hero":"dynamike",
            "over_wall":True,"flight_only":True,"pierce":False,"bounces":0,"hit":[],
            "is_super":barrel or kind=="cluster","hyper":u.get("hyper_until",0)>tick,"realm":sim.in_realm(u,tick)}


def emit_dyna_spinner(sim,uid,u,bullets,tick):
    spin=u["dyna_spin"]
    count=min(20,1+round((tick-spin["start"])*sim.DT/.1))
    for index in range(spin["fired"],count):
        angle=math.radians(100*index)
        distance=(7+index)/3
        end=clamp_pos(sim,[u["pos"][0]+math.cos(angle)*distance,u["pos"][1]+math.sin(angle)*distance])
        bullets.append(dyna_packet(sim,uid,u,u["pos"],end,tick,2800,"spinner"))
    spin["fired"]=count
    if count==20:
        u.pop("dyna_spin")


def execute_attack(sim, state, uid, u, aim, alive, bullets, tick, hits, full_ammo_shot, reach, damage, speed, is_hyper, *, charge_frac=1.0, shelly_clay=False):
    """Authentic per-hero main attack patterns for all 111 heroes.
    Returns True if handled specifically, False to use the standard single-projectile path.
    """
    hero = u["hero"]
    sidx = sp_idx(u)
    side = uid[0]
    mechs = sim.hero_mechs(hero)
    d = sim.distance(u["pos"], aim)
    if (d<.03 and hero not in ("ziggy","barley","berry","doug","grom","dynamike","jacky","trunk","gigi","bolt")
            and not (hero=="rt" and u.get("split_origin") is not None)):
        return True
    direction = [(aim[i] - u["pos"][i]) / max(d,.03) for i in range(2)]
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
            "bounces": bounces, "hit": [], "is_super": False, "hyper": is_hyper, "realm": sim.in_realm(u,tick),
            "aoe_r": aoe_r, "spawn_zone": spawn_zone, "knockback": kb, "charge_gain": cg,
            "start_tick": start_tick,
        }
        if extra:
            b.update(extra)
        if start_tick>tick and not b.get("keep_pos"):
            b["main_muzzle_pending"]=True
        bullets.append(b)

    if hero=="colette":
        mk_b(2200*scale,left=26/3,spd=4000/300,cg=25,
             extra={"colette_pct":.39,"colette_floor":1000*scale,"extra_radius":.5})
        if is_hyper and "hyper" in active_buffies(sim, u):
            mk_b(2200*scale*.225,left=26/3,spd=4000/300,cg=0,start_tick=tick+math.ceil(.25/sim.DT),
                 extra={"colette_pct":.39*.225,"colette_floor":1000*scale*.225,
                        "colette_followup":True,"extra_radius":.5})
        return True

    if hero=="bea":
        charged=u.get("bea_charged",False)
        metadata={"bea_sting":True,"bea_life":u.get("bea_life",0),"bea_super_shot":charged,"extra_radius":.5}
        if charged:
            if sidx==0 and not u.get("bea_retry_spent"):
                metadata["bea_retry_cycle"]=u.get("bea_charge_cycle",0)
            u["bea_charged"]=False
        mk_b(damage,cg=26,extra=metadata)
        return True

    if hero=="jessie":
        mk_b(damage,spd=3050/300,cg=16.695,
             extra={"jessie_orb":True,"chain_left":2,"original_damage":damage,"repair_turret":sidx==0,"extra_radius":.5})
        return True

    if hero=="chuck":
        wide=is_hyper and "hyper" in active_buffies(sim, u)
        offsets=(-math.radians(80),0.,math.radians(80)) if wide else (0.,)
        for wave in range(3):
            group=[]
            for offset in offsets:
                angle=base_ang+offset
                packet={"chuck_steam":True,"chuck_muzzle":True,"extra_radius":200/300}
                if wide:
                    packet["hit_group"]=group
                mk_b(1080*scale,vec=[math.cos(angle),math.sin(angle)],pierce=True,cg=23,
                     start_tick=tick+wave*.15/sim.DT,extra=packet)
        return True

    if hero=="brock":
        buffies=active_buffies(sim,u)
        if "star" in buffies and sidx==1 and tick>=u.get("brock_long_shot_at",round(8/sim.DT)):
            reach+=2.
            u["brock_long_shot_at"]=tick+round(8/sim.DT)
        mk_b(damage,extra={"brock_splash":True,"extra_radius":101/300,"burn_damage":round(688*scale)})
        if is_hyper and "hyper" in buffies:
            for offset in (-.15,.15):
                angle=base_ang+offset
                mk_b(damage*.4,vec=[math.cos(angle),math.sin(angle)],
                     extra={"brock_splash":True,"extra_radius":60/300})
        return True

    # --- Edgar: 2 separate punches with lifesteal (+30% with Fisticuffs) ---
    if hero == "edgar":
        ls = 0.455 if sidx == 1 else 0.35
        count=4 if is_hyper and "hyper" in active_buffies(sim, u) else 2
        for i in range(count):
            long=i>=2
            reach_i=4. if long else 2.
            mk_b((540 if long else 1080)*scale,left=reach_i,spd=(7000 if long else 3500)/300,
                 pierce=True,start_tick=tick+i//2,cg=8.775*(.5 if long else 1.),
                 extra={"edgar_punch":True,"lifesteal_ratio":ls,"extra_radius":1.,"reach":reach_i,
                        "first_travel_scale":.5 if i%2 else 1.})
        return True

    if hero=="colt":
        reach,speed=(10.,4440/300) if sidx==1 else (9.,4000/300)
        # The 50 ms spacing models the reported halving. Native scheduling of the 95 ms field is unverified.
        spacing=.05 if colt_hyper_buffie(sim,u,tick) else .10
        colt_volley(sim,state,uid,u,bullets,direction,tick,6,spacing,720*scale,reach,speed,50/300,
                    8.35,"basic",colt_magnum=sidx==1 and "star" in active_buffies(sim,u))
        return True

    # --- Shelly: 5-pellet fan (narrow & 10-tile range with Clay Pigeons) ---
    if hero == "shelly":
        cp = shelly_clay
        equipped = active_buffies(sim,u)
        r = 10. if cp else 23/3
        spread = math.radians(13.5 if cp else 27)
        speed = (4300 if cp else 4430 if is_hyper and "hyper" in equipped else 3100) / 300
        for pi in range(5):
            ang = base_ang + (pi - 2) * (spread / 4.0)
            mk_b(680 * scale, vec=[math.cos(ang), math.sin(ang)], left=r, spd=speed,
                 cg=7.5 if cp else 10.05,
                 extra={"reach": r, "shelly_clay": cp and "gadget" in equipped,
                        "hero_hyper_base": (2.25 if cp else 3.) / .30})
        return True

    if hero=="bull":
        empowered=is_hyper and "hyper" in active_buffies(sim,u)
        count=3 if empowered else 5
        hit_group=[] if empowered else None
        for index in range(count):
            ang=base_ang+math.radians(40.5)*(index/(count-1)-.5)
            reach=14/3 if empowered else 16/3
            speed=14. if empowered else 2853/300
            mk_b((4400 if empowered else 880)*scale,vec=[math.cos(ang),math.sin(ang)],
                 left=reach,spd=speed,pierce=empowered,cg=55. if empowered else 11.,
                 extra={"reach":reach,"bull_hyper_shot":empowered,
                        "extra_radius":250/300 if empowered else 0.,"hit_group":hit_group})
        return True

    if hero == "crow":
        returns=is_hyper and "hyper" in active_buffies(sim,u)
        tags=sim.crow_attack_tags(u,round(160*scale))
        for offset in (-10.125,0,10.125):
            angle=base_ang+math.radians(offset)
            mk_b(640*scale,vec=[math.cos(angle),math.sin(angle)],left=26/3,spd=3261/300,
                 cg=7.875,over_wall=False,pierce=returns,extra=tags | {
                     "boomerang":returns,"crow_main_return":returns,"crow_antiheal":True,
                     "cordelius_token":sim.shadow_realm_token(u),
                     "hero_hyper_base":4.325/.55,"extra_radius":50/300})
        return True

    # --- Leon: 4-blade sequential fan ---
    if hero == "leon":
        far_factor=.75 if is_hyper and "hyper" in active_buffies(sim, u) else .35
        reveal_boost=u.get("leon_reveal_boost_until",0)>tick
        for pi in range(4):
            ang=base_ang+math.radians((pi-1.5)*17.5/3)
            whole_ticks=math.floor(pi*.1/sim.DT)
            first_step=1-(pi*.1/sim.DT-whole_ticks)
            mk_b(960*scale,vec=[math.cos(ang),math.sin(ang)],left=29/3,spd=3500/300,
                 start_tick=tick+whole_ticks,cg=12.6,
                 extra={"reach":29/3,"leon_falloff_floor":far_factor,"leon_first_step":first_step,
                        "leon_reveal_boost":reveal_boost})
        return True

    if hero=="clancy":
        stage=clancy_stage(u)
        reach=23/3
        damage=(1400,1500,1600)[stage-1]*scale
        charge=(11.2,12.,12.8)[stage-1]
        for wave in range(1 if stage==1 else 2):
            offsets=(0.,-15. if wave==0 else 15.) if stage==3 else (0.,)
            for offset in offsets:
                angle=base_ang+math.radians(offset)
                mk_b(damage,vec=[math.cos(angle),math.sin(angle)],spd=3500/300,
                     start_tick=tick+wave,cg=charge,extra={"clancy_token":True})
        return True

    if hero=="chester":
        stage=u.get("chester_stage",1)
        u["chester_stage"]=stage%4+1
        buffs=active_buffies(sim,u)
        hyper_bells=is_hyper and "hyper" in buffs
        count=stage*(2 if hyper_bells else 1)
        first=sidx==0 and stage==1 and not hyper_bells
        kind=u.get("chester_super",0) if first and "star" in buffs else None
        damage_factor=(1.50+.50*(kind==0)) if first else (.65 if hyper_bells else 1.)
        charge=15.075*(1.30 if sidx==1 and stage==4 else 1.)*(.65 if hyper_bells else 1.)
        # Hyper Buffie doubles the volley density while retaining its sequence's spread.
        for index in range(count):
            angle=base_ang if stage==1 and count==1 else base_ang+math.radians(13.5)*max(1,stage-1)*(index/(count-1)-.5)
            mk_b(1340*scale*damage_factor,vec=[math.cos(angle),math.sin(angle)],left=25/3,spd=11.,cg=charge,
                 extra={"chester_hyper_base":15.075,"chester_first_effect":kind,
                        "extra_radius":100/300,"reach":25/3})
        return True

    # --- Griff: 3 waves of 3 coins, or 4 waves with Keep the Change ---
    if hero == "griff":
        buffies=active_buffies(sim,u)
        piercing=is_hyper and "hyper" in buffies
        spread=math.radians(23.9625 if sidx==0 else 13.5)
        for row in range(4 if sidx==0 else 3):
            start=tick+row*(.15 if sidx==0 else .20)/sim.DT
            for column in (-1,0,1):
                angle=base_ang+column*spread/2
                big=full_ammo_shot and sidx==0 and "star" in buffies and column==0 and row==0
                mk_b((840 if big else 560)*scale,vec=[math.cos(angle),math.sin(angle)],
                     spd=3100/300,pierce=piercing,start_tick=start,cg=7.,
                     extra={"griff_coin":True,"griff_muzzle":row>0,"extra_radius":(80 if big else 50)/300})
        return True

    if hero == "rico":
        buffies=active_buffies(sim,u)
        enhanced=is_hyper and "hyper" in buffies
        for index in range(7 if enhanced else 5):
            delay=index*.12/sim.DT
            start=math.floor(delay+1e-9)
            spread=math.radians(6.75)
            angle=base_ang+((index%5)-2)*spread/4
            mk_b(600*scale,vec=[math.cos(angle),math.sin(angle)],left=29/3,
                 spd=(3700 if enhanced else 3478)/300,bounces=6,start_tick=tick+start,cg=6.375,
                 extra={"rico_carom":500/300,"rico_vending_contact":True,"extra_radius":101/300,
                        "super_bouncy":sidx==0,"rico_bouncy_charge":sidx==0 and "star" in buffies,
                        "first_travel_scale":1.-(delay-start)})
        return True

    if hero=="8bit":
        delay=0.
        if eightbit_infinite(sim,u,tick):
            canceled=sim.cancel_eightbit_volley(uid,bullets,tick)
            if canceled or u.get("eightbit_attack_until",0)>tick:
                delay=.15
        u["eightbit_attack_until"]=tick+(.65+delay)/sim.DT
        eightbit_volley(sim,state,uid,u,aim,bullets,tick,680*scale,delay=delay)
        return True

    if hero=="max":
        buffies=active_buffies(sim,u)
        for index in range(4):
            angle=base_ang+math.radians(13.5)*(index/3-.5)
            delay=index*.1/sim.DT
            mk_b(640*scale,vec=[math.cos(angle),math.sin(angle)],left=25/3,spd=4000/300,
                 start_tick=tick+delay,cg=5.882,
                 extra={"reach":25/3,"max_muzzle":True,"max_main":True,"extra_radius":50/300,
                        "hero_hyper_base":3.3/.45,"max_extend":sidx==0,
                        "max_run_hit":sidx==1 and "star" in buffies,
                        "max_charge_share":is_hyper and "hyper" in buffies})
        return True

    # Eagle-Eyed fans three arrows, or four during a Hyper Buffie window.
    if hero == "bo":
        count = 4 if is_hyper and "hyper" in active_buffies(sim, u) else 3
        for bi in range(count):
            ang = base_ang + math.radians(15) * (bi/(count-1) - .5)
            delay=bi*(.15 if count==4 else .20)/sim.DT
            offset=math.floor(delay)
            mk_b(1400*scale,vec=[math.cos(ang),math.sin(ang)],left=26/3,spd=2800/300,
                 start_tick=tick+offset,aoe_r=4/3 if count==4 else 1.,cg=11.825,
                 extra={"extra_radius":70/300,"first_travel_scale":1-(delay-offset)})
        return True

    if hero=="gale":
        snow=sidx==1
        equipped=active_buffies(sim,u)
        metadata={"reach":25/3,"gale_freezing":snow,"gale_freezing_buffed":snow and "star" in equipped,
                  "gale_snow_origin":u["pos"][:],"hero_hyper_base":6.75,
                  "cordelius_token":sim.shadow_realm_token(u)}
        heading=direction if any(direction) else [1. if side=="A" else -1.,0.]
        perp=[-heading[1],heading[0]]
        for i in range(6):
            center=[p+v*(i-2.5)/3 for p,v in zip(u["pos"],perp)]
            mk_b(600*scale,vec=heading[:],left=25/3,spd=10.,cg=6.75,
                 extra=dict(metadata,pos=center,origin=center[:],extra_radius=50/300))
        if is_hyper and "hyper" in equipped:
            mk_b(1200*scale,vec=heading[:],left=25/3,spd=10.,cg=6.75,start_tick=tick+.15/sim.DT,
                 extra=dict(metadata,extra_radius=200/300,gale_large_snowball=True,gale_snowball_muzzle=True))
        return True

    # --- Otis: 3 ink drops (4 with Ink Refills); Phat Splatter puddle ---
    if hero == "otis":
        if u.pop("otis_splatter", False):
            u["gadget_cd"]=tick+u.pop("otis_splatter_cd",round(17/sim.DT))
            mk_b(1250*scale,left=9.,spd=12.,over_wall=False,pierce=False,cg=0.,
                 extra={"extra_radius":200/300,"otis_ink_ball":True})
            return True
        count=4 if sidx==1 else 3
        for index in range(count):
            angle=base_ang+math.radians(11*(index/(count-1)-.5))
            delay=index*.12/sim.DT
            step=math.floor(delay)
            mk_b(1000*scale,vec=[math.cos(angle),math.sin(angle)],left=9.,spd=12.,
                 over_wall=False,pierce=False,start_tick=tick+step,cg=7.75,
                 extra={"extra_radius":100/300,"first_travel_scale":1-(delay-step),
                        "hero_hyper_base":7.75})
        return True

    # --- Lola: 6 star projectiles (synced with Ego if present) ---
    if hero == "lola":
        ego=sim.lola_ego(state,uid)
        hyper_ego=bool(ego and ego.get("lola_hyper",ego["max_hp"]>4800))
        echo=bool(ego and ego.get("ammo",3)>0)
        if echo:
            ammo=ego.get("ammo",3)
            if ammo==3:
                ego["reload_tick"]=tick+sim.lola_ego_reload_ticks(u)
            ego["ammo"]=ammo-1
        u["next_fire"]=max(u["next_fire"],tick+math.ceil(.7/sim.DT))
        step_ms=round(1000*sim.DT)
        for bi in range(6):
            angle=base_ang+math.radians(-7.5+3*bi)
            vector=[math.cos(angle),math.sin(angle)]
            due=tick+100*bi/step_ms
            muzzle={"lola_muzzle":True,"extra_radius":100/300}
            mk_b(560*scale,vec=vector,spd=15.,start_tick=due,cg=7,
                 extra={**muzzle,"hero_hyper_base":2.45/.35})
            if echo:
                mk_b(760 if hyper_ego else 560,vec=vector,spd=15.,
                     start_tick=due,cg=4.75 if hyper_ego else 3.5,
                     extra={**muzzle,"lola_ego_shot":True,"lola_ego_id":ego.get("lola_ego_id"),
                            "pos":ego["pos"][:],"origin":ego["pos"][:],"realm":False,
                            "heal_ally":(304 if hyper_ego else 224) if sidx==1 else 0,
                            "hero_hyper_base":(1.65 if hyper_ego else 1.225)/.35})
        return True

    # --- Pam: sequential scrap pellets sweep across the fan and back ---
    if hero == "pam":
        steal=u.pop("pam_scrapsucker",False)
        if steal:
            u["gadget_cd"]=tick+u.pop("pam_scrapsucker_cd",round(17/sim.DT))
        for index in range(9):
            angle=base_ang+math.radians(15*(1-abs(index%4-2)))
            delay=index*.1/sim.DT
            step=math.floor(delay)
            mk_b(600*scale,vec=[math.cos(angle),math.sin(angle)],left=9.,spd=4130/300,
                 start_tick=tick+step,cg=6.75,
                 extra={"pam_hug":sidx==0,"pam_steal_ammo":steal,"extra_radius":50/300,
                        "hero_hyper_base":2/.30,"first_travel_scale":1-(delay-step)})
        return True

    # --- Tara: 3 piercing cards ---
    if hero == "tara":
        for pi in range(3):
            ang = base_ang + math.radians((pi-1)*12.5)
            mk_b(960*scale,vec=[math.cos(ang),math.sin(ang)],spd=3152/300,
                 pierce=True,cg=8.4,extra={"extra_radius":100/300,"tara_card":True})
        return True

    # --- El Primo: 4 sequential punches ---
    if hero=="elprimo":
        equipped=active_buffies(sim,u)
        fire=is_hyper and "hyper" in equipped
        reach=(10 if fire else 9)/3
        for i in range(4):
            mk_b(760*scale,left=reach,spd=3261/300,pierce=True,start_tick=tick+i*.15/sim.DT,cg=9.5,
                 extra={"reach":reach,"extra_radius":1. if fire else .5,"elprimo_punch":True,
                        "primo_muzzle":(-1 if i%2 else 1)*50/300,
                        "cordelius_token":sim.shadow_realm_token(u),
                        "elprimo_hyper_fire":fire,"primo_burn_damage":round(400*scale),
                        "elprimo_fuego_extend":sidx==0 and "star" in equipped})
        return True

    # Each punch covers the same fan and can hit each target once.
    if hero == "rosa":
        bonus = 300 if (sidx == 1 and u.get("rosa_shield_until", 0) > tick) else 0
        for punch in range(3):
            hit_group = []
            elapsed = punch * .250 / sim.DT
            whole = math.floor(elapsed)
            for ray in range(-2, 3):
                angle = base_ang + math.radians(ray * 16.25)
                mk_b((1000 + bonus) * scale, vec=[math.cos(angle), math.sin(angle)],
                     left=11 / 3, spd=5000 / 300, pierce=True, over_wall=False,
                     start_tick=tick + whole, cg=8.5,
                     extra={"reach":11 / 3, "extra_radius":.5, "hit_group":hit_group,
                            "rosa_punch":True, "first_travel_scale":1 - (elapsed - whole),
                            "cordelius_token":sim.shadow_realm_token(u)})
        u["next_fire"] = max(u["next_fire"], tick + math.ceil(.800 / sim.DT))
        return True

    # Buzz sweeps five piercing sound waves left to right, 150 ms apart.
    if hero == "buzz":
        step_ms = round(1000 * sim.DT)
        for wave in range(5):
            angle = base_ang + math.radians((wave - 2) * (74.25 / 4))
            delay, within_step = divmod(150 * wave, step_ms)
            mk_b(840 * scale, vec=[math.cos(angle), math.sin(angle)], left=8/3, spd=4000/300,
                 pierce=True, start_tick=tick+delay, cg=10.075,
                 extra={"reach":8/3,"buzz_whistle_pending":True,"extra_radius":250/300,
                        "first_travel_scale":1-within_step/step_ms,"hero_hyper_base":2.5/.30,
                        "cordelius_token":sim.shadow_realm_token(u)})
        u["next_fire"]=max(u["next_fire"],tick+math.ceil(.750/sim.DT))
        return True

    # --- Darryl: 2 shotgun volleys of 5 pellets ---
    if hero == "darryl":
        for wave in range(2):
            for pi in range(5):
                ang = base_ang + math.radians((pi-2)*10)
                elapsed=wave*.25/sim.DT
                offset=math.floor(elapsed+1e-9)
                mk_b(480*scale,vec=[math.cos(ang),math.sin(ang)],left=6.,spd=4000/300,
                     start_tick=tick+offset,cg=5.1,
                     extra={"darryl_barrel":wave,"first_travel_scale":1-(elapsed-offset)})
        u["next_fire"]=max(u["next_fire"],tick+math.ceil(.55/sim.DT))
        return True

    # --- Lou: 3 sequential snowcones ---
    if hero == "lou":
        buffies=active_buffies(sim,u)
        for bi in range(3):
            elapsed=bi*.1/sim.DT
            offset=math.floor(elapsed+1e-9)
            mk_b(880*scale,left=28/3,spd=4000/300,over_wall=False,cg=12.5,start_tick=tick+offset,
                 extra={"lou_cone":True,"cold_snap":sidx==0,"hypo":sidx==1,"extra_radius":.2,
                        "reach":28/3,"lou_first_step":1-(elapsed-offset),
                        "lou_cold_buddy":sidx==0 and "star" in buffies,
                        "lou_trail":bi==0 and is_hyper and "hyper" in buffies})
        u["next_fire"]=max(u["next_fire"],tick+math.ceil(.60/sim.DT))
        return True

    # --- Cordelius: 2 sequential mushrooms (Comboshrooms +20% on 2nd hit) ---
    if hero == "cordelius":
        mute = u.pop("cord_mute_shot", False)
        if mute:
            mk_b(1600*scale,spd=3800/300,cg=18.,extra={"mute_ticks":5,"extra_radius":200/300})
        else:
            for bi in range(2):
                mk_b(1600*scale,spd=3800/300,start_tick=tick+bi,cg=18.,
                     extra={"cord_combo":f"{uid}:{tick}" if sidx==0 else None,
                            "cord_combo_second":bi==1,"extra_radius":100/300})
        return True

    # --- Starr Nova: 2 bolts normal / sword slash while transformed ---
    if hero == "starrnova":
        if u.get("nova_form_until",0)>tick:
            sim.nova_sword(state,uid,u,direction,round(2200*scale),hits,tick)
        else:
            for index,offset in enumerate((-.333,.333)):
                pos=[u["pos"][0]-direction[1]*offset,u["pos"][1]+direction[0]*offset]
                if sim.wall_entry(state,u["pos"],pos)<=1.:
                    pos=u["pos"][:]
                mk_b(960*scale,left=17/3,spd=50.,pierce=True,
                     start_tick=tick+index*.25/sim.DT,cg=10.125,
                     extra={"pos":pos,"origin":pos[:],"extra_radius":.48,
                            "first_travel_scale":.25 if index else 1.,
                            "heal_ally":384 if sidx==1 else 0,"nova_starpower_heal":sidx==1,
                            "hit_group":[]})
        return True

    # --- Ruffs: 2 bouncing lasers ---
    if hero == "ruffs":
        for offset in (-.28,.28):
            muzzle=[u["pos"][0]-direction[1]*offset,u["pos"][1]+direction[0]*offset]
            if sim.wall_entry(state,u["pos"],muzzle)<=1:muzzle=u["pos"][:]
            mk_b(1200*scale,spd=3800/300,left=9.,bounces=3,cg=12.2,
                 extra={"pos":muzzle[:],"origin":muzzle[:],"reach":9.,"ruffs_laser":True,
                        "extra_radius":70/300,"hero_hyper_base":7.93/.35})
        return True

    if hero == "eve":
        sizes=(2,1,0) if sidx==0 else (0,1,2)
        for index,size in enumerate(sizes):
            delay=index*.15/sim.DT
            step=math.floor(delay)
            mk_b((800,1040,1280)[size]*scale,left=28/3,spd=3500/300,start_tick=tick+step,cg=12.,
                 extra={"extra_radius":(100+50*size)/300,"eve_big":size==2 and sidx==1,
                        "first_travel_scale":1-(delay-step)})
        return True

    # --- Finx: 3 bolts (center highest) ---
    if hero == "finx":
        frz = u.pop("finx_freeze_shot", False)
        for off, d0 in ((-0.18, 900), (0.0, 1800), (0.18, 900)):
            ang = base_ang + off
            mk_b(d0 * scale, vec=[math.cos(ang), math.sin(ang)], cg=11.25,
                 extra={"finx_attack": True, "finx_halt": sidx == 0,
                        "finx_primer": sidx == 1, "finx_freeze": frz})
        return True

    if hero=="penny":
        mk_b(1960*scale,spd=3400/300,cg=21.8,left=26/3,pierce=False,
             extra={"penny_pouch":True,"penny_coffers":sidx==0,"penny_coin_damage":round(1465*scale),
                    "reach":26/3,"extra_radius":.5})
        return True

    # --- Buster: wide fan beam (close-range scaled, pulls with Slo-Mo Replay) ---
    if hero == "buster":
        pull = u.pop("buster_pull", False)
        hg = []
        for offset in (-math.pi/8,0.,math.pi/8):
            ang = base_ang + offset
            mk_b(2760*scale, vec=[math.cos(ang), math.sin(ang)], left=16/3, pierce=True, cg=34.5,
                 extra={"buster_attack":True,"buster_pull_hit":pull,"hit_group":hg,
                        "reach":16/3,"extra_radius":250/300})
        return True

    if hero == "poco":
        wide = is_hyper and "hyper" in active_buffies(sim, u)
        mk_b(damage, pierce=True, cg=20.8, extra={"poco_wave":180 if wide else 65,
             "wave_heal":1200 if sidx==0 else 400,
             "poco_full_health_charge":sidx==0 and "star" in active_buffies(sim,u)})
        return True

    # --- Sandy: wide piercing gravel cone ---
    if hero == "sy":
        slp = u.pop("sandy_sleep_shot", False)
        if slp:
            u["gadget_cd"]=tick+u.pop("sandy_dream_cd",round(18/sim.DT))
        hg = []
        for index in range(3):
            angle=base_ang+math.radians((index-1)*18)
            mk_b(damage,vec=[math.cos(angle),math.sin(angle)],pierce=True,cg=16.875,
                 spd=3500/300,extra={"sandy_wave":True,"sandy_sleep":slp,"hit_group":hg,
                                      "extra_radius":2/3,"first_travel_scale":1.-index*.5})
        return True

    # --- Frank: wide frontal hammer cone ---
    if hero == "frank":
        hg = []
        for pi in range(4):
            ang=base_ang+math.radians((pi/3-.5)*58.5)
            mk_b(damage,vec=[math.cos(ang),math.sin(ang)],left=6.,spd=5000/300,pierce=True,cg=34.8,
                 extra={"hit_group":hg,"reach":6.,"extra_radius":.5,"hero_hyper_base":10.425/.30,
                        "frank_wave":True})
        return True

    if hero=="carl":
        token=f"{uid}:{tick}"
        heat=u.pop("carl_heat_ejector",False)
        hook = not is_grounded(u,tick) and u.pop("carl_flying_hook", False)
        u["carl_pickaxe"]=token
        if hook:
            u["carl_hook_active"]=token
        mk_b(damage,spd=(3312 if sidx==0 else 3000)/300,pierce=True,over_wall=hook,cg=19.475,
             extra={"carl_pickaxe":token,"carl_return":False,"carl_heat":heat,"carl_hook":hook,
                    "carl_last_owner":u["pos"][:],"extra_radius":250/300})
        return True
    if hero=="charlie":
        token=f"{uid}:{tick}"
        u["charlie_yoyo"]=token
        u["next_fire"]=tick+math.ceil(.5/sim.DT)
        mk_b(damage,left=9.,spd=14.,pierce=False,over_wall=False,cg=16.8,
             extra={"reach":9.,"charlie_yoyo":token,"returning":False,"extra_radius":.5})
        return True

    if hero == "spike":
        buffies=active_buffies(sim,u)
        mk_b(1080*scale,left=23/3,spd=2174/300,over_wall=False,cg=12.975,
             extra={"reach":23/3,"spike_burst":6,"curveball":sidx==1,"extra_radius":.5,
                    "spike_curve_buffie":sidx==1 and "star" in buffies,
                    "spike_double":is_hyper and "hyper" in buffies})
        return True

    # --- Gene: smoke ball splitting into 6-fan at max range ---
    if hero == "gene":
        mk_b(damage,left=17/3,spd=3200/300,cg=25,
             extra={"gene_split_damage":round(326*scale),"extra_radius":.5})
        return True

    # --- Grom: thrown bomb splitting in 4-way cross ---
    if hero == "grom":
        count=3 if u.pop("grom_radio",False) else 1
        for i in range(count):
            sim.throw_grom_bomb(u,uid,side,aim,bullets,tick+i,damage,False,is_hyper,sidx==1)
        return True

    if hero == "moe":
        if u.get("moe_driller_until",0)>tick:
            shot_range=(10 if u.get("moe_form_hyper") else 5)/3
            bonus=1.05 if u.get("moe_form_hyper") and not is_hyper else 1.
            mk_b(560*scale*bonus,left=shot_range,spd=3500/300,pierce=True,cg=5.6,
                 extra={"reach":shot_range,"extra_radius":200/300,"hero_hyper_base":1.675/.30,
                        "moe_drill_ray":True})
            return True
        lengths=(11/3,2.,4/3) if sidx==0 else (5.,8/3)
        mk_b(0,left=lengths[0],spd=2800/300,cg=0.,
             extra={"reach":lengths[0],"moe_rock":lengths[1:],"moe_shard_damage":round(1000*scale),
                    "moe_split_no":0,"extra_radius":150/300})
        return True

    if hero == "mrp":
        mk_b(damage,left=7.,spd=10.,cg=12.525,extra=mrp_suitcase(sim,u,tick,is_hyper))
        return True

    if hero == "dynamike":
        satchel=u.pop("dyna_satchel",False)
        origin=u["pos"]
        fdist=min(22/3,d)
        center=sim.advance(origin,aim,fdist)
        offset=min(fdist,1000/300)*math.tan(math.radians(15))
        for sign in (-1,1):
            landing=clamp_pos(sim,[center[0]-sign*direction[1]*offset,center[1]+sign*direction[0]*offset])
            bullets.append(dyna_packet(sim,uid,u,origin,landing,tick,round(damage*.5),"stick",satchel=satchel))
        return True

    if hero == "larrylawrie":
        if u.get("larry_swapped"):
            sim.fire_larrylawrie_shotgun(bullets,u["pos"],direction,uid,side,tick,
                                        round(400*scale),sim.in_realm(u,tick))
        else:
            sim.throw_larrylawrie_packet(bullets,u["pos"],aim,uid,side,tick,
                                         damage=round(1400*scale),realm=sim.in_realm(u,tick))
        return True

    if hero=="emz":
        sim.fire_emz_spray(bullets,uid,u,aim,tick,"basic",scale)
        return True

    # --- Squeak: sticky blomb attaching & exploding after delay ---
    if hero == "squeak":
        wu = u.pop("squeak_windup", False)
        res = u.pop("squeak_residue", False)
        r = (46 if wu else 23)/3
        dm = damage * (1.5 if wu else 1.0)
        mk_b(dm,left=min(r,d),spd=4000/300,cg=25.5,
             extra={"sticky":True,"chain_react":sidx==0,"residue":res,"extra_radius":50/300})
        bullets[-1]["reach"]=r
        return True

    # --- Maisie: accelerating pressure rocket ---
    if hero == "maisie":
        fin = u.pop("maisie_finish", False)
        mk_b(damage,left=26/3,spd=3200/300,cg=26.25,over_wall=False,pierce=False,
             extra={"maisie_rocket":True,"pinpoint":sidx==0,"finish_them":fin,"extra_radius":101/300})
        bullets[-1]["reach"]=26/3
        return True

    if hero == "meeple":
        if u.get("meeple_mansion"):
            before = sim.reload_ticks(hero, u.get("gears", ()), u, state, uid, tick)
            u.pop("meeple_mansion")
            after = sim.reload_ticks(hero, u.get("gears", ()), u, state, uid, tick)
            sim.rescale_reload(u, tick, after/before)
            sim.throw_meeple_lob(u, uid, aim, bullets, tick, "mansion", damage=1000)
        else:
            mk_b(2520 * scale,left=23/3,spd=10.,cg=22.05,extra={
                "meeple_steer":tick, "reach":23/3, "extra_radius":101/300,
                "pass_go":sidx==0, "cordelius_token":sim.shadow_realm_token(u)})
        return True

    if hero == "cosmo":
        mk_b(0,left=9.,spd=1600/300,pierce=True,over_wall=True,cg=0,
             extra={"cosmo_carrier":True,"flight_only":True})
        for bi in range(3):
            mk_b(2000*scale,left=9.,spd=4000/300,pierce=False,over_wall=False,cg=16.33,
                 extra={"cosmo_orb":True,"cosmo_axis":direction[:],"cosmo_phase":math.tau*bi/3.,
                        "cosmo_orbit_rate":1.25 if sidx==0 else 1.})
            bullets[-1]["reach"]=9.
        return True

    if hero=="rt":
        if u.get("split_origin") is not None:
            sim.rt_split_attack(state,uid,u,alive,hits,round(2480*scale),tick)
        else:
            mk_b(1400*scale,left=10.,spd=15.,cg=25.375,
                 extra={"rt_weapon":True,"rt_tag_ticks":round((8 if sidx==0 else 5)/sim.DT),
                        "hero_hyper_base":6.325/.25,"extra_radius":50/300})
        return True

    if hero == "sprout":
        large=sidx==0 and tick-u.get("sprout_og_tick",-100)>=round(5/sim.DT)
        if large:
            u["sprout_og_tick"]=tick
        end=clamp_pos(sim,sim.advance(u["pos"],aim,5.))
        mk_b(damage,spd=1700/300,left=10/3,over_wall=True,cg=24.2,
             extra={"sprout_land":end,"lands":tick+math.ceil(5/(1700/300)/sim.DT)-1,
                    "cast":tick,"blast_r":2.5 if large else 2.,"bounces":2})
        return True

    if hero == "belle":
        wb=1 if u.pop("belle_bounce",False) else 0
        mk_b(damage,spd=4000/300,bounces=wb,cg=21.84,
             extra={"belle_bounces":3,"belle_bounce_dmg":round(damage*.5),"belle_sp0":sidx==0,
                    "extra_radius":101/300,"belle_wall_bonus":10. if wb else 0.})
        return True

    if hero == "nani":
        convergence=min(26/3,d)
        total=convergence+3.
        for wing in (-1,0,1):
            mk_b(1600*scale,left=total,spd=4000/300,cg=20.,
                 extra={"reach":total,"nani_orb_axis":direction[:],"nani_orb_wing":wing,
                        "nani_convergence":convergence,"extra_radius":40/300})
        return True

    if hero == "fang":
        mk_b(2720 * scale, left=8/3, spd=3200/300, cg=25.5,
             extra={"fang_kick": True, "reach": 8/3, "extra_radius": 1.,
                    "cordelius_token": sim.shadow_realm_token(u)})
        return True

    # --- Piper: Ambush (+1260 in bush), Snappy Sniping (+0.4 ammo on hit), Homemade Recipe (homing 11.67) ---
    if hero == "piper":
        hr = u.pop("homemade_recipe", False)
        shot_range = 35/3 if hr else 10.
        if hr:
            u["gadget_cd"] = tick + round(18 * (.85 if has_gear(u,"gadget_cd") else 1.) / sim.DT)
        ambush = sidx==0 and sim.inside_cover(state,u["pos"])
        mk_b(damage*(1.35 if ambush else 1.),left=shot_range,spd=4000/300,cg=41.225,
             extra={"reach":shot_range,"extra_radius":101/300,"piper_falloff_floor":.25 if hr else .20,
                    "piper_steer":tick if hr else None,"snappy":sidx==1,
                    "cordelius_token":sim.shadow_realm_token(u)})
        return True

    if hero == "my":
        reach,speed=sim.mandy_attack_profile(u,tick)
        focused=sim.mandy_focus_fraction(u,tick)>=1.
        mk_b(damage,left=reach,spd=speed,cg=29.05,
             extra={"extra_radius":100/300,"hero_hyper_base":10.15/.35,
                    "mandy_focus_epoch":u.get("mandy_focus_epoch",0) if focused and sidx==0 else None})
        return True

    # --- Mortis: shovel dash (4.67 with Coiled Snake bar ready, else 2.67) ---
    if hero == "mortis":
        long=u.pop("mortis_long_ready",False)
        u["mortis_bar"]=0
        start=u["pos"][:]
        end,_,_=sim.sweep_displacement(state,start,direction,(14 if long else 8)/3)
        u["mortis_dash"]={"owner":uid,"end":end,"direction":direction,"long":long,
                          "hit":[],"damage":damage,"realm":sim.in_realm(u,tick)}
        if is_hyper and "hyper" in active_buffies(sim, u):
            bullets.append({"hero":"mortis","owner":uid,"side":side,"pos":start[:],"origin":start[:],
                            "vec":direction,"left":sim.distance(start,end),"reach":sim.distance(start,end),
                            "speed":3478/300,"damage":round(damage*.5),"start_tick":tick+round(1.8/sim.DT),
                            "mortis_phantom":True,"keep_pos":True,"pierce":True,"over_wall":False,"bounces":0,
                            "hit":[],"realm":sim.in_realm(u,tick),"extra_radius":280/300,
                            "charge_gain":0,"hyper":True,"is_super":True})
        sim.tick_mortis_dash(state,uid,u,alive,hits,tick)
        return True

    if hero=="mico":
        reach=16/3 if u.pop("mico_presto",False) else 4.
        gap=min(reach,d)
        end=clamp_pos(sim,sim.advance(u["pos"],aim,gap))
        while gap>0 and not sim.can_move(state,end,end,u):
            gap=max(0.,gap-.1)
            end=clamp_pos(sim,sim.advance(u["pos"],aim,gap))
        ticks=max(1,math.ceil(sim.distance(u["pos"],end)/(5200/300*sim.DT)))
        u["airborne"]={"hero":"mico","basic":True,"start":list(u["pos"]),"end":end,
                       "start_tick":tick,"until":tick+ticks,"damage":damage,"is_hc":is_hyper}
        return True

    # --- Bibi: delayed bat swing (knockback only when Home Run bar ready!) ---
    if hero == "bibi":
        charged=u.pop("homerun_ready",False)
        u["homerun_ticks"] = 0
        extra_damage=1.15 if charged and sidx==0 and "star" in active_buffies(sim, u) else 1.
        sim.swing_bibi_bat(state,uid,u,direction,alive,hits,tick,round(2800*scale*extra_damage),
                           charged,u.pop("bibi_vitamin_swing",False))
        return True

    if hero == "kenji":
        is_dash = sim.kenji_attacks_with_dash(u,tick)
        if is_dash:
            u["kenji_dash"] = {"direction": direction, "left": 8/3,
                               "damage": round(1500*scale), "hit": [],
                               "attack_tick":tick,"attack_distance":0.}
            sim.tick_kenji_dash(state, uid, u, alive, hits, tick)
        else:
            def inside_slash(point, padding):
                gap = sim.distance(u["pos"], point)
                forward = sum((q-p)*v for p,q,v in zip(u["pos"], point, direction))
                return (gap <= 11/3+padding and forward >= gap*math.cos(math.radians(67.5))
                        and sim.wall_entry(state,u["pos"],point)>1.)

            sim.kenji_contacts(state,uid,u,alive,hits,tick,inside_slash,round(2000*scale),28.75,7.175,[])
            u["kenji_step"] = 0
        return True

    if hero == "mina":
        step_i=sim.mina_combo_step(u,tick)
        u["mina_combo"]=(step_i+1)%3
        u["mina_combo_until"]=tick+1.35/sim.DT
        if step_i<2:
            reach,amount,charge,rad=((8.,1600,14.4,.5),(6.,2000,18.,2/3))[step_i]
            mk_b(amount*scale,left=reach,cg=charge,
                 extra={"reach":reach,"extra_radius":rad,"mina_combo_shot":step_i+1,
                        "hero_hyper_base":(4.3 if step_i==0 else 5.4)/.30})
            sim.mina_dash(state,u,tick)
        else:
            sim.mina_dash(state,u,tick)
            u["mina_wind"]={"due":tick+.5/sim.DT,"aim":u.get("mina_move_dir") or direction,
                            "damage":round(3600*scale),"heal":.50 if sidx==0 else 0.,
                            "side":side,"realm":sim.in_realm(u,tick),"hyper":is_hyper}
            u["next_fire"]=max(u["next_fire"],u["mina_wind"]["due"]+round(.4/sim.DT))
        return True

    if hero=="damian":
        charged=u.get("damian_combo",0)>=2
        if charged:
            u["damian_combo"]=0
            u["damian_speed_until"]=tick+math.ceil(1.5/sim.DT)
        mk_b((1760 if charged else 1600)*scale,left=8/3,spd=5000/300,pierce=True,cg=12. if charged else 10.5,
             extra={"reach":8/3,"extra_radius":1. if charged else .2,"damian_punch":True,
                    "damian_charged":charged,"damian_blast":round(800*scale),
                    "crowdkill":charged and sidx==0,"knockback":4. if charged else 0.,
                    "hero_hyper_base":(4.197 if charged else 3.675)/.35})
        return True

    if hero == "alli":
        enhanced = u.pop("alli_super_bonus", None)
        attack = {"damage":damage, "enhanced":bool(enhanced),
                  "max_health":enhanced=="hyper" or bool(enhanced and is_hyper),
                  "heal":1. if u.pop("alli_lifesteal", False) else .2 if is_hyper else 0.}
        enraged = sim.alli_enraged(u,tick)
        if sim.alli_leap_terrain(state,u):
            leap_range = (13 if enraged else 11)/3
            destination = clamp_pos(sim, sim.advance(u["pos"], aim, min(d,leap_range)))
            u["airborne"] = {"hero":hero, "start":u["pos"][:], "end":destination,
                             "start_tick":tick, "until":tick+math.ceil(.33/sim.DT), "alli_attack":attack}
        else:
            origin = u["pos"]
            end,_,_ = sim.sweep_displacement(state,origin,direction,(9 if enraged else 8)/3,ignore_water=True)
            u["pos"] = end
            u["vel"] = [round((q-p)/sim.DT,3) for p,q in zip(origin,end)]
            sim.alli_swipe(state,uid,u,alive,hits,tick,attack,origin,end)
        return True

    if hero == "bolt":
        u["bolt_vent_until"]=tick+round(.8/sim.DT)
        return True

    if hero == "gigi":
        u["gigi_spin_until"]=tick+2
        sim.gigi_area_hit(state,uid,u,alive,hits,tick,round(1200*scale),"gigi_spin")
        return True

    if hero == "shade":
        longarms=u.pop("shade_longarms",False)
        attack_range = 16/3 if longarms else 11/3
        realm = sim.in_realm(u, tick)
        buffies = active_buffies(sim, u)
        boosted_center = is_hyper and "hyper" in buffies
        center_damage = round(damage * (2.30 if boosted_center else 2.))
        # GhostDeadCenterBoost uses size 100, its Buffied version 200.
        # The simulation measures width as a half-angle within the outer cone.
        center_cos = math.cos(SHADE_CENTER_HALF_ANGLE * (2 if boosted_center else 1))

        def hug_damage(point, radius=0.):
            gap = sim.distance(u["pos"], point)
            if gap == 0. or gap > attack_range + radius:
                return 0, False
            dot = sum((point[i]-u["pos"][i])*direction[i] for i in range(2))/gap
            if dot < math.cos(math.radians(67.5)):
                return 0, False
            crit = dot >= center_cos
            return (center_damage if crit else damage), crit

        for eid, e in alive.items():
            if (sim.in_realm(e, tick) != realm or sim.is_untargetable(e, tick)
                    or sim.damage_immune(e, tick)):
                continue
            dealt, crit = hug_damage(e["pos"])
            if not dealt:
                continue
            if e.get("cocoon_hp"):
                if sim.charlie_cocoon_hit_side(eid, e, side):
                    hits.append((eid, dealt, uid, "charlie_shell", side))
                continue
            if sim.combat_side(eid, e) == side:
                continue
            record_hit(hits, eid, dealt, uid)
            sim.add_charge(u, 17.6, state, uid, tick, hyper_gain=6.8 / .32)
            if longarms and "gadget" in buffies:
                offset=[p-q for p,q in zip(e["pos"],u["pos"])]
                depth=sum(value*axis for value,axis in zip(offset,direction))
                toward=[depth*axis-value for value,axis in zip(offset,direction)]
                sim.knockback(state,e,toward,math.hypot(*toward),source_side=side)
            if crit and sidx == 0:
                old_expiry = u.get("shade_speed_until", 0)
                expiries = [end for end in u.get("shade_speed_stacks", (old_expiry,)) if end > tick]
                u["shade_speed_until"] = tick + round(2 / sim.DT)
                u["shade_speed_stacks"] = expiries + [u["shade_speed_until"]]
                if "star" in buffies:
                    remaining = max(0, u["gadget_cd"] - tick)
                    u["gadget_cd"] -= round(.15 * remaining)
        for pet in state.get("summons", ()):
            if pet.get("realm", False) == realm and pet["side"] != side and pet["hp"] > 0:
                dealt, _ = hug_damage(pet["pos"], .4)
                if dealt:
                    sim.damage_summon(pet, dealt, tick, state, uid)
        if not realm and state["mode"] == "heist":
            enemy_side = sim.other(side)
            dealt, _ = hug_damage(state["heist_state"]["safes"][enemy_side]["pos"], .85)
            if dealt:
                sim.damage_safe(state, enemy_side, dealt, tick)
        return True

    if hero == "trunk":
        sim.trunk_spin(state,uid,u,alive,hits,tick,scale)
        return True

    if hero == "lumi":
        end=clamp_pos(sim,sim.advance(u["pos"],aim,min(8.,d)))
        sim.launch_lumi_mace(uid,u,end,bullets,tick,round(1200*scale))
        return True

    if hero=="thunderfrogs":
        end=clamp_pos(sim,sim.advance(u["pos"],aim,min(reach,d)))
        sim.launch_frog(uid,u,end,bullets,tick,scale)
        return True

    # --- Melodie: hit spawns orbiting note (max 3) ---
    if hero == "melodie":
        mk_b(damage, cg=20.7, extra={"spawn_note": True, "ext_mix": (sidx == 1)})
        return True

    if hero == "gus":
        wide=is_hyper and "hyper" in active_buffies(sim, u)
        mk_b(damage,spd=4000/300,over_wall=wide,cg=23.345,
             extra={"gus_balloon":True,"extra_radius":(225 if wide else 150)/300,
                    "bonanza":sidx==0,"gus_homing":sidx==0 and "star" in active_buffies(sim, u)})
        return True

    if hero == "pierce":
        last = (u["ammo"] == 0)
        mk_b(2800*scale if last else damage,spd=4000/300,pierce=False,
             cg=24.375 if last else 15.425,
             extra={"drop_shell":True,"pierce_last_slow":last and sidx==0,
                    "extra_radius":(110 if last else 100)/300})
        return True

    # --- Sirius: dual shot (single + AoE) & collects shadows ---
    if hero == "sirius":
        gap=min(22/3,d)
        mk_b(1200*scale,left=gap,spd=2500/300,cg=25.05,over_wall=True,pierce=False,
             extra={"sirius_bomb":True,"flight_only":True,"reach":22/3})
        delay=.25/sim.DT
        offset=math.floor(delay)
        mk_b(1200*scale,left=22/3,spd=2500/300,cg=25.05,over_wall=False,pierce=False,
             start_tick=tick+offset,extra={"sirius_strike":2 if sidx==1 else 1,"reach":22/3,
                                          "extra_radius":70/300,"sirius_first_step":1-(delay-offset)})
        u["next_fire"]=max(u["next_fire"],tick+math.ceil(.55/sim.DT))
        return True

    if hero == "sam":
        has_k = u.get("sam_has_knuckles", True)
        reach=3.
        for punch in range(2):
            angle=base_ang+math.radians((25. if has_k else 12.5)*(2*punch-1))
            delay=punch*(.3 if has_k else .15)/sim.DT
            whole=math.floor(delay+1e-9)
            mk_b((1600 if has_k else 1000)*scale,vec=[math.cos(angle),math.sin(angle)],
                 spd=(5000 if has_k else 3261)/300,pierce=True,start_tick=tick+whole,
                 cg=20 if has_k else 12.5,
                 extra={"sam_punch_step":1.-(delay-whole),"extra_radius":.5})
        return True

    # --- Jae-yong: Work mode speed trail vs Party mode ally-healing piercing shot ---
    if hero == "jaeyong":
        form=u.get("jaeyong_mode","work")
        if tick<u.get("jaeyong_override_until",0):
            form=u["jaeyong_override"]
        power,gain={"work":(1500,.175),"party":(1700,.2),"weekend":(2100,.25),"slow":(1500,.175)}[form]
        mk_b(power*scale,left=25/3,spd=(3700 if form=="work" else 3500)/300,pierce=True,cg=gain,
             extra={"jaeyong_shot":True,"jaeyong_trail":form if form in ("work","slow") else None,
                    "next_paper":1.,"heal_ally":1500 if form=="party" else 0,
                    "extra_radius":225/300,"jaeyong_pierce_amp":sidx==1})
        return True

    # --- Wendy: damages enemy (builds shield) & shields allies along path ---
    if hero == "wendy":
        mk_b(damage,left=8.,spd=3500/300,cg=17,extra={"wendy_ally_shield":1520,"extra_radius":.67})
        return True

    # --- Rey & Ruby: authentic projectile hit on partner (Rey heals Ruby 1600; Ruby crosses 2 cards & heals Rey 400) ---
    if hero == "rey":
        mk_b(damage, cg=22, extra={"partner_heal": ("ruby", 1600), "en_passant": (sidx == 1)})
        return True
    if hero == "ruby":
        for hand in (-1.,1.):
            mk_b(damage*.5, pierce=True, cg=6, extra={"partner_heal":("rey",400), "ruby_pair":tick,
                 "ruby_sp1":sidx==1, "ruby_hand":hand, "ruby_axis":direction[:]})
        return True

    # --- Byron: projectile hits ally for HoT heal & enemy for DoT; Booster Shots 3 darts; Injection pierce ---
    if hero == "byron":
        boost = u.pop("byron_booster", False)
        inj = sidx == 1 and tick >= u.get("byron_injection_ready", 0)
        if inj:
            u["byron_injection_ready"] = tick+math.ceil(3.5/sim.DT)
        heal = base_dmg/3 * (1.20 if u.get("ruffs_buff") else 1.0)
        for offset in (-15, 0, 15) if boost else (0,):
            ang = base_ang + math.radians(offset)
            mk_b(damage * (0.80 if boost else 1.0), vec=[math.cos(ang), math.sin(ang)],
                 pierce=inj, cg=10.9 if boost else 11.3,
                 extra={"byron_heal_ally": round(heal * (0.60 if boost else 1.0)),
                        "byron_dart": True, "byron_hyper_gain": (3.25 if boost else 3.375)/.30,
                        "extra_radius": .5})
        return True

    if hero == "vince":
        mk_b(2200*scale,left=25/3,spd=4000/300,cg=26,over_wall=False,pierce=False,
             extra={"reach":25/3,"extra_radius":100/300,"vince_basic":True,
                    "cordelius_token":sim.shadow_realm_token(u)})
        return True

    if hero == "glowy":
        mk_b(560*scale,left=22/3,spd=5000/300,cg=0,over_wall=False,pierce=False,
             extra={"reach":22/3,"extra_radius":.5,"glowy_link":True,
                    "cordelius_token":sim.shadow_realm_token(u)})
        return True

    if hero == "draco":
        if u.get("draco_until",0)>tick:
            reach_value=9. if is_hyper else 17/3
            count=8 if is_hyper else 4
            spread=math.radians(45 if not is_hyper else 90)
            for index in range(count):
                angle=base_ang+spread*(index/(count-1)-.5)
                mk_b(161*scale,vec=[math.cos(angle),math.sin(angle)],left=reach_value,spd=3500/300,
                     pierce=False,cg=1.4,extra={"reach":reach_value,"extra_radius":250/300,"draco_flame":True})
            return True
        uppercut=u.pop("draco_uppercut",False)
        expose=sidx==0 and tick-u.get("draco_exp_tick",-100)>=round(5/sim.DT)
        if expose:
            u["draco_exp_tick"]=tick
        mk_b(1400*scale,left=4.,spd=3800/300,pierce=True,cg=17.5,
             extra={"reach":4.,"extra_radius":200/300,"draco_lance":True,
                    "draco_launch":uppercut,"expose":expose})
        return True

    if hero == "bonnie":
        if u.get("bonnie_form") == "human":
            for index in range(3):
                elapsed=index*.1/sim.DT
                frames=math.floor(elapsed+1e-9)
                angle=base_ang+math.radians((index-1)*20)
                mk_b(1160*scale,vec=[math.cos(angle),math.sin(angle)],left=5.,spd=10.,cg=11.6,
                     pierce=False,over_wall=False,start_tick=tick+frames,
                     extra={"reach":5.,"extra_radius":1/3,"bonnie_grenade":True,
                            "first_travel_scale":1-(elapsed-frames)})
            return True
        mk_b(2440*scale,left=9.,spd=3800/300,cg=18.3,pierce=False,over_wall=False,
             extra={"reach":9.,"extra_radius":.5,"bonnie_wisdom":sidx==1})
        return True

    if hero == "meg":
        buddy = is_hyper and "hyper" in active_buffies(sim, u)
        u["meg_facing"] = direction[:]
        human = not meg_is_mecha(u)
        reach = 9. if human else 22/3
        for wave in range((3 if buddy else 2) if human else 8):
            elapsed=wave*.1/sim.DT
            offset=math.floor(elapsed+1e-9)
            for gun in ((0,) if human else (-1,1)):
                angle=base_ang+math.radians(gun*4.5)
                mk_b((600 if human else 300)*scale,vec=[math.cos(angle),math.sin(angle)],left=reach,
                     spd=(2500/300 if buddy else 4000/300) if human else 4500/300,
                     start_tick=tick+offset,cg=13.5 if human else 2.703,
                     extra={"reach":reach,"extra_radius":.5 if human else 1/3,
                            "first_travel_scale":1-(elapsed-offset),"homing":human and buddy,
                            "meg_home_at":tick+offset+math.ceil(.25/sim.DT) if human and buddy else 0,
                            "meg_bolt_form":"human" if human else "mecha",
                            "meg_explosive":not human and buddy,"meg_form_epoch":u.get("meg_form_epoch",0)})
                if gun:
                    muzzle=bullets[-1]
                    muzzle["pos"]=[u["pos"][0]-gun*direction[1]/3,u["pos"][1]+gun*direction[0]/3]
                    muzzle["origin"]=muzzle["pos"][:]
        return True

    if hero == "kaze":
        if u.get("kaze_form","geisha")=="geisha":
            sim.start_kaze_dash(state,uid,u,direction,min(8/3,d),tick,
                                kind="strike",damage=round(1500*scale))
            if u.get("kaze_dash"):
                sim.tick_kaze_dash(state,uid,u,alive,hits,tick)
        else:
            for bi in range(2):
                mk_b(1500*scale,left=20/3,spd=3500/300,over_wall=False,
                     start_tick=tick+bi*.15/sim.DT,cg=21.55,
                     extra={"reach":20/3,"extra_radius":100/300,"kaze_shuriken":True,
                            "kaze_shuriken_queued":bi>0,
                            "hero_hyper_base":6.45/.3,"cordelius_token":sim.shadow_realm_token(u)})
        return True

    if hero == "kit":
        att = u.get("kit_attached")
        if att and att["until"]>tick:
            speed=1900/300
            fuse=1.35 if att["is_hc"] else 1.1
            reach=10. if att["is_hc"] else 22/3
            mk_b(3200*scale,left=min(reach,d,fuse*speed),spd=speed,over_wall=True,aoe_r=1.5,cg=32,
                 extra={"kit_yarn_at":tick+math.ceil(fuse/sim.DT)-1,"flight_only":True})
        else:
            def in_claw(point):
                gap=sim.distance(u["pos"],point)
                return (gap<=11/3 and
                        sum((point[i]-u["pos"][i])*direction[i] for i in range(2))>=gap*math.cos(math.radians(33.75))
                        and sim.line_of_fire(state,u["pos"],point))

            realm=sim.in_realm(u,tick)
            for eid,enemy in alive.items():
                if (sim.in_realm(enemy,tick)!=realm or sim.is_untargetable(enemy,tick) or not in_claw(enemy["pos"])
                        or sim.record_shell_hit(hits,eid,enemy,side,damage,uid)):
                    continue
                if sim.combat_side(eid,enemy)!=side and not sim.damage_immune(enemy,tick):
                    record_hit(hits,eid,damage,uid)
                    sim.add_charge(u,20,state,uid,tick)
            for summon in state["summons"]:
                if (summon["side"]!=side and summon["hp"]>0 and bool(summon.get("realm"))==realm
                        and in_claw(summon["pos"])):
                    sim.damage_summon(summon,damage,tick,state,uid)
            if not realm and state["mode"]=="heist":
                defender=sim.other(side)
                if in_claw(state["heist_state"]["safes"][defender]["pos"]):
                    sim.damage_safe(state,defender,damage,tick)
        return True

    if hero == "doug":
        gadget=u.pop("doug_gadget",None)
        centers=[(uid,u,gadget)]
        for oid,ally in alive.items():
            mark=ally.get("marks",{}).get("doug",{})
            if (oid!=uid and mark.get("by")==uid and mark.get("hc") and tick<mark["until"]
                    and sim.combat_side(oid,ally)==side and not sim.is_untargetable(ally,tick)
                    and not ally.get("cocoon_hp") and sim.in_realm(ally,tick)==sim.in_realm(u,tick)):
                centers.append((oid,ally,None if gadget=="heal2" else gadget))
        def heal_ally(target,amount):
            restored=apply_heal(sim,None,target,amount,tick)
            sim.add_charge(u,restored*12.6/1200,state,uid,tick)
        for host_id,host,boost in centers:
            if sidx==1:
                heal_ally(host,480)
            amount=damage*(2 if boost=="dmg2" else 1)
            for oid,target in alive.items():
                if (sim.in_realm(target,tick)!=sim.in_realm(host,tick) or sim.is_untargetable(target,tick)
                        or sim.distance(host["pos"],target["pos"])>10/3):
                    continue
                if sim.record_shell_hit(hits,oid,target,side,0 if boost=="heal2" else amount,uid):
                    continue
                if sim.combat_side(oid,target)==side:
                    if oid!=host_id and boost!="dmg2":
                        heal_ally(target,2400 if boost=="heal2" else 1200)
                elif boost!="heal2" and not sim.damage_immune(target,tick):
                    record_hit(hits,oid,amount,uid)
                    sim.add_charge(u,42 if boost=="dmg2" else 21,state,uid,tick)
            if boost!="heal2":
                _hit_non_heroes(sim,state,side,host["pos"],10/3,amount,tick,uid,realm=sim.in_realm(host,tick))
        return True

    # --- Hank: max range 3.33, Water Balloons slow ---
    if hero == "hank":
        sl = 15 if u.pop("hank_slow_shot", False) else 0
        radius=.5+(8/3-.5)*charge_frac
        center=[u["pos"][i]+direction[i]*(reach-radius) for i in range(2)]
        realm=sim.in_realm(u,tick)
        for eid,enemy in alive.items():
            if (sim.in_realm(enemy,tick)!=realm or sim.is_untargetable(enemy,tick)
                    or sim.distance(center,enemy["pos"])>radius
                    or sim.record_shell_hit(hits,eid,enemy,side,damage,uid)):
                continue
            if sim.combat_side(eid,enemy)!=side and not sim.damage_immune(enemy,tick):
                record_hit(hits,eid,round(damage),uid)
                if sl and enemy.get("cc_immune_until",0)<=tick and not sim.in_poco_cleanse(state,eid,enemy,tick):
                    enemy["hank_water_slow_until"]=tick+sl
                sim.add_charge(u,6.55+(26.25-6.55)*charge_frac,state,uid,tick,
                               hyper_gain=(2.6+(10.5-2.6)*charge_frac)/.40)
        _hit_non_heroes(sim,state,side,center,radius,damage,tick,uid,realm=realm)
        return True

    # Two 100 ms firing slots fit in each 200 ms simulation tick.
    if hero == "amber":
        flame_dmg = round(360 * scale)
        slots=(0.,) if charge_frac<1. else (-7.5,7.5)
        for slot,offset in enumerate(slots):
            angle=base_ang+math.radians(offset)
            mk_b(flame_dmg,vec=[math.cos(angle),math.sin(angle)],spd=3500/300,
                 pierce=True,over_wall=False,cg=4.25,
                 extra={"ignite_oil":True,"extra_radius":200/300,"first_travel_scale":1.-slot*.5,
                        "amber_flame_burn":is_hyper and "hyper" in active_buffies(sim, u)})
        return True

    # --- Angelo: arrow empowered by swamp poison + Master Fletcher pierce ---
    if hero == "angelo":
        pr = u.pop("angelo_pierce", False)
        in_swamp = any(z["kind"] == "angelo_swamp" and z.get("owner") == uid
                       and z["until"]>tick and z.get("realm",False)==sim.in_realm(u,tick)
                       and sim.distance(u["pos"], z["pos"]) <= z["r"] for z in state.get("zones", ()))
        mk_b(damage,spd=4000/300,pierce=pr,over_wall=pr,cg=3.5+31.5*charge_frac,
             extra={"extra_radius":100/300,"angelo_poison":round(damage/8) if in_swamp else 0,
                    "angelo_fletcher":pr})
        return True

    # The lantern applies poison only at the landing point. Spellbound converts it to one hit.
    if hero == "willow":
        spellbound = u.pop("willow_spellbound", False)
        mk_b(damage + 600 if spellbound else round(damage/3),
             left=min(reach, d), over_wall=True, aoe_r=2., cg=31.875 if spellbound else 8.5,
             extra={"flight_only": True, "willow_lantern": True, "willow_love": sidx == 0,
                    "willow_spellbound": spellbound})
        return True

    if hero == "barley":
        if sidx == 0:
            apply_heal(sim, u, u, 540, tick)
        per_tick = round((1600 + (200 if sidx == 1 else 0)) * scale)
        end = clamp_pos(sim,sim.advance(u["pos"],aim,22/3))
        barley_lob(sim,bullets,u,uid,end,tick,1750/300,per_tick,"barley_attack",sim.combat_side(uid,u))
        return True

    if hero=="berry":
        berry_lob(sim,bullets,u,uid,aim,tick,round(1320*scale),is_hyper)
        return True

    if hero=="nita":
        enhanced = is_hyper and "hyper" in active_buffies(sim, u)
        radius = (300 if enhanced else 250)/300
        mk_b(damage,left=20/3 if enhanced else 6.,spd=(3718 if enhanced else 2718)/300,
             pierce=True,cg=20.9,
             extra={"reach":20/3 if enhanced else 6., "extra_radius":radius,
                    "nita_wave":True, "nita_growing":enhanced})
        return True

    if hero == "nori":
        if charge_frac*2.5 >= .2-1e-9:
            hook_range=(8+16*charge_frac)/3
            mk_b(1440*scale,left=hook_range,spd=4000/300,pierce=False,over_wall=charge_frac>=1.,
                 cg=100/6,extra={"nori_hook":True,"extra_radius":130/300})
        else:
            sim.nori_slash(state,uid,u,direction,alive,hits,tick,round(2000*scale))
        return True

    # --- Gray: Walking Cane / Grand Piano ---
    if hero == "gray":
        cane = u.pop("gray_cane", False)
        piano = u.pop("gray_piano", False)
        mk_b(2560*scale,spd=(3200 if cane else 3804)/300,left=9.,over_wall=cane,pierce=False,cg=32.,
             extra={"gray_cane":cane,"grand_piano":piano,"reach":9.,"extra_radius":(200 if cane else 50)/300})
        return True

    # The parent lob separates in the air; only the individual landed mines deal damage.
    if hero == "tick":
        count = 6 if u.pop("tick_mine_mania",False) else 3
        target = clamp_pos(sim,sim.advance(u["pos"],aim,26/3))
        mk_b(1360*scale,left=sim.distance(u["pos"],target),spd=1.5,over_wall=True,cg=18.7,
             extra={"tick_cluster":count,"tick_target":target,"tick_cast":tick,
                    "tick_split":tick+math.ceil(.9/sim.DT),"flight_only":True})
        return True

    if hero == "janet":
        reach=(12+13*charge_frac)/3
        half_angle=math.radians((80-65*charge_frac)/2)
        hit_group=[]
        for index in range(4):
            angle=base_ang+half_angle*(2*index/3-1)
            mk_b(damage,vec=[math.cos(angle),math.sin(angle)],pierce=True,cg=21,
                 extra={"janet_note":True,"hit_group":hit_group,"extra_radius":100/300})
        if not is_grounded(u,tick) and u.pop("janet_backstage",False):
            length=1.+2.*charge_frac
            end=clamp_pos(sim,[p-v*length for p,v in zip(u["pos"],direction)])
            u["pos"]=sim.nearest_walkable_pos(state,end)
        return True

    if hero=="ziggy":
        sim.queue_ziggy_lightning(state,uid,u,aim,tick,damage)
        return True

    if hero == "ollie":
        hypnotize = u.pop("ollie_hypno", False)
        group = []
        for offset in (-6.75, 6.75):
            angle = base_ang + math.radians(offset)
            mk_b(damage, vec=[math.cos(angle), math.sin(angle)], left=19/3, pierce=True, cg=16.875,
                 extra={"ollie_wave":f"{uid}:{tick}", "hit_group":group, "extra_radius":100/300,
                        "hero_hyper_base":4.2/.25, "ollie_taunt":hypnotize})
        return True

    # --- Surge: To the Max! bounces off walls + Stage 3 independent split projectiles ---
    if hero == "surge":
        buffies=active_buffies(sim,u)
        parts={"surge_split":6 if u.get("surge_stage",0)>=3 else 2,
               "surge_wall_split":sidx==0 and "star" in buffies}
        mk_b(damage,bounces=int(sidx==0),cg=35.4,extra=parts)
        if is_hyper and "hyper" in buffies:
            mk_b(damage*.5,bounces=int(sidx==0),cg=17.7,start_tick=tick+1,extra=parts)
        return True

    if hero=="pearl":
        u["pearl_burst"]={"start":tick,"index":0,"angle":base_ang,"scale":scale,"hyper":is_hyper,
                          "owner":uid,"controller":(u.get("controlled_by") or {}).get("by"),
                          "burn":u.pop("pearl_overcooked",False),"love":u.pop("pearl_love",False)}
        emit_pearl_burst(sim,uid,u,bullets,tick)
        return True

    if hero == "lily":
        bonus=round(1060*scale) if u.pop("lily_spiky",False) else 0
        mk_b(damage+bonus,left=2.,spd=3500/300,pierce=True,cg=26.5,
             extra={"lily_stab":True,"extra_radius":1.})
        return True

    if hero == "juju":
        all_elements = u.pop("juju_all_elements", False)
        grass = sim.inside_cover(state, u["pos"])
        water = not grass and in_water(state, u["pos"])
        earth = all_elements or not (grass or water)
        reach = 9. if grass or all_elements else 19/3
        mk_b(damage * (1.25 if earth else 1.), left=min(reach, d), over_wall=True,
             aoe_r=2., cg=18.75 if earth else 15.,
             extra={"flight_only": True, "juju_attack": True,
                    "super_slow": round(3 / sim.DT) if water or all_elements else 0})
        return True

    if hero == "ash":
        stage=ash_rage_stage(u)
        mult=1.+.5*stage
        mk_b(1600*scale*mult,left=14/3,spd=5000/300,pierce=True,cg=14.28*mult,
             extra={"ash_rage":17.4,"ash_first_bash":sidx==0 and full_ammo_shot,"extra_radius":250/300})
        return True

    return False


def fire_brock_rain(sim, state, uid, u, bullets, tick):
    rain=u["rocket_rain"]
    elapsed_ms=round((tick-rain["start"])*sim.DT*1000)
    hyper=rain["hyper"]
    width=7 if hyper else 1
    while rain["sent"]<rain["count"] and (rain["sent"]//width)*rain["interval_ms"]<=elapsed_ms:
        index=rain["sent"]
        if hyper:
            center=rain["aim"]
            spoke=index%7
            angle=math.tau*(spoke-1)/6+(index//7)*.25
            spread=1.6 if spoke else 0.
        else:
            center=[a+b-c for a,b,c in zip(rain["aim"],u["pos"],rain["origin"])]
            angle=index*math.pi*(3-math.sqrt(5))
            spread=2.3*math.sqrt((index%9)/8)
        point=clamp_pos(sim,[center[0]+spread*math.cos(angle),center[1]+spread*math.sin(angle)])
        distance=sim.distance(u["pos"],point)
        vec=[(b-a)/max(.001,distance) for a,b in zip(u["pos"],point)]
        damage=(800 if hyper else 2080)*rain.get("gear_mult",1.)
        if u.get("hyper_until",0)>tick:
            damage*=1+sim.hero_hc("brock")["damage"]/100
        bullets.append({"pos":list(u["pos"]),"origin":list(u["pos"]),"vec":vec,
                        "speed":distance,"left":distance,"reach":distance,"damage":round(damage),
                        "side":uid[0],"owner":uid,"hero":"brock","is_super":True,"hyper":hyper,
                        "over_wall":True,"flight_only":True,"pierce":False,"bounces":0,"hit":[],
                        "rain_impact":point,"rain_lands":tick+round(1/sim.DT),"start_tick":tick})
        rain["sent"]+=1
    if elapsed_ms>=rain["duration_ms"] and rain["sent"]==rain["count"]:
        u.pop("rocket_rain")


def chester_poison_bullets(bullets, center, uid, side, realm, cast, angle, hyper, *, damage_mult=1.):
    offsets=tuple(i*45. for i in range(8)) if hyper else (-22.5,-11.25,0.,11.25,22.5)
    reach=(14 if hyper else 17)/3
    group=[]
    for offset in offsets:
        heading=angle+math.radians(offset)
        bullets.append({"pos":list(center),"origin":list(center),"vec":[math.cos(heading),math.sin(heading)],
                        "left":reach,"reach":reach,"speed":6. if hyper else 2000/300,
                        "damage":round((609 if hyper else 580)*damage_mult),
                        "side":side,"owner":uid,"hero":"chester","over_wall":False,"pierce":True,"hit":[],
                        "is_super":True,"hyper":hyper,"realm":realm,"hit_group":group,
                        "chester_cloud":cast,"chester_super_hit":True,
                        "charge_gain":13.25 if hyper else 11.6})


def spike_lob(sim,state,bullets,unit,owner,aim,tick,reach,speed,damage,kind,**metadata):
    origin=unit["pos"][:]
    distance=min(reach,sim.distance(origin,aim))
    end=clamp_pos(sim,sim.advance(origin,aim,distance))
    if kind=="spike_plant":
        while distance>0 and not sim.can_move(state,end,end):
            distance=max(0.,distance-.1)
            end=clamp_pos(sim,sim.advance(origin,aim,distance))
    gap=sim.distance(origin,end)
    vec=[(p-q)/gap for p,q in zip(end,origin)] if gap else [0.,0.]
    bullets.append({"pos":origin[:],"origin":origin,"vec":vec,"left":gap,"reach":reach,"speed":speed,
                    "owner":owner,"side":sim.combat_side(owner,unit),"hero":"spike","damage":damage,
                    "realm":sim.in_realm(unit,tick),"spike_land":end,"spike_kind":kind,
                    "hit":[],"is_super":kind=="spike_ult","over_wall":True,"flight_only":True,**metadata})


def berry_lob(sim,bullets,unit,owner,aim,tick,damage,hyper,*,secret=False):
    origin = unit["pos"][:]
    end = clamp_pos(sim,sim.advance(origin,aim,19/3))
    gap = sim.distance(origin,end)
    vec = [(p-q)/gap for p,q in zip(end,origin)] if gap else [0.,0.]
    bullets.append({"pos":origin[:],"origin":origin,"vec":vec,"left":gap,"reach":19/3,"speed":22/3,
                    "owner":owner,"side":sim.combat_side(owner,unit),"hero":"berry","damage":damage,
                    "over_wall":True,"flight_only":True,"is_super":False,"hyper":hyper,"hit":[],
                    "realm":sim.in_realm(unit,tick),"berry_land":end,"berry_secret":secret,
                    "berry_secret_bounce":secret and "gadget" in active_buffies(sim,unit),
                    "berry_hyper_split":not secret and hyper and "hyper" in active_buffies(sim,unit),
                    "berry_sticky_speed":not secret and sp_idx(unit)==1 and "star" in active_buffies(sim,unit),
                    "berry_slow":not secret and sp_idx(unit)==1})


def barley_lob(sim, bullets, unit, owner, end, tick, speed, damage, kind, side):
    origin = unit["pos"][:]
    gap = sim.distance(origin,end)
    vec = [(p-q)/gap for p,q in zip(end,origin)] if gap else [0.,0.]
    bullets.append({"pos":origin[:],"origin":origin,"vec":vec,"left":gap,"reach":gap,"speed":speed,
                    "owner":owner,"side":side,"hero":"barley","damage":damage,"hit":[],
                    "over_wall":True,"flight_only":True,"is_super":kind in ("barley_super","barley_hyper"),
                    "hyper":kind=="barley_hyper","realm":sim.in_realm(unit,tick),
                    "barley_land":list(end),"barley_kind":kind,"start_tick":tick})


def cast_barley_super(sim, uid, unit, aim, bullets, tick):
    origin = unit["pos"]
    heading = math.atan2(aim[1]-origin[1],aim[0]-origin[0])
    center = sim.advance(origin,aim,28/3)
    hyper = unit.get("hyper_until",0)>tick
    radius = 1.5 if hyper else 2.5
    # Approximate the spread shift by one frame of radial motion.
    vx,vy=unit.get("vel",(0.,0.))
    forward=vx*math.cos(heading)+vy*math.sin(heading)
    radius-=max(-.6,min(.6,forward*sim.DT))
    offsets = [(radius,index*math.tau/3) for index in range(3)] if hyper else [
        (0.,0.), *[(radius,(index+.5)*math.tau/4) for index in range(4)]]
    for index,(length,angle) in enumerate(offsets):
        end = clamp_pos(sim,[center[0]+length*math.cos(heading+angle),center[1]+length*math.sin(heading+angle)])
        barley_lob(sim,bullets,unit,uid,end,tick+index,2300/300 if hyper else 1700/300,
                   1680 if hyper else 1600,"barley_hyper" if hyper else "barley_super",sim.combat_side(uid,unit))


def execute_super(sim, state, uid, u, aim, alive, hits, bullets, tick):
    if u["hero"]=="sirius":
        sim.use_sirius_super(state,uid,u,aim,bullets,tick)
        return True
    """Authentic per-hero Super & Hypercharge Super execution for all 111 heroes.
    Returns True if handled, False to fall back to sim2d.py's existing specialized handlers.
    """
    hero = u["hero"]
    if hero=="sam":
        sim.cast_sam_super(state,uid,u,aim,bullets,tick)
        return True
    if hero=="darryl":
        sim.start_darryl_rush(state,uid,u,aim,tick)
        return True
    if hero=="bull":
        sim.start_bull_rush(state,uid,u,aim or u["pos"],tick,u.get("hyper_until",0)>tick)
        return True
    sidx = sp_idx(u)
    side = uid[0]
    is_hc = u.get("hyper_until", 0) > tick
    max_hp, _, reach, damage, speed, _ = sim.roster_stats(hero)
    max_hp = unit_max_hp(sim, u)
    aim = aim or u["pos"]
    d = max(0.03, sim.distance(u["pos"], aim))
    direction = [(aim[i] - u["pos"][i]) / d for i in range(2)]
    base_ang = math.atan2(direction[1], direction[0])

    # Melodie consumes the ordinary meter together with her remaining dashes.
    if hero!="melodie":
        u["super"] = 0

    if hero=="edgar":
        sim.cast_super(state,uid,u,aim,alive,hits,bullets,tick)
        return True

    if hero=="colt":
        scale=unit_outgoing_damage_mult(sim,state,uid,u,tick)
        if is_hc:
            scale*=1.05
        # Bullet Storm cuts off the outstanding ordinary burst. Launched rounds keep flying.
        u["colt_volley_id"]=u.get("colt_volley_id",0)+1
        u["colt_super_active_until"]=tick+1.25/sim.DT
        u["weapon_reload_pause_until"]=u["colt_super_active_until"]
        wall_radius=101/300
        muzzle_offset=(110 if is_hc else 50)/300
        colt_volley(sim,state,uid,u,bullets,direction,tick,12,.1,640*scale,11.,4891/300,101/300,
                    6.95,"super",wall_radius=wall_radius,muzzle_offset=muzzle_offset)
        u["next_fire"]=max(u["next_fire"],tick+math.ceil(1.30/sim.DT))
        return True

    # --- Shelly: 9-pellet Super, with a wider 12-pellet Hypercharge pattern. ---
    if hero == "shelly":
        r = 23/3
        count = 12 if is_hc else 9
        spread = math.radians(59.85 if is_hc else 45)
        burn = sidx == 0 and "star" in active_buffies(sim,u)
        pellet_damage=round((756 if is_hc else 720)*sim.damage_gear_mult(u))
        for pi in range(count):
            ang = base_ang + (pi / (count - 1) - .5) * spread
            b = {"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                 "left": r, "reach": r, "speed": 4130/300, "damage": pellet_damage,"extra_radius":50/300,
                 "side": side, "owner": uid, "hero": "shelly", "over_wall": False,
                 "pierce": True, "break_wall": True, "bounces": 0, "hit": [],
                 "is_super": True, "hyper": is_hc,"shelly_cast":tick,"shelly_push":direction,
                 "shelly_shell_shock": sidx == 0, "charge_gain": 4.8, "hero_hyper_base": 1.425/.30}
            if burn and pi in (0,(count-1)//2,count-1):
                b["shelly_burn_endpoint"]=True
            bullets.append(b)
        return True

    if hero == "brock":
        more=sidx==0
        count=(35 if more else 28) if is_hc else (13 if more else 9)
        u["rocket_rain"]={"origin":list(u["pos"]),"aim":sim.advance(u["pos"],aim,25/3),
                          "start":tick,"count":count,"sent":0,"hyper":is_hc,"gear_mult":sim.damage_gear_mult(u),
                          "interval_ms":450 if is_hc else (150 if more else 200),
                          "duration_ms":2050 if more else 1850}
        fire_brock_rain(sim,state,uid,u,bullets,tick)
        return True

    if hero == "piper":
        sim.cast_super(state,uid,u,aim,alive,hits,bullets,tick)
        return True

    if hero=="emz":
        sim.cast_emz_aura(state,uid,u,alive,bullets,tick)
        return True

    # --- Griff: 5 banknotes fanning out & returning (HC Tax Rebate multiplies & pierces walls) ---
    if hero == "griff":
        power=1440*sim.damage_gear_mult(u)*unit_outgoing_damage_mult(sim,state,uid,u,tick)
        if is_hc:
            power*=1+sim.hero_hc(hero)["damage"]/100
        for index in range(5):
            angle=base_ang+math.radians((index-2)*67.5/4)
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":[math.cos(angle),math.sin(angle)],
                            "left":9.,"reach":9.,"speed":15. if is_hc else 3200/300,"damage":round(power),
                            "side":side,"owner":uid,"hero":hero,"over_wall":is_hc,"pierce":True,"bounces":0,
                            "hit":[],"is_super":True,"hyper":is_hc,"boomerang":True,"returning":False,
                            "griff_note":True,"griff_heals":sidx==1 and "star" in active_buffies(sim,u),
                            "extra_radius":.5,"realm":sim.in_realm(u,tick)})
        return True

    if hero == "rico":
        damage=round(720*sim.damage_gear_mult(u)*(1.05 if is_hc else 1.))
        for index in range(12):
            angle=base_ang+((index%5)-2)*math.radians(9)/4
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":[math.cos(angle),math.sin(angle)],
                            "left":40/3,"reach":40/3,"speed":4891/300,"damage":damage,
                            "side":side,"owner":uid,"hero":"rico","over_wall":False,"pierce":True,
                            "bounces":8 if is_hc else 6,"hit":[],"is_super":True,"hyper":is_hc,
                            "start_tick":tick+index//2,"first_travel_scale":1.-.5*(index%2),
                            "super_bouncy":sidx==0,"rico_carom":(1800 if is_hc else 500)/300,
                            "rico_vending_contact":True,"extra_radius":101/300,"charge_gain":9.45,
                            "rico_bouncy_charge":sidx==0 and "star" in active_buffies(sim,u)})
        return True

    # --- Bibi: bouncing piercing bubble (HC Out of Bounds splits on hit) ---
    if hero == "bibi":
        bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                        "left":40.,"reach":40.,"speed":10.,"damage":1890 if is_hc else 1800,"side":side,
                        "owner":uid,"hero":"bibi","over_wall":False,"pierce":not is_hc,"bounces":80,
                        "hit":[],"is_super":True,"hyper":is_hc,"bibi_hc_split":is_hc,
                        "bibi_hit_after":{},"extra_radius":250/300,"charge_gain":25.2,
                        "bibi_bubble_shield":sidx==1 and "star" in active_buffies(sim, u)})
        return True

    # --- Bo: 3 delayed mines (5 with HC Catch a Bear; Snare a Bear stuns 2s) ---
    if hero == "bo":
        impact = sim.bo_mine_center(state,u["pos"],aim,side)
        n = 5 if is_hc else 3
        state["zones"] = [z for z in state["zones"] if not
                          (z["kind"]=="bo_mine" and z.get("owner")==uid and z.get("hyper_mine",False)==is_hc)]
        for mi in range(n):
            ang = mi * (2 * math.pi / n)
            pt = clamp_pos(sim, [impact[0]+(1 if side=="A" else -1)*math.cos(ang)*1.1,
                                 impact[1]+math.sin(ang)*1.1])
            launch_speed = (2391/300) * (2 if sidx==1 and "star" in active_buffies(sim, u) else 1)
            flight = math.ceil(sim.distance(u["pos"], impact) / launch_speed / sim.DT)
            sim.add_zone(state, pt, 1., side, "bo_mine", 999999, 3024 if is_hc else 2880, uid)
            state["zones"][-1].update(snare=sidx == 1, hyper_mine=is_hc, land_at=tick+flight,
                                      ready=tick+flight+math.ceil(.8/sim.DT))
        return True

    # --- Mortis: piercing bat swarm (HC Blood Boomerang returns for double dmg & heal) ---
    if hero == "mortis":
        bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                        "left":10.,"reach":10.,"speed":3500/300 if is_hc else 10.,
                        "damage":1890 if is_hc else 1800,"side":side,
                        "owner": uid, "hero": "mortis", "over_wall": True, "pierce": True, "bounces": 0,
                        "hit":[],"is_super":True,"hyper":is_hc,"mortis_bats":True,"extra_radius":400/300,
                        "boomerang":is_hc,"returning":False,"realm":sim.in_realm(u,tick)})
        return True

    if hero == "my":
        fast=sidx==1 and "star" in active_buffies(sim, u) and sim.mandy_focus_fraction(u,tick)>=1.
        windup=.75*(MANDY_FOCUSED_SUPER_CAST_FACTOR if fast else 1.)
        u["mandy_super_cast"]={"at":tick+math.ceil(windup/sim.DT),
                               "origin":u["pos"][:],"angle":base_ang,"hyper":is_hc,
                               "extra_radius":1. if sidx==1 else 5/6,
                               "damage":round((5250 if is_hc else 5000)*sim.damage_gear_mult(u))}
        return True

    if hero == "chester":
        roll=u.get("chester_super_roll",0)+1
        u["chester_super_roll"]=roll
        kind=u.get("chester_super",sim.seed_for(state["seed"],f"{uid}:chester-super",0)%5)
        next_kind=sim.seed_for(state["seed"],f"{uid}:chester-super",roll)%4
        u["chester_super"]=next_kind+int(next_kind>=kind)
        if sidx==1 and "star" in active_buffies(sim,u):
            u["chester_stage"]=4
        realm=sim.in_realm(u,tick)
        cast=f"{uid}:{roll}"
        candy_damage=1.20 if u.get("candy_buff")=="damage" and u.get("candy_until",0)>tick else 1.
        if kind==0 or is_hc:
            reach=19/3
            end=clamp_pos(sim,sim.advance(u["pos"],aim,min(d,reach)))
            flight=math.ceil(reach/(800/300)/sim.DT)
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":sim.distance(u["pos"],end),
                            "reach":reach,"speed":800/300,"damage":round(3200*(1.05 if is_hc else 1.)*candy_damage),
                            "side":side,"owner":uid,"hero":hero,"over_wall":True,"is_super":True,
                            "hyper":is_hc,"realm":realm,"chester_bomb":end,"chester_bomb_cast":cast,
                            "chester_bomb_start":tick,"chester_bomb_lands":tick+flight-1})
        elif kind==1:
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                            "left": 26/3, "reach": 26/3, "speed": 10.0, "damage": round(400*candy_damage), "side": side,
                            "owner": uid, "hero": "chester", "over_wall": False, "pierce": False, "bounces": 0,
                            "hit": [],"realm":realm,"is_super":True,"hyper":False,"gadget_stun":round(1/sim.DT),
                            "chester_super_hit":True,"charge_gain":4.,"extra_radius":150/300})
        elif kind==2:
            chester_poison_bullets(bullets,u["pos"],uid,side,realm,cast,base_ang,False,damage_mult=candy_damage)
        elif kind==3:
            sim.add_zone(state,u["pos"],1100/300,side,"chester_pop",tick+round(10/sim.DT),
                         round(320*candy_damage*sim.damage_gear_mult(u)),uid)
            state["zones"][-1].update(next_tick=tick+round(1/sim.DT),realm=realm)
        else:
            u["chester_mint"]={"next":tick+round(1/sim.DT),"remaining":3}
        return True

    # --- Melodie: 3-dash Super (adds 3 HC notes on HC) ---
    if hero == "melodie":
        if not sim.spend_melodie_super(u):
            return True
        u["pos"], _, _ = sim.sweep_displacement(state, u["pos"], direction, min(d, 16/3))
        if is_hc:
            notes = u.setdefault("orbit_notes", [])
            if sum(note.get("hyper_note", note.get("dmg") == 504) for note in notes if note["until"] > tick) < 3:
                notes.append({"ang": len(notes) * 1.0, "until": tick + (50 if sidx == 1 else 40),
                              "dmg": 504, "hyper_note": True})
        return True

    if hero == "amber":
        if d>.03:
            reach=22/3
            impact=clamp_pos(sim,sim.advance(u["pos"],aim,min(reach,d)))
            length=sim.distance(u["pos"],impact)
            if length>.03:
                bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],
                                "vec":[(impact[i]-u["pos"][i])/length for i in range(2)],
                                "left":length,"reach":reach,"speed":1750/300,"damage":0,
                                "side":side,"owner":uid,"hero":hero,"over_wall":True,
                                "flight_only":True,"pierce":False,"bounces":0,"hit":[],
                                "is_super":True,"hyper":is_hc,"amber_flask":True})
        return True

    # --- Lou: ice zone (HC Slushie Storm instantly freezes enemies inside!) ---
    if hero == "lou":
        buddy="star" in active_buffies(sim, u)
        impact=clamp_pos(sim,sim.advance(u["pos"],aim,min(23/3,d)))
        bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,
                        "left":sim.distance(u["pos"],impact),"reach":23/3,"speed":1739/300,
                        "damage":84 if is_hc else 80,"owner":uid,"side":side,"hero":"lou",
                        "over_wall":True,"flight_only":True,"is_super":True,"hyper":is_hc,"hit":[],
                        "lou_super":True,"hypo":sidx==1,"cold_snap":sidx==0,
                        "lou_cold_buddy":sidx==0 and buddy,"lou_hypo_edge":sidx==1 and buddy})
        return True

    if hero=="stu":
        if not any(direction):
            direction=[1. if side=="A" else -1.,0.]
        u["stu_dash"]={"direction":direction,"left":4. if sidx==0 else 7/3,
                       "breakthrough":u.pop("stu_breakthrough",False),"hyper":is_hc}
        if sidx==1:
            apply_heal(sim,u,u,560,tick)
        if is_hc:
            u["super"]=100
        sim.tick_stu_dash(state,uid,u,bullets,tick)
        return True

    # --- Squeak: big blomb splitting into 6 secondary sticky blombs ---
    if hero == "squeak":
        impact=clamp_pos(sim,sim.advance(u["pos"],aim,min(25/3,d)))
        left=sim.distance(u["pos"],impact)
        if left<.03:
            direction=[1.,0.]
        else:
            direction=[(p-q)/left for p,q in zip(impact,u["pos"])]
        bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":left,
                        "reach":left,"speed":max(.03,left)/(25/8),"damage":2310 if is_hc else 2200,
                        "side":side,"owner":uid,"hero":"squeak","over_wall":True,"pierce":False,
                        "bounces":0,"hit":[],"is_super":True,"hyper":is_hc,"flight_only":True,
                        "realm":sim.in_realm(u,tick),"squeak_cluster":True,"squeak_aim":base_ang,
                        "squeak_hop":is_hc,"super_slow":sidx==1})
        return True

    if hero == "fang":
        if d > .03:
            sim.start_fang_dash(state, uid, u, direction, tick, is_hc)
        return True

    if hero=="gale":
        side=sim.combat_side(uid,u)
        direction=direction if any(direction) else [1. if side=="A" else -1.,0.]
        perp=[-direction[1],direction[0]]
        count=7 if is_hc else 4
        stun=sidx==0
        bonus=880 if stun and "star" in active_buffies(sim,u) else 0
        damage=round((1680 if is_hc else 1600)*unit_outgoing_damage_mult(sim,state,uid,u,tick))
        realm=sim.in_realm(u,tick)
        for wave in range(2 if is_hc else 1):
            group=[]
            for i in range(count):
                center=[p+(i-(count-1)/2)*v for p,v in zip(u["pos"],perp)]
                bullets.append({"pos":center,"origin":center[:],"vec":direction[:],
                                "left":10.,"reach":10.,"speed":5000/300,"damage":damage,
                                "side":side,"owner":uid,"hero":"gale","over_wall":True,"pierce":True,
                                "realm":realm,"cordelius_token":sim.shadow_realm_token(u),
                                "bounces":0,"hit":[],"is_super":True,"hyper":is_hc,"extra_radius":.5,
                                "gale_wave":True,"gale_push":25/3*(700/450 if is_hc else 1.),
                                "gale_wall_stun":stun,"gale_wall_damage":bonus,
                                "hit_group":group,"charge_gain":12.45,"hero_hyper_base":12.4,
                                "start_tick":tick+wave*math.ceil(.2/sim.DT)})
        return True

    if hero == "gus":
        packet={"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,
                "reach":28/3,"left":28/3,"speed":12.,"damage":0,"owner":uid,"hero":hero,
                "side":side,"over_wall":True,"gus_shield":True,"is_super":True,"hyper":is_hc,
                "gus_animal":sidx==1,"gus_speed":sidx==1 and "star" in active_buffies(sim, u),
                "realm":sim.in_realm(u,tick)}
        if sim.distance(u["pos"],aim)<.03:
            sim.resolve_gus_shield(state,packet,u,alive,bullets,tick)
        else:
            bullets.append(packet)
        return True

    if hero == "mina":
        sim.cast_mina_hurricane(state,uid,u,direction,bullets,tick,is_hc,sidx==1)
        return True

    if hero=="8bit":
        sim.throw_eightbit_booster(state,uid,u,aim,bullets,tick,is_hc,sidx)
        return True

    if hero == "pam":
        sim.throw_pam_station(state,uid,u,aim,bullets,tick,is_hc,sidx)
        return True

    if hero == "mrp":
        sim.throw_mrp_home_base(state,uid,u,aim,bullets,tick,is_hc,sidx==1)
        return True

    # Byron's indirect flask resolves on landing.
    if hero == "byron":
        end = clamp_pos(sim, sim.advance(u["pos"], aim, 22/3))
        distance = sim.distance(u["pos"], end)
        bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                        "left": distance, "reach": 22/3, "speed": 20/3, "damage": 3150 if is_hc else 3000,
                        "side": sim.combat_side(uid,u), "owner": uid, "hero": hero, "over_wall": True,
                        "pierce": False, "bounces": 0, "hit": [], "is_super": True, "hyper": is_hc,
                        "realm": sim.in_realm(u,tick), "byron_flask": end, "byron_malaise": sidx==0,
                        "byron_flask_heal": round(3000*sim.damage_gear_mult(u))})
        return True

    if hero == "dynamike":
        impact=clamp_pos(sim,sim.advance(u["pos"],aim,min(22/3,d)))
        damage=4400+(1600 if sidx==1 else 0)
        if is_hc:
            damage=round(damage*1.05)
        bullets.append(dyna_packet(sim,uid,u,u["pos"],impact,tick,damage,"barrel"))
        return True

    if hero == "crow":
        sim.cast_super(state,uid,u,aim,alive,hits,bullets,tick)
        return True

    if hero=="frank":
        delay=math.ceil(1.1/sim.DT)
        damage=round(2480*(1+sim.hero_hc(hero)["damage"]/100 if is_hc else 1.))
        u["frank_super_cast"]={"until":tick+delay,"angle":base_ang,"hyper":is_hc,
                               "damage":round(damage*sim.damage_gear_mult(u))}
        u["root_until"]=max(u.get("root_until",0),tick+delay)
        u["next_fire"]=max(u.get("next_fire",0),tick+delay+1)
        return True

    if hero == "carl":
        u["carl_spin_until"] = tick + 15
        u["carl_spin_next"] = tick+.25/sim.DT
        u["carl_spin_damage"] = round(1000*(1.05 if is_hc else 1.)*sim.damage_gear_mult(u))
        u["carl_spin_last"] = u["pos"][:]
        u["carl_hc_spin"] = is_hc
        return True

    # --- Mico: airborne slam at aim (+HC Sound Check 1.5s stun) ---
    if hero == "mico":
        tp = clamp_pos(sim, sim.advance(u["pos"], aim, min(9.0, d)))
        if sim.wall_entry(state, tp, tp, sim.RADIUS, walk=True) > 1:
            u["pos"] = tp
        for eid, e in alive.items():
            if eid[0] != side and sim.distance(u["pos"], e["pos"]) <= 3.0:
                record_hit(hits, eid, 2400, uid)
                if is_hc:
                    e["stun_until"] = max(e.get("stun_until", 0), tick + 8)
                    e["pending_shot"] = None
        return True

    if hero == "kit":
        sim.cast_super(state,uid,u,aim,alive,hits,bullets,tick)
        return True

    if hero == "kenji":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(22/3, d)))
        sim.cleanse_negative_effects(state, u)
        u["kenji_super"] = {"origin": u["pos"][:], "center": impact, "next": tick+3, "pull_from": tick+1,
                            "slice": 0, "hyper": is_hc,
                            "half_length": 3.2*(1.30 if sidx == 0 else 1.),
                            "damage": round((2730 if is_hc else 2600)*sim.damage_gear_mult(u))}
        return True

    if hero == "poco":
        sim.heal_poco_wave(u,u,4200,is_hc,tick)
        if d > .03:
            bullets.append({"poco_wave":65, "pos":u["pos"][:], "origin":u["pos"][:],
                            "vec":direction, "left":28/3, "reach":28/3, "speed":50/3,
                            "damage":round(1520*(1+sim.hero_hc(hero)["damage"]/100 if is_hc else 1)) if sidx==1 else 0,
                            "wave_heal":4200, "side":side, "owner":uid, "hero":hero,
                            "poco_silence":sidx==1 and "star" in active_buffies(sim,u),
                            "is_super":True, "hyper":is_hc, "over_wall":True, "pierce":True,
                            "bounces":0, "hit":[uid], "charge_gain":0, "realm":sim.in_realm(u,tick)})
        return True

    if hero == "bea":
        damage=round(260*sim.damage_gear_mult(u)*(1.05 if is_hc else 1.))
        for pi in range(7):
            ang=base_ang+math.radians((pi-3)*13.5/6)
            axis=[math.cos(ang),math.sin(ang)]
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec":axis[:],
                            "left":9.,"reach":9.,"speed":2500/300,"damage":damage,"side":side,
                            "owner":uid,"hero":hero,"over_wall":False,"pierce":False,
                            "hit":[],"is_super":True,"hyper":is_hc,"realm":sim.in_realm(u,tick),
                            "charge_gain":1.9,"extra_radius":.5,"bea_iron_hive":True,"bea_queen_split":is_hc,
                            "bea_jet_axis":axis,"bea_jet":(1 if pi%2 else -1) if pi!=3 else 0})
        return True

    if hero == "buzz":
        bullets.append({"buzz_torpedo":True,"buzz_stun":not u.pop("buzz_no_stun",False),
                        "buzz_tougher":sidx==0,"origin":u["pos"][:],"pos":u["pos"][:],
                        "vec":direction,"left":10.,"reach":10.,"speed":3800/300,
                        "extra_radius":.5,"damage":0,"charge_gain":0.,"side":sim.combat_side(uid,u),
                        "owner":uid,"hero":hero,"over_wall":False,"pierce":False,"hit":[],
                        "is_super":True,"hyper":is_hc,"realm":sim.in_realm(u,tick)})
        return True

    if hero == "nani":
        sim.start_nani_peep(u,uid,direction,tick,is_hc,sidx==0)
        return True

    if hero == "gigi":
        sim.start_gigi_blink(state,uid,u,aim,tick,is_hc)
        return True

    if hero == "shade":
        end = clamp_pos(sim, sim.advance(u["pos"], aim, 10/3))
        if sim.distance(u["pos"], end) > .03:
            u["shade_dash_end"] = end
        duration = 5 if sidx == 1 and "star" in active_buffies(sim, u) else 4
        u["shade_ghost_until"] = tick + round(duration / sim.DT)
        if is_hc:
            u["shade_hc_until"] = u["shade_ghost_until"]
            u["shade_wall_ticks"] = 0
        return True

    if hero == "lily":
        repot=u.pop("lily_repot",False)
        scale=1.05 if is_hc else 1.
        bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                        "left":min(9.,sim.distance(u["pos"],aim)) if repot else 9.,"reach":9.,
                        "speed":(2000 if repot else 5000 if is_hc else 3800)/300,
                        "damage":round((2000 if repot else 1000)*scale),"side":side,"owner":uid,
                        "hero":"lily","over_wall":repot,"flight_only":repot,"pierce":False,
                        "bounces":5 if is_hc and not repot else 0,"hit":[],"is_super":True,
                        "hyper":is_hc,"extra_radius":200/300,"realm":sim.in_realm(u,tick),
                        "lily_tp":not repot,"lily_repot":repot,"lily_bounce":is_hc and not repot,
                        "lily_spiky":sidx==0})
        return True

    if hero == "kaze":
        if u.get("kaze_form","geisha")=="geisha":
            sim.cast_kaze_storm(uid,u,aim,bullets,tick,is_hc)
        elif d>.03:
            sim.start_kaze_dash(state,uid,u,direction,9.,tick,kind="mark",hyper=is_hc)
        return True

    if hero == "alli":
        u["alli_stealth_start"] = tick
        u["alli_stealth_until"] = tick+round(7/sim.DT)
        u["alli_super_bonus"] = "hyper" if is_hc else "normal"
        return True

    # --- Angelo: poison swamp empowering arrows (HC follows Angelo) ---
    if hero == "angelo":
        sim.add_zone(state,u["pos"],700/300,side,"angelo_swamp",tick+round(8/sim.DT),1000,uid)
        zone=state["zones"][-1]
        zone.update(follow_owner=is_hc,realm=sim.in_realm(u,tick),next_pulse=tick,empower=sidx==0)
        sim.tick_angelo_swamp(state,zone,alive,hits,tick)
        return True

    # --- Berry: dash leaving ice cream puddles along path (HC double scoops) ---
    if hero == "berry":
        if sim.start_rush(u,aim,25/3,round(3040*(1.05 if is_hc else 1.)*sim.damage_gear_mult(u)),1.):
            u["rush"].update(berry=True,hyper=is_hc,side=sim.combat_side(uid,u),
                             realm=sim.in_realm(u,tick),distance=0.,next_scoop=0.)
        return True

    if hero == "janet":
        sim.start_janet_flight(state,uid,u,direction,tick,is_hc)
        return True

    # --- Clancy: dense stage-scaled bullet storm (HC Recall of Duty returns) ---
    if hero == "clancy":
        stage=clancy_stage(u)
        reach=(17 if stage==1 else 25)/3
        per=(1400 if stage==3 else 1200)*sim.damage_gear_mult(u)*(1.05 if is_hc else 1.)
        charge=11.375 if stage==3 else 9.75
        for wave in range(6):
            elapsed=wave*.15/sim.DT
            delay=math.floor(elapsed+1e-9)
            fraction=1-max(0.,elapsed-delay)
            for sign in (-1,1):
                angle=base_ang+math.radians(sign*(49.5-wave*9.))
                bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":[math.cos(angle),math.sin(angle)],
                                "left":reach,"reach":reach,"speed":10.,"damage":round(per),"side":side,
                                "owner":uid,"hero":hero,"over_wall":is_hc,"pierce":is_hc,"hit":[],
                                "is_super":True,"hyper":is_hc,"start_tick":tick+delay,
                                "boomerang":is_hc,"returning":False,"clancy_first_step":fraction,
                                "clancy_torrent":True,"clancy_token":True,"clancy_gain":charge,"extra_radius":150/300,
                                "realm":sim.in_realm(u,tick)})
        return True

    if hero == "tara":
        reach=20/3
        impact=clamp_pos(sim,sim.advance(u["pos"],aim,min(reach,d)))
        gap=sim.distance(u["pos"],impact)
        vec=[(end-start)/max(gap,.001) for start,end in zip(u["pos"],impact)]
        bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec,"left":gap,
                        "reach":reach,"speed":1522/300,"extra_radius":0.,
                        "damage":1680 if is_hc else 1600,"side":side,"owner":uid,"hero":hero,
                        "over_wall":True,"flight_only":True,"pierce":False,"bounces":0,"hit":[],
                        "is_super":True,"hyper":is_hc,"tara_gravity":True,
                        "tara_healer":sidx==1,"tara_pet_gear":has_gear(u,"pet_power")})
        return True

    if hero == "lumi":
        if d>.03:
            sim.cast_lumi_super(state,uid,u,direction,tick,is_hc)
        return True

    if hero == "sprout":
        end=clamp_pos(sim,sim.advance(u["pos"],aim,23/3))
        gap=sim.distance(u["pos"],end)
        bullets.append({"owner":uid,"side":side,"hero":"sprout","pos":u["pos"][:],"origin":u["pos"][:],
                        "vec":direction,"left":gap,"reach":23/3,"speed":1739/300,"damage":0,"over_wall":True,
                        "sprout_land":end,"sprout_hedge":True,"is_super":True,"hyper":is_hc,"realm":sim.in_realm(u,tick),
                        "cast":tick,"lands":tick+max(1,math.ceil(gap/(1739/300)/sim.DT))-1})
        return True

    # --- Maisie: self-centered shockwave knockback (+Tremors SP1 slow; HC radial rockets) ---
    if hero == "maisie":
        u["maisie_wave"]={"at":tick+math.ceil(.5/sim.DT),"hyper":is_hc,"realm":sim.in_realm(u,tick),
                         "scale":sim.damage_gear_mult(u)*unit_outgoing_damage_mult(sim,state,uid,u,tick)
                                 *(1.05 if is_hc else 1.),"slow":sidx==1}
        return True

    if hero == "glowy":
        if d>.03 or is_hc:
            sim.cast_glowy_super(u,uid,direction,bullets,tick,is_hc)
        return True

    if hero == "draco":
        u["draco_mount_at"]=tick+math.ceil(.5/sim.DT)
        u.pop("draco_uppercut",None)
        return True

    # --- Bolt: overdrive rolling + DR + damage trail (+Unstoppaball CC immune; HC wallbreak) ---
    if hero == "bolt":
        u["bolt_overdrive_until"] = tick + round(4/sim.DT)
        u["bolt_hc_wallbreak"] = is_hc
        u["bolt_roll_time"] = sim.BOLT_ACCEL_TIME
        if sidx == 1:
            u["cc_immune_until"] = tick + 5
        return True

    if hero == "bonnie":
        if u.get("bonnie_form")=="human":
            u["bonnie_return_at"]=tick+math.ceil(.5/sim.DT)
        else:
            reach=(30 if sidx==0 else 22)/3
            start=u["pos"][:]
            dest=clamp_pos(sim,sim.advance(start,aim,min(reach,d)))
            if not sim.can_move(state,dest,dest,u):
                dest=sim.nearest_walkable_pos(state,dest)
            scale=sim.damage_gear_mult(u)*(1.05 if is_hc else 1.)
            windup=tick+math.ceil(.15/sim.DT)
            flight=max(1,math.ceil(sim.distance(start,dest)/(2500/300)/sim.DT))
            u["airborne"]={"start":start,"end":dest,"start_tick":windup,"until":windup+flight,
                           "hero":"bonnie","is_hc":is_hc,"damage":round(2000*scale)}
            if is_hc:
                sim.bonnie_stun(state,uid,u,alive,tick)
        u["pending_shot"]=None
        return True

    if hero == "meeple":
        sim.throw_meeple_lob(u, uid, aim, bullets, tick, "super", hyper=is_hc, rule=sidx==1)
        return True

    if hero == "willow":
        if d>.03:
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,
                            "left":25/3,"reach":25/3,"speed":4130/300,"extra_radius":.5,
                            "damage":0,"side":side,"owner":uid,"hero":hero,"over_wall":False,
                            "pierce":False,"bounces":0,"hit":[],"is_super":True,"hyper":is_hc,
                            "super_special":"willow_mc","realm":sim.in_realm(u,tick)})
        return True

    if hero == "moe":
        sim.start_moe_machine(state,uid,u,aim,tick,is_hc)
        return True

    # --- Grom: giant cross bomb + knockback + wallbreak (HC secondary X explosion) ---
    if hero == "grom":
        amount=round(3200*sim.damage_gear_mult(u)*(1.05 if is_hc else 1.))
        sim.throw_grom_bomb(u,uid,side,aim,bullets,tick,amount,True,is_hc,False)
        return True

    if hero == "meg":
        mecha=meg_is_mecha(u)
        aim_direction=direction if sim.distance(u["pos"],aim)>.03 else u.get("meg_facing",[1.,0.])
        u["meg_super_cast"]={"due":tick+round((.2 if mecha else 1.)/sim.DT),"mecha":mecha,
                             "direction":aim_direction,"hyper":is_hc,"side":sim.combat_side(uid,u),
                             "realm":sim.in_realm(u,tick),"damage_mult":sim.damage_gear_mult(u)*(1.05 if is_hc else 1.),
                             "active_buffies":active_buffies(sim,u)}
        return True

    # --- Ruffs: supply drop dmg (+Air Superiority +72% & wallbreak) + pickup buff (HC fills Hyper) ---
    if hero == "ruffs":
        impact=clamp_pos(sim,sim.advance(u["pos"],aim,min(23/3,d)))
        flight=sim.distance(u["pos"],impact)/(1700/300)
        scale=sim.damage_gear_mult(u)*unit_outgoing_damage_mult(sim,state,uid,u,tick)
        damage=round(2000*(1.72 if sidx==0 else 1.)*(1.25*1.05 if is_hc else 1.)*scale)
        state["pickups"]=[pk for pk in state["pickups"] if pk["kind"]!="ruffs_buff" or pk.get("owner")!=uid]
        u["ruffs_supply_cast"]=tick
        sim.add_zone(state,impact,7/3,side,"ruffs_supply",tick+math.ceil((flight+.8)/sim.DT),damage,uid)
        state["zones"][-1].update(cast=tick,hc=is_hc,demolish=sidx==0,realm=sim.in_realm(u,tick))
        return True

    # --- Gene: Magic Hand (+Talk To The Hand +1 tile; Spirit Slap 2000 dmg; HC 3 hands!) ---
    if hero == "gene":
        r = 23/3 + (1.0 if has_gear(u, "talk_to_the_hand") else 0.0)
        spread=math.radians(25)
        angs = (-spread, 0.0, spread) if is_hc else (0.0,)
        dm = round(2000*(1.05 if is_hc else 1.)) if sidx == 1 else 0
        for off in angs:
            ang = base_ang + off
            bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": [math.cos(ang), math.sin(ang)],
                            "left": r, "reach": r, "speed": 3200/300, "damage": dm, "side": side,
                            "owner": uid, "hero": "gene", "over_wall": True, "pierce": False, "bounces": 0,
                            "hit": [], "is_super": True, "hyper": is_hc, "gene_hand": True,
                            "extra_radius":200/300,"realm":sim.in_realm(u,tick)})
        return True

    # --- Sandy: Sandstorm (+Rude Sands / Healing Winds / Exhausting Storm / HC Swift Winds) ---
    if hero == "sy":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, min(22/3,d)))
        bullets.append({"sandy_land":impact,"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,
                        "left":sim.distance(u["pos"],impact),"speed":2000/300,"damage":0,"side":side,
                        "owner":uid,"hero":hero,"over_wall":True,"is_super":True,"hyper":is_hc,
                        "realm":sim.in_realm(u,tick),"rude_sands":sidx==0,
                        "exhausting":has_gear(u,"exhausting_storm")})
        return True

    # --- Finx: Time Warp zone (slows enemy bullets, speeds friendly bullets; HC follows Finx) ---
    if hero == "finx":
        impact = clamp_pos(sim, sim.advance(u["pos"], aim, 22 / 3))
        if is_hc:
            sim.add_zone(state, u["pos"], 3., side, "time_warp", tick + round(7 / sim.DT), 0, uid)
            state["zones"][-1]["follow_owner"] = True
        travel = sim.distance(u["pos"], impact)
        if travel <= .03:
            sim.add_zone(state, impact, 3., side, "time_warp", tick + round(7 / sim.DT), 0, uid)
        else:
            vec = [(b - a) / travel for a, b in zip(u["pos"], impact)]
            bullets.append({"finx_warp_impact": impact, "pos": u["pos"][:], "vec": vec,
                            "left": travel, "speed": 20 / 3, "damage": 0, "side": side,
                            "owner": uid, "hero": hero, "over_wall": True,
                            "is_super": True, "hyper": is_hc})
        return True

    if hero=="damian":
        sim.start_damian_jump(state,uid,u,aim,tick,is_hc)
        return True

    if hero == "ash":
        origin=u["pos"][:]
        point=clamp_pos(sim,sim.advance(origin,aim,min(5.,d)))
        gap=sim.distance(origin,point)
        vector=[(p-q)/gap for p,q in zip(point,origin)] if gap else [0.,0.]
        bullets.append({"ash_lob":True,"pos":origin,"origin":origin[:],"vec":vector,"left":gap,
                        "reach":5.,"speed":1196/300,"damage":0,"side":side,"owner":uid,"hero":"ash",
                        "over_wall":True,"flight_only":True,"pierce":False,"bounces":0,"hit":[],
                        "is_super":True,"hyper":is_hc,"realm":sim.in_realm(u,tick)})
        return True

    if hero == "eve":
        sim.throw_eve_egg(state,uid,u,aim,bullets,tick,is_hc)
        return True

    if hero == "larrylawrie":
        sim.throw_larrylawrie_packet(bullets,u["pos"],aim,uid,side,tick,
                                     summon="lawrie",hyper=is_hc)
        if is_hc:
            angle=base_ang+math.radians(20)
            other_aim=[a+min(5.,d)*v for a,v in zip(u["pos"],(math.cos(angle),math.sin(angle)))]
            sim.throw_larrylawrie_packet(bullets,u["pos"],other_aim,uid,side,tick,
                                         summon="lawrie_hc",hyper=True)
        return True

    # Rosa's shield and the hypercharged aura last four seconds.
    if hero == "rosa":
        u["rosa_shield_until"] = tick + round(4 / sim.DT)
        if is_hc:
            u["rosa_hc_until"] = u["rosa_shield_until"]
        return True

    if hero=="ziggy":
        sim.start_ziggy_storm(state,uid,u,direction,tick,is_hc)
        return True

    # --- Buster: directional reflecting shield (360° with HC Plot Armor!) ---
    if hero == "buster":
        u["buster_shield_until"] = tick + 15
        u["buster_shield_dir"] = direction
        u["buster_shield_360"] = is_hc
        if sidx == 1:  # Kevlar Vest CC immune
            u["cc_immune_until"] = tick + 15
        return True

    if hero=="jacky":
        # Select targets on cast. Impassable terrain can shorten each pull.
        for eid,enemy in alive.items():
            if (sim.combat_side(eid,enemy)==side or sim.in_realm(enemy,tick)!=sim.in_realm(u,tick)
                or sim.is_untargetable(enemy,tick) or sim.blocks_hit_effects(enemy,tick) or enemy.get("cocoon_hp",0)
                or enemy.get("cc_immune_until",0)>tick or sim.in_poco_cleanse(state,eid,enemy,tick)):
                continue
            gap=sim.distance(u["pos"],enemy["pos"])
            if gap>5.:continue
            travel=min(3.,max(0.,gap-4/3))
            if travel:
                enemy["jacky_pull"]={"by":uid,"left":travel,"until":tick+round(1/sim.DT)}
                sim.advance_jacky_pull(state,eid,enemy,alive,tick)
            enemy["pending_shot"]=None
            if is_hc:
                enemy["jacky_slow_until"]=tick+math.ceil(1.5/sim.DT)
        return True

    if hero == "ollie":
        u["ollie_dash"] = {"direction":direction, "left":min(d,(20 if is_hc else 17)/3),
                           "hyper":is_hc, "damage":round((1680 if is_hc else 1600)*sim.damage_gear_mult(u))}
        sim.tick_ollie_dash(state, uid, u, tick)
        return True

    if hero=="wendy":
        sim.queue_wendy_lob(state,uid,u,aim,tick,"wendy_tower_drop",hyper=is_hc)
        return True

    # --- Jae-yong: toggle Work (speed) <-> Party (heal) ---
    if hero == "jaeyong":
        nxt="party" if u.get("jaeyong_mode","work")=="work" else "work"
        u["jaeyong_mode"]=nxt
        u.pop("jaeyong_override",None)
        u.pop("jaeyong_override_until",None)
        for oid,ally in alive.items():
            if (sim.combat_side(oid,ally)!=side or ally.get("cocoon_hp") or sim.is_untargetable(ally,tick)
                or sim.in_realm(ally,tick)!=sim.in_realm(u,tick)
                or sim.shadow_realm_token(ally)!=sim.shadow_realm_token(u) or sim.distance(u["pos"],ally["pos"])>25/6+1e-9):
                continue
            if nxt=="work":
                ally["jaeyong_work_speed"]=tick+round(2/sim.DT)
                ally["jaeyong_work_boost"]=1.40 if is_hc else 1.30
            else:
                apply_heal(sim,u,ally,2000 if is_hc else 1500,tick)
        return True

    # --- Starr Nova: dash & transform into sword mode ---
    if hero == "starrnova":
        sim.start_nova_dash(state,uid,u,aim,is_hc,hits,tick)
        return True

    if hero == "nori":
        sim.start_nori_dive(state,uid,u,aim,tick,is_hc)
        return True

    if hero == "vince":
        sim.cast_vince_barrage(state,uid,u,base_ang,bullets,tick,is_hc)
        return True

    # --- Pierce: mark zone & shoot each enemy inside dropping shells (HC 2 waves piercing) ---
    if hero == "pierce":
        impact=clamp_pos(sim,sim.advance(u["pos"],aim,25/3))
        marked_at=tick+round(.8/sim.DT)
        sim.add_zone(state,impact,3.,side,"pierce_warning",marked_at+math.ceil(.5/sim.DT),
                     round(2800*sim.damage_gear_mult(u)*(1.05 if is_hc else 1.)),uid)
        state["zones"][-1].update(mark_at=marked_at,marked=[],hyper=is_hc,realm=sim.in_realm(u,tick))
        return True

    if hero == "najia":
        sim.cast_najia_super(state,uid,u,aim,bullets,tick,is_hc)
        return True

    if hero=="max":
        sim.cast_max_super(state,uid,u,alive,bullets,tick,is_hc,sidx==0 and "star" in active_buffies(sim,u))
        return True

    # --- Spike: cactus zone (+20% with HC; Fertilize SP0 heals 75% of dmg dealt) ---
    if hero == "spike":
        faster=sidx==0 and "star" in active_buffies(sim, u)
        spike_lob(sim,state,bullets,u,uid,aim,tick,23/3,1739/300*(1.30 if faster else 1.),
                  840 if is_hc else 800,"spike_ult",hyper=is_hc,fertilize=sidx==0)
        return True

    # --- Otis: silence starfish (+Stencil Glue 33% longer; HC 1.5s stun) ---
    if hero == "otis":
        dormant = u.pop("otis_dormant", False)
        if dormant:
            u["gadget_cd"] = tick + u.pop("otis_dormant_cd", round(11/sim.DT))
        bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                        "left": 9., "reach": 9., "speed": 3200/300, "extra_radius": 2/3,
                        "damage": 714 if is_hc else 680, "side": side, "owner": uid, "hero": hero,
                        "over_wall": False, "pierce": False, "bounces": 0, "hit": [],
                        "is_super": True, "hyper": is_hc, "overcharged": is_hc,
                        "otis_pulses": 4 if sidx == 0 else 3, "otis_dormant": dormant})
        return True

    if hero == "tick":
        origin=u["pos"][:]
        distance=min(10/3,sim.distance(origin,aim))
        end=clamp_pos(sim,sim.advance(origin,aim,distance))
        while distance>0 and not sim.can_move(state,end,end):
            distance=max(0.,distance-.1)
            end=clamp_pos(sim,sim.advance(origin,aim,distance))
        hp=3200+(1000 if has_gear(u,"thicc_head") else 0)
        head={"kind":"tick_head","side":sim.combat_side(uid,u),"owner":uid,"pos":end,
              "hp":hp,"max_hp":hp,"speed":14/3 if is_hc else 4.,"range":.75,
              "dmg":4000,"hyper":is_hc,"realm":sim.in_realm(u,tick)}
        bullets.append({"tick_head_lob":head,"pos":origin[:],"origin":origin,"vec":direction,
                        "left":sim.distance(origin,end),"reach":10/3,"speed":10. if is_hc else 1196/300,
                        "hero":"tick","side":head["side"],"owner":uid,"is_super":True,"hyper":is_hc,
                        "over_wall":True,"hit":[]})
        return True

    # --- Nita / Jessie / Penny / Sirius / Juju / Lola summons with authentic SP/Gear/HC ---
    if hero=="jessie":
        dist=min(5.,sim.distance(u["pos"],aim))
        end=clamp_pos(sim,sim.advance(u["pos"],aim,dist))
        while dist>0 and not sim.can_move(state,end,end):
            dist=max(0.,dist-.1)
            end=clamp_pos(sim,sim.advance(u["pos"],aim,dist))
        hp=10800 if is_hc else 7200
        turret={"kind":"turret","side":side,"owner":uid,"pos":end,"hp":hp,"max_hp":hp,
                "speed":0.,"range":9.,"dmg":round((720 if is_hc else 600)*(1.25 if has_gear(u,"pet_power") else 1.)),
                "cd":1.5,"shocky":sidx==1,"over_wall":False,"hyper":is_hc}
        bullets.append({"jessie_turret":turret,"pos":list(u["pos"]),"origin":list(u["pos"]),"vec":list(direction),
                        "left":sim.distance(u["pos"],end),"speed":1196/300,"owner":uid,"hero":"jessie",
                        "side":side,"is_super":True,"over_wall":True,"hit":[]})
        return True
    if hero=="nita":
        origin = u["pos"][:]
        end = clamp_pos(sim,sim.advance(origin,aim,5.))
        dist = sim.distance(origin,end)
        while dist>0 and not sim.can_move(state,end,end):
            dist = max(0.,dist-.1)
            end = clamp_pos(sim,sim.advance(origin,aim,dist))
        hp = 10320 if is_hc else 8600
        bear = {"kind":"bear","side":sim.combat_side(uid,u),"owner":uid,"pos":end,
                "hp":hp,"max_hp":hp,"speed":610/300*(1.15 if is_hc else 1.),
                "range":2.,"dmg":800,"cd":(.24 if sidx==1 else .60)/sim.DT,"over_wall":False,
                "hyper":is_hc,"realm":sim.in_realm(u,tick)}
        bullets.append({"nita_bear":bear,"pos":origin[:],"origin":origin,"vec":direction,
                        "left":dist,"reach":5.,"speed":1196/300,"owner":uid,"hero":"nita",
                        "side":bear["side"],"is_super":True,"hyper":is_hc,"over_wall":True,"hit":[]})
        if sidx==1 and "star" in active_buffies(sim, u):
            set_reload_window(sim,u,"nita_reload_until",tick+round(3/sim.DT),tick)
        return True
    if hero=="penny":
        impact=clamp_pos(sim,sim.advance(u["pos"],aim,min(5.,d)))
        travel=sim.distance(u["pos"],impact)
        bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":travel,
                        "reach":5.,"speed":1196/300,"owner":uid,"hero":"penny","side":side,
                        "damage":0,"is_super":True,"hyper":is_hc,"over_wall":True,
                        "flight_only":True,"hit":[],"penny_deploy":True,"penny_master":sidx==1,
                        "penny_geared":has_gear(u,"pet_power")})
        return True
    if hero == "juju":
        bullets.append({"pos": u["pos"][:], "origin": u["pos"][:], "vec": direction,
                        "left": min(5., d), "reach": 5., "speed": 1196/300,
                        "damage": 0, "side": side, "owner": uid, "hero": hero,
                        "is_super": True, "hyper": is_hc, "over_wall": True,
                        "flight_only": True, "hit": [], "juju_deploy": sidx})
        return True
    if hero == "lola":
        impact=clamp_pos(sim,sim.advance(u["pos"],aim,min(5.,d)))
        travel=sim.distance(u["pos"],impact)
        bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,
                        "left":travel,"reach":5.,"speed":1196/300,"damage":0,
                        "owner":uid,"hero":"lola","side":side,"is_super":True,"hyper":is_hc,
                        "over_wall":True,"flight_only":True,"hit":[],"lola_deploy":impact})
        return True

    if hero == "trunk":
        sim.start_trunk_rush(state,uid,u,aim,tick,is_hc)
        return True

    # --- Cordelius / Charlie / Colette / Hank / Gray / Surge / Leon / Pearl / R-T / Belle / Cosmo / Rey / Ruby / Doug / Barley ---
    # Let sim2d.py handle these with enhanced HC/SP hooks!
    u["super"] = 100  # Restore so sim2d.py's activate_super consumes it cleanly
    return False
