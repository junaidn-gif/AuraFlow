import unittest
from unittest.mock import Mock
from auraflow.camera_optimizer import quick_enough, optimize
from auraflow.camera_cache import cache_key

class QuickOptimizerTests(unittest.TestCase):
    def test_threshold_requires_hd_and_stable_delivery(self):
        good=dict(width=1280,height=720,fps=29.9,gap_p95_ms=47)
        self.assertTrue(quick_enough(good))
        for change in ({'width':640},{'fps':15},{'gap_p95_ms':100}):
            self.assertFalse(quick_enough({**good,**change}))

    def test_one_shot_full_search_does_not_change_cache_key(self):
        self.assertEqual(cache_key(0,{}),cache_key(0,{'thorough':True}))

    def fake_capture(self,rate=30):
        cv=Mock()
        cv.CAP_PROP_FRAME_WIDTH=1
        cv.CAP_PROP_FRAME_HEIGHT=2
        cv.CAP_PROP_FPS=3
        cv.CAP_PROP_FOURCC=4
        cv.CAP_PROP_BUFFERSIZE=5
        counter=[0.]
        opened=[]
        def clock(): return counter[0]
        def new_cap(*args):
            cap=Mock()
            props={}
            cap.isOpened.return_value=True
            def set_prop(k,v):
                props[k]=v
                return True
            cap.set.side_effect=set_prop
            cap.get.side_effect=lambda k:props.get(k,0)
            def read():
                counter[0]+=1/rate
                frame=Mock()
                frame.shape=(props[2],props[1],3)
                return True,frame
            cap.read.side_effect=read
            opened.append(cap)
            return cap
        cv.VideoCapture.side_effect=new_cap
        return cv,clock,opened

    def test_quick_search_compares_backends_then_stops(self):
        cv,clock,opened=self.fake_capture()
        cap,frame,stamp,audit=optimize(cv,0,clock=clock)
        self.assertIsNotNone(cap)
        self.assertEqual(audit['search_mode'],'quick')
        self.assertEqual(audit['attempted_profiles'],2)
        self.assertEqual(len(opened),3)
        self.assertGreater(audit['available_profiles'],audit['attempted_profiles'])
        for old in opened[:-1]: old.release.assert_called_once()
        cap.release.assert_not_called()

    def test_full_search_measures_all_profiles(self):
        cv,clock,opened=self.fake_capture()
        cap,frame,stamp,audit=optimize(cv,0,clock=clock,thorough=True)
        self.assertIsNotNone(cap)
        self.assertEqual(audit['search_mode'],'full')
        self.assertEqual(audit['attempted_profiles'],audit['available_profiles'])
        self.assertEqual(len(opened),audit['attempted_profiles']+1)
