"""Approval state machine.

Flagged orders always enter at pending_manager. A finance-tier order cannot jump
from there to approved: the manager can only escalate it.
"""

from enum import Enum


class Status(str, Enum):
    DRAFT = "draft"
    PENDING_MANAGER = "pending_manager"
    PENDING_FINANCE = "pending_finance"
    APPROVED = "approved"
    REJECTED = "rejected"


class Tier(str, Enum):
    NONE = "none"
    MANAGER = "manager"
    FINANCE = "finance"


TIER_RANK = {Tier.NONE: 0, Tier.MANAGER: 1, Tier.FINANCE: 2}


class TransitionError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def initial_status(tier: Tier) -> Status:
    if tier is Tier.NONE:
        return Status.APPROVED
    return Status.PENDING_MANAGER


def approve(status: Status, role: str, tier: Tier) -> Status:
    if status is Status.PENDING_MANAGER and role == "manager":
        if tier is Tier.FINANCE:
            return Status.PENDING_FINANCE
        if tier is Tier.MANAGER:
            return Status.APPROVED
        raise TransitionError("invalid_state", "This order is not waiting on a manager.")
    if status is Status.PENDING_FINANCE and role == "finance":
        if tier is not Tier.FINANCE:
            raise TransitionError("invalid_state", "This order is not waiting on finance.")
        return Status.APPROVED
    if status in (Status.APPROVED, Status.REJECTED, Status.DRAFT):
        raise TransitionError("invalid_state", f"An order in {status.value} cannot be approved.")
    raise TransitionError("forbidden", "This role cannot approve the order in its current state.")


def reject(status: Status, role: str) -> Status:
    if status is Status.PENDING_MANAGER and role == "manager":
        return Status.REJECTED
    if status is Status.PENDING_FINANCE and role == "finance":
        return Status.REJECTED
    if status in (Status.APPROVED, Status.REJECTED, Status.DRAFT):
        raise TransitionError("invalid_state", f"An order in {status.value} cannot be rejected.")
    raise TransitionError("forbidden", "This role cannot reject the order in its current state.")
