import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import time
import unittest
from unittest.mock import Mock,patch
from PySide6.QtWidgets import QApplication
from auraflow.app import MainWindow
from auraflow.gestures import Pose

APP=QApplication.instance() or QApplication([])

class WindowContinuity(unittest.TestCase):
    def setUp(self):
        w=self.w=MainWindow(demo=True)
        w.timer.stop(); w.poll.stop(); w.show(); APP.processEvents()
        w.demo=False; w.camera_live=True; w.verification_enabled=False
        w.worker=Mock(); w.pointer_worker=Mock()
        w.router.paused=False; w.click_mode='fist'
        self.point=Pose('point',.9,hand='Right',fingertip=(.4,.5))
        self.fist=Pose('fist',hand='Left')
        self.palm=Pose('palm',hand='Left')
        self.events=[]
        w.pointer_worker.submit.side_effect=lambda a,*args:self.events.append(a.name)
        self.t=time.monotonic()

    def tearDown(self):
        w=self.w
        w.worker=w.pointer_worker=w.camera=None; w.demo=True
        w.close(); APP.processEvents()

    def frames(self,poses,count=12):
        for _ in range(count):
            self.t+=1/30
            self.w.process(poses,self.t)

    def test_minimize_with_closed_click_hand(self):
        self.w.minimize_dashboard(); APP.processEvents()
        self.frames([self.point,self.fist],30)
        self.assertIn('move',self.events)
        self.assertNotIn('drag_down',self.events)
        self.frames([self.point,self.palm])
        self.frames([self.point,self.fist])
        self.frames([self.point,self.palm])
        self.assertEqual(self.events.count('drag_down'),1)
        self.assertEqual(self.events.count('drag_up'),1)

    def test_scroll_after_transition(self):
        self.w.release_for_window_transition()
        for y in (.2,.35,.5):
            self.frames([Pose('peace',hand='Right',palm=(.4,y))],6)
        self.assertIn('scroll',self.events)

    def test_verification_gets_open_palm(self):
        self.w.verification_enabled=True
        self.w.release_for_window_transition()
        with patch.object(self.w.identity,'verify',return_value=False) as check:
            self.frames([self.palm],5)
            self.assertEqual(check.call_count,5)
            self.assertFalse(self.events)

    def test_cycles_during_click_and_drag(self):
        w=self.w
        for _ in range(5):
            self.frames([self.point,self.palm])
            self.frames([self.point,self.fist])
            self.assertTrue(w.router.holding_button)
            w.minimize_dashboard(); APP.processEvents()
            self.assertTrue(w.isMinimized())
            self.assertFalse(w.router.holding_button)
            self.events.clear()
            self.frames([self.fist,self.point])
            self.assertEqual(set(self.events),{'move'})
            w.showNormal(); APP.processEvents()
            self.events.clear()
            self.frames([self.point,self.palm])
            self.assertIn('move',self.events)
            self.assertFalse(w.router.paused)

    def test_worker_does_not_drop_new_epoch(self):
        import threading
        from PySide6.QtCore import Qt
        from auraflow.workers import ControlWorker
        from auraflow.system import SystemController
        from auraflow.gestures import Action
        c=SystemController.__new__(SystemController)
        c.drag_held=True; c.input=Mock()
        worker=ControlWorker()
        moved=threading.Event(); expired=[]
        worker.drag_expired.connect(expired.append,Qt.ConnectionType.DirectConnection)
        worker.result.connect(lambda name,*args:moved.set() if name=='move' else None,Qt.ConnectionType.DirectConnection)
        with patch('auraflow.system.SystemController',return_value=c):
            worker.invalidate()
            worker.submit(Action('move',(.35,.4)))
            worker.start()
            try:
                self.assertTrue(moved.wait(2))
                self.assertFalse(expired)
                c.input.mouse_button.assert_called_once_with(False)
                c.input.move.assert_called_once_with((.35,.4))
            finally:
                worker.stop(); worker.wait(3000)

    def test_modal_loop_gap_and_pointer_error(self):
        w=self.w
        for trigger in [w.release_for_window_transition,
                        lambda:w.show_control_error('move','Windows could not move the pointer.'),
                        lambda:w.drag_watchdog_released(w.pointer_worker.epoch)]:
            self.events.clear()
            trigger()
            self.frames([self.point,self.fist],15)
            self.assertIn('move',self.events)
            self.assertNotIn('drag_down',self.events)
            self.assertFalse(w.router.paused)
