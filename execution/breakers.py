from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from models.contracts import BankrollMark, CheckResult


class CircuitBreaker(Protocol):
    def is_halted(self) -> bool: ...
    def can_exit(self) -> bool: ...
    def record_failure(self) -> None: ...
    def record_trade(self, pnl: float) -> None: ...


class DefaultBreaker:
    def __init__(
        self,
        max_transient: int = 5,
        max_loss: int = 5,
        max_drawdown: float = 50.0,
        peak: float = 0.0,
    ) -> None:
        self.max_transient = max_transient
        self.max_loss = max_loss
        self.max_drawdown = max_drawdown
        self.peak = peak
        self.transient_count = 0
        self.consecutive_losses = 0
        self.current_equity = peak
        self.halted = False

    def is_halted(self) -> bool:
        return self.halted

    def can_exit(self) -> bool:
        return True

    def record_failure(self) -> None:
        self.transient_count += 1
        if self.transient_count >= self.max_transient:
            self.halted = True

    async def entry_allowed(self) -> "CheckResult":
        from models.contracts import CheckResult, OperationalReason

        if self.halted:
            return CheckResult(passed=False, reason=OperationalReason.preflight_failed)
        return CheckResult(passed=True)

    async def evaluate(self, mark: "BankrollMark") -> "CheckResult":
        from models.contracts import CheckResult

        return CheckResult(passed=True)

    def record_trade(self, pnl: float) -> None:
        if pnl < 0:
            self.consecutive_losses += 1
        else:
            self.consecutive_losses = 0

        self.current_equity += pnl
        if self.current_equity > self.peak:
            self.peak = self.current_equity

        if self.consecutive_losses >= self.max_loss:
            self.halted = True

        drawdown = self.peak - self.current_equity
        if drawdown >= self.max_drawdown:
            self.halted = True
