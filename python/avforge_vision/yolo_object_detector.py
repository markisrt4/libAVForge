# SPDX-FileCopyrightText: 2026 Mark G. Russell
# SPDX-License-Identifier: MIT

"""Ultralytics YOLO object detector implementation."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Iterable

from .diagnostics import Diagnostics, LogFactory
from .model_readiness import (
    YoloModel,
    YoloModelReadiness,
    load_yolo_model,
)
from .object_detector_if import (
    Detection,
    DetectionFrame,
    ObjectDetectorIf,
)
from .camera_if import CameraFrame

DEFAULT_ROAD_CLASSES = frozenset({"person", "bicycle", "motorcycle", "car", "bus", "truck"})


class YoloObjectDetector(ObjectDetectorIf):
    """Run a pretrained Ultralytics YOLO model on camera frames."""

    log_factory: LogFactory = Diagnostics

    def __init__(
        self,
        model_name: str = "yolo11n.pt",
        *,
        confidence: float = 0.35,
        image_size: int = 640,
        labels: Iterable[str] = DEFAULT_ROAD_CLASSES,
        model: YoloModel | None = None,
    ) -> None:
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        if image_size <= 0:
            raise ValueError("image_size must be positive")

        self._diagnostics = self.log_factory("vision.model", "vision")
        if model is None:
            with self._diagnostics.action("model_load"):
                model = self._load_model(model_name)
            self._diagnostics.changed("model", "ready")

        self._model = model
        self._confidence = confidence
        self._image_size = image_size
        self._labels = frozenset(labels)

    @staticmethod
    def _load_model(model_name: str) -> YoloModel:
        try:
            return load_yolo_model(model_name)
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                "Ultralytics is required for YOLO detection; install it with "
                "'python -m pip install ultralytics'"
            ) from exc

    def detect(self, frame: CameraFrame) -> DetectionFrame:
        start = time.perf_counter()
        results = self._model.predict(
            source=frame.image,
            conf=self._confidence,
            imgsz=self._image_size,
            verbose=False,
        )
        inference_time_ms = (time.perf_counter() - start) * 1000.0

        detections: list[Detection] = []
        if results:
            result = results[0]
            image_height, image_width = frame.image.shape[:2]
            names = result.names

            for box in result.boxes:
                class_id = int(box.cls[0].item())
                label = str(names[class_id])
                if self._labels and label not in self._labels:
                    continue

                confidence = float(box.conf[0].item())
                x1, y1, x2, y2 = (float(value) for value in box.xyxy[0].tolist())
                x1 = max(0.0, min(x1, float(image_width)))
                y1 = max(0.0, min(y1, float(image_height)))
                x2 = max(x1, min(x2, float(image_width)))
                y2 = max(y1, min(y2, float(image_height)))

                detections.append(
                    Detection(
                        label=label,
                        confidence=confidence,
                        x=x1 / image_width,
                        y=y1 / image_height,
                        width=(x2 - x1) / image_width,
                        height=(y2 - y1) / image_height,
                    )
                )

        return DetectionFrame(
            timestamp_s=frame.timestamp_s,
            sequence=frame.sequence,
            inference_time_ms=inference_time_ms,
            detections=tuple(detections),
        )


class LazyYoloObjectDetector(ObjectDetectorIf):
    """Load YOLO on the first inference request instead of during UI startup."""

    def __init__(
        self,
        readiness: YoloModelReadiness,
        *,
        confidence: float = 0.35,
        image_size: int = 640,
        detector_factory: Callable[..., ObjectDetectorIf] = YoloObjectDetector,
    ) -> None:
        self._readiness = readiness
        self._confidence = confidence
        self._image_size = image_size
        self._detector_factory = detector_factory
        self._detector: ObjectDetectorIf | None = None
        self._lock = threading.Lock()

    def detect(self, frame: CameraFrame) -> DetectionFrame:
        return self.prepare().detect(frame)

    def prepare(self) -> ObjectDetectorIf:
        """Construct and retain the concrete detector on first activation."""
        detector = self._detector
        if detector is None:
            with self._lock:
                detector = self._detector
                if detector is None:
                    model = self._readiness.prepare()
                    detector = self._detector_factory(
                        self._readiness.model_name,
                        confidence=self._confidence,
                        image_size=self._image_size,
                        model=model,
                    )
                    self._detector = detector
        return detector
