"""Absolute index-tip mapping, calibration and gesture isolation."""
import unittest
from auraflow.gestures import GestureEngine, Pose, analyze, preview_to_screen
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
        engine.cursor_origin = (.5, .5)
        x, y = engine.cursor_target(Pose('point', fingertip=(.6, .4)))
        self.assertAlmostEqual(x, .85)
        self.assertAlmostEqual(y, .37)

    def test_center_and_bounds(self):
        engine = GestureEngine('Pointer')
        engine.cursor_gain = 5
        engine.cursor_origin = (.5, .5)
        self.assertEqual(engine.cursor_target(Pose('point', fingertip=(.5, .5))), (.5, .5))
        self.assertEqual(engine.cursor_target(Pose('point', fingertip=(0, 1))), (.005, .995))

    def test_live_gain_and_zero_smoothing(self):
        engine = GestureEngine('Pointer')
        engine.cursor_smooth = 0
        pose = Pose('point', .7, fingertip=(.6, .6))
        engine.update(pose, 0)
        self.assertEqual(engine.update(pose, .2)[0].value, (.6, .6))
        engine.cursor_gain = 2
        moved = Pose('point', .7, fingertip=(.65, .65))
        x, y = engine.update(moved, .23)[0].value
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

    def test_first_confirmed_frame_is_unscaled_at_every_gain(self):
        for gain in (.5, 1, 3, 5):
            engine = GestureEngine('Pointer')
            engine.cursor_gain = gain
            engine.update(Pose('point', .7, fingertip=(.2, .2)), 0)
            first = engine.update(Pose('point', .7, fingertip=(.31, .67)), .2)
            self.assertEqual(first[0].value, (.31, .67))

    def test_reactivation_preserves_cursor_and_amplifies_displacement(self):
        engine = GestureEngine('Pointer')
        engine.cursor_gain = 3
        engine.cursor_smooth = 0
        engine.update(Pose('point', .7, fingertip=(.3, .4)), 0)
        self.assertEqual(engine.update(Pose('point', .7, fingertip=(.3, .4)), .2)[0].value, (.3, .4))
        x, y = engine.update(Pose('point', .7, fingertip=(.4, .45)), .23)[0].value
        self.assertAlmostEqual(x, .6)
        self.assertAlmostEqual(y, .55)
        engine.update(None, .25)
        engine.update(Pose('point', .7, fingertip=(.8, .3)), .3)
        self.assertEqual(engine.update(Pose('point', .7, fingertip=(.8, .3)), .51)[0].value, (x, y))
        moved = engine.update(Pose('point', .7, fingertip=(.82, .31)), .54)[0].value
        self.assertAlmostEqual(moved[0], x + .06)
        self.assertAlmostEqual(moved[1], y + .03)

    def test_either_hand_can_move_and_click_without_switching_jump(self):
        router = HandsFree()
        router.single.cursor_gain = 4
        router.single.cursor_smooth = 0
        for hand, start, xy in [('Left', 0, (.25, .65)), ('Right', .7, (.75, .35))]:
            pose = Pose('point', .7, hand=hand, fingertip=xy)
            router.update([pose], start)
            first = router.update([pose], start + .2)
            self.assertEqual(first[0].value, (.25, .65))
            closed = Pose('point', .1, hand=hand, fingertip=(.5, .5))
            self.assertEqual(router.update([closed], start + .23), [])
            self.assertEqual([a.name for a in router.update([closed], start + .43)], ['click'])

    def test_two_hands_suppress_pointer(self):
        router = HandsFree()
        poses = [Pose('point', .7, hand='Left'), Pose('point', .7, hand='Right')]
        for i in range(30):
            self.assertEqual(router.update(poses, i/30), [])

    def test_preview_projection_uses_image_rectangle_not_whole_window(self):
        # A letterboxed preview at desktop (240, 160), size 640 x 480.
        x, y = preview_to_screen((.25, .5), (240, 160, 640, 480), (0, 0, 1921, 1081))
        self.assertAlmostEqual(x, 400 / 1920)
        self.assertAlmostEqual(y, 400 / 1080)

    def test_preview_origin_overrides_camera_coordinates_at_any_gain(self):
        for gain in (.5, 1, 5):
            engine = GestureEngine('Pointer')
            engine.cursor_gain = gain
            engine.update(Pose('point', .7, fingertip=(.3, .7), screen_fingertip=(.6, .4)), 0)
            pose = Pose('point', .7, fingertip=(.32, .72), screen_fingertip=(.61, .42))
            self.assertEqual(engine.update(pose, .2)[0].value, (.61, .42))

    def test_preview_displacement_uses_sensitivity_after_activation(self):
        engine = GestureEngine('Pointer')
        engine.cursor_gain = 3
        engine.cursor_smooth = 0
        pose = Pose('point', .7, fingertip=(.3, .3), screen_fingertip=(.4, .5))
        engine.update(pose, 0)
        self.assertEqual(engine.update(pose, .2)[0].value, (.4, .5))
        moved = Pose('point', .7, fingertip=(.4, .4), screen_fingertip=(.45, .54))
        x, y = engine.update(moved, .23)[0].value
        self.assertAlmostEqual(x, .55)
        self.assertAlmostEqual(y, .62)
        # Changing coordinate spaces must preserve the current cursor.
        camera_only = Pose('point', .7, fingertip=(.2, .3))
        self.assertEqual(engine.update(camera_only, .26)[0].value, (x, y))

    def test_projection_outside_primary_screen_is_unavailable(self):
        self.assertIsNone(preview_to_screen((.5, .5), (2200, 0, 640, 480), (0, 0, 1920, 1080)))

    def test_pinch_click_and_release_preserve_cursor_at_high_gain(self):
        engine = GestureEngine('Pointer')
        engine.cursor_gain = 4
        engine.cursor_smooth = 0
        def p(x, ratio=.7, preview=True):
            return Pose('point', ratio, fingertip=(x, .4),
                        screen_fingertip=(x, .4) if preview else None)
        engine.update(p(.25), 0)
        engine.update(p(.25), .2)
        destination = engine.update(p(.35), .23)[0].value
        self.assertAlmostEqual(destination[0], .65)
        self.assertEqual(engine.update(p(.3, .34), .26), [])
        self.assertEqual(engine.update(p(.28, .1), .29), [])
        click = engine.update(p(.28, .1), .49)[0]
        self.assertEqual((click.name, click.value), ('click', destination))
        self.assertEqual(engine.update(p(.27, .1), .52), [])
        self.assertEqual(engine.update(p(.29), .55)[0].value, destination)
        after = engine.update(p(.31), .58)[0].value
        self.assertAlmostEqual(after[0], .73)
        self.assertAlmostEqual(after[1], .4)

    def test_short_pose_flicker_during_pinch_preserves_session(self):
        for hand in ('Left', 'Right'):
            router = HandsFree()
            router.single.cursor_gain = 3
            router.single.cursor_smooth = 0
            def p(x, ratio=.7, kind='point'):
                return Pose(kind, ratio, hand=hand, fingertip=(x, .4))
            router.update([p(.2)], 0)
            router.update([p(.2)], .2)
            destination = router.update([p(.3)], .23)[0].value
            self.assertEqual(router.update([p(.25, .34)], .26), [])
            self.assertEqual(router.update([p(.24, .4, 'neutral')], .29), [])
            self.assertEqual(router.update([p(.24, .1)], .32), [])
            click = router.update([p(.24, .1)], .52)[0]
            self.assertEqual((click.name, click.value), ('click', destination))
            self.assertEqual(router.update([p(.26)], .55)[0].value, destination)
            router.update([], .58)
            router.update([p(.7)], .61)
            self.assertEqual(router.update([p(.7)], .82)[0].value, destination)

    def test_pinch_survives_preview_visibility_change_and_setting_change(self):
        engine = GestureEngine('Pointer')
        engine.cursor_gain = 3
        engine.cursor_smooth = 0
        pose = Pose('point', .7, fingertip=(.3, .3), screen_fingertip=(.4, .5))
        engine.update(pose, 0)
        destination = engine.update(pose, .2)[0].value
        closed = Pose('point', .1, fingertip=(.2, .3))
        engine.update(closed, .23)
        self.assertEqual(engine.update(closed, .43)[0].value, destination)
        engine.cursor_gain = 5
        engine.cursor_offset_x = .1
        engine.freeze_cursor()
        reopened = Pose('point', .7, fingertip=(.25, .35))
        self.assertEqual(engine.update(reopened, .46)[0].value, destination)

    def test_sustained_other_pose_ends_pointer_session(self):
        router = HandsFree()
        point = Pose('point', .7, hand='Right', fingertip=(.2, .4))
        router.update([point], 0)
        router.update([point], .2)
        other = Pose('neutral', hand='Right')
        router.update([other], .23)
        router.update([other], .43)
        new = Pose('point', .7, hand='Right', fingertip=(.8, .4))
        router.update([new], .46)
        self.assertEqual(router.update([new], .67)[0].value, (.2, .4))

    def test_early_pinch_motion_does_not_displace_click_at_high_gain(self):
        for hand in ('Left', 'Right'):
            router = HandsFree()
            router.single.cursor_gain = 5
            router.single.cursor_smooth = 0
            def p(x, ratio=.85):
                return Pose('point', ratio, hand=hand, fingertip=(x, .4),
                            index_extension=1.0 - max(0, .85-ratio))
            router.update([p(.25)], 0)
            router.update([p(.25)], .2)
            destination = router.update([p(.35)], .23)[0].value
            # Early evidence records the aim without falsely freezing open movement.
            for time, ratio, x in [(.26,.81,.34),(.29,.7,.32)]:
                self.assertEqual([a.name for a in router.update([p(x, ratio)], time)], ['move'])
            for time, ratio, x in [(.32,.5,.30),(.35,.1,.28)]:
                self.assertEqual(router.update([p(x, ratio)], time), [])
            click = router.update([p(.28, .1)], .55)[0]
            self.assertEqual((click.name, click.value), ('click', destination))
            for time, ratio, x in [(.58,.45,.29),(.61,.65,.31),(.64,.79,.33)]:
                self.assertEqual(router.update([p(x, ratio)], time), [])
            self.assertEqual(router.update([p(.34,.84)], .67)[0].value, destination)
            self.assertGreater(router.update([p(.35,.84)], .70)[0].value[0], destination[0])

    def test_first_activation_only_and_resume_actual_desktop_position(self):
        engine = GestureEngine('Pointer')
        engine.cursor_smooth = 0
        engine.cursor_gain = 2
        engine.read_cursor_position = lambda: (.7, .6)
        def p(x): return Pose('point', .8, fingertip=(x, .4))
        engine.update(p(.25), 0)
        self.assertEqual(engine.update(p(.25), .2)[0].value, (.25, .4))
        engine.reset()
        engine.update(p(.8), .5)
        self.assertEqual(engine.update(p(.8), .71)[0].value, (.7, .6))
        moved = engine.update(p(.85), .74)[0].value
        self.assertAlmostEqual(moved[0], .8)
        self.assertAlmostEqual(moved[1], .6)

    def test_tracking_gap_and_two_hands_preserve_cursor(self):
        router = HandsFree()
        router.single.cursor_smooth = 0
        def p(x, hand='Right'): return Pose('point', .8, hand=hand, fingertip=(x, .4))
        router.update([p(.3)], 0)
        router.update([p(.3)], .2)
        destination = router.update([p(.45)], .23)[0].value
        router.update([p(.8)], 1)
        self.assertEqual(router.update([p(.8)], 1.2+ .01)[0].value, destination)
        router.update([p(.7), p(.2,'Left')], 1.24)
        router.update([p(.2,'Left')], 1.27)
        self.assertEqual(router.update([p(.2,'Left')], 1.48)[0].value, destination)
        router.reset()
        router.update([p(.7)], 1.6)
        self.assertEqual(router.update([p(.7)], 1.81)[0].value, destination)

    def test_reactivation_uses_tip_not_knuckle_and_retains_offset(self):
        engine = GestureEngine('Pointer')
        engine.cursor_smooth = 0
        engine.cursor_offset_x = .1
        def p(x, k): return Pose('point', .8, pointer=(k,.4), fingertip=(x,.4))
        engine.update(p(.2,.1),0)
        first=engine.update(p(.2,.1),.2)[0].value
        engine.update(None,.23)
        engine.update(p(.7,.2),.26)
        self.assertEqual(engine.update(p(.7,.2),.47)[0].value,first)
        self.assertEqual(engine.update(p(.7,.8),.5)[0].value,first)
        self.assertAlmostEqual(engine.update(p(.75,.8),.53)[0].value[0],first[0]+.05)

    def test_router_reset_preserves_settings(self):
        router = HandsFree()
        router.single.cursor_gain = 3
        router.reset()
        self.assertEqual(router.single.cursor_gain, 3)


if __name__ == '__main__':
    unittest.main()
