import unittest
from dataclasses import replace
from auraflow.gestures import Pose, ThumbTuck, analyze
from auraflow.handsfree import HandsFree


class TuckTests(unittest.TestCase):
    def sequence(self, values):
        gate=ThumbTuck()
        router=HandsFree(drag_enabled=True)
        actions=[]
        for i,x in enumerate(values):
            p=Pose('point',.9,hand='Right',index_open=True,thumb_across=x,
                   fingertip=(.4+i*.002,.5),palm=(.55 if i>=24 else .5,.5))
            actions.extend(router.update(gate.update([p],i/30),i/30))
        return [a.name for a in actions]

    def test_resting_thumb_allows_motion_without_click(self):
        self.assertEqual(set(self.sequence([.45]*40)),{'move'})
        self.assertNotIn('drag_down',self.sequence([-.3]*2+[.5]*35))

    def test_press_drag_release_and_rearm(self):
        events=self.sequence([-.4]*14+[.45]*18+[-.4]*14+[.5]*12+[-.4]*10)
        self.assertEqual(events.count('drag_down'),2)
        self.assertEqual(events.count('drag_up'),2)
        self.assertIn('drag_move',events)

    def test_partial_and_brief_tuck(self):
        for values in [[.16]*12,[.6]*2, [None]*8+[.5]*15]:
            self.assertNotIn('drag_down',self.sequence([-.4]*15+values+[-.4]*12))

    def test_other_gestures_and_hand_switch(self):
        g=ThumbTuck()
        p=Pose('point',.9,index_open=True,thumb_across=-.4,hand='Left')
        g.update([p],0); g.update([p],.13)
        q=replace(p,hand='Right',thumb_across=.5)
        self.assertEqual(g.update([q],.16)[0].ratio,1)
        for poses in [[p,q],[replace(p,kind='adjust')],[]]:
            self.assertEqual(g.update(poses,.2),poses)

    def test_mirrored_geometry(self):
        for sign in (-1,1):
            points=[(.5,.5)]*21
            points[0]=(.5,.8)
            points[5]=(.5-.1*sign,.5)
            points[17]=(.5+.1*sign,.5)
            points[4]=(.5,.55)
            self.assertAlmostEqual(analyze(points,1000,1000).thumb_across,.5)
