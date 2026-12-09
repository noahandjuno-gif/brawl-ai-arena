"""Exercise both equipped slots and the configured Hypercharge bonuses in live battles."""
import unittest

import sim2d as engine
from test_sim2d_movement import battle, step
from test_sim2d_passives import projectile


def loadout_trial(hero, star, gadget):
    match = battle(hero, enemy_pos=(12, 10))
    u = match["units"]["A0"]
    warnings = engine.apply_loadout(match, "A", {"A0": {"star_power": star, "gadget": gadget}})
    if warnings or (u["star_power_idx"],u["gadget_idx"]) != (star,gadget):
        raise AssertionError((hero, star, gadget, warnings))
    u["hp"] //= 2
    u["ammo"] = max(0,u["ammo"]-1)
    step(match, {"A0":{"aim_at":[12,10],"gadget":True,"super":False}})
    if u["gadget_cd"] <= match["tick"]:
        raise AssertionError((hero, gadget, "missing cooldown"))
    u["ammo"] = engine.max_ammo(hero, u)
    # Strict Dive (Willow) / Sleep Stimulator (Sandy): locked during channel, resumes firing after
    if u.get("dive_until", 0) > match["tick"] or u.get("sleep_heal_at", 0) > match["tick"]:
        step(match, {"A0": {"aim_at": [12, 10], "fire": True, "super": False}})
        if u["ammo"] < engine.max_ammo(hero, u):
            raise AssertionError((hero, gadget, "should NOT fire during Dive/Sleep"))
        while u.get("dive_until", 0) > match["tick"] or u.get("sleep_heal_at", 0) > match["tick"]:
            step(match)
        u["ammo"] = engine.max_ammo(hero, u)
    step(match, {"A0":{"aim_at":[12,10],"fire":True,"super":False}})
    if u["ammo"] >= engine.max_ammo(hero, u):
        raise AssertionError((hero, star, gadget, "no shot"))
    for _ in range(20):
        step(match)
    match = battle(hero, enemy_pos=(12, 10))
    engine.apply_loadout(match, "A", {"A0": {"star_power": star, "gadget": gadget}})
    u = match["units"]["A0"]
    u["super"] = u["hyper"] = 100
    step(match, {"A0":{"aim_at":[12,10],"hyper":True,"super":True}})
    if u["hyper_until"] <= match["tick"] or u["super"] == 100:
        raise AssertionError((hero, star, gadget, "super/hyper did not activate"))
    return match


class RosterTests(unittest.TestCase):
    def test_all_loadout_combinations(self):
        for hero in engine.ROSTER:
            for star in range(2):
                for gadget in range(2):
                    with self.subTest(hero=hero, star=star, gadget=gadget):
                        loadout_trial(hero, star, gadget)

    def test_hypercharge_damage_reduction(self):
        for hero in engine.ROSTER:
            loss = []
            for enabled in (False,True):
                match = battle(hero)
                u = match["units"]["A0"]
                u["gear_shield"] = u["personal_shield"] = 0
                if enabled:
                    u["hyper"] = 100
                    step(match, {"A0":{"hyper":True}})
                else:
                    step(match)
                original = u["hp"]
                projectile(match, [11,10],[-1,0],damage=1000)
                step(match)
                loss.append(original-u["hp"])
            with self.subTest(hero=hero):
                self.assertGreater(loss[0], 0)
                self.assertEqual(loss[1], round(loss[0]*(1-engine.hero_hc(hero)["shield"]/100)))
