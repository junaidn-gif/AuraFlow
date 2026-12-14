import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call
from auraflow.performance import open_camera


class CaptureHD(unittest.TestCase):
    def run_camera(self, sizes):
        cv = Mock(error=RuntimeError)
        cams = []
        for width, height in sizes:
            cam = Mock()
            cam.read.return_value = True, SimpleNamespace(shape=(height, width, 3))
            cams.append(cam)
        cv.VideoCapture.side_effect = cams
        handle, frame, _ = open_camera(cv, 0, 'Camera default', True,
            device_indices={'DirectShow': 2, 'Media Foundation': 1}, prefer_hd=True)
        self.assertIs(handle, cams[-1])
        for cam in cams[:-1]:
            cam.release.assert_called_once()
        cams[0].set.assert_has_calls([call(cv.CAP_PROP_FRAME_WIDTH, 1920),
            call(cv.CAP_PROP_FRAME_HEIGHT, 1080), call(cv.CAP_PROP_FPS, 30)])
        return cv, cams, frame

    def test_dshow_reasserts_mjpg_after_fps(self):
        cv, cams, _ = self.run_camera([(1920, 1080)])
        self.assertEqual(cams[0].set.call_args_list[-2:], [
            call(cv.CAP_PROP_FPS, 30),
            call(cv.CAP_PROP_FOURCC, cv.VideoWriter_fourcc.return_value)])
        cv.VideoWriter_fourcc.assert_called_with(*'MJPG')

    def test_retry_on_silent_vga(self):
        cv, cams, frame = self.run_camera([(640, 480), (1920, 1080)])
        self.assertEqual(cv.VideoCapture.call_args_list,
            [call(2, cv.CAP_DSHOW), call(1, cv.CAP_MSMF)])
        self.assertEqual(frame.shape[:2], (1080, 1920))

    def test_720_before_default(self):
        cv, cams, _ = self.run_camera([(640, 480)] * 2 + [(1280, 720)])
        cams[-1].set.assert_any_call(cv.CAP_PROP_FRAME_WIDTH, 1280)

    def test_default_still_usable(self):
        cv, cams, _ = self.run_camera([(640, 480)] * 5)
        cams[-1].set.assert_not_called()
