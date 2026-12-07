import math
import unittest
from auraflow.demo import landmarks
from auraflow.gestures import Pose, analyze, Action
from auraflow.handsfree import HandsFree


def point(x, kind='point', ratio=.8, hint=True, hand='Right'):
    return Pose(kind, ratio, palm=(x,.6), hand=hand, fingertip=(x,.4),
                index_extension=1.0, point_hint=hint)


class PointerContinuityTests(unittest.TestCase):
    def start(self, hand='Right'):
        r=HandsFree(drag_enabled=True)
        r.single.cursor_smooth=0
        r.update([point(.3, hand=hand)],0)
        r.update([point(.3, hand=hand)],.2)
        return r

    def test_borderline_finger_geometry_is_reported_as_hint(self):
        points=landmarks('point',.8)
        # Ring finger tip between its confidently folded and extended positions.
        found=False
        for i in range(101):
            q=list(points)
            q[16]=(points[16][0],.40+i*.001)
            pose=analyze(q, hand='Right')
            if pose.kind=='neutral' and pose.point_hint:
                found=True
                break
        self.assertTrue(found)

    def test_borderline_geometry_continues_tip_motion(self):
        for hand in ('Left','Right'):
            r=self.start(hand)
            for i in range(1,21):
                x=.3+i*.004
                kind='neutral' if i%2 else 'point'
                a=r.update([point(x,kind,hand=hand)],.2+i/30)
                self.assertEqual([v.name for v in a],['move'])
                self.assertAlmostEqual(a[0].value[0],x)
            self.assertIsNone(r.drag)

    def test_brief_missing_sample_resumes_without_rearming_delay(self):
        r=self.start()
        self.assertEqual(r.update([], .23), [])
        a=r.update([point(.32)], .26)
        self.assertEqual([v.name for v in a],['move'])
        self.assertAlmostEqual(a[0].value[0],.32)

    def test_missing_sample_cannot_complete_a_click(self):
        r=self.start()
        r.update([point(.29,ratio=.1)],.23)
        r.update([], .26)
        self.assertEqual(r.update([point(.28,ratio=.1)],.29),[])
        self.assertEqual(r.update([point(.28,ratio=.1)],.50),[])
        self.assertIsNone(r.drag)

    def test_long_dropout_resumes_from_last_cursor_not_fingertip(self):
        r=self.start()
        r.update([], .23)
        r.update([], .37)
        r.update([point(.8)], .40)
        self.assertEqual(r.update([point(.8)], .61),[Action('move',(.3,.4))])

    def test_clear_other_gestures_and_two_hands_not_overridden(self):
        for poses in ([point(.32,'peace')], [point(.32,'adjust')],
                      [point(.32),point(.6,hand='Left')]):
            r=self.start()
            self.assertFalse(any(v.name=='move' for v in r.update(poses,.23)))

    def test_no_new_pointer_from_ambiguous_pose(self):
        r=HandsFree(drag_enabled=True)
        for i in range(30):
            self.assertFalse(any(a.name=='move' for a in
                                 r.update([point(.3,'neutral')],i/30)))
