import unittest
from auraflow.smart_precision import camera_options, precision_rank, NoiseAdaptive
from auraflow.camera_cache import cache_key

class SmartPrecisionTests(unittest.TestCase):
    def test_prefers_stable_hd_over_slow_full_hd(self):
        fast=dict(width=1280,height=720,fps=30,gap_p95_ms=40)
        slow=dict(width=1920,height=1080,fps=5,gap_p95_ms=220)
        self.assertGreater(precision_rank(fast),precision_rank(slow))
    def test_profile_distinct(self):
        self.assertNotEqual(cache_key(0,{}),cache_key(0,camera_options()))
    def test_bounded_smoothing_and_no_learning_from_large_motion(self):
        n=NoiseAdaptive()
        initial=n.observe((.2,.4),'Right',True,0)
        for i in range(1,50):
            v=n.observe((.2+.004*(i%2),.4),'Right',True,i/30)
        self.assertGreater(v,initial)
        for i in range(50,65):
            v2=n.observe((.234+.03*(i-50),.4),'Right',True,i/30)
        self.assertAlmostEqual(v,v2)
        self.assertTrue(.055<=v2<=.14)
