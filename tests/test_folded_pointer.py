import unittest
from dataclasses import replace
from auraflow.demo import landmarks
from auraflow.gestures import Pose, analyze
from auraflow.handsfree import HandsFree


class FoldedPointerTests(unittest.TestCase):
    def fist(self,hand,i):
        points=landmarks('fist',dx=i*.003)
        points[4]=(points[8][0]+.02,points[8][1])
        return analyze(points,hand=hand)

    def test_folded_pinch_never_moves(self):
        for hand in ('Left','Right'):
            r=HandsFree(True)
            for i in range(40):
                p=self.fist(hand,i)
                self.assertTrue(p.folded)
                self.assertEqual(r.update_fist([p],i/30),[])

    def test_pointer_to_fist_and_back(self):
        r=HandsFree(True)
        p=Pose('point',.9,hand='Right',fingertip=(.4,.5))
        for i in range(15): r.update_fist([p],i/30)
        self.assertIsNotNone(r.single.cursor)
        for i in range(15,45):
            f=self.fist('Right',i)
            if i%2: f=replace(f,folded=False,index_open=False,point_hint=True)
            self.assertEqual(r.update_fist([f],i/30),[])
        self.assertIn('move',[a.name for i in range(45,60) for a in r.update_fist([p],i/30)])

    def test_click_hand_still_works_and_releases_on_pointer_loss(self):
        r=HandsFree(True)
        p=Pose('point',.9,hand='Left',fingertip=(.4,.5))
        for i in range(15): r.update_fist([p,Pose('palm',hand='Right')],i/30)
        events=[a.name for i in range(15,25) for a in r.update_fist([p,self.fist('Right',i)],i/30)]
        self.assertEqual(events.count('drag_down'),1)
        events=[a.name for i in range(25,65) for a in r.update_fist([self.fist('Right',i)],i/30)]
        self.assertEqual(events,['drag_up'])
