from analyzers.detector_registry import DetectorRegistry


def test_detector_registry_keeps_registration_and_result_order():
    registry: DetectorRegistry[str, str] = DetectorRegistry()
    registry.register(lambda value: [f"first:{value}"])
    registry.register(lambda value: [f"second:{value}", "extra"])

    assert registry.detect("repo") == ["first:repo", "second:repo", "extra"]
