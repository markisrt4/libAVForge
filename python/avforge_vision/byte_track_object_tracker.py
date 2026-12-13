# SPDX-FileCopyrightText: 2026 Mark G. Russell
# SPDX-License-Identifier: MIT

"""ByteTrack adapter for normalized detections."""

from __future__ import annotations

import warnings
from importlib import import_module
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from .diagnostics import Diagnostics, LogFactory
from .object_detector_if import Detection, DetectionFrame
from .object_tracker_if import ObjectTrack, ObjectTrackerIf, TrackFrame

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray


class _TrackedDetections(Protocol):
    @property
    def tracker_id(self) -> NDArray[np.int_] | None: ...

    @property
    def xyxy(self) -> NDArray[np.float32]: ...

    @property
    def confidence(self) -> NDArray[np.float32] | None: ...


@runtime_checkable
class _ByteTrack(Protocol):
    def update_with_detections(self, detections: object) -> _TrackedDetections: ...


class ByteTrackObjectTracker(ObjectTrackerIf):
    """Track detections with Supervision's ByteTrack implementation."""

    log_factory: LogFactory = Diagnostics

    def __init__(self, *, frame_rate: int = 30) -> None:
        self._diagnostics = self.log_factory("vision.tracker", "vision")
        try:
            sv = import_module("supervision")
        except ModuleNotFoundError as exc:
            self._diagnostics.failed("tracker_load", exc)
            raise RuntimeError(
                "supervision is required for ByteTrack; run the camera perception setup script"
            ) from exc
        if not callable(getattr(sv, "ByteTrack", None)):
            raise RuntimeError(
                "Installed supervision does not provide ByteTrack. "
                "Install supervision==0.28.0."
            )
        try:
            self._match_boxes = import_module("avforge").match_boxes
        except (ImportError, AttributeError):
            self._match_boxes = None
        self._sv = sv
        self._frame_rate = frame_rate
        with self._diagnostics.action("tracker_load"):
            self._tracker = self._new_tracker()
        self._diagnostics.changed("tracker", "ready")
        self._first_seen: dict[int, float] = {}
        self._labels: dict[int, str] = {}

    def reset(self) -> None:
        with self._diagnostics.action("reset"):
            self._tracker = self._new_tracker()
            self._first_seen.clear()
            self._labels.clear()

    def _new_tracker(self) -> _ByteTrack:
        # Supervision 0.28 deprecated this adapter in favor of ByteTrackTracker
        # from the separate `trackers` distribution. Keep the proven adapter
        # until that new dependency and API migration are explicitly adopted.
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message=r"The `ByteTrack` was deprecated.*",
                category=FutureWarning,
            )
            tracker = self._sv.ByteTrack(frame_rate=self._frame_rate)
        if not isinstance(tracker, _ByteTrack):
            raise RuntimeError("Installed supervision does not provide a compatible ByteTrack")
        return tracker

    def update(self, detections: DetectionFrame) -> TrackFrame:
        import numpy as np

        source = detections.detections
        if source:
            xyxy = np.asarray(
                [[d.x, d.y, d.x + d.width, d.y + d.height] for d in source],
                dtype=np.float32,
            )
            scores = np.asarray([d.confidence for d in source], dtype=np.float32)
            # ByteTrack requires a numeric class id. Stable per-frame label ids
            # are sufficient because the adapter preserves the authoritative text label
            # separately and resolves it by overlap below.
            labels = sorted({d.label for d in source})
            label_to_id = {label: index for index, label in enumerate(labels)}
            class_id = np.asarray([label_to_id[d.label] for d in source], dtype=int)
            sv_detections = self._sv.Detections(
                xyxy=xyxy,
                confidence=scores,
                class_id=class_id,
            )
        else:
            sv_detections = self._sv.Detections.empty()

        tracked = self._tracker.update_with_detections(sv_detections)
        result: list[ObjectTrack] = []
        tracker_ids = tracked.tracker_id
        if tracker_ids is None:
            return TrackFrame(detections.timestamp_s, detections.sequence, ())

        matches = None
        if self._match_boxes is not None and source:
            matches = self._match_boxes(tracked.xyxy.tolist(), xyxy.tolist())

        for index, raw_id in enumerate(tracker_ids):
            track_id = int(raw_id)
            x1, y1, x2, y2 = (float(v) for v in tracked.xyxy[index])
            confidence = float(tracked.confidence[index]) if tracked.confidence is not None else 0.0
            if matches is None:
                label = self._match_label(x1, y1, x2, y2, source)
            else:
                match = matches[index]
                label = source[match].label if match >= 0 else None
            if label is not None:
                self._labels[track_id] = label
            else:
                label = self._labels.get(track_id, "object")

            first_seen = self._first_seen.setdefault(track_id, detections.timestamp_s)
            result.append(
                ObjectTrack(
                    track_id=track_id,
                    label=label,
                    confidence=max(0.0, min(1.0, confidence)),
                    x=max(0.0, min(1.0, x1)),
                    y=max(0.0, min(1.0, y1)),
                    width=max(0.0, min(1.0, x2) - max(0.0, min(1.0, x1))),
                    height=max(0.0, min(1.0, y2) - max(0.0, min(1.0, y1))),
                    age_s=max(0.0, detections.timestamp_s - first_seen),
                )
            )

        return TrackFrame(detections.timestamp_s, detections.sequence, tuple(result))

    @staticmethod
    def _match_label(
        x1: float, y1: float, x2: float, y2: float, source: tuple[Detection, ...]
    ) -> str | None:
        """Return the source label with greatest IoU for one tracked box."""
        best_label = None
        best_iou = 0.0
        for detection in source:
            dx1, dy1 = detection.x, detection.y
            dx2, dy2 = dx1 + detection.width, dy1 + detection.height
            ix1, iy1 = max(x1, dx1), max(y1, dy1)
            ix2, iy2 = min(x2, dx2), min(y2, dy2)
            intersection = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
            union = (x2 - x1) * (y2 - y1) + detection.width * detection.height - intersection
            iou = intersection / union if union > 0.0 else 0.0
            if iou > best_iou:
                best_iou = iou
                best_label = detection.label
        return best_label
