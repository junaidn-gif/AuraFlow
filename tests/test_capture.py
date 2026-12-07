import unittest
from unittest.mock import Mock, patch
from auraflow.capture import LatestFrame, CaptureThread


class CaptureTests(unittest.TestCase):
    def test_only_newest_frame_is_retained(self):
        m=LatestFrame()
        m.put('a',1.0)
        m.put('b',1.04)
        m.put('c',1.08)
        frame,stamp,sequence,fps,dropped=m.take(0)
        self.assertEqual((frame,stamp,sequence,dropped),('c',1.08,3,2))
        self.assertAlmostEqual(fps,25)
        self.assertIsNone(m.take(0))

    def test_finished_mailbox_discards_stale_frame(self):
        m=LatestFrame()
        m.put('old',1)
        m.finish('camera disconnected')
        self.assertIsNone(m.take(0))
        self.assertEqual(m.error,'camera disconnected')
        m.put('late',2)
        self.assertIsNone(m.take(0))

    def test_capture_handle_released_on_stop(self):
        cap=Mock()
        cap.get.return_value=30
        cv=Mock()
        thread=CaptureThread(cv,0,'Balanced')
        def read():
            thread.stop()
            return True,'last'
        cap.read.side_effect=read
        with patch('auraflow.capture.open_camera',return_value=(cap,'first',1)):
            thread.start()
            thread.join(2)
        self.assertFalse(thread.is_alive())
        cap.release.assert_called_once()
        self.assertTrue(thread.mailbox.finished)

    def test_capture_failure_propagates(self):
        thread=CaptureThread(Mock(),0,'Balanced')
        with patch('auraflow.capture.open_camera',return_value=(None,None,None)):
            thread.start()
            thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertTrue(thread.mailbox.finished)
        self.assertIn('Cannot read',thread.mailbox.error)
