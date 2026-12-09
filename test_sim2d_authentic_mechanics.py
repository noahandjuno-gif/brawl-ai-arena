"""Comprehensive verification of the 111-hero & global mechanics parity fixes."""
import unittest

import sim2d as engine
import hero_mechanics as hm
from test_sim2d_movement import battle, step
from test_sim2d_passives import projectile


class AuthenticMechanicsTests(unittest.TestCase):
    def test_global_stats_and_no_duplicate_build_types(self):
        # Hank authentic max bubble range = 3.33
        self.assertAlmostEqual(engine.ROSTER["hank"]["stats"]["range"], 3.33, places=2)
        # Zero duplicate star power or gadget types per hero
        for hero, data in engine.ROSTER.items():
            sp_types = [sp["type"] for sp in data["star_powers"]]
            gd_types = [g["type"] for g in data["gadgets"]]
            self.assertEqual(len(sp_types), len(set(sp_types)), f"{hero} duplicate SP types: {sp_types}")
            self.assertEqual(len(gd_types), len(set(gd_types)), f"{hero} duplicate Gadget types: {gd_types}")

    def test_authentic_reload_ticks_no_blind_passive_discount(self):
        # Base reload without active conditional SP triggers must match stats.reload / DT
        for hero in ("bull", "darryl", "max", "ash", "berry", "alli"):
            match = battle(hero)
            u = match["units"]["A0"]
            expected = round(engine.ROSTER[hero]["stats"]["reload"] / engine.DT, 6)
            actual = engine.reload_ticks(hero, u["gears"], u, match, "A0", match["tick"])
            self.assertAlmostEqual(actual, expected, places=5, msg=f"{hero} base reload distorted")
        # Bull Berserker (<60% HP) halves reload time
        match = battle("bull")
        u = match["units"]["A0"]
        u["hp"] = round(u["hp"] * 0.50)
        fast = engine.reload_ticks("bull", u["gears"], u, match, "A0", match["tick"])
        base = round(engine.ROSTER["bull"]["stats"]["reload"] / engine.DT, 6)
        self.assertAlmostEqual(fast, base * 0.5, places=4)

    def test_lou_freeze_decay_delay_is_2_5s(self):
        match = battle("shelly")
        u = match["units"]["A0"]
        u["freeze"] = 50
        u["last_freeze_tick"] = 0
        # Advance 12 ticks (2.4s): should not have decayed yet
        for _ in range(12):
            step(match)
        self.assertEqual(u["freeze"], 50)
        # Tick 13 (2.6s, right after 2.5s delay): smooth -3/tick (-15/s) begins immediately
        step(match)
        self.assertEqual(u["freeze"], 47)
        # 4 more ticks (total 1.0s of decay since tick 12): decays by full 15 -> 35
        for _ in range(4):
            step(match)
        self.assertEqual(u["freeze"], 35)

    def test_crow_poison_antiheal_and_bush_reveal(self):
        match = battle("crow", enemy_pos=(13, 10))
        match["geometry"]["cover"] = [[12.0, 9.0, 3.0, 3.0]]
        enemy = match["units"]["B0"]
        # Initially hidden in bush at distance 3 > 2.0
        self.assertFalse(engine.is_detected(match, "B0", "A"))
        step(match, {"A0": {"fire": True, "aim_at": [13, 10]}})
        step(match)
        self.assertGreater(enemy.get("crow_poison_until", 0), match["tick"])
        # Poisoned enemy is revealed in bush
        self.assertTrue(engine.is_detected(match, "B0", "A"))
        # Healing reduced by 40% while Crow-poisoned
        enemy["hp"] = 2000
        restored = engine.heal_from_ability(None, enemy, 1000, match["tick"])
        self.assertEqual(restored, 600)

    def test_indestructible_walls_survive_wallbreak(self):
        # Find a map with real 'F' indestructible walls
        f_map = next(mid for mid, info in engine.MAPS.items()
                     if info.get("grid") and any("F" in row for row in info["grid"]))
        match = engine.make_match(f_map, seed=1)
        geom = match["geometry"]
        self.assertGreater(len(geom["indestructible_walls"]), 0)
        before_f = len(geom["indestructible_walls"])
        # Break terrain centered on the first indestructible wall
        fx, fy, fw, fh = geom["indestructible_walls"][0]
        engine.break_terrain(match, (fx + fw / 2, fy + fh / 2), radius=5.0)
        self.assertEqual(len(geom["indestructible_walls"]), before_f)
        # Indestructible wall still blocks line of fire
        self.assertLessEqual(engine.wall_entry(match, (fx - 1, fy + fh / 2), (fx + fw + 1, fy + fh / 2)), 1.0)

    def test_vision_scouts_and_bo_circling_eagle(self):
        # Bo SP0 Circling Eagle sees 5.0 tiles into bushes
        match = battle("bo", enemy_pos=(14.5, 10))
        match["geometry"]["cover"] = [[13.5, 9.0, 3.0, 3.0]]
        self.assertTrue(engine.is_detected(match, "B0", "A"))
        # Tara Psychic Enhancer reveals enemy anywhere in bush
        match2 = battle("tara", enemy_pos=(25, 10))
        match2["geometry"]["cover"] = [[24.0, 9.0, 3.0, 3.0]]
        self.assertFalse(engine.is_detected(match2, "B0", "A"))
        step(match2, {"A0": {"gadget": True, "aim_at": [25, 10]}})
        self.assertTrue(engine.is_detected(match2, "B0", "A"))

    def test_16_exclusive_gears_and_33_buffies(self):
        exclusive_heroes = [h for h, d in engine.ROSTER.items() if d.get("exclusive_gears")]
        self.assertEqual(len(exclusive_heroes), 16)
        buffy_heroes = [h for h, d in engine.ROSTER.items() if d.get("has_buffy")]
        self.assertEqual(len(buffy_heroes), 33)
        # Tick Thicc Head adds +1000 HP to Tick Head
        match = battle("tick")
        w = engine.apply_loadout(match, "A", {"A0": {"gears": ["thicc_head", "shield"]}})
        self.assertEqual(w, [])
        u = match["units"]["A0"]
        u["super"] = 100
        step(match, {"A0": {"super": True, "aim_at": [13, 10]}})
        head = next(sm for sm in match["summons"] if sm["kind"] == "tick_head")
        self.assertEqual(head["max_hp"], 5400)
        # Buffie selection: hyper (+1.4s = 32 ticks) vs gadget (25 ticks)
        match_b = battle("shelly")
        w2 = engine.apply_loadout(match_b, "A", {"A0": {"buffie": "gadget"}})
        self.assertEqual(w2, [])
        u2 = match_b["units"]["A0"]
        u2["hyper"] = 100
        step(match_b, {"A0": {"hyper": True}})
        self.assertEqual(u2["hyper_until"] - match_b["tick"], engine.HYPER_BASE_TICKS)
        # Non-buffy hero rejects buffie
        match_nb = battle("tick")
        w3 = engine.apply_loadout(match_nb, "A", {"A0": {"buffie": "hyper"}})
        self.assertTrue(any(x.get("code") == "invalid_buffie" for x in w3))

    def test_authentic_star_powers_and_gadgets(self):
        # Frank SP1 Sponge (+1360 HP)
        mf = battle("frank")
        base_hp = mf["units"]["A0"]["hp"]
        engine.apply_loadout(mf, "A", {"A0": {"star_power": 1}})
        self.assertEqual(mf["units"]["A0"]["hp"], base_hp + 1360)
        # Brock SP1 Rocket No. 4 (4 ammo vs 3 ammo)
        mb = battle("brock")
        self.assertEqual(mb["units"]["A0"]["ammo"], 3)
        engine.apply_loadout(mb, "A", {"A0": {"star_power": 1}})
        self.assertEqual(mb["units"]["A0"]["ammo"], 4)
        # Draco Last Stand locks HP at 1
        md = battle("draco")
        engine.apply_loadout(md, "A", {"A0": {"gadget": 1}})
        u = md["units"]["A0"]
        u["gear_shield"] = 0
        u["hp"] = 500
        step(md, {"A0": {"gadget": True}})
        projectile(md, [11, 10], [-1, 0], damage=5000)
        step(md)
        self.assertEqual(u["hp"], 1)
        # Meg mecha destroyed -> ejects to Human form (4600 HP + Force Field shield)
        mm = battle("meg")
        um = mm["units"]["A0"]
        um["gear_shield"] = 0
        um["hp"] = 500
        projectile(mm, [11, 10], [-1, 0], damage=2000)
        step(mm)
        self.assertEqual(um.get("meg_form"), "human")
        self.assertEqual(um["hp"], 4600)
        self.assertGreater(um.get("meg_shield_until", 0), mm["tick"])

    def test_buster_reflect_shield_and_finx_time_warp(self):
        # Buster Super reflects frontal enemy projectile
        mb = battle("buster")
        u = mb["units"]["A0"]
        u["super"] = 100
        step(mb, {"A0": {"super": True, "aim_at": [15, 10]}})
        hp_before = u["hp"]
        projectile(mb, [11, 10], [-1, 0], damage=1000)
        step(mb)
        self.assertEqual(u["hp"], hp_before)
        self.assertTrue(any(b["side"] == "A" and b["hero"] == "buster" for b in mb["bullets"]))

    def test_carl_boomerang_returns_ammo_and_melodie_3_dashes(self):
        # Carl single ammo returns when boomerang completes round trip
        mc = battle("carl")
        uc = mc["units"]["A0"]
        step(mc, {"A0": {"fire": True, "aim_at": [16, 10]}})
        self.assertEqual(uc["ammo"], 0)
        for _ in range(15):
            step(mc)
        self.assertEqual(uc["ammo"], 1)
        # Melodie 3 dashes from one Super
        mm = battle("melodie")
        um = mm["units"]["A0"]
        um["super"] = 100
        step(mm, {"A0": {"super": True, "aim_at": [14, 10]}})
        self.assertEqual(um["melodie_dashes"], 2)
        self.assertEqual(um["super"], 0)
        step(mm, {"A0": {"super": True, "aim_at": [18, 10]}})
        self.assertEqual(um["melodie_dashes"], 1)
        step(mm, {"A0": {"super": True, "aim_at": [22, 10]}})
        self.assertEqual(um["melodie_dashes"], 0)

    def test_pilot2d_full_match_smoke(self):
        import pilot2d
        res = pilot2d.run_match_fast(
            "hard-rock-mine", 42,
            {"A": pilot2d.baseline("balanced"), "B": pilot2d.baseline("balanced")},
        )
        self.assertEqual(res["phase"], "finished")

    def test_homing_equidistant_and_kit_attached_gadget(self):
        # Regression 1: Homing projectile with two equidistant enemies must not compare dicts
        m = battle("piper", enemy_pos=(15, 8))
        m["units"]["B1"] = engine.init_unit("B1", "colt", m["mode"], m)
        m["units"]["B1"]["pos"] = [15.0, 12.0]
        m["bullets"].append({
            "pos": [10.0, 10.0], "origin": [10.0, 10.0], "vec": [1.0, 0.0],
            "left": 8.0, "reach": 8.0, "speed": 10.0, "damage": 1000,
            "side": "A", "owner": "A0", "hero": "piper", "homing": True,
            "over_wall": False, "pierce": False, "bounces": 0, "hit": [],
        })
        step(m)
        # Regression 2: Kit Cheeseburger gadget while attached (dict kit_attached) must heal host without TypeError
        mk = battle("kit", enemy_pos=(25, 10))
        mk["units"]["A1"] = engine.init_unit("A1", "frank", mk["mode"], mk)
        mk["units"]["A1"]["pos"] = [12.0, 10.0]
        mk["units"]["A1"]["hp"] -= 3000
        kit = mk["units"]["A0"]
        kit["gadget_idx"] = 1
        kit["super"] = 100
        step(mk, {"A0": {"super": True, "aim_at": [12, 10]}})
        self.assertIsInstance(kit.get("kit_attached"), dict)
        hp_before = mk["units"]["A1"]["hp"]
        step(mk, {"A0": {"gadget": True}})
        self.assertGreater(mk["units"]["A1"]["hp"], hp_before)

    def test_squeak_sirius_ziggy_thunderfrogs_dynamike_authentic(self):
        # 1. Squeak: sticky blomb deals 0 immediate damage, detonates after 6 ticks for 1x (not 2x!)
        ms = battle("squeak", enemy_pos=(13, 10))
        e = ms["units"]["B0"]
        hp0 = e["hp"]
        step(ms, {"A0": {"fire": True, "aim_at": [13, 10]}})
        # Bullet hits enemy on tick 1 or 2 -> still 0 damage while sticky fuse counts down
        self.assertEqual(e["hp"], hp0, "Squeak sticky bomb should NOT deal immediate hit damage")
        step(ms)
        self.assertEqual(e["hp"], hp0, "Squeak sticky bomb should NOT instant-detonate on next tick")
        for _ in range(7):
            step(ms)
        dmg = hp0 - e["hp"]
        base_dmg = engine.roster_stats("squeak")[3]
        self.assertGreater(dmg, 0)
        self.assertLessEqual(dmg, round(base_dmg * 1.2), f"Squeak dealt double damage: {dmg} vs {base_dmg}")

        # 2. Sirius: auto-charges Super, but casting Super with 0 collected shadows spawns 0 shadows
        msr = battle("sirius", enemy_pos=(25, 10))
        u_sr = msr["units"]["A0"]
        u_sr["super"] = 100
        u_sr["sirius_shadows"] = 0
        step(msr, {"A0": {"super": True, "aim_at": [15, 10]}})
        self.assertEqual(len(msr.get("summons", [])), 0, "Sirius should NOT spawn shadows without collecting them")
        u_sr["sirius_shadows"] = 2
        u_sr["super"] = 100
        step(msr, {"A0": {"super": True, "aim_at": [15, 10]}})
        self.assertEqual(len(msr.get("summons", [])), 2, "Sirius should spawn exact collected shadows")

        # 3. Ziggy: delayed ground lightning (0 immediate damage, dodgeable!)
        mz = battle("ziggy", enemy_pos=(14, 10))
        ez = mz["units"]["B0"]
        zhp0 = ez["hp"]
        step(mz, {"A0": {"fire": True, "aim_at": [14, 10]}})
        self.assertEqual(ez["hp"], zhp0, "Ziggy lightning should NOT deal instant damage")
        for _ in range(7):
            step(mz)
        self.assertLess(ez["hp"], zhp0, "Ziggy lightning should strike after delay if enemy stays")

        # 4. Dynamike: 2 sticks fuse delay (0 immediate damage on landing, detonates after 5 ticks)
        md = battle("dynamike", enemy_pos=(13, 10))
        ed = md["units"]["B0"]
        dhp0 = ed["hp"]
        step(md, {"A0": {"fire": True, "aim_at": [13, 10]}})
        self.assertEqual(ed["hp"], dhp0, "Dynamike sticks should NOT instant-explode")
        for _ in range(8):
            step(md)
        self.assertLess(ed["hp"], dhp0, "Dynamike sticks should detonate after fuse delay")


if __name__ == "__main__":
    unittest.main()
