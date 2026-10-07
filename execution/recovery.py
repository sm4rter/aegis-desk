from typing import Any, Dict


def startup_recovery(unmanaged_positions: bool, mode: str, valid_creds: bool) -> Dict[str, Any]:
    if mode == "LIVE" and not valid_creds:
        return {"status": "halted", "reason": "invalid_creds"}

    if unmanaged_positions and mode == "LIVE":
        return {"status": "halted", "reason": "unmanaged_positions"}

    return {"status": "running"}
