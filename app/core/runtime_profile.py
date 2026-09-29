"""Runtime profile selection for server and desktop deployments."""

from __future__ import annotations

from enum import StrEnum


class RuntimeProfile(StrEnum):
    """Supported runtime/database profiles."""

    SERVER = "server"
    DESKTOP = "desktop"

    @classmethod
    def parse(cls, value: str | RuntimeProfile) -> RuntimeProfile:
        """Parse a profile value and fail closed on unknown values."""
        if isinstance(value, cls):
            return value

        try:
            return cls(str(value).strip().lower())
        except ValueError as exc:
            valid_values = ", ".join(profile.value for profile in cls)
            raise ValueError(f"Runtime profile must be one of: {valid_values}") from exc
