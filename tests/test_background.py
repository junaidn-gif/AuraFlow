import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import unittest
from unittest.mock import Mock
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage
from auraflow.app import MainWindow
from auraflow.gestures import Pose
from auraflow.workers import drag_lease_expired
import time

APP=QApplication.instance() or QApplication([])

class BackgroundTests(unittest.TestCase):
    def setUp(self):
        self.w=MainWindow(demo=True); self.w.timer.stop(); self.w.poll.stop()
        self.w.show(); APP.processEvents()
    def tearDown(self):
        self.w.demo=True; self.w.camera=None; self.w.worker=None; self.w.pointer_worker=None
        self.w.close(); APP.processEvents()
    def test_minimize_keeps_camera_and_pause_state(self):
        self.w.demo=False; self.w.verification_enabled=False
        camera=Mock(); self.w.camera=camera; self.w.camera_live=True
        self.w.router.paused=False
        self.w.minimize_dashboard(); APP.processEvents()
        self.assertFalse(self.w.router.paused)
        self.assertIs(self.w.camera,camera)
        self.assertTrue(self.w.window_release_guard)
        self.w.process([Pose('point',.1,hand='Right')],1)
        self.assertTrue(self.w.window_release_guard)
        self.w.process([Pose('point',.8,hand='Right',fingertip=(.4,.4))],1.1)
        self.assertFalse(self.w.window_release_guard)
        self.assertFalse(self.w.router.paused)
    def test_hidden_window_still_consumes_camera_frames(self):
        self.w.demo=False; self.w.verification_enabled=False; self.w.camera_live=True
        self.w.camera=Mock()
        self.w.minimize_dashboard(); APP.processEvents()
        now=time.monotonic()
        image=QImage(16,12,QImage.Format.Format_RGB888)
        self.w.camera.take_frame.return_value=(image,[],[],45,now,{'capture_size':(16,12),'processing_size':(16,12)})
        self.w.active_backend=None
        self.w.tick()
        self.assertEqual(self.w.diagnostics.background_frames,1)
        self.assertEqual(self.w.last_frame,now)
    def test_drag_lease_expires_without_fresh_samples(self):
        self.assertFalse(drag_lease_expired(10,10.3))
        self.assertTrue(drag_lease_expired(10,10.5))
        self.assertTrue(drag_lease_expired(None,10))
