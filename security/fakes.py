"""Fake security checkers for testing without live networks."""

from typing import Any

from models.contracts import (
    CheckResult,
    OperationalReason,
    Reason,
    SecurityEvidence,
    SecurityResult,
)


class FakeSecurityChecker:
    """Configurable fake security checker implementing SecurityChecker protocol."""

    def __init__(
        self,
        should_pass: bool = True,
        reject_reason: Reason | OperationalReason | None = None,
        transient: bool = False,
        sources: list[str] | None = None,
    ) -> None:
        self.should_pass = should_pass
        self.reject_reason = reject_reason
        self.transient = transient
        self.sources = sources or ["fake_security"]
        self.call_count = 0

    async def check(self, token: Any, *, refresh: bool = False) -> SecurityResult:
        self.call_count += 1
        if self.should_pass:
            check_res = CheckResult(passed=True)
            return SecurityResult(
                check=check_res,
                token=token,
                evidence=SecurityEvidence(sources=self.sources),
                transient=False,
            )
        else:
            reason = self.reject_reason or Reason.data_unavailable
            check_res = CheckResult(
                passed=False,
                reason=reason,
                transient=self.transient,
            )
            return SecurityResult(
                check=check_res,
                token=token,
                evidence=SecurityEvidence(
                    sources=self.sources,
                    flags_found=[str(reason)],
                ),
                transient=self.transient,
            )
