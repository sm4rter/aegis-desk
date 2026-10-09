import subprocess


def test_gate_scripts() -> None:
    assert subprocess.run(["python3", "scripts/check_repo.py"]).returncode == 0
