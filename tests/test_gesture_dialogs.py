import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import unittest
from unittest.mock import Mock, patch
from PySide6.QtWidgets import QApplication, QPushButton
from PySide6.QtCore import QTimer
from auraflow.app import MainWindow
from auraflow.gestures import Pose,Action

APP=QApplication.instance() or QApplication([])

class DialogTests(unittest.TestCase):
    def setUp(self):
        w=self.w=MainWindow(demo=True)
        w.timer.stop(); w.poll.stop()
        w.demo=False; w.camera_live=True; w.verification_enabled=False
        w.click_mode='fist'; w.router.paused=False
        w.worker=Mock(); w.pointer_worker=Mock()
        w.router.single.cursor_reanchor=True
        self.t=1.
        self.events=[]
        w.pointer_worker.submit.side_effect=lambda a,*args:self.events.append(a)

    def tearDown(self):
        w=self.w
        w.demo=True; w.worker=w.pointer_worker=None
        w.close(); APP.processEvents()

    def modal(self,op,func):
        errors=[]
        def inspect():
            dialog=APP.activeModalWidget()
            try:
                self.assertIsNotNone(dialog)
                func(dialog)
            except BaseException as exc:
                errors.append(exc)
            finally:
                if dialog and dialog.isVisible(): dialog.reject()
        QTimer.singleShot(0,inspect)
        with patch('auraflow.app.discover',return_value=[]),patch('auraflow.app.adapters',return_value=[]):
            op()
        if errors: raise errors[0]

    def click(self,dlg,button=None):
        geo=APP.primaryScreen().geometry()
        pos=button.mapToGlobal(button.rect().center()) if button else dlg.frameGeometry().center()
        xy=((pos.x()-geo.x())/(geo.width()-1),(pos.y()-geo.y())/(geo.height()-1))
        point=Pose('point',.8,hand='Right',fingertip=xy,screen_fingertip=xy)
        self.events.clear()
        for k,n in [('palm',12),('fist',6),('palm',1)]:
            for _ in range(n):
                self.t+=1/30
                self.w.process([point,Pose(k,hand='Left')],self.t)
        self.assertIn('move',[a.name for a in self.events])
        self.assertEqual([a.name for a in self.events if a.name!='move'],['drag_down','drag_up'])
        if button:
            x,y=self.events[-1].value
            self.assertAlmostEqual(x,xy[0],places=3)
            self.assertAlmostEqual(y,xy[1],places=3)
            button.click()

    def test_settings_guide_and_hands(self):
        for op in (self.w.open_settings,self.w.open_guide,self.w.open_hands):
            self.modal(op,self.click)
            self.assertFalse(self.w.router.paused or self.w.router.holding_button)

    def test_calibration_start_measure_apply(self):
        w=self.w
        def inspect(d):
            start=next(b for b in d.findChildren(QPushButton) if b.text()=='Start calibration')
            apply=next(b for b in d.findChildren(QPushButton) if b.text().startswith('Apply recommended'))
            with patch('auraflow.app.time.monotonic',return_value=100) as clock:
                self.click(d,start)
                self.assertEqual(w.calibration.phase,'steady')
                timer=next(t for t in d.findChildren(QTimer) if t.interval()==100)
                for i in range(140):
                    if not timer.isActive(): break
                    phase=w.calibration.phase
                    v=.3+.4*(i%10)/9
                    xy=(v if phase=='sweep' else .5,v if phase=='vertical' else .5)
                    self.t+=.1
                    w.process([Pose('point',.8,hand='Right',fingertip=xy),Pose('palm',hand='Left')],self.t)
                    clock.return_value+=.1
                    timer.timeout.emit()
                self.assertTrue(apply.isEnabled())
                for _ in range(10):
                    self.t+=.04
                    w.process([],self.t)
                self.click(d,apply)
        with patch.object(w,'apply_cursor_settings') as save:
            self.modal(w.open_calibration,inspect)
            save.assert_called_once()
        self.assertIsNone(w.calibration)

    def test_block_unrelated_actions_and_respect_pause(self):
        w=self.w
        def inspect(d):
            self.assertEqual(w.dialog_actions(d,[Action('close_app'),Action('desktop'),Action('mute')]),[])
            self.assertTrue(w.router.paused)
        w.pause()
        self.modal(w.open_guide,inspect)
        self.assertTrue(w.router.paused)
