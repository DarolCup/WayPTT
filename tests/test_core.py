import tempfile
import unittest
from pathlib import Path

from evdev import ecodes as e

from wayptt.core import Config, Gate


class GateTests(unittest.TestCase):
    def setUp(self):
        self.g = Gate(Config())

    def test_disabled_passes_side_button_when_reservation_is_disabled(self):
        self.g = Gate(Config(reserve_talk=False))
        self.assertFalse(self.g.event("m", e.BTN_SIDE, 1))
        self.assertFalse(self.g.event("m", e.BTN_SIDE, 0))
        self.assertFalse(self.g.muted)

    def test_reserved_button_never_navigates_when_ptt_is_off(self):
        for value in (1, 2, 0):
            self.assertTrue(self.g.event("m", e.BTN_SIDE, value))
            self.assertFalse(self.g.speaking)
            self.assertFalse(self.g.muted)
        self.assertFalse(self.g.event("m", e.BTN_EXTRA, 1))

    def test_super_u_toggle_ignores_autorepeat(self):
        self.g.event("k", e.KEY_LEFTMETA, 1)
        self.g.event("k", e.KEY_U, 1)
        self.assertTrue(self.g.muted)
        self.g.event("k", e.KEY_U, 2)
        self.assertTrue(self.g.enabled)
        self.g.event("k", e.KEY_U, 0)
        self.g.event("k", e.KEY_U, 1)
        self.assertFalse(self.g.enabled)

    def test_duplicate_interfaces_do_not_toggle_twice(self):
        self.g.event("k1", e.KEY_LEFTMETA, 1)
        self.g.event("k1", e.KEY_U, 1)
        self.g.event("k2", e.KEY_U, 1)
        self.assertTrue(self.g.enabled)
        self.g.event("k1", e.KEY_U, 0)
        self.g.event("k2", e.KEY_U, 0)
        self.g.event("k1", e.KEY_U, 1)
        self.assertFalse(self.g.enabled)

    def test_hold_consumes_press_repeat_release(self):
        self.g.mode(True)
        for value in (1, 2, 0):
            self.assertTrue(self.g.event("m", e.BTN_SIDE, value))
            self.assertEqual(self.g.muted, value == 0)
        self.assertFalse(self.g.event("m", e.BTN_EXTRA, 1))

    def test_off_while_held_does_not_leak_release(self):
        self.g.mode(True)
        self.g.event("m", e.BTN_SIDE, 1)
        self.g.mode(False)
        self.assertTrue(self.g.event("m", e.BTN_SIDE, 0))
        self.assertTrue(self.g.event("m", e.BTN_SIDE, 1))

    def test_enable_while_held_requires_fresh_press(self):
        self.g.event("m", e.BTN_SIDE, 1)
        self.g.mode(True)
        self.assertTrue(self.g.muted)
        self.assertTrue(self.g.event("m", e.BTN_SIDE, 0))
        self.assertTrue(self.g.muted)
        self.g.event("m", e.BTN_SIDE, 1)
        self.assertFalse(self.g.muted)

    def test_multiple_mice_and_disconnect(self):
        self.g.mode(True)
        self.g.event("m1", e.BTN_SIDE, 1)
        self.g.event("m2", e.BTN_SIDE, 1)
        self.g.forget("m1")
        self.assertFalse(self.g.muted)
        self.g.forget("m2")
        self.assertTrue(self.g.muted)

    def test_cross_keyboard_chord_and_unplug_clears_modifier(self):
        self.g.event("k1", e.KEY_LEFTMETA, 1)
        self.g.event("k2", e.KEY_U, 1)
        self.assertTrue(self.g.enabled)
        self.g.forget("k1")
        self.g.event("k2", e.KEY_U, 0)
        self.g.event("k2", e.KEY_U, 1)
        self.assertTrue(self.g.enabled)

    def test_config_validation_and_roundtrip(self):
        for kwargs in (
            {"talk": "bad"},
            {"toggle": "KEY_U"},
            {"toggle": 123},
            {"talk": "KEY_U"},
            {"audio_scope": "bogus"},
            {"toggle": "KEY_A+KEY_U"},
            {"devices": "bad"},
            {"reserve_talk": "true"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Config(**kwargs)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.toml"
            c = Config(devices=("/dev/input/by-id/test",))
            c.save(path)
            loaded = Config.load(path)
            self.assertEqual(loaded.toggle, c.toggle)
            self.assertEqual(list(loaded.devices), list(c.devices))


if __name__ == "__main__":
    unittest.main()
