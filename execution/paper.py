"""Paper trading broker and execution simulation per brief §9 [S6-02]."""

from execution.executor import PaperExecutor

PaperBroker = PaperExecutor

__all__ = ["PaperBroker", "PaperExecutor"]
