import unittest
from unittest.mock import Mock
from auraflow.gestures import Pose
from auraflow.handsfree import HandsFree
from auraflow.system import WindowsInput


class FistPauseTests(unittest.TestCase):
    def test_click_hand_left_in_view(self):
        for fps in (15, 24, 30, 45, 60):
            for side in ('Left','Right'):
                for loss in ('held','released','before'):
                    with self.subTest(fps=fps,side=side,loss=loss):
                        r=HandsFree(True)
                        p=Pose('point',.9,fingertip=(.4,.5),hand=side)
                        other='Left' if side=='Right' else 'Right'
                        events=[]
                        for i in range(fps*4):
                            k='palm' if i<fps or loss=='before' else 'fist'
                            if loss=='released' and i>=1.4*fps: k='palm'
                            poses=[p,Pose(k,hand=other)] if i<1.5*fps else [Pose('thumb_up',hand=other)]
                            events.extend(a.name for a in r.update_fist(poses,i/fps))
                        self.assertFalse(r.paused or r.holding_button)
                        self.assertNotIn('toggle_pause',events)
                        self.assertEqual(events.count('drag_down'),int(loss!='before'))
                        self.assertEqual(events.count('drag_down'),events.count('drag_up'))

    def test_manual_pause_can_resume_and_stay_live(self):
        r=HandsFree(True)
        r.paused=True
        events=[a.name for i in range(180) for a in r.update_fist([Pose('thumb_up',hand='Left')],i/30)]
        self.assertEqual(events,['toggle_pause'])
        self.assertFalse(r.paused)

    def test_opt_in_and_legacy(self):
        for fist in (True,False):
            r=HandsFree(True)
            r.fist_thumb_pause=fist
            r.reset()
            for i in range(40):
                (r.update_fist if fist else r.update)([Pose('thumb_up',hand='Left')],i/30)
            self.assertTrue(r.paused)

    def test_real_corner_only(self):
        monitor=WindowsInput.__new__(WindowsInput)
        monitor.user32=Mock()
        for x,y,expected in [(0,0,True),(2,2,True),(1919,0,False),(-1200,-400,False),(-350,0,False)]:
            def position(ptr):
                ptr._obj.x=x
                ptr._obj.y=y
                return 1
            monitor.user32.GetCursorPos.side_effect=position
            self.assertEqual(monitor.corner_stop(),expected)

    def test_windows_position_failure(self):
        from ctypes import set_last_error
        monitor=WindowsInput.__new__(WindowsInput)
        monitor.user32=Mock()
        monitor.user32.GetSystemMetrics.return_value=101
        def position(ptr):
            ptr._obj.x=50; ptr._obj.y=50
            return 1
        monitor.user32.GetCursorPos.side_effect=position
        monitor.move((.5,.5))
        monitor.user32.SetCursorPos.assert_not_called()
        def blocked(x,y):
            set_last_error(5)
            return 0
        monitor.user32.SetCursorPos.side_effect=blocked
        with self.assertRaisesRegex(RuntimeError,'Windows could not move the pointer.*5'):
            monitor.move((.6,.5))

    def test_worker_drops_stale_presses_and_recovers(self):
        import threading
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from auraflow.system import SystemController
        from auraflow.workers import ControlWorker
        from auraflow.gestures import Action
        for name in ('move','drag_down','drag_move','drag_up','click'):
            with self.subTest(name=name):
                controller=SystemController.__new__(SystemController)
                controller.input=Mock()
                controller.drag_held=name in ('drag_move','drag_up')
                controller.input.move.side_effect=[RuntimeError('Windows could not move the pointer.'),None]
                if name=='drag_move':
                    controller.input.mouse_button.side_effect=[RuntimeError('blocked'),None]
                worker=ControlWorker()
                failed=threading.Event(); recovered=threading.Event()
                errors=[]
                def on_error(k,m,e):
                    errors.append((k,m)); failed.set()
                def on_result(k,data,e):
                    if k=='move': recovered.set()
                worker.error.connect(on_error,Qt.ConnectionType.DirectConnection)
                worker.result.connect(on_result,Qt.ConnectionType.DirectConnection)
                with patch('auraflow.system.SystemController',return_value=controller):
                    worker.submit(Action(name,(.3,.4)))
                    worker.submit(Action('drag_down',(.6,.6)))
                    worker.renew_drag()
                    worker.start()
                    try:
                        self.assertTrue(failed.wait(3),errors)
                        self.assertEqual(errors,[(name,'Windows could not move the pointer.')])
                        self.assertFalse(controller.drag_held)
                        self.assertFalse(worker.queue)
                        worker.submit(Action('drag_down',(.5,.5)))
                        self.assertFalse(worker.queue)
                        worker.invalidate()
                        worker.submit(Action('move',(.2,.3)))
                        self.assertTrue(recovered.wait(3),errors)
                        self.assertTrue(all(not c.args[0] for c in controller.input.mouse_button.call_args_list))
                        controller.input.click.assert_not_called()
                    finally:
                        worker.stop(); worker.wait(3000)

    def test_gui_windows_errors_restore_fist_control(self):
        import os,time
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        from PySide6.QtWidgets import QApplication
        from auraflow.app import MainWindow
        app=QApplication.instance() or QApplication([])
        w=MainWindow(demo=True)
        w.poll.stop(); w.timer.stop()
        w.demo=False; w.verification_enabled=False; w.router.paused=False
        w.click_mode='fist'; w.pointer_worker=Mock(epoch=7)
        w.router.fist_thumb_pause=False
        try:
            p=Pose('point',.9,hand='Right',fingertip=(.3,.4))
            for name in ('move','drag_down','drag_move','drag_up','click'):
                w.pointer_error(name,'Windows could not move the pointer.',7)
                self.assertFalse(w.router.paused)
                self.assertEqual(w.last_pointer_error['action'],name)
                self.assertTrue(w.window_release_guard)
                w.process([p,Pose('fist',hand='Left')],time.monotonic())
                self.assertFalse(w.router.holding_button)
                start=time.monotonic()+.2
                for i in range(15):
                    w.process([p,Pose('palm',hand='Left')],start+i/30)
                self.assertIsNotNone(w.router.single.cursor)
                self.assertFalse(w.window_release_guard or w.router.paused)
        finally:
            w.demo=True; w.pointer_worker=None; w.close(); app.processEvents()
