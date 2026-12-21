import pytest

from spendlens import __version__
from spendlens.cli import main


def test_version_flag_prints_version(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_info_reads_environment(monkeypatch, capsys):
    monkeypatch.setenv("SPENDLENS_ENV", "test")
    assert main(["info"]) == 0
    assert "env=test" in capsys.readouterr().out
