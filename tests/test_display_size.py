import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
from auraflow.app import MainWindow
from auraflow.display_size import edid_size, sensitivity_scale
from auraflow.gestures import Pose

APP=QApplication.instance() or QApplication([])

class DisplayTests(unittest.TestCase):
    def test_edid(self):
        d=bytearray(128)
        d[1:7]=bytes([255]*6)
        d[21:23]=bytes([38,22])
        d[127]=-sum(d[:127])%256
        self.assertEqual(edid_size(d),(380,220))
        d[54]=1
        d[66:69]=bytes([126,215,16])
        d[127]=-sum(d[:127])%256
        self.assertEqual(edid_size(d),(382,215))
        d[21]=0
        self.assertIsNone(edid_size(d))
        self.assertIsNone(edid_size(b''))

    def test_switch(self):
        with TemporaryDirectory() as tmp, patch('auraflow.app.primary_size',return_value=(382,215)) as detect:
            settings=QSettings(tmp+'/prefs.ini',QSettings.Format.IniFormat)
            with patch('auraflow.app.QSettings',return_value=settings):
                w=MainWindow(demo=True)
                w.timer.stop(); w.poll.stop()
                try:
                    e=w.router.single
                    self.assertEqual(e.display_scale,(1,1))
                    w.detect_display()
                    self.assertIn('38.2',w.display_info.text())
                    w.physical_box.setChecked(False)
                    self.assertIsNone(e.display_scale)
                    w.physical_box.setChecked(True)
                    self.assertEqual(e.display_scale,(1,1))
                    self.assertTrue(settings.value('physical_display',False,bool))
                    detect.return_value=(764,430)
                    w.detect_display()
                    self.assertEqual(e.display_scale,(.5,.5))
                    w.cursor_sliders['cursor_gain'].setValue(150)
                    self.assertEqual(e.movement_gain(),(.75,.75))
                    self.assertEqual(settings.value('cursor_gain',0.,float),1.5)
                    w.cursor_sliders['cursor_gain'].setValue(100)
                    e.cursor_smooth=0
                    p=Pose('point',.8,fingertip=(.2,.2))
                    e.update(p,0)
                    self.assertEqual(e.update(p,.21)[0].value,(.5,.5))
                    q=Pose('point',.8,fingertip=(.3,.3))
                    self.assertAlmostEqual(e.update(q,.25)[0].value[0],.55)
                    detect.return_value=None
                    w.detect_display()
                    self.assertIsNone(e.display_scale)
                    w.physical_box.setChecked(False)
                    self.assertFalse(settings.value('physical_display',True,bool))
                finally:
                    w.close(); APP.processEvents()

    def test_fixed_reference_and_fallback(self):
        self.assertEqual(sensitivity_scale((764,430)),(.5,.5))
        self.assertEqual(sensitivity_scale((191,107.5)),(2.,2.))
        self.assertIsNone(sensitivity_scale(None))
        self.assertIsNone(sensitivity_scale((0,215)))
