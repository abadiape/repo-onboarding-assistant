"""Ordered registry for static repository detectors."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Generic, TypeVar

ContextT = TypeVar("ContextT")
ResultT = TypeVar("ResultT")
Detector = Callable[[ContextT], Iterable[ResultT]]


class DetectorRegistry(Generic[ContextT, ResultT]):
    def __init__(self, detectors: Iterable[Detector[ContextT, ResultT]] = ()) -> None:
        self._detectors = list(detectors)

    def register(
        self, detector: Detector[ContextT, ResultT]
    ) -> Detector[ContextT, ResultT]:
        self._detectors.append(detector)
        return detector

    def detect(self, context: ContextT) -> list[ResultT]:
        return [result for detector in self._detectors for result in detector(context)]
