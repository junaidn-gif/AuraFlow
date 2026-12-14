import unittest
from dataclasses import replace
from auraflow.gestures import Pose, GestureEngine, analyze
from auraflow.calibration import Calibration
from auraflow.smart_precision import DistanceGain
from auraflow.demo import landmarks


class DistanceTests(unittest.TestCase):
    p=Pose('point',.9,hand='Right',palm_size=.2,fingertip=(.4,.4))

    def travel(self,size,ref=.2,fps=30):
        e=GestureEngine('Pointer')
        e.cursor_smooth=0
        e.palm_reference=ref
        p=replace(self.p,palm_size=size)
        for i in range(2*fps):
            e.update(p,i/fps)
        start=e.cursor
        e.update(replace(p,fingertip=(.4+size*.5,.4+size*.25)),2)
        return tuple(a-b for a,b in zip(e.cursor,start))

    def test_physical_motion(self):
        for fps in (15,30,60):
            for size in (.1,.15,.2,.3,.4):
                x,y=self.travel(size,fps=fps)
                self.assertAlmostEqual(x,.1,delta=.002)
                self.assertAlmostEqual(y,.05,delta=.001)
        self.assertAlmostEqual(self.travel(.1,0)[0],.05)

    def test_no_jump_after_motion(self):
        e=GestureEngine('Pointer')
        e.palm_reference=.2
        e.cursor_smooth=0
        for i in range(30): e.update(self.p,i/30)
        moved=replace(self.p,fingertip=(.57,.32))
        e.update(moved,1)
        start=e.cursor
        for i in range(120):
            e.update(replace(moved,palm_size=.1 if i<60 else .4),1+(i+1)/30)
            self.assertEqual(e.cursor,start)

    def test_noise_limits(self):
        d=DistanceGain()
        for s in [.2]*8+[.02]+[.2]*6+[None,float('nan')]:
            self.assertEqual(d.observe(.2,s,.033),1.)
        for s in [.01]*60+[1.]*60:
            self.assertTrue(.5<=d.observe(.2,s,.033)<=2.)

    def test_calibration(self):
        c=Calibration()
        c.phase='steady'
        for s in [.2]*15+[.9,None]:
            c.observe(replace(self.p,palm_size=s))
        c.phase='sweep'
        for _ in range(30): c.observe(replace(self.p,palm_size=.3))
        self.assertEqual(c.reference(),.2)

    def test_resolution_independence(self):
        p=[(.5+(x-.5)*9/16,y) for x,y in landmarks('point',.8)]
        a=analyze(p,960,540)
        b=analyze(p,1920,1080)
        self.assertIsNotNone(a.palm_size)
        self.assertAlmostEqual(a.palm_size,b.palm_size)

    def test_gap_resets_gain_but_keeps_reference(self):
        e=GestureEngine('Pointer')
        e.palm_reference=.2
        p=replace(self.p,palm_size=.1)
        for i in range(30): e.update(p,i/30)
        self.assertGreater(e.distance.gain,1.8)
        self.assertEqual(e.update(self.p,2),[])
        self.assertEqual(e.distance.gain,1.)
        self.assertEqual(e.palm_reference,.2)

    def test_click_hand_size_does_not_affect_pointer(self):
        from auraflow.handsfree import HandsFree
        r=HandsFree(True)
        r.single.palm_reference=.2
        p=replace(self.p,hand='Right')
        events=[]
        for i in range(60):
            other=Pose('fist' if 20<=i<45 else 'palm',hand='Left',palm_size=.05)
            events.extend(a.name for a in r.update_fist([other,p],i/30))
        self.assertEqual(r.single.distance.gain,1.)
        self.assertEqual(events.count('drag_down'),1)
        self.assertEqual(events.count('drag_up'),1)
