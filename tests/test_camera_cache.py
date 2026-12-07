import unittest
from unittest.mock import Mock
from auraflow.camera_cache import cache_key, cache_record, valid_record, open_cached

def options(**kwargs):
    return dict(backend='Auto',compression='Auto',exposure=-5,auto_exposure=False,**kwargs)

def record():
    return {'selected':{'request':{'backend':'Media Foundation','width':1280,'height':720,'fps':30,'fourcc':'MJPG'},
                       'width':1280,'height':720,'fps':30,'gap_p95_ms':47},'auto_value':None,'trials':[]}

class CacheTests(unittest.TestCase):
    def test_separate_camera_and_settings(self):
        opt=options()
        self.assertNotEqual(cache_key(0,opt),cache_key(1,opt))
        self.assertNotEqual(cache_key(0,opt),cache_key(0,{**opt,'exposure':-6}))
        self.assertEqual(cache_key(0,opt),cache_key(0,dict(reversed(list(opt.items())))))
    def test_invalid_profile_rejected(self):
        self.assertTrue(valid_record(record(),options(),True))
        self.assertFalse(valid_record(record(),{**options(),'backend':'DirectShow'},True))
        self.assertFalse(valid_record({},options(),True))
        self.assertIsNone(cache_record({'selected':None}))
    def fake(self,rate,width=1280):
        cv=Mock(); cap=cv.VideoCapture.return_value
        cap.isOpened.return_value=True
        frame=Mock(); frame.shape=(720,width,3)
        cap.read.return_value=(True,frame)
        counter=[0.]
        def clock():
            counter[0]+=1/(rate*2)
            return counter[0]
        return cv,cap,clock
    def test_reopens_one_camera_and_reuses_profile(self):
        cv,cap,clock=self.fake(30)
        actual,frame,stamp,audit=open_cached(cv,0,record(),options(),True,clock=clock)
        self.assertIs(actual,cap)
        self.assertEqual(audit['startup_source'],'cached')
        cv.VideoCapture.assert_called_once()
        cap.release.assert_not_called()
    def test_rejects_slow_or_wrong_resolution(self):
        for fps,width in ((10,1280),(30,640)):
            cv,cap,clock=self.fake(fps,width)
            self.assertEqual(open_cached(cv,0,record(),options(),True,clock=clock),(None,None,None,None))
            cap.release.assert_called_once()
    def test_cancelled_does_not_open_camera(self):
        cv=Mock()
        self.assertEqual(open_cached(cv,0,record(),options(),True,cancelled=lambda:True),(None,None,None,None))
        cv.VideoCapture.assert_not_called()
