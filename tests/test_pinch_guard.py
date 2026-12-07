import unittest
from auraflow.pinch_guard import PinchGuard

class PinchGuardTests(unittest.TestCase):
    def test_freeze_early_and_until_reopened(self):
        g = PinchGuard()
        self.assertFalse(g.update(.85, 0, .38))
        self.assertTrue(g.update(.81, .03, .38))
        for t, ratio in [(.06,.7),(.09,.5),(.12,.1),(.32,.1),(.35,.45),(.38,.65),(.41,.79)]:
            self.assertTrue(g.update(ratio,t,.38))
        self.assertFalse(g.update(.84,.44,.38))
    def test_slow_closure_and_noise(self):
        g = PinchGuard()
        for i, r in enumerate([.8,.79,.81,.80,.79]):
            self.assertFalse(g.update(r,i*.03,.38))
        self.assertFalse(g.update(.77,.15,.38))
        self.assertTrue(g.update(.75,.18,.38))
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

if __name__ == '__main__': unittest.main()
