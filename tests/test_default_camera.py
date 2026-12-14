import unittest
from unittest.mock import Mock
from auraflow.performance import open_camera, PerformancePolicy

class DefaultCameraTests(unittest.TestCase):
    def test_no_capture_property_writes(self):
        cv=Mock()
        cap=cv.VideoCapture.return_value
        cap.isOpened.return_value=True
        frame=Mock()
        cap.read.return_value=(True,frame)
        handle,image,stamp=open_camera(cv,1,'Camera default',True,compression='YUY2',exposure=-7)
        self.assertIs(handle,cap)
        self.assertIs(image,frame)
        cv.VideoCapture.assert_called_once_with(1,cv.CAP_ANY)
        cap.set.assert_not_called()
        cap.release.assert_not_called()

    def test_named_camera_only_uses_matching_backend_index(self):
        cv=Mock()
        cap=cv.VideoCapture.return_value
        cap.isOpened.return_value=True
        cap.read.return_value=(True,Mock())
        open_camera(cv,0,'Camera default',True,device_indices={'DirectShow':2})
        cv.VideoCapture.assert_called_once_with(2,cv.CAP_DSHOW)
        cap.set.assert_not_called()

    def test_inference_remains_adaptive(self):
        policy=PerformancePolicy('Camera default')
        self.assertEqual(policy.long_edge,640)
        for _ in range(40): policy.observe(.05,30)
        self.assertEqual(policy.long_edge,480)
