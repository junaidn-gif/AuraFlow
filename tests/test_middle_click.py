import unittest
from dataclasses import replace
from auraflow.gestures import GestureEngine, Pose, map_motion, pointer_contact, analyze
from auraflow.handsfree import HandsFree


class PointerContactTests(unittest.TestCase):
    p=Pose('point',.9,hand='Right',fingertip=(.5,.5),middle_ratio=.85,index_open=True,middle_presented=True)

    def test_anchor_and_motion(self):
        for anchor in [(.4,.4),(.73,.65)]:
            engine=GestureEngine('Pointer')
            engine.cursor_smooth=0
            engine.cursor_gain=2
            p=map_motion(self.p,anchor,.4,.4)
            engine.update(p,0)
            self.assertEqual(engine.update(p,.2)[0].value,anchor)
            q=map_motion(replace(self.p,fingertip=(.6,.5)),(.8,.4),.4,.4)
            self.assertAlmostEqual(engine.update(q,.24)[0].value[0],anchor[0]+.08)
            self.assertEqual(p.screen_palm,q.screen_palm)

    def test_middle_press_drag_release(self):
        router=HandsFree(drag_enabled=True)
        events=[]
        for i in range(32):
            p=replace(self.p,middle_ratio=.1 if 12<=i<28 else .85,
                      palm=(.55 if i>=23 else .5,.5))
            events.extend(router.update(pointer_contact([p],True),i/30))
        self.assertEqual(sum(a.name=='drag_down' for a in events),1)
        self.assertTrue(any(a.name=='drag_move' for a in events))
        self.assertEqual(sum(a.name=='drag_up' for a in events),1)

    def test_other_gestures(self):
        p=replace(self.p,ratio=.12)
        self.assertNotEqual(pointer_contact([p],True)[0].kind,'point')
        self.assertEqual(pointer_contact([p],False),[p])
        self.assertEqual(pointer_contact([p,p],True),[p,p])
        level=replace(p,kind='adjust')
        self.assertEqual(pointer_contact([level],True),[level])

    def test_middle_landmark(self):
        points=[(.5,.5)]*21
        points[0]=(.5,.8)
        points[4]=(.5,.53)
        points[6]=(.5,.4)
        points[8]=(.5,.1)
        for i in (10,14,18):
            points[i]=(.5,.35)
            points[i+2]=(.5,.56)
        p=analyze(points,1000,1000)
        self.assertAlmostEqual(p.middle_ratio,.1)
        self.assertFalse(p.middle_presented)
        self.assertGreater(pointer_contact([p],True)[0].ratio,.65)
        # A raised, bent middle finger can touch the thumb deliberately.
        points[12]=(.41,.45)
        points[4]=(.41,.48)
        for sign in (1,-1):
            q=analyze([(.5+sign*(x-.5),y) for x,y in points],1000,1000)
            self.assertTrue(q.middle_presented)
            self.assertAlmostEqual(pointer_contact([q],True)[0].ratio,.1)

    def test_resting_contact_keeps_moving_after_open_point(self):
        router=HandsFree(drag_enabled=True)
        events=[]
        for i in range(60):
            p=replace(self.p,middle_ratio=.8 if i<15 else .02,
                      middle_presented=i<15,fingertip=(.3+i*.005,.5))
            events.extend(router.update(pointer_contact([p],True),i/30))
        self.assertFalse(any(a.name in ('click','drag_down') for a in events))
        self.assertGreater(events[-1].value[0],.5)

    def test_folding_after_press_releases(self):
        router=HandsFree(drag_enabled=True)
        events=[]
        for i in range(40):
            p=replace(self.p,middle_ratio=.85 if i<12 else .08,middle_presented=i<25)
            events.extend(router.update(pointer_contact([p],True),i/30))
        self.assertEqual([a.name for a in events if a.name.startswith('drag')],
                         ['drag_down','drag_up'])

    def test_mini_resize_keeps_scale(self):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QImage
        from auraflow.app import MainWindow
        app=QApplication.instance() or QApplication([])
        w=MainWindow(demo=True)
        try:
            w.timer.stop(); w.poll.stop()
            w.move(0,0); w.show(); app.processEvents()
            w.vision.demo=False
            w.vision.image=QImage(1920,1080,QImage.Format.Format_RGB32)
            p=replace(self.p,fingertip=(.37,.41),palm=(.38,.53))
            main=w.preview_pose(p)
            self.assertIsNotNone(main.motion_tip)
            w.open_mini()
            for size in [(320,260),(580,420)]:
                w.mini.move(10,10); w.mini.resize(*size); app.processEvents()
                mini=w.preview_pose(p)
                self.assertEqual(main.motion_tip,mini.motion_tip)
                self.assertEqual(main.screen_palm,mini.screen_palm)
                self.assertNotEqual(main.screen_fingertip,mini.screen_fingertip)
        finally:
            w.closing=True
            if w.mini: w.mini.close()
            w.close(); app.processEvents()
