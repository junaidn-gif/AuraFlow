import unittest
from types import SimpleNamespace

from auraflow.performance import native_input


class NativeInputTests(unittest.TestCase):
    def test_full_frame_for_each_camera_mode(self):
        for w, h in [(640, 480), (1920, 1080), (3840, 2160), (721, 1281)]:
            with self.subTest(width=w, height=h):
                frame = SimpleNamespace(shape=(h, w, 3))
                image, size = native_input(frame)
                self.assertIs(image, frame)
                self.assertEqual(size, (w, h))
