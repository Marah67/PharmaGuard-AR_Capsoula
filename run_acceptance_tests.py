"""Runner for the competition acceptance scenarios."""

import pytest


if __name__ == "__main__":
    exit_code = pytest.main(["-q", "tests/test_acceptance.py"])
    raise SystemExit(exit_code)

