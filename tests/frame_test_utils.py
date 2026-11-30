"""Helpers for the frame's tests."""

import pytest

from beratools.core.registry import get_registry


def requires_tools(*tool_apis):
    """Skip a test when a tool it uses isn't installed (its module isn't in this repository)."""
    missing = [tool_api for tool_api in tool_apis if tool_api not in get_registry().by_api()]
    return pytest.mark.skipif(bool(missing), reason=f"needs {', '.join(missing)}")
