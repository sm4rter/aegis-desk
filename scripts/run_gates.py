#!/usr/bin/env python3
import json
import subprocess
import sys
from pathlib import Path


def run_cmd(name: str, cmd: list[str], cwd: Path | None = None) -> tuple[bool, str]:
    print(f"\n=== Running {name} ===")
    print(f"Command: {' '.join(cmd)}")
    res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout)
        print(res.stderr)
        print(f"❌ {name} FAILED (exit code {res.returncode})")
        return False, res.stdout + res.stderr
    print(f"✅ {name} PASSED")
    return True, res.stdout


def main() -> None:
    Path("artifacts").mkdir(exist_ok=True)
    gates = [
        ("G0_Python", [sys.executable, "--version"]),
        ("G0_PipCheck", [sys.executable, "-m", "pip", "check"]),
        ("G1_Ruff_Check", ["./.venv/bin/ruff", "check", "."]),
        ("G1_Ruff_Format", ["./.venv/bin/ruff", "format", "--check", "."]),
        ("G2_Mypy", ["./.venv/bin/mypy", "."]),
        (
            "G3_Pytest",
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-x",
                "--junitxml=artifacts/tests.xml",
                "--cov=.",
                "--cov-report=term-missing",
                "--cov-report=json:artifacts/coverage.json",
            ],
        ),
        ("G4_CheckRepo", [sys.executable, "scripts/check_repo.py", "--json"]),
        ("G5_Recovery", [sys.executable, "-m", "pytest", "-q", "-x", "-m", "recovery"]),
        ("G6_Execution", [sys.executable, "-m", "pytest", "-q", "-x", "-m", "execution_contract"]),
        ("G7_Operational_CLI", [sys.executable, "main.py", "selfcheck", "--offline", "--json"]),
        ("G7_Operational_Tests", [sys.executable, "-m", "pytest", "-q", "-x", "-m", "operational"]),
        (
            "G8_Simulate",
            [
                sys.executable,
                "simulate.py",
                "--output-dir",
                "artifacts/simulation",
                "--seed",
                "1234",
            ],
        ),
        (
            "G9_Traceability",
            [
                sys.executable,
                "scripts/check_traceability.py",
                "--spec",
                "SPEC.md",
                "--junit",
                "artifacts/tests.xml",
                "--json",
            ],
        ),
        (
            "G10_ConfigUsage",
            [sys.executable, "scripts/check_config_usage.py", "--config", "config.yaml", "--json"],
        ),
        ("G11_Handoff", [sys.executable, "scripts/check_handoff.py", "--json"]),
    ]

    results = {}
    all_passed = True

    for name, cmd in gates:
        passed, out = run_cmd(name, cmd)
        results[name] = {"passed": passed, "output": out[:500]}
        if not passed:
            all_passed = False
            break

    Path("artifacts/gates.json").write_text(json.dumps(results, indent=2))

    if all_passed:
        print("\n🎉 ALL GATES GREEN!")
        sys.exit(0)
    else:
        print("\n❌ SOME GATES FAILED. See artifacts/gates.json")
        sys.exit(1)


if __name__ == "__main__":
    main()
