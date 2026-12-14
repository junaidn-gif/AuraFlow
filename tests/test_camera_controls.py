import unittest
from unittest.mock import Mock
from auraflow.camera_controls import apply_controls,restore_controls,valid_controls

class CameraControlTests(unittest.TestCase):
    def fake(self):
        cv=Mock()
        cv.CAP_PROP_BRIGHTNESS=1
        cv.CAP_PROP_EXPOSURE=2
        cv.CAP_PROP_AUTO_EXPOSURE=3
        cap=Mock()
        props={1:128,2:-5,3:1}
        cap.get.side_effect=lambda key:props[key]
        def set_value(key,value):
            props[key]=value
            return True
        cap.set.side_effect=set_value
        return cv,cap,props
    def test_defaults_never_write(self):
        cv,cap,props=self.fake()
        old,results=apply_controls(cv,cap,{})
        restore_controls(cv,cap,old)
        self.assertEqual(results,{})
        cap.set.assert_not_called()
    def test_apply_restore_only_requested_controls(self):
        cv,cap,props=self.fake()
        original,audit=apply_controls(cv,cap,{'brightness':95,'exposure':-7})
        self.assertEqual(props,{1:95,2:-7,3:0})
        self.assertTrue(audit['brightness']['matched'])
        self.assertTrue(audit['exposure']['matched'])
        restore_controls(cv,cap,original)
        self.assertEqual(props,{1:128,2:-5,3:1})
    def test_unsupported_driver_reported_not_confirmed(self):
        cv,cap,props=self.fake()
        cap.set.side_effect=None
        cap.set.return_value=False
        _,audit=apply_controls(cv,cap,{'brightness':90})
        self.assertFalse(audit['brightness']['matched'])
    def test_invalid_values_ignored(self):
        self.assertEqual(valid_controls({'brightness':float('nan'),'exposure':-20}),{})
