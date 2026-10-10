"""Root module alias for CircuitBreaker and DefaultBreaker [CB-01..CB-07]."""

from execution.breakers import CircuitBreaker, DefaultBreaker

__all__ = ["CircuitBreaker", "DefaultBreaker"]
