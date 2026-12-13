import sys
import unittest

import avforge


@unittest.skipUnless(sys.platform.startswith("linux"), "V4L2 requires Linux")
class CameraTests(unittest.TestCase):
    def test_lifecycle(self):
        camera = avforge.V4L2Camera("/dev/null", width=320, height=240, fps=30)
        self.assertIsInstance(camera, avforge.Camera)
        with self.assertRaises(RuntimeError):
            camera.open()
        self.assertFalse(camera.is_open)
        for operation in (camera.read, camera.controls, lambda: camera.width):
            with self.assertRaises(RuntimeError):
                operation()
        camera.close()
        camera.close()

    def test_discovery(self):
        for device in avforge.V4L2Camera.devices():
            self.assertTrue(device.path.startswith("/dev/video"))
            self.assertTrue(device.name)

    def test_empty_mode(self):
        with self.assertRaises(ValueError):
            avforge.V4L2Camera(width=0)
