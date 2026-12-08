import math
import unittest

import sim2d as engine


def battle(hero, enemy_pos=(23, 10)):
    match = engine.make_match("hard-rock-mine", 17, "A")
    match["phase"] = "battle"
    match["geometry"].update(walls=[], water=[], cover=[])
    for uid, name, position in (("A0", hero, (10, 10)), ("B0", "colt", enemy_pos)):
        match["units"][uid] = engine.init_unit(uid, name, match["mode"], match)
        match["units"][uid]["pos"] = list(position)
    return match


def step(match, actions=None):
    for side in engine.SIDES:
        engine.submit(match, side, {
            "revision": match["revision"],
            "actions": (actions or {}) if side == "A" else {},
        })
    return match["turns"][-1]["frames"][-1]


def cast(match):
    match["units"]["A0"]["super"] = 100
    return step(match, {"A0": {"aim_at": [22, 10], "super": True}})


class MovementTests(unittest.TestCase):
    def test_rush_advances_over_multiple_replay_frames(self):
        for hero, end in (("darryl", 16.5), ("trunk", 14.6)):
            with self.subTest(hero=hero):
                match = battle(hero)
                first = cast(match)
                positions = [first["units"]["A0"]["pos"][0]]
                while "rush" in match["units"]["A0"] and len(positions) < 8:
                    positions.append(step(match)["units"]["A0"]["pos"][0])
                self.assertEqual(positions[:3], [10, 12, 14])
                self.assertAlmostEqual(positions[-1], end)
                self.assertNotIn("rush", match["units"]["A0"])
                self.assertEqual(first["units"]["A0"]["pos"], [10, 10])

    def test_wall_added_mid_rush_is_solid_on_next_tick(self):
        for hero in ("darryl", "trunk"):
            with self.subTest(hero=hero):
                match = battle(hero, enemy_pos=(13.6, 10))
                enemy = match["units"]["B0"]
                enemy["gear_shield"] = 0
                initial_hp = enemy["hp"]
                cast(match)
                before = step(match)
                self.assertEqual(before["units"]["A0"]["pos"], [12, 10])
                self.assertTrue(engine.place_wall(match, [13, 9, .1, 2]))
                after = step(match)
                self.assertFalse(before["walls"])
                self.assertEqual(after["walls"], [[13, 9, .1, 2]])
                x = after["units"]["A0"]["pos"][0]
                if hero == "darryl":
                    self.assertLess(x, 12)
                    self.assertEqual(after["units"]["A0"]["rush"]["direction"], [-1, 0])
                    self.assertEqual(enemy["hp"], initial_hp)
                else:
                    self.assertAlmostEqual(x, 12.545)
                    self.assertNotIn("rush", match["units"]["A0"])
                    self.assertEqual(enemy["hp"], initial_hp)

    def test_rolling_knockback_cannot_push_target_through_wall(self):
        match = battle("darryl", enemy_pos=(12, 10))
        target = match["units"]["B0"]
        target["gear_shield"] = 0
        hp = target["hp"]
        self.assertTrue(engine.place_wall(match, [13, 9, .1, 2]))
        cast(match)
        step(match)
        self.assertAlmostEqual(target["pos"][0], 12.545)
        self.assertLess(target["hp"], hp)
        hit_hp = target["hp"]
        step(match)
        self.assertEqual(target["hp"], hit_hp)

    def test_knockback_caps_at_world_boundary(self):
        match = battle("trunk")
        unit = match["units"]["A0"]
        unit["pos"] = [engine.WIDTH - 1, 10]
        engine.knockback(match, unit, [5, 0], 3)
        self.assertAlmostEqual(unit["pos"][0], engine.WIDTH - engine.RADIUS - engine.CONTACT_GAP)
        engine.knockback(match, unit, [-1, 0], 1)
        self.assertAlmostEqual(unit["pos"][0], engine.WIDTH - engine.RADIUS - engine.CONTACT_GAP - 1)

    def test_diagonal_sweep_reports_both_axes_at_corner(self):
        match = battle("trunk")
        self.assertTrue(engine.place_wall(match, [13, 13, 1, 1]))
        c = math.sqrt(.5)
        endpoint, _, axes = engine.sweep_displacement(match, [12, 12], [c, c], 3)
        self.assertEqual(axes, (0, 1))
        self.assertAlmostEqual(endpoint[0], endpoint[1])
        self.assertLess(endpoint[0], 13 - engine.RADIUS)

    def test_crowd_control_interrupts_ongoing_rush(self):
        match = battle("trunk")
        cast(match)
        step(match)
        unit = match["units"]["A0"]
        unit["stun_until"] = match["tick"] + 5
        frame = step(match)
        self.assertEqual(frame["units"]["A0"]["pos"], [12, 10])
        self.assertNotIn("rush", unit)

    def test_wall_placement_rejects_occupied_reserved_and_invalid_rectangles(self):
        match = battle("trunk")
        mine_x, mine_y = match["geometry"]["mine"]
        match["geometry"]["water"] = [[7, 7, 1, 1]]
        for rect in ([10, 10, 1, 1], [mine_x, mine_y, 1, 1], [7.5, 7, 1, 1],
                     [float("nan"), 5, 1, 1], [engine.WIDTH - .5, 4, 1, 1]):
            with self.subTest(rect=rect):
                self.assertFalse(engine.place_wall(match, rect))
        self.assertEqual(match["geometry"]["walls"], [])
        self.assertTrue(engine.place_wall(match, [12, 7, 1, 1]))
        self.assertFalse(engine.place_wall(match, [12.5, 7, 1, 1]))
        self.assertLessEqual(engine.wall_entry(match, [10, 7.5], [14, 7.5]), 1)


if __name__ == "__main__":
    unittest.main()
