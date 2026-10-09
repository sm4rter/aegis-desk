import pytest

from main import main, reset, selfcheck

pytestmark = pytest.mark.operational


def test_cli_exit_behavior() -> None:
    """[[CLI-EXIT]]"""
    with pytest.raises(SystemExit) as excinfo:
        main(["--halt"])
    assert excinfo.value.code == 0


def test_cli_selfcheck_behavior() -> None:
    """[[CLI-SELFCHECK]]"""
    result = selfcheck(offline=True, json_output=True)
    assert result is True


def test_cli_reset_behavior() -> None:
    """[[CLI-RESET]]"""
    result = reset()
    assert result is True


def test_cli_run_once_starts_paper_scanner(monkeypatch: pytest.MonkeyPatch) -> None:
    from ingestion import paper_scanner

    calls: list[bool] = []

    async def fake_run_paper_scanner(*, once: bool = False) -> None:
        calls.append(once)

    monkeypatch.setattr(paper_scanner, "run_paper_scanner", fake_run_paper_scanner)
    main(["run", "--once"])

    assert calls == [True]


def test_cli_dashboard_starts_local_interface(monkeypatch: pytest.MonkeyPatch) -> None:
    import dashboard

    calls: list[bool] = []

    async def fake_run_dashboard() -> None:
        calls.append(True)

    monkeypatch.setattr(dashboard, "run_dashboard", fake_run_dashboard)
    main(["dashboard"])

    assert calls == [True]
