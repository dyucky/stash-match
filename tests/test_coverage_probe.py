import pytest

from app.coverage_probe import describe


@pytest.mark.parametrize(("yards", "size"), [(100, "small"), (500, "medium"), (900, "large")])
def test_describe(yards, size):
    assert describe(yards) == f"{size} project"
