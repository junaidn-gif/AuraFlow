import unittest
from dataclasses import replace
from auraflow.gestures import Pose
from auraflow.handsfree import HandsFree

class FistClickTests(unittest.TestCase):
    def setUp(self):
        self.r=HandsFree(drag_enabled=True)
        self.t=0
        self.p=Pose('point',.8,hand='Right',fingertip=(.35,.4))
        self.o=Pose('palm',hand='Left')
        self.f=Pose('fist',hand='Left')

    def run_frames(self,poses,count=1):
        result=[]
        for _ in range(count):
            self.t+=1/30
            result.extend(self.r.update_fist(poses,self.t))
        return result

    def press(self):
        self.run_frames([self.p],12)
        self.run_frames([self.o,self.p],5)
        result=self.run_frames([self.p,self.f],6)
        self.assertEqual(sum(a.name=='drag_down' for a in result),1)
        self.assertTrue(self.r.holding_button)

    def test_both_roles(self):
        for hand,other in [('Left','Right'),('Right','Left')]:
            self.p=replace(self.p,hand=hand)
            self.f=replace(self.f,hand=other)
            self.o=replace(self.o,hand=other)
            self.press()
            moves=self.run_frames([self.f,replace(self.p,fingertip=(.65,.4))],12)
            self.assertTrue(all(a.name=='drag_move' for a in moves))
            self.assertGreater(moves[-1].value[0],.5)
            self.assertEqual([a.name for a in self.run_frames([self.o,self.p])],['drag_up'])
            self.assertFalse(self.r.holding_button)

    def test_no_closed_entry_or_pinch(self):
        events=self.run_frames([self.p,self.f],40)
        events+=self.run_frames([replace(self.p,ratio=.05)],25)
        self.assertTrue(all(a.name=='move' for a in events))

    def test_loss(self):
        self.press()
        self.assertEqual(self.run_frames([self.f])[0].name,'drag_up')
        self.assertFalse(self.run_frames([self.f],40))
        self.assertNotIn('drag_down',[a.name for a in self.run_frames([self.p,self.f],20)])

    def test_repeated_and_brief(self):
        self.press()
        self.run_frames([self.p,self.o],3)
        self.assertNotIn('drag_down',[a.name for a in self.run_frames([self.p,self.f])])
        self.run_frames([self.p,self.o],3)
        self.assertEqual([a.name for a in self.run_frames([self.p,self.f],30)].count('drag_down'),1)
        self.t+=.4
        self.assertEqual(self.run_frames([self.p,self.f])[0].name,'drag_up')

    def test_other_gestures(self):
        self.run_frames([replace(self.p,ratio=.1),replace(self.p,ratio=.1,hand='Left')],12)
        self.assertIn('zoom',self.r.status.lower())
        self.assertIn('desktop',[a.name for a in self.run_frames([self.o,replace(self.o,hand='Right')],45)])

    def test_click_stays_at_press_position(self):
        self.press()
        pos=self.r.fist_origin
        self.assertEqual(self.run_frames([replace(self.p,fingertip=(.351,.4)),self.f],8),[])
        self.assertEqual(self.run_frames([self.p,self.o])[0].value,pos)

    def test_pause_and_wrong_hand(self):
        self.press()
        self.r.paused=True
        self.assertEqual(self.run_frames([self.p,self.f])[0].name,'drag_up')
        self.assertFalse(self.r.holding_button)
        self.r.paused=False
        bad=replace(self.f,hand='Right')
        self.assertNotIn('drag_down',[a.name for a in self.run_frames([self.p,bad],20)])
