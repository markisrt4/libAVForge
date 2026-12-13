"""Default logging hooks. Applications can supply a structured log factory."""

import logging
from contextlib import AbstractContextManager, contextmanager
from collections.abc import Callable, Iterator
from typing import Protocol
from uuid import uuid4


class EventLog(Protocol):
    def emit(self, level: int, suffix: str, operation_id: str | None = None) -> None: ...
    def failed(self, stage: str, error: BaseException | None = None,
               operation_id: str | None = None, *, reason: str = "exception") -> None: ...
    def succeeded(self, stage: str, operation_id: str | None = None) -> None: ...
    def changed(self, stage: str, value: object, operation_id: str | None = None) -> None: ...
    def action(self, stage: str) -> AbstractContextManager[str]: ...


LogFactory = Callable[[str, str], EventLog]
Operation = Callable[[str], AbstractContextManager[str]]


class Diagnostics:
    def __init__(self, component: str, prefix: str) -> None:
        self.logger = logging.getLogger(component)

    def emit(self, level: int, suffix: str, operation_id: str | None = None) -> None:
        self.logger.log(level, "%s", suffix)

    def failed(self, stage: str, error: BaseException | None = None,
               operation_id: str | None = None, *, reason: str = "exception") -> None:
        self.logger.warning("%s failed (%s)", stage, type(error).__name__ if error else reason)

    def succeeded(self, stage: str, operation_id: str | None = None) -> None:
        self.logger.debug("%s completed", stage)

    def changed(self, stage: str, value: object, operation_id: str | None = None) -> None:
        self.logger.debug("%s changed to %s", stage, value)

    @contextmanager
    def action(self, stage: str) -> Iterator[str]:
        try:
            yield uuid4().hex
        except Exception as error:
            self.failed(stage, error)
            raise
