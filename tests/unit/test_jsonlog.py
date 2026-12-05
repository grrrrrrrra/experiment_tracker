import io
import json
import logging
from collections.abc import Iterator

import pytest

from tracker.jsonlog import configure_logging


@pytest.fixture(autouse=True)
def _restore_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    root.handlers, root.level = handlers, level


def test_emits_valid_json_with_extra_fields() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream)

    logging.getLogger("xt.test").info("run started", extra={"run_id": "abc"})

    record = json.loads(stream.getvalue())
    assert record["message"] == "run started"
    assert record["level"] == "INFO"
    assert record["logger"] == "xt.test"
    assert record["run_id"] == "abc"


@pytest.mark.parametrize(
    ("level", "emitted"),
    [("DEBUG", True), ("INFO", True), ("WARNING", False)],
)
def test_level_filters_records(level: str, emitted: bool) -> None:
    stream = io.StringIO()
    configure_logging(level, stream)

    logging.getLogger("xt.test").info("hello")

    assert bool(stream.getvalue()) is emitted


def test_exception_is_included() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream)

    try:
        raise ValueError("boom")
    except ValueError:
        logging.getLogger("xt.test").exception("failed")

    record = json.loads(stream.getvalue())
    assert "ValueError: boom" in record["exc_info"]
