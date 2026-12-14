import unittest
from auraflow.calibration import recommend, adaptive_smoothing, Calibration
from auraflow.gestures import Pose

class GuidedTests(unittest.TestCase):
    steady=[(.5,.5)]*60
    horizontal=[(.2+i*.005,.5) for i in range(101)]
    vertical=[(.5,.4+i*.002) for i in range(101)]

    def test_independent_axes_and_outlier(self):
        r=recommend(self.steady,self.horizontal+[(1,0)],self.vertical)
        self.assertAlmostEqual(r['cursor_gain']*r['cursor_gain_y']*.18,.95)
        self.assertAlmostEqual(r['cursor_gain']*r['cursor_gain_x']*.455,.95)  # percentile indices 5 and 96
        self.assertEqual(r['cursor_smooth'],.045)

    def test_noise_and_unsteady_hand(self):
        r=recommend([(.499,.5),(.501,.5)]*30,self.horizontal,self.vertical)
        self.assertGreater(r['cursor_smooth'],.045)
        with self.assertRaises(ValueError):
            recommend(self.horizontal,self.horizontal,self.vertical)
        with self.assertRaises(ValueError):
            recommend(self.steady,self.horizontal,self.vertical[:8])

    def test_baseline(self):
        self.assertEqual(adaptive_smoothing(.09,.075),.09)
        self.assertAlmostEqual(adaptive_smoothing(.09,.14),.125)
        self.assertEqual(adaptive_smoothing(0,.14),0)

    def test_same_hand(self):
        c=Calibration()
        for phase in ('steady','sweep','vertical'):
            c.phase=phase
            for hand in ('Right','Left'):
                c.observe(Pose('point',.8,hand=hand,fingertip=(.3,.4)))
            self.assertEqual(getattr(c,phase),[(.3,.4)])
