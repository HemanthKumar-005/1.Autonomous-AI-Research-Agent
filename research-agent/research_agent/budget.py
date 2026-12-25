"""Hard limits. Every external call must be paid for here first."""
import time


class BudgetExceeded(Exception):
    pass


class Budget:
    def __init__(self, searches: int, fetches: int, llm_calls: int, seconds: float):
        self.limits = {"search": searches, "fetch": fetches, "llm": llm_calls}
        self.used = dict.fromkeys(self.limits, 0)
        self.started = time.monotonic()
        self.seconds = seconds

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def remaining_time(self) -> float:
        return self.seconds - self.elapsed()

    def spend(self, kind: str) -> None:
        if self.remaining_time() <= 0:
            raise BudgetExceeded("time limit reached")
        if self.used[kind] >= self.limits[kind]:
            raise BudgetExceeded(f"{kind} call limit reached ({self.limits[kind]})")
        self.used[kind] += 1
