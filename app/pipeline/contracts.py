"""Typed stage-boundary contracts for fetched document inputs."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class FetchedArtifactKind(StrEnum):
    XML = "xml"
    PDF = "pdf"


class CleanupOwner(StrEnum):
    RUNNER = "runner"
    STAGING_SWEEPER = "staging_sweeper"


@dataclass(frozen=True, slots=True)
class FetchedArtifact:
    """The source handoff from Fetcher to Parser.

    ``reference`` is a storage reference, never raw document bytes. PDF inputs
    are temporary staging objects and must be deleted after the parser commits
    its result (or by the staging sweeper after a crash).
    """

    kind: FetchedArtifactKind
    reference: str | Path
    checksum: str
    cleanup_owner: CleanupOwner = CleanupOwner.RUNNER
    recovery_state: str = "available"

    @property
    def is_temporary(self) -> bool:
        return self.kind is FetchedArtifactKind.PDF or "staging" in str(self.reference).replace(
            "\\", "/"
        ).split("/")
