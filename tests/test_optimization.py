import unittest
from unittest.mock import Mock
from auraflow.calibration import Calibration, recommend
from auraflow.camera_optimizer import acceptable_exposure, exposure_quality
from auraflow.gpu import landmark_roi, roi_matches
from auraflow.gestures import Pose
import numpy as np

class OptimizationTests(unittest.TestCase):
    def test_exposure_rejects_dark_or_slow_frames(self):
        b=dict(fps=15,brightness=100,contrast=60,gap_p95_ms=70)
        self.assertTrue(acceptable_exposure(dict(fps=30,brightness=80,contrast=45,gap_p95_ms=35),b))
        self.assertFalse(acceptable_exposure(dict(fps=30,brightness=25,contrast=10,gap_p95_ms=35),b))
        self.assertFalse(acceptable_exposure(dict(fps=16,brightness=100,contrast=60,gap_p95_ms=70),b))
        self.assertEqual(exposure_quality(np.full((32,32,3),80,dtype=np.uint8)),(80,0))
    def test_calibration_recommendation_and_small_range_rejection(self):
        s=[(.5,.5)]*30
        m=[(.2+i/100,.3+i/200) for i in range(40)]
        r=recommend(s,m)
        self.assertGreater(r['cursor_gain'],1)
        self.assertGreater(r['cursor_gain_y'],r['cursor_gain_x'])
        self.assertAlmostEqual(r['cursor_smooth'],.045)
        with self.assertRaises(ValueError): recommend(s,s)
    def test_calibration_ignores_other_hand_and_closed_pinch(self):
        c=Calibration(); c.phase='steady'
        c.observe(Pose('point',.8,hand='Right',fingertip=(.3,.4)))
        c.observe(Pose('point',.8,hand='Left',fingertip=(.4,.5)))
        c.observe(Pose('point',.2,hand='Right',fingertip=(.4,.5)))
        self.assertEqual(c.steady,[(.3,.4)])
    def test_roi_rejects_uncertain_or_displaced_hand(self):
        p=np.zeros((21,3)); p[:,0]=100; p[:,1]=np.arange(21)*5+40
        crop=landmark_roi(p)
        self.assertIsNotNone(crop)
        self.assertTrue(roi_matches(p,p+1,True,True,.99,crop[2]))
        self.assertFalse(roi_matches(p,p+1000,True,True,.99,crop[2]))
        self.assertFalse(roi_matches(p,p,True,False,.99,crop[2]))
        self.assertIsNone(landmark_roi(np.zeros((21,3))))
