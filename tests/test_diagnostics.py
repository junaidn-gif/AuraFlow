import unittest
from auraflow.diagnostics import LiveDiagnostics
from auraflow.gestures import Action


class DiagnosticsTests(unittest.TestCase):
    def test_no_samples(self):
        self.assertEqual(LiveDiagnostics().summary()['frames'],0)

    def test_frame_gaps_latency_and_commands(self):
        d=LiveDiagnostics()
        d.frame(1,1.02,30,(1280,720),(640,360),1)
        d.actions([Action('move',(.2,.2)),Action('drag_down',(.2,.2))])
        d.frame(1.04,1.06,30,(1280,720),(640,360),1)
        d.actions([Action('drag_move',(.3,.3))])
        d.frame(1.20,1.25,15,(640,480),(480,360),0)
        d.block()
        s=d.summary()
        self.assertEqual(s['frames'],3)
        self.assertEqual(s['frame_gaps_over_100ms'],1)
        self.assertEqual(s['capture_read_to_gui_p95_ms'],50)
        self.assertEqual(s['verification_blocked_frames'],1)
        self.assertEqual(s['pointer_move_commands'],1)
        self.assertEqual(s['drag_move_commands'],1)
        self.assertEqual(s['click_or_press_commands'],1)
        self.assertEqual(s['last_capture_resolution'],[640,480])

    def test_bounded_buffer_and_no_coordinates(self):
        d=LiveDiagnostics(3)
        for i in range(6):
            d.frame(i,i+.01,30,(640,480),(640,480),1)
            d.actions([Action('move',(.123456,.987654))])
        self.assertEqual(d.summary()['frames'],3)
        self.assertEqual(d.summary()['pointer_move_commands'],3)
        self.assertNotIn('0.123456',str(d.samples))

    def test_capture_timing_is_separate_from_processed_fps(self):
        d=LiveDiagnostics()
        d.frame(1,1.03,15,(640,480),(640,480),1,dict(capture_sequence=10,
                 capture_overwritten=4,inference_ms=23,processing_ms=27,queue_ms=3))
        d.frame(2,2.05,15,(640,480),(640,480),1,dict(capture_sequence=40,
                 capture_overwritten=19,inference_ms=25,processing_ms=30,queue_ms=20))
        s=d.summary()
        self.assertEqual(s['camera_capture_fps'],30)
        self.assertEqual(s['processed_fps'],1)
        self.assertEqual(s['capture_frames_overwritten'],15)
        self.assertEqual(s['inference_p95_ms'],25)
        self.assertEqual(s['capture_queue_p95_ms'],20)
