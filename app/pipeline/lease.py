"""Queue lease fencing shared by the pipeline runner and stages."""

from collections.abc import Callable


class PipelineLeaseLostError(RuntimeError):
    """Raised when a worker no longer owns the queue lease for a job."""


def assert_lease(lease_check: Callable[[], bool] | None) -> None:
    if lease_check is not None and not lease_check():
        raise PipelineLeaseLostError("Pipeline queue lease was lost")
