import unittest
from auraflow.camera_devices import group_devices, resolve, backend_index
from auraflow.camera_optimizer import trials
from auraflow.camera_cache import cache_key

class ExternalCameraTests(unittest.TestCase):
    def test_backend_indices_do_not_mix(self):
        ds=group_devices([('DirectShow',0,'Integrated','internal',1),
                          ('DirectShow',1,'Logitech C922','usb1',0x46d),
                          ('Media Foundation',0,'Logitech C922','usb1',0x46d),
                          ('Media Foundation',1,'Integrated','internal',1)])
        d=resolve(ds,'auto')
        self.assertEqual(d.name,'Logitech C922')
        self.assertEqual(backend_index(0,'DirectShow',d.indices),1)
        self.assertEqual(backend_index(0,'Media Foundation',d.indices),0)
        self.assertIsNone(backend_index(0,'Default',d.indices))
    def test_no_name_only_merge(self):
        ds=group_devices([('DirectShow',0,'Logitech','',0x46d),('Media Foundation',0,'Logitech','',0x46d)])
        self.assertEqual(len(ds),2)
        self.assertIsNone(resolve(ds,'auto'))
    def test_full_hd_and_device_backend_filter(self):
        opts=trials(device_indices={'DirectShow':1})
        self.assertTrue(any(t.width==1920 and t.fps==30 for t in opts))
        self.assertTrue(any(t.width==1280 and t.fps==60 for t in opts))
        self.assertTrue(all(t.backend=='DirectShow' for t in opts))
    def test_cache_separates_webcams(self):
        self.assertNotEqual(cache_key(0,{},'a'),cache_key(0,{},'b'))
        self.assertEqual(cache_key(0,{},'a'),cache_key(1,{},'a'))
