import re
from release_version import VERSION


def test_release_baseline():
    assert VERSION == '0.43.0'
    assert re.fullmatch(r'0\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)', VERSION)
