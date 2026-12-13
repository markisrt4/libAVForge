import unittest

import numpy as np
from avforge import CameraFrame, LatestFrame


class FrameTests(unittest.TestCase):
    def test_ownership(self):
        image = np.arange(18, dtype=np.uint8).reshape(2, 3, 3)
        frame = CameraFrame(image=image, timestamp_s=1.25, sequence=7)
        self.assertEqual((frame.timestamp_s, frame.sequence), (1.25, 7))
        view = frame.image
        self.assertTrue(np.shares_memory(view, frame.image))
        del frame
        image.fill(0)
        np.testing.assert_array_equal(view.ravel(), np.arange(18))
        with self.assertRaises(ValueError):
            view.setflags(write=True)

    def test_latest(self):
        slot = LatestFrame()
        image = np.zeros((2, 3, 3), np.uint8)
        self.assertFalse(slot.submit(CameraFrame(image, 1, 1)))
        self.assertTrue(slot.submit(CameraFrame(image, 2, 2)))
        self.assertEqual(slot.take().sequence, 2)
        self.assertIsNone(slot.take())

    def test_invalid(self):
        image = np.zeros((2, 3, 3), np.uint8)
        for bad in (image[:, ::2], image[:0], image[0], image.astype(float)):
            with self.assertRaises(ValueError):
                CameraFrame(bad, 1, 1)
        with self.assertRaises(ValueError):
            CameraFrame(image, float("nan"), 1)
