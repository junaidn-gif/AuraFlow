import math
import random
import unittest
from auraflow.pinch_guard import PinchGuard


class PinchGuardTests(unittest.TestCase):
    def test_freeze_early_with_corroborating_index_curl(self):
        g = PinchGuard()
        self.assertFalse(g.update(.85, 0, .38, 1.0))
        self.assertTrue(g.update(.81, .03, .38, .95))
        for t, ratio in [(.06,.7),(.09,.5),(.12,.1),(.32,.1),(.35,.45),(.38,.65),(.41,.79)]:
            self.assertTrue(g.update(ratio,t,.38))
        self.assertFalse(g.update(.84,.44,.38))

    def test_slow_closure_and_noise(self):
        g = PinchGuard()
        for i, r in enumerate([.8,.79,.81,.80,.79,.77,.75]):
            self.assertFalse(g.update(r,i*.03,.38))
        self.assertTrue(g.update(.70,.21,.38))

    def test_reopen_to_different_spacing(self):
        g = PinchGuard()
        g.update(.85,0,.38)
        g.update(.1,.03,.38)
        self.assertTrue(g.update(.55,.06,.38))
        self.assertTrue(g.update(.56,.24,.38))
        self.assertFalse(g.update(.55,.32,.38))
        self.assertFalse(g.update(.55,.35,.38))

    def test_reset(self):
        g = PinchGuard()
        g.update(.8,0,.38)
        self.assertTrue(g.update(.7,.03,.38))
        g.reset()
        self.assertFalse(g.update(.55,.06,.38))

    def test_stationary_and_continuous_noisy_pointing(self):
        rng = random.Random(42)
        for fps in (15,30,60):
            for kind in ('steady','random','periodic','perspective'):
                g = PinchGuard()
                for i in range(10*fps):
                    t = i/fps
                    if kind == 'steady': ratio=.8
                    elif kind == 'random': ratio=.8+rng.uniform(-.02,.02)
                    elif kind == 'periodic': ratio=.8+.025*math.sin(9*t)
                    else: ratio=.8+.12*math.sin(1.1*t)
                    self.assertFalse(g.update(ratio,t,.38,1+.008*math.sin(3*t)),
                                     (fps,kind,t,ratio))

    def test_false_approach_recovers_without_long_freeze(self):
        g=PinchGuard()
        self.assertFalse(g.update(.85,0,.38))
        self.assertTrue(g.update(.74,.03,.38))
        self.assertTrue(g.update(.74,.06,.38))
        self.assertFalse(g.update(.74,.17,.38))

if __name__ == '__main__': unittest.main()
