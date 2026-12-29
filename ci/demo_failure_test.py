"""Explicitly selected failure demonstration. Not selected by normal pytest."""
def test_intentional_failure_demonstration():
    assert False, "Intentional academic failure: CI must block Docker packaging and deployment."
