from dataclasses import dataclass


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 4
    base: float = 2.0
    factor: float = 3.0
    cap: float = 60.0

    def delay(self, attempts):
        """Seconds to wait after the given number of attempts: 2, 6, 18, 54, 60, ..."""
        return min(self.cap, self.base * self.factor ** (attempts - 1))

    def should_retry(self, attempts, error):
        return attempts < self.max_attempts and not isinstance(error, PermanentError)


class PermanentError(Exception):
    """Raised by a handler when trying again cannot help."""
