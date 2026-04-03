# tests/test_confidence.py


def test_confidence_level_ordering():
    from src.confidence import ConfidenceLevel

    assert ConfidenceLevel.high > ConfidenceLevel.medium > ConfidenceLevel.low


def test_confidence_level_max():
    from src.confidence import ConfidenceLevel

    values = [ConfidenceLevel.low, ConfidenceLevel.high, ConfidenceLevel.medium]
    assert max(values) == ConfidenceLevel.high


def test_confidence_level_from_string():
    from src.confidence import ConfidenceLevel

    assert ConfidenceLevel["high"] == ConfidenceLevel.high
    assert ConfidenceLevel["low"] == ConfidenceLevel.low
