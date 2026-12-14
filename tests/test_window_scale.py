import unittest
from dataclasses import replace
from auraflow.gestures import GestureEngine, Pose, preview_motion
from auraflow.calibration import Calibration


class WindowScaleTests(unittest.TestCase):
    screen=(0,0,1920,1080)
    rects=((100,100,640,360),(180,80,1440,810),(760,400,320,180),(0,0,1920,1080))
    point=Pose('point',.9,hand='Right',fingertip=(.4,.4),palm=(.35,.55))

    def test_resize_during_pointing(self):
        for rect in self.rects:
            engine=GestureEngine('Pointer')
            engine.cursor_smooth=0
            engine.cursor_gain=1.5
            p=preview_motion(self.point,rect,self.screen)
            engine.update(p,0)
            start=engine.update(p,.2)[0].value
            self.assertEqual(start,p.screen_fingertip)
            for i,other in enumerate(self.rects):
                same=preview_motion(self.point,other,self.screen)
                self.assertEqual(engine.update(same,.23+i*.03)[0].value,start)
                self.assertEqual(same.screen_palm,p.palm)
            moved=preview_motion(replace(self.point,fingertip=(.5,.45)),self.rects[2],self.screen)
            x,y=engine.update(moved,.36)[0].value
            self.assertAlmostEqual(x-start[0],.15)
            self.assertAlmostEqual(y-start[1],.075)

    def test_calibration_uses_camera_samples(self):
        c=Calibration()
        c.phase='steady'
        for rect in self.rects:
            c.observe(preview_motion(self.point,rect,self.screen))
        self.assertEqual(c.steady,[self.point.fingertip]*len(self.rects))
