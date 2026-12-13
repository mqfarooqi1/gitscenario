import pytest


@pytest.fixture
def basket():
    """A basket holding two items worth 30.00 in total."""
    return [("pen", 10.0, 1), ("book", 20.0, 1)]
