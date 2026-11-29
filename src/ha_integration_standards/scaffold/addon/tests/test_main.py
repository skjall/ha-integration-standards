"""The add-on starts."""

from __future__ import annotations

import logging

import pytest

from {{slug}}.__main__ import main


def test_main_starts_and_says_so(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        assert main() == 0

    assert "started" in caplog.text
