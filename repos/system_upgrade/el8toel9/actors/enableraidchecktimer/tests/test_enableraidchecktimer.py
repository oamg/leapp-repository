from leapp.libraries.actor import enableraidchecktimer
from leapp.libraries.common.testutils import logger_mocked
from leapp.libraries.stdlib import api, CalledProcessError


def test_success(monkeypatch):

    def mock_enable_unit(unit):
        assert unit == 'raid-check.timer'

    monkeypatch.setattr(enableraidchecktimer, "enable_unit", mock_enable_unit)
    enableraidchecktimer.process()


def test_failed_to_enable(monkeypatch):

    def mock_enable_unit(unit):
        assert unit == 'raid-check.timer'
        raise CalledProcessError(
            "Failed to enable raid-check.timer",
            ["systemctl", "enable", "raid-check.timer"],
            {
                "exit_code": 1,
                "stderr": "err",
            },
        )

    monkeypatch.setattr(enableraidchecktimer, "enable_unit", mock_enable_unit)
    monkeypatch.setattr(api, "current_logger", logger_mocked())
    enableraidchecktimer.process()
    assert "Failed to enable raid-check.timer" in api.current_logger.errmsg[0]
