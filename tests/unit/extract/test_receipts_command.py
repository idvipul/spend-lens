"""The receipts command: the sample, and clear messages when something is missing."""

import pytest

from spendlens.cli import main


def test_sample_writes_a_pdf(tmp_path, capsys):
    assert main(["receipts", "--files", str(tmp_path), "--sample"]) == 0
    pdf = (tmp_path / "sample-receipt.pdf").read_bytes()
    assert pdf.startswith(b"%PDF-1.4")
    start = int(pdf.split(b"startxref\n")[1].split()[0])
    assert pdf[start:].startswith(b"xref")


def test_an_empty_folder_is_an_error(tmp_path):
    assert main(["receipts", "--files", str(tmp_path)]) == 1


def test_no_sign_in_is_one_clear_message(tmp_path, monkeypatch, capsys):
    pytest.importorskip("anthropic", reason="install the ai extra")
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    main(["receipts", "--files", str(tmp_path), "--sample"])
    arguments = ["--landing", str(tmp_path / "landing"), "--quarantine", str(tmp_path / "q")]
    assert main(["receipts", "--files", str(tmp_path), *arguments]) == 1
    assert "ant auth login" in capsys.readouterr().err
    assert not (tmp_path / "q").exists()
