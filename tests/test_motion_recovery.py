import unittest
from auraflow.camera_optimizer import motion_exposure_ok
from auraflow.handsfree import HandsFree
from auraflow.gestures import Pose

def point(x,ratio=.8,hand='Right'):
    return Pose('point',ratio,hand=hand,palm=(x,.6),fingertip=(x,.4),point_hint=True)

class MotionTests(unittest.TestCase):
    def test_same_fps_short_shutter_accepted_if_quality_ok(self):
        b=dict(fps=30,brightness=100,contrast=60,gap_p95_ms=40)
        self.assertTrue(motion_exposure_ok(dict(fps=30,brightness=80,contrast=50,gap_p95_ms=42),b))
        self.assertFalse(motion_exposure_ok(dict(fps=30,brightness=20,contrast=10,gap_p95_ms=42),b))
        self.assertFalse(motion_exposure_ok(dict(fps=15,brightness=80,contrast=50,gap_p95_ms=42),b))
    def start(self):
        r=HandsFree(drag_enabled=True); r.motion_recovery=True; r.single.cursor_smooth=0
        r.update([point(.3)],0); r.update([point(.3)],.2)
        return r
    def test_short_dropout_rebases_without_jump(self):
        r=self.start()
        self.assertEqual(r.update([],.26),[])
        self.assertEqual(r.update([],.32),[])
        a=r.update([point(.42)],.37)
        self.assertEqual(a[0].name,'move')
        self.assertEqual(a[0].value,(.3,.4))
        self.assertEqual(r.recovered_points,1)
        self.assertGreater(r.update([point(.44)],.40)[0].value[0],.3)
    def test_missing_hand_cannot_create_click(self):
        r=self.start()
        r.update([],.26)
        self.assertEqual(r.update([point(.31,.1)],.32),[])
        self.assertEqual(r.update([point(.31,.1)],.55),[])
        self.assertIsNone(r.drag)
