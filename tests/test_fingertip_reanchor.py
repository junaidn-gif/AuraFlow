import unittest
from auraflow.gestures import GestureEngine, Pose
from auraflow.handsfree import HandsFree

def p(x, ratio=.8, hand='Right', preview=True):
    return Pose('point',ratio,hand=hand,fingertip=(x,.4),
                screen_fingertip=(x,.4) if preview else None)

class ReanchorTests(unittest.TestCase):
    def test_new_point_reanchors_at_visible_tip(self):
        e=GestureEngine('Pointer'); e.cursor_reanchor=True; e.cursor_smooth=0
        e.cursor_gain=3; e.read_cursor_position=lambda:(.9,.9)
        e.update(p(.2),0); self.assertEqual(e.update(p(.2),.2)[0].value,(.2,.4))
        e.update(None,.23); e.update(p(.6),.26)
        self.assertEqual(e.update(p(.6),.47)[0].value,(.6,.4))
        self.assertAlmostEqual(e.update(p(.65),.50)[0].value[0],.75)
    def test_pinch_release_does_not_reanchor(self):
        e=GestureEngine('Pointer'); e.cursor_reanchor=True; e.cursor_smooth=0
        e.update(p(.2),0); e.update(p(.2),.2)
        e.update(p(.15,.1),.23); click=e.update(p(.15,.1),.44)[0]
        self.assertEqual(click.value,(.2,.4))
        self.assertEqual(e.update(p(.3),.47)[0].value,(.2,.4))
    def test_background_keeps_actual_cursor(self):
        e=GestureEngine('Pointer'); e.cursor_reanchor=True; e.cursor_smooth=0
        e.update(p(.2),0); e.update(p(.2),.2)
        e.read_cursor_position=lambda:(.7,.6)
        e.reset(); e.update(p(.4,preview=False),.5)
        self.assertEqual(e.update(p(.4,preview=False),.71)[0].value,(.7,.6))
    def test_both_hands_reanchor(self):
        r=HandsFree(); r.single.cursor_reanchor=True; r.single.cursor_smooth=0
        r.update([p(.2,hand='Left')],0); r.update([p(.2,hand='Left')],.2)
        r.update([p(.7,hand='Right')],.24)
        self.assertEqual(r.update([p(.7,hand='Right')],.45)[0].value,(.7,.4))
