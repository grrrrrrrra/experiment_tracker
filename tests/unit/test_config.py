from pathlib import Path

import pytest

from tracker.config import Settings


def test_defaults_when_environment_is_empty():
    assert Settings.from_env({}) == Settings()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1", True),
        ("true", True),
        ("YES", True),
        (" on ", True),
        ("0", False),
        ("", False),
        ("no", False),
    ],
)
def test_offline_flag_parsing(value, expected):
    assert Settings.from_env({"XT_OFFLINE": value}).offline is expected


def test_values_are_read_from_environment():
    settings = Settings.from_env(
        {
            "XT_SERVER_URL": "http://tracker:9000",
            "XT_OFFLINE_DIR": "/tmp/xt",
            "XT_BATCH_SIZE": "250",
            "XT_FLUSH_INTERVAL": "0.5",
            "XT_TIMEOUT": "2",
            "XT_RETRIES": "5",
        }
    )

    assert settings.server_url == "http://tracker:9000"
    assert settings.offline_dir == Path("/tmp/xt")
    assert (settings.batch_size, settings.flush_interval) == (250, 0.5)
    assert (settings.timeout, settings.retries) == (2.0, 5)
