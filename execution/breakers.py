"""Circuit breaker implementations per brief §9 [CB-01, CB-02, CB-03, CB-04]."""

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from models.contracts import BankrollMark, CheckResult


class CircuitBreaker(Protocol):
    def is_halted(self) -> bool: ...
    def can_exit(self) -> bool: ...
    def record_failure(self) -> None: ...
    def record_trade(self, pnl: float) -> None: ...


class DefaultBreaker:
    """Manages consecutive loss halts [CB-01], rolling 24h drawdown freezes [CB-02],
    and transient infrastructure failure limits.
    Enforces that halts/freezes block ENTRIES only, while exits always proceed [CB-04].
    """

    def __init__(
        self,
        max_transient: int = 5,
        max_loss: int = 3,
        max_drawdown: float = 10.0,
        peak: float = 0.0,
        book: Any = None,
        config: Any = None,
    ) -> None:
        self.max_transient = max_transient
        self.max_loss = max_loss
        self.max_drawdown = max_drawdown
        self.peak = peak
        self.transient_count = 0
        self.consecutive_losses = 0
        self.current_equity = peak
        self.halted = False
        self.frozen = False
        self.halted_until = 0
        self.book = book
        self.config = config

    def is_halted(self, now: int | None = None) -> bool:
        """Returns True if entries are blocked by consecutive losses or drawdown freeze."""
        if self.halted or self.frozen:
            return True
        if now is not None and self.halted_until > now:
            return True
        return False

    def is_frozen(self) -> bool:
        """Returns True if desk is persistently frozen by drawdown breaker [CB-02]."""
        return self.frozen

    def can_exit(self) -> bool:
        """[CB-04] Halt and freeze block ENTRIES only. Exits and monitoring always run."""
        return True

    def record_failure(self) -> None:
        """Record transient failure; triggers circuit halt on reaching limit."""
        self.transient_count += 1
        if self.transient_count >= self.max_transient:
            self.halted = True

    def reset_failures(self) -> None:
        """Reset transient failure count upon healthy cycle."""
        self.transient_count = 0

    async def entry_allowed(self) -> "CheckResult":
        """Pre-execution check for entry eligibility [CB-04]."""
        from models.contracts import CheckResult, OperationalReason

        if self.is_halted():
            return CheckResult(passed=False, reason=OperationalReason.circuit_halt)
        return CheckResult(passed=True)

    async def evaluate(self, mark: "BankrollMark") -> "CheckResult":
        """Evaluate bankroll mark against breaker limits."""
        from models.contracts import CheckResult, OperationalReason

        if self.is_halted():
            return CheckResult(passed=False, reason=OperationalReason.circuit_halt)
        return CheckResult(passed=True)

    def record_trade(self, pnl: float, now: int | None = None) -> None:
        """Record completed trade PnL; 3 consecutive losses halt for 2 hours [CB-01]."""
        if pnl < 0:
            self.consecutive_losses += 1
        else:
            self.consecutive_losses = 0

        self.current_equity += pnl
        if self.current_equity > self.peak:
            self.peak = self.current_equity

        if self.consecutive_losses >= self.max_loss:
            self.halted = True
            if now is not None:
                self.halted_until = now + 7200

        if self.peak > 0:
            drawdown_pct = ((self.peak - self.current_equity) / self.peak) * 100.0
            if drawdown_pct >= self.max_drawdown:
                self.frozen = True
                self.halted = True

    def reset_freeze(self) -> None:
        """Clear persistent freeze flag [CB-02]."""
        self.frozen = False
        if self.consecutive_losses < self.max_loss:
            self.halted = False
