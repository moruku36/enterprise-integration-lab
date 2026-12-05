"""Opt-in local PoC: separate the verified caller from its role when staging.

Only the test fixture supplies identities. No credentials or provider calls.
"""
from collections.abc import Callable
from dataclasses import dataclass

import case_release
from worker import LabError


@dataclass(frozen=True)
class FixtureIdentity:
    role: str
    workload: str


@dataclass(frozen=True)
class StageEvent:
    run_id: str
    role: str | None
    workload: str | None
    outcome: str


# The boundary only accepts this specific role/identity pair. A same-role
# identity does not inherit the ability to replace the read copy.
PREVIEW_PUBLISHER = FixtureIdentity("stage-verified-preview", "fixture-preview-publisher")


def stage_as_fixture(
    run_id: str,
    *,
    verified_caller: FixtureIdentity | None,
    audit: Callable[[StageEvent], None],
) -> dict:
    """Boundary demonstration, not an authentication implementation.

    The caller identity must come from the fixture verifier, never from fields
    in the staging request. The sink is test-only, not durable audit storage.
    """
    role = verified_caller.role if verified_caller else None
    workload = verified_caller.workload if verified_caller else None

    if verified_caller != PREVIEW_PUBLISHER:
        audit(StageEvent(run_id, role, workload, "denied"))
        raise LabError("preview staging is not allowed for this fixture identity", "fixture_identity_denied")

    try:
        receipt = case_release.stage(run_id)
    except LabError:
        audit(StageEvent(run_id, role, workload, "stage_rejected"))
        raise
    audit(StageEvent(run_id, role, workload, "staged" if receipt["changed"] else "unchanged"))
    return receipt
