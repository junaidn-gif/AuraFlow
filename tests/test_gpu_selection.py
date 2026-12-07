import unittest
from auraflow.gpu import Adapter, choices, select_devices, faster, comparable, Result, Point, Category

class GPUSelectionTests(unittest.TestCase):
    def test_named_adapter_selection_and_cpu(self):
        devices=[Adapter(0,'Intel Graphics',128),Adapter(1,'NVIDIA RTX',4096)]
        self.assertEqual(select_devices('cpu',devices),[])
        self.assertEqual(select_devices('gpu:1',devices),[devices[1]])
        self.assertEqual(select_devices('gpu:4',devices),[])
        self.assertEqual(select_devices('auto',devices),devices[::-1])
        self.assertIn('NVIDIA RTX',choices(devices)[-1][0])

    def test_auto_requires_measurable_speed_improvement(self):
        self.assertTrue(faster([30,31,32],[20,21,22]))
        self.assertFalse(faster([30,31,32],[29,30,31]))
        self.assertFalse(faster([],[]))

    def test_auto_agreement_check(self):
        points=[Point(.4,.5,0)]*21
        def result(label,pts): return Result([pts],[[Category(label,.99)]],[pts])
        cpu=result('Right',points)
        self.assertTrue(comparable(cpu,result('Right',[Point(.405,.505,0)]*21)))
        self.assertFalse(comparable(cpu,result('Left',points)))
        self.assertFalse(comparable(cpu,result('Right',[Point(.8,.9,0)]*21)))
        self.assertFalse(comparable(cpu,Result([],[],[])))
