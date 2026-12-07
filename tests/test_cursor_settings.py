"""Absolute index-tip mapping, calibration and gesture isolation."""
import unittest
from auraflow.gestures import GestureEngine, Pose, analyze
from auraflow.demo import landmarks
from auraflow.handsfree import HandsFree


class CursorSettingsTests(unittest.TestCase):
    def test_landmark_8_drives_cursor_not_knuckle(self):
        points = landmarks('point', .7)
        pose = analyze(points, hand='Right')
        self.assertEqual(pose.fingertip, points[8])
        self.assertEqual(pose.pointer, points[5])
        x, y = GestureEngine('Pointer').cursor_target(pose)
        self.assertAlmostEqual(x, points[8][0])
        self.assertAlmostEqual(y, points[8][1])

    def test_gain_and_offsets_are_independent(self):
        engine = GestureEngine('Pointer')
        engine.cursor_gain = 2
        engine.cursor_gain_x = 1.5
        engine.cursor_gain_y = .5
        engine.cursor_offset_x = .05
        engine.cursor_offset_y = -.03
        x, y = engine.cursor_target(Pose('point', fingertip=(.6, .4)))
        self.assertAlmostEqual(x, .85)
        self.assertAlmostEqual(y, .37)

    def test_center_and_bounds(self):
        engine = GestureEngine('Pointer')
        engine.cursor_gain = 5
        self.assertEqual(engine.cursor_target(Pose('point', fingertip=(.5, .5))), (.5, .5))
        self.assertEqual(engine.cursor_target(Pose('point', fingertip=(0, 1))), (.005, .995))

    def test_live_gain_and_zero_smoothing(self):
        engine = GestureEngine('Pointer')
        engine.cursor_smooth = 0
        pose = Pose('point', .7, fingertip=(.6, .6))
        engine.update(pose, 0)
        self.assertEqual(engine.update(pose, .2)[0].value, (.6, .6))
        engine.cursor_gain = 2
        x, y = engine.update(pose, .23)[0].value
        self.assertAlmostEqual(x, .7)
        self.assertAlmostEqual(y, .7)

    def test_pinch_does_not_move_or_repeat(self):
        engine = GestureEngine('Pointer')
        engine.update(Pose('point', .7, fingertip=(.5, .5)), 0)
        engine.update(Pose('point', .7, fingertip=(.5, .5)), .2)
        closed = Pose('point', .1, fingertip=(.9, .9))
        self.assertEqual(engine.update(closed, .23), [])
        engine.cursor_gain = 3
        engine.cursor = None
        self.assertEqual([a.name for a in engine.update(closed, .43)], ['click'])
        self.assertEqual(engine.update(closed, .5), [])

    def test_router_reset_preserves_settings(self):
        router = HandsFree()
        router.single.cursor_gain = 3
        router.reset()
        self.assertEqual(router.single.cursor_gain, 3)


if __name__ == '__main__':
    unittest.main()
