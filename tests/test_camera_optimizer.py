import unittest
from auraflow.camera_optimizer import trials, measure, rank
from auraflow.gpu import label_alignment, Point, Category, Result

class CameraOptimizationTests(unittest.TestCase):
    def test_probe_variants_and_overrides(self):
        options=trials()
        self.assertTrue(any(t.backend=='Media Foundation' and t.fourcc=='MJPG' and t.fps==60 for t in options))
        self.assertTrue(any(t.backend=='DirectShow' and t.fourcc=='YUY2' for t in options))
        self.assertTrue(all(t.backend=='DirectShow' and t.fourcc=='MJPG' for t in trials('DirectShow','MJPG')))
        self.assertTrue(all(t.backend=='Default' for t in trials(windows=False)))
    def test_measure_real_cadence(self):
        self.assertEqual(measure([i/30 for i in range(31)])['fps'],30)
        self.assertEqual(measure([i/15 for i in range(16)])['fps'],15)
        self.assertIsNone(measure([0,1]))
    def test_faster_camera_wins_over_resolution(self):
        self.assertGreater(rank(dict(fps=30,gap_p95_ms=34,width=640,height=480)),
                           rank(dict(fps=15,gap_p95_ms=70,width=1280,height=720)))

class AlignmentTests(unittest.TestCase):
    def result(self,labels,xs):
        points=[[Point(x,.5,0)]*21 for x in xs]
        return Result(points,[[Category(l,.99)] for l in labels],points)
    def test_same_and_opposite_labels(self):
        cpu=self.result(['Left'],[.3])
        self.assertIs(label_alignment(cpu,self.result(['Left'],[.3])),False)
        self.assertIs(label_alignment(cpu,self.result(['Right'],[.3])),True)
        self.assertIsNone(label_alignment(cpu,self.result(['Right'],[.7])))
    def test_two_hands_reordered(self):
        cpu=self.result(['Left','Right'],[.2,.8])
        self.assertIs(label_alignment(cpu,self.result(['Left','Right'],[.8,.2])),True)
        self.assertIsNone(label_alignment(cpu,self.result(['Left','Left'],[.2,.8])))
