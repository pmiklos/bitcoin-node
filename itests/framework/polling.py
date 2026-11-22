from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

ResultType = TypeVar("ResultType")


class PollingTimeoutError(TimeoutError):
    pass


def wait_until(
    condition: Callable[[], ResultType],
    timeout_seconds: float,
    interval_seconds: float,
    description: str,
    fatal_exceptions: tuple[type[BaseException], ...] = (AssertionError,),
) -> ResultType:
    deadline = time.monotonic() + timeout_seconds
    last_error: Exception | None = None

    while time.monotonic() < deadline:
        try:
            result = condition()
            if result is not None and result is not False:
                return result
        except fatal_exceptions:
            raise
        except Exception as error:
            last_error = error

        time.sleep(interval_seconds)

    if last_error is not None:
        raise PollingTimeoutError(
            f"Timed out after {timeout_seconds:.1f}s waiting for {description}. "
            f"Last error: {type(last_error).__name__}: {last_error}"
        ) from last_error

    raise PollingTimeoutError(
        f"Timed out after {timeout_seconds:.1f}s waiting for {description}."
    )
