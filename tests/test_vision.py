import os
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from avforge_vision.camera_frame_processor import CameraFrameProcessor, CameraMode
from avforge_vision.camera_if import CameraFrame
from avforge_vision.pipeline import VideoPipeline
from avforge_vision.yolo_object_detector import YoloObjectDetector


class PipelineTests(unittest.TestCase):
    def test_fanout(self):
        processor = CameraFrameProcessor(CameraMode.DAY)
        pipeline = VideoPipeline(processor)
        preview = pipeline.subscribe()
        recording = pipeline.subscribe(capacity=2, overflow="newest")
        sampled = pipeline.subscribe(fps=2)
        worker = Mock()
        frames = [CameraFrame(np.zeros((2, 4, 3), np.uint8), i / 4, i) for i in range(3)]
        for frame in frames:
            self.assertIs(pipeline.publish(frame, inference=worker), frame)
        self.assertIs(worker.submit.call_args.args[0], frames[2])
        self.assertIs(preview.take(), frames[2])
        self.assertEqual(preview.dropped, 2)
        self.assertEqual((sampled.dropped, sampled.skipped), (1, 1))
        self.assertIs(sampled.take(), frames[2])
        pipeline.close()
        self.assertEqual(recording.dropped, 1)
        self.assertIs(recording.take(), frames[0])
        self.assertIs(recording.take(), frames[1])
        self.assertIsNone(recording.take(None))
        with self.assertRaises(RuntimeError):
            pipeline.publish(frames[0])

    def test_shutdown(self):
        pipeline = VideoPipeline()
        stream = pipeline.subscribe()
        finished = threading.Event()

        def read():
            if stream.take(None) is None:
                finished.set()

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        pipeline.unsubscribe(stream)
        self.assertTrue(finished.wait(1))
        reader.join(1)
        for kwargs in (dict(capacity=0), dict(fps=-1), dict(overflow="bad")):
            with self.assertRaises(ValueError):
                pipeline.subscribe(**kwargs)

    def test_detection_filter_clipping_and_metadata(self):
        box = SimpleNamespace(cls=np.array([0]), conf=np.array([0.9]),
                              xyxy=np.array([[-1, 1, 20, 4]]))
        model = Mock()
        model.predict.return_value = [SimpleNamespace(names=["car"], boxes=[box])]
        frame = CameraFrame(np.zeros((4, 8, 3), np.uint8), 2.5, 12)
        result = YoloObjectDetector(model=model).detect(frame)
        self.assertEqual((result.timestamp_s, result.sequence), (2.5, 12))
        found, = result.detections
        self.assertEqual((found.x, found.y, found.width, found.height), (0, .25, 1, .75))
        self.assertFalse(YoloObjectDetector(model=model, labels=["bus"]).detect(frame).detections)

    def test_native_association(self):
        import avforge
        tracks = [[0, 0, 1, 1], [3, 3, 4, 4]]
        self.assertEqual(avforge.match_boxes(tracks, []), [-1, -1])
        self.assertEqual(avforge.match_boxes(tracks, [[0, 0, .5, .5], *tracks]), [1, 2])

    @unittest.skipUnless(os.getenv("AVFORGE_TEST_WEIGHTS"), "requires local YOLO11n weights")
    def test_real_inference_and_tracking(self):
        from pathlib import Path
        import cv2
        import ultralytics
        from avforge_vision.byte_track_object_tracker import ByteTrackObjectTracker
        from avforge_vision.model_readiness import YoloModelReadiness
        from avforge_vision.yolo_object_detector import LazyYoloObjectDetector

        model = YoloModelReadiness(os.environ["AVFORGE_TEST_WEIGHTS"])
        detector = LazyYoloObjectDetector(model)
        tracker = ByteTrackObjectTracker()
        image = cv2.imread(str(Path(ultralytics.__file__).parent / "assets/bus.jpg"))
        self.assertIsNotNone(image)
        ids = []
        for i in range(3):
            result = detector.detect(CameraFrame(image, i / 30, i))
            tracks = tracker.update(result)
            ids.append(next(t.track_id for t in tracks.tracks if t.label == "bus"))
        self.assertEqual(len(set(ids)), 1)


class CaptureTests(unittest.TestCase):
    def test_low_light_and_hysteresis(self):
        try:
            import cv2  # noqa: F401
        except ImportError:
            self.skipTest("OpenCV is optional")
        processor = CameraFrameProcessor()
        pipeline = VideoPipeline(processor)
        stream = pipeline.subscribe()
        for i, (value, mode) in enumerate(((40, CameraMode.LOW_LIGHT),
                                            (76, CameraMode.LOW_LIGHT),
                                            (110, CameraMode.DAY))):
            source = CameraFrame(np.full((32, 64, 3), value, np.uint8), i / 30, i)
            frame = pipeline.publish(source)
            self.assertIs(frame, stream.take())
            self.assertEqual(frame.sequence, i)
            self.assertEqual(processor.last_effective_mode, mode)
            self.assertEqual(frame.image.shape, source.image.shape)

    def test_inference_does_not_block_preview(self):
        from avforge_vision.object_detector_if import DetectionFrame
        from avforge_vision.perception_worker import PerceptionWorker

        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        seen = []

        def detect(frame):
            seen.append(frame.sequence)
            entered.set()
            release.wait(2)
            if frame.sequence == 3:
                finished.set()
            return DetectionFrame(frame.timestamp_s, frame.sequence, 0, ())

        worker = PerceptionWorker(Mock(detect=detect))
        pipeline = VideoPipeline()
        worker.start()
        try:
            pipeline.publish(CameraFrame(None, 1, 1), inference=worker)
            self.assertTrue(entered.wait(1))
            for i in (2, 3):
                preview = pipeline.publish(CameraFrame(None, i, i), inference=worker)
                self.assertEqual(preview.sequence, i)
            release.set()
            self.assertTrue(finished.wait(1))
        finally:
            release.set()
            worker.stop()
        self.assertEqual(seen, [1, 3])
