import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import unittest
import time
from unittest.mock import Mock
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage
from auraflow.app import MainWindow
from auraflow.gestures import Pose

APP=QApplication.instance() or QApplication([])

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        w=self.w=MainWindow(demo=True)
        w.timer.stop(); w.poll.stop()
        w.demo=False; w.camera_live=True; w.verification_enabled=False
        w.camera=Mock(capture_size=(1920,1080),processing_size=(1920,1080))
        w.camera.take_frame.return_value=None
        w.pointer_worker=Mock()
        w.active_backend=None; w.monitor=None; w.router.paused=False; w.click_mode='fist'
        self.point=Pose('point',.8,hand='Right',fingertip=(.4,.4))
        self.open=Pose('palm',hand='Left')
        self.closed=Pose('fist',hand='Left')

    def tearDown(self):
        w=self.w
        w.demo=True; w.camera=None; w.pointer_worker=None; w.close()
        APP.processEvents()

    def test_gap_releases_once_and_recovers_with_both_hands(self):
        w=self.w
        w.router.fist_down=True; w.last_frame=time.monotonic()-.5
        w.tick(); w.tick()
        self.assertFalse(w.router.paused)
        self.assertFalse(w.router.holding_button)
        w.pointer_worker.invalidate.assert_called_once()
        w.process([self.point,self.closed],time.monotonic())
        self.assertTrue(w.window_release_guard)
        w.process([self.point,self.open],time.monotonic())
        self.assertFalse(w.window_release_guard)
        self.assertFalse(w.router.holding_button)

    def test_fresh_packet_after_gui_stall(self):
        w=self.w
        w.last_frame=time.monotonic()-2
        w.camera.take_frame.return_value=(QImage(16,12,QImage.Format.Format_RGB32),[],[self.point,self.open],30,time.monotonic())
        w.tick()
        self.assertFalse(w.router.paused or w.window_release_guard or w.tracking_gap)
        w.pointer_worker.invalidate.assert_called_once()

    def test_pointer_error_does_not_require_resume(self):
        w=self.w
        w.show_control_error('drag_down','blocked')
        self.assertFalse(w.router.paused)
        self.assertTrue(w.window_release_guard)
        self.assertIsNotNone(w.ready_at)
        w.show_control_error('release_failed','failed')
        self.assertTrue(w.router.paused)

    def test_explicit_pause_survives_gaps(self):
        w=self.w
        w.pause(); w.last_frame=time.monotonic()-4
        w.tick(); w.process([self.point,self.open],time.monotonic())
        self.assertTrue(w.router.paused)
