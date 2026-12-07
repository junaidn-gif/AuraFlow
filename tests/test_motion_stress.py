import math
import random
import unittest
from auraflow.gestures import GestureEngine, Pose
from auraflow.cursor_filter import smooth_cursor


class MotionStressTests(unittest.TestCase):
    def test_adaptive_filter_reduces_noise_and_tracks_motion(self):
        rng=random.Random(123)
        current=(.5,.5)
        raw=[]; filtered=[]
        for i in range(300):
            target=(.5+rng.uniform(-.006,.006),.5+rng.uniform(-.006,.006))
            raw.append(math.dist(target,(.5,.5)))
            current=smooth_cursor(current,target,5,5,1/30,.1)
            filtered.append(math.dist(current,(.5,.5)))
        self.assertLess(sum(filtered),sum(raw)*.65)
        current=(.2,.2)
        for _ in range(6):
            current=smooth_cursor(current,(.8,.8),1,1,1/30,.1)
        self.assertGreater(current[0],.77)

    def test_zero_smoothing_exact(self):
        self.assertEqual(smooth_cursor((.3,.3),(.65,.2),5,5,1/30,0),(.65,.2))

    def test_continuous_movement_with_noisy_ratio_at_every_gain(self):
        for gain in (.5,1,2,5):
            for fps in (15,30,60):
                engine=GestureEngine('Pointer')
                engine.cursor_gain=gain
                engine.cursor_smooth=0
                frames=5*fps
                moves=[]
                rng=random.Random(12)
                for i in range(frames):
                    t=i/fps
                    x=.25+.04*math.sin(t*2)
                    ratio=.8+.025*math.sin(t*7)+rng.uniform(-.008,.008)
                    pose=Pose('point',ratio,fingertip=(x,.4),index_extension=1+.005*math.sin(t))
                    actions=engine.update(pose,t)
                    if t>=.18:
                        self.assertEqual([a.name for a in actions],['move'],(gain,fps,i))
                        moves.append(actions[0].value)
                self.assertGreater(max(x for x,y in moves)-min(x for x,y in moves),.06*gain)
    
    def test_repeated_clicks_preserve_target_and_resume(self):
        for gain in (1,3,5):
            e=GestureEngine('Pointer')
            e.cursor_gain=gain
            e.cursor_smooth=0
            def p(x,ratio=.8,ext=1):
                return Pose('point',ratio,fingertip=(x,.4),index_extension=ext)
            e.update(p(.3),0)
            e.update(p(.3),.2)
            for i in range(8):
                t=.23+i*.6
                dest=e.update(p(.32),t)[0].value
                self.assertEqual([a.name for a in e.update(p(.30,.75,.94),t+.03)],['move'])
                self.assertEqual(e.update(p(.28,.5,.8),t+.06),[])
                self.assertEqual(e.update(p(.27,.1,.6),t+.09),[])
                click=e.update(p(.27,.1,.6),t+.29)[0]
                self.assertEqual((click.name,click.value),('click',dest))
                self.assertEqual(e.update(p(.29,.5,.8),t+.32),[])
                self.assertEqual(e.update(p(.3),t+.35)[0].value,dest)

    def test_open_hand_perspective_and_curl_do_not_freeze_motion(self):
        for fps in (15,30,60):
            e=GestureEngine('Pointer')
            e.cursor_gain=3
            e.cursor_smooth=.08
            for i in range(10*fps):
                t=i/fps
                ratio=.78+.13*math.sin(7*t)
                ext=.95+.10*math.sin(7*t)
                pose=Pose('point',ratio,fingertip=(.4+.04*math.sin(2*t),.5),
                          index_extension=ext)
                acts=e.update(pose,t)
                if t>=.18:
                    self.assertEqual([a.name for a in acts],['move'],(fps,t))

    def test_edge_reversal_does_not_require_unwinding_overshoot(self):
        e=GestureEngine('Pointer')
        e.cursor_gain=5
        e.cursor_smooth=0
        def p(x): return Pose('point',.8,fingertip=(x,.5))
        e.update(p(.5),0)
        e.update(p(.5),.2)
        self.assertAlmostEqual(e.update(p(.8),.23)[0].value[0],.995)
        self.assertAlmostEqual(e.update(p(.9),.26)[0].value[0],.995)
        self.assertAlmostEqual(e.update(p(.89),.29)[0].value[0],.945)
        self.assertAlmostEqual(e.update(p(.1),.32)[0].value[0],.005)
        self.assertAlmostEqual(e.update(p(.11),.35)[0].value[0],.055)

    def test_small_continuous_motion_has_no_filter_deadband(self):
        current=(.5,.5)
        for i in range(1,10):
            target=(.5+i*.0001,.5)
            updated=smooth_cursor(current,target,1,1,1/30,.1)
            self.assertGreater(updated[0],current[0])
            current=updated
