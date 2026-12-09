import unittest

import sim2d as e
from test_sim2d_movement import battle, step


def projectile(match, start, direction, damage=100, side="B"):
    match["bullets"].append(dict(pos=list(start), origin=list(start), vec=direction,
        left=7, speed=5, damage=damage, side=side, owner=side+"0", hero="colt"))


def ally(match, hero="colt"):
    unit = e.init_unit("A1", hero, match["mode"], match)
    unit["pos"] = [11.5, 10]
    match["units"]["A1"] = unit
    return unit


class PassiveTests(unittest.TestCase):
    def test_gigi_swept_projectile_once_and_occlusion(self):
        for side, wall, expected in (("B", False, 7.8), ("A", False, 0), ("B", True, 0)):
            with self.subTest(side=side, wall=wall):
                match = battle("gigi")
                if wall:
                    match["geometry"]["walls"] = [[7, 10.5, .5, 1]]
                projectile(match, [6, 11], [1, 0], side=side)
                for _ in range(8):
                    step(match)
                self.assertEqual(match["units"]["A0"]["super"], expected)

    def test_bolt_speed_charge_stop_and_restart(self):
        match = battle("bolt")
        u = match["units"]["A0"]
        for _ in range(15):
            step(match, {"A0":{"move_to":[32,10]}})
        self.assertAlmostEqual(u["vel"][0], 5.45, places=2)
        charge = u["super"]
        self.assertGreater(charge, 0)
        step(match)
        self.assertEqual(u["super"], charge)
        step(match, {"A0":{"move_to":[32,10]}})
        self.assertAlmostEqual(u["vel"][0], 1.817, places=2)

    def test_pearl_heat_damage_and_expenditure(self):
        volleys = []
        for ticks in (0, 45):
            match = battle("pearl")
            for _ in range(ticks):
                step(match)
            u = match["units"]["A0"]
            step(match, {"A0":{"aim_at":[22,10],"fire":True}})
            volleys.append([b["damage"] for b in match["bullets"]])
            self.assertEqual(len(volleys[-1]), 6)
            if ticks:
                self.assertAlmostEqual(u["heat"], 1-6*.38/9)
                u["super"] = 100
                prev = u["heat"]
                step(match, {"A0":{"super":True,"aim_at":[20,10]}})
                self.assertLess(u["heat"], prev)
        self.assertGreater(min(volleys[1]), max(volleys[0]))

    def test_rt_crosses_water_only_after_split(self):
        match = battle("rt")
        match["geometry"]["water"] = [[11,9,2,2]]
        u = match["units"]["A0"]
        move = {"A0":{"move_to":[14,10]}}
        for _ in range(5):
            step(match, move)
        self.assertLess(u["pos"][0], 11)
        origin = u["pos"][:]
        u["super"] = 100
        step(match, {"A0":{"aim_at":[18,10],"super":True}})
        for _ in range(5):
            step(match, move)
        self.assertGreater(u["pos"][0], 12)
        u["super"] = 100
        step(match, {"A0":{"aim_at":[18,10],"super":True}})
        self.assertEqual(u["pos"], origin)
        self.assertFalse(e.walks_on_water(u))

    def test_actual_healing_and_proximity(self):
        for h in ("doug","berry","glowy"):
            for hp_loss in (0,100):
                with self.subTest(hero=h, loss=hp_loss):
                    match = battle(h)
                    friend = ally(match)
                    friend["hp"] -= hp_loss
                    step(match, {"A0":{"fire":True,"aim_at":friend["pos"]}})
                    self.assertEqual(friend["hp"], e.roster_stats("colt")[0])
                    self.assertEqual(match["units"]["A0"]["super"] > 0, bool(hp_loss))
        match = battle("buster")
        step(match)
        self.assertEqual(match["units"]["A0"]["super"], 0)
        ally(match)
        step(match)
        self.assertGreater(match["units"]["A0"]["super"], 0)

    def test_damage_taken_in_match(self):
        for h in e.ROSTER:
            if "tank_charge" not in e.hero_mechs(h):
                continue
            with self.subTest(hero=h):
                match = battle(h)
                u = match["units"]["A0"]
                u["gear_shield"] = 0
                projectile(match, [11,10], [-1,0], damage=1000)
                step(match)
                self.assertGreater(u["super"], 0)
                self.assertLess(u["hp"], e.roster_stats(h)[0])

    def test_every_brawler_walks_in_battle_and_obeys_water(self):
        swimmers = {"alli","angelo","eve","juju","shade","wendy"}
        for hero in e.ROSTER:
            with self.subTest(hero=hero):
                match = battle(hero)
                u = match["units"]["A0"]
                self.assertEqual(u["hp"], e.ROSTER[hero]["stats"]["health"])
                match["geometry"]["water"] = [[12,9,2,2]]
                for _ in range(8):
                    step(match, {"A0":{"move_to":[16,10]}})
                self.assertGreater(u["pos"][0], 10)
                self.assertEqual(u["pos"][0] > 12, hero in swimmers)

    def test_wendy_shield_and_clancy_tokens(self):
        match = battle("wendy")
        u = match["units"]["A0"]
        u["gear_shield"] = 0
        initial = u["personal_shield"]
        projectile(match, [11,10], [-1,0], damage=500)
        step(match)
        self.assertEqual(u["personal_shield"], initial-500)
        self.assertGreater(u["super"], 0)
        self.assertEqual(u["hp"], e.roster_stats("wendy")[0])
        match = battle("clancy", enemy_pos=(12,10))
        step(match, {"A0":{"fire":True,"aim_at":[12,10]}})
        for _ in range(4):
            step(match)
        self.assertEqual(match["units"]["A0"]["tokens"], 1)

    def test_partner_approach_and_pursuit(self):
        for hero,partner in (("rey","ruby"),("ruby","rey")):
            match = battle(hero)
            friend = ally(match, partner)
            friend["pos"] = [18,10]
            step(match, {"A0":{"move_to":[18,10]}})
            toward = match["units"]["A0"]["vel"][0]
            step(match, {"A0":{"move_to":[4,10]}})
            away = abs(match["units"]["A0"]["vel"][0])
            self.assertAlmostEqual(toward/away, 1.1, places=2)
        match = battle("alli", enemy_pos=(14,10))
        step(match, {"A0":{"move_to":[18,10]}})
        speed = match["units"]["A0"]["vel"][0]
        match["units"]["B0"]["hp"] = 100
        step(match, {"A0":{"move_to":[18,10]}})
        self.assertAlmostEqual(match["units"]["A0"]["vel"][0]/speed, 1.3, places=2)
