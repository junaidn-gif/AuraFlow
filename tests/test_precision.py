import math
import random
import unittest
from auraflow.cursor_filter import PrecisionFilter
from auraflow.performance import PerformancePolicy, profile, inference_size, camera_attempts, open_camera
from unittest.mock import Mock
from auraflow.gestures import GestureEngine, Pose


class PrecisionTests(unittest.TestCase):
    def test_filter_noise_suppression_at_different_frame_rates(self):
        for fps in (15,30,60,100):
            rng=random.Random(42)
            f=PrecisionFilter()
            cur=(.5,.5)
            raw=filtered=0
            for _ in range(fps*10):
                target=(.5+rng.uniform(-.004,.004),.5+rng.uniform(-.004,.004))
                cur=f.update(cur,target,2,2,1/fps,.07)
                raw+=math.dist(target,(.5,.5))
                filtered+=math.dist(cur,(.5,.5))
            self.assertLess(filtered,raw*.85)

    def test_filter_monotonic_step_and_no_overshoot_on_stop(self):
        f=PrecisionFilter()
        cur=(.2,.3)
        for _ in range(8):
            nxt=f.update(cur,(.7,.5),2,2,1/60,.06)
            self.assertTrue(cur[0]<=nxt[0]<=.7)
            cur=nxt
        self.assertGreater(cur[0],.60)
        for _ in range(90):
            cur=f.update(cur,(.7,.5),2,2,1/60,.06)
        self.assertAlmostEqual(cur[0],.7,places=5)
        for _ in range(30):
            nxt=f.update(cur,(.4,.5),2,2,1/60,.06)
            self.assertTrue(.4<=nxt[0]<=cur[0])
            cur=nxt

    def test_reset_and_zero_smoothing(self):
        f=PrecisionFilter()
        f.update((.2,.2),(.8,.8),1,1,.033,.1)
        f.reset()
        self.assertEqual(f.update((.3,.3),(.4,.5),1,1,.033,0),(.4,.5))
        self.assertEqual(f.update((.4,.5),(.4,.5),1,1,.033,.1),(.4,.5))

    def test_first_origin_reactivation_and_click_still_precise(self):
        e=GestureEngine('Pointer')
        e.cursor_smooth=.07
        def p(x,r=.8): return Pose('point',r,fingertip=(x,.4))
        e.update(p(.3),0)
        self.assertEqual(e.update(p(.3),.2)[0].value,(.3,.4))
        for i in range(1,20):
            dest=e.update(p(.3+i*.002),.2+i*.033)[0].value
        t=.2+19*.033
        self.assertEqual(e.update(p(.25,.1),t+.03),[])
        click=e.update(p(.25,.1),t+.23)[0]
        self.assertEqual((click.name,click.value),('click',dest))
        self.assertEqual(e.update(p(.3),t+.26)[0].value,dest)

    def test_camera_profiles_and_aspect_ratio(self):
        self.assertEqual(profile('High'),(1280,720,60))
        self.assertEqual(profile('unknown'),profile('Auto'))
        self.assertEqual(inference_size(1280,720,640),(640,360))
        self.assertEqual(inference_size(640,480,1280),(640,480))
        self.assertEqual(inference_size(640,480,480),(480,360))

    def test_auto_adapts_and_manual_modes_remain_fixed(self):
        p=PerformancePolicy('Auto')
        for _ in range(200): p.observe(.080,60)
        self.assertEqual(p.long_edge,480)
        for _ in range(800): p.observe(.003,60)
        self.assertEqual(p.long_edge,1280)
        for mode,size in [('Low',480),('Balanced',640),('High',1280)]:
            p=PerformancePolicy(mode)
            for _ in range(800): p.observe(.080,60)
            self.assertEqual(p.long_edge,size)

    def test_auto_handles_unknown_camera_fps_and_invalid_measurements(self):
        p=PerformancePolicy()
        for _ in range(100): p.observe(float('nan'),0)
        self.assertEqual(p.long_edge,960)
        for _ in range(200): p.observe(.06,0)
        self.assertEqual(p.long_edge,480)


    def test_camera_profile_fallback_releases_failed_handles(self):
        cv=Mock()
        cv.CAP_DSHOW=700
        cv.CAP_ANY=0
        first,second,third=Mock(),Mock(),Mock()
        first.isOpened.return_value=True
        first.read.return_value=(False,None)
        second.isOpened.return_value=False
        third.isOpened.return_value=True
        frame=object()
        third.read.return_value=(True,frame)
        cv.VideoCapture.side_effect=[first,second,third]
        cap,actual,stamp=open_camera(cv,0,'High',windows=True)
        self.assertIs(cap,third)
        self.assertIs(actual,frame)
        self.assertGreater(stamp,0)
        first.release.assert_called_once()
        second.release.assert_called_once()
        third.release.assert_not_called()
        third.set.assert_any_call(cv.CAP_PROP_FRAME_WIDTH,640)
        self.assertEqual(camera_attempts('Low'),((640,480,30),None))

    def test_camera_cancel_before_open(self):
        cv=Mock()
        self.assertEqual(open_camera(cv,0,'Auto',cancelled=lambda:True),(None,None,None))
        cv.VideoCapture.assert_not_called()


    def test_full_hd_profile_and_fallback_order(self):
        mode='Full HD (1080p)'
        self.assertEqual(profile(mode),(1920,1080,60))
        self.assertEqual(camera_attempts(mode),((1920,1080,60),(1920,1080,30),
                                               (1280,720,60),(640,480,30),None))
        self.assertEqual(inference_size(1920,1080,1280),(1280,720))
        self.assertEqual(inference_size(1920,1080,1920),(1920,1080))

    def test_full_hd_adapts_tracking_resolution_independently_of_capture(self):
        mode='Full HD (1080p)'
        policy=PerformancePolicy(mode)
        self.assertEqual(policy.long_edge,1280)
        for _ in range(200): policy.observe(.08,60)
        self.assertEqual(policy.long_edge,480)
        for _ in range(1200): policy.observe(.003,60)
        self.assertEqual(policy.long_edge,1920)
        self.assertEqual(profile(mode),(1920,1080,60))

    def test_full_hd_fallback_tries_30fps_before_lower_resolution(self):
        cv=Mock()
        cv.CAP_ANY=0
        first,second=Mock(),Mock()
        first.isOpened.return_value=True
        second.isOpened.return_value=True
        first.read.return_value=(False,None)
        frame=object()
        second.read.return_value=(True,frame)
        cv.VideoCapture.side_effect=[first,second]
        cap,actual,stamp=open_camera(cv,0,'Full HD (1080p)')
        self.assertIs(cap,second)
        self.assertIs(actual,frame)
        self.assertGreater(stamp,0)
        first.release.assert_called_once()
        first.set.assert_any_call(cv.CAP_PROP_FPS,60)
        second.set.assert_any_call(cv.CAP_PROP_FRAME_WIDTH,1920)
        second.set.assert_any_call(cv.CAP_PROP_FRAME_HEIGHT,1080)
        second.set.assert_any_call(cv.CAP_PROP_FPS,30)
