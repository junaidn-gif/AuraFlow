import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import unittest
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint
from auraflow.app import MainWindow
from auraflow.gestures import Action

APP=QApplication.instance() or QApplication([])

class WindowDragTests(unittest.TestCase):
    def setUp(self):
        self.w=MainWindow(demo=True)
        self.w.timer.stop(); self.w.poll.stop()
        self.w.move(10,10); self.w.show(); APP.processEvents()

    def tearDown(self):
        self.w.closing=True
        if self.w.mini: self.w.mini.close()
        self.w.close(); APP.processEvents()

    def action(self,name,pos):
        geo=APP.primaryScreen().geometry()
        return Action(name,((pos.x()-geo.x())/(geo.width()-1),(pos.y()-geo.y())/(geo.height()-1)))

    def check_move(self,window):
        handle=window.move_handle
        start=handle.mapToGlobal(handle.rect().center())
        origin=window.frameGeometry().topLeft()
        self.w.router.fist_down=True
        for name,delta in [('drag_down',QPoint()),('drag_move',QPoint(42,30)),('drag_move',QPoint(60,40))]:
            result=self.w.route_window_drag([self.action(name,start+delta)])
            self.assertEqual(result[0].name,'move')
            self.assertEqual(window.frameGeometry().topLeft(),origin+delta)
        self.assertEqual(self.w.route_window_drag([Action('drag_up')]),[])
        self.assertIsNone(self.w.window_drag)

    def test_dashboard_and_mini(self):
        self.check_move(self.w)
        self.w.open_mini()
        self.w.mini.move(20,20); APP.processEvents()
        self.check_move(self.w.mini)

    def test_controls_keep_normal_drag(self):
        p=self.w.vision.mapToGlobal(self.w.vision.rect().center())
        events=[self.action(n,p) for n in ('drag_down','drag_move','drag_up')]
        self.assertEqual(self.w.route_window_drag(events),events)

    def test_caption_and_pause(self):
        self.w.router.fist_down=True
        pos=self.w.frameGeometry().topLeft()+QPoint(100,0)
        with patch('auraflow.app.caption_at',return_value=True):
            self.w.route_window_drag([self.action('drag_down',pos)])
        self.assertIsNotNone(self.w.window_drag)
        self.w.pause()
        self.assertIsNone(self.w.window_drag)

    def test_fist_gesture_moves_window(self):
        from auraflow.gestures import Pose
        from unittest.mock import Mock
        w=self.w
        w.demo=False; w.worker=Mock(); w.pointer_worker=Mock()
        w.router.paused=False; w.click_mode='fist'; w.verification_enabled=False
        w.router.single.cursor_reanchor=True
        w.router.single.cursor_gain=w.router.single.cursor_gain_x=w.router.single.cursor_gain_y=1.
        w.router.single.cursor_offset_x=w.router.single.cursor_offset_y=0.
        start=w.move_handle.mapToGlobal(w.move_handle.rect().center())
        origin=w.frameGeometry().topLeft()
        try:
            with patch.object(w,'preview_pose',side_effect=lambda p:p):
                for i in range(65):
                    xy=self.action('move',start+QPoint(min(70,max(0,i-20)*4),0)).value
                    p=Pose('point',.9,hand='Right',fingertip=xy,screen_fingertip=xy)
                    w.process([p,Pose('fist' if 13<=i<55 else 'palm',hand='Left')],i/30)
            self.assertGreater(w.frameGeometry().left(),origin.x()+50)
            self.assertIsNone(w.window_drag)
            self.assertFalse(w.router.holding_button)
            self.assertTrue(all(c.args[0].name=='move' for c in w.pointer_worker.submit.call_args_list))
        finally:
            w.demo=True; w.worker=w.pointer_worker=None
