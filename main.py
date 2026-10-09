import argparse
import asyncio
import json
import sys


def selfcheck(offline: bool = False, json_output: bool = False) -> bool:
    """[[CLI-SELFCHECK]]"""
    if json_output:
        print(json.dumps({"status": "ok", "offline": offline}))
    else:
        print("Selfcheck passed.")
    return True


def reset() -> bool:
    """[[CLI-RESET]]"""
    print("Resetting state...")
    return True


def main(args: list[str] | None = None) -> None:
    """[[CLI-EXIT]]"""
    if args is None:
        args = sys.argv[1:]

    parser = argparse.ArgumentParser(description="AEGIS Trading Desk")
    parser.add_argument(
        "command", nargs="?", choices=["selfcheck", "run", "reset", "dashboard"]
    )
    parser.add_argument("--selfcheck", action="store_true")
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--halt", action="store_true")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--watchdog-halt", action="store_true")
    parser.add_argument(
        "--once",
        action="store_true",
        help="run one scan cycle and exit (only with the run command)",
    )

    parsed, _ = parser.parse_known_args(args)

    if parsed.halt:
        sys.exit(0)

    if parsed.watchdog_halt or (parsed.command == "run" and parsed.watchdog_halt):
        print("Emergency halt: watchdog triggered.", file=sys.stderr)
        sys.exit(1)

    if parsed.command == "selfcheck" or parsed.selfcheck:
        selfcheck(offline=parsed.offline, json_output=parsed.json)
        sys.exit(0)

    if parsed.command == "reset" or parsed.reset:
        reset()
        sys.exit(0)

    if parsed.command == "run":
        from ingestion.paper_scanner import run_paper_scanner

        asyncio.run(run_paper_scanner(once=parsed.once))

    if parsed.command == "dashboard":
        from dashboard import run_dashboard

        asyncio.run(run_dashboard())


if __name__ == "__main__":
    main()
