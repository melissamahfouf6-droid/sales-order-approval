import pytest

from app.domain.workflow import Status, Tier, TransitionError, approve, initial_status, reject


def test_clean_orders_are_approved_and_flagged_orders_enter_the_manager_queue():
    assert initial_status(Tier.NONE) is Status.APPROVED
    assert initial_status(Tier.MANAGER) is Status.PENDING_MANAGER
    assert initial_status(Tier.FINANCE) is Status.PENDING_MANAGER


def test_finance_tier_cannot_be_approved_by_the_manager():
    assert approve(Status.PENDING_MANAGER, "manager", Tier.FINANCE) is Status.PENDING_FINANCE
    assert approve(Status.PENDING_FINANCE, "finance", Tier.FINANCE) is Status.APPROVED
    with pytest.raises(TransitionError) as exc:
        approve(Status.PENDING_MANAGER, "finance", Tier.FINANCE)
    assert exc.value.code == "forbidden"
    with pytest.raises(TransitionError) as exc:
        approve(Status.PENDING_FINANCE, "manager", Tier.FINANCE)
    assert exc.value.code == "forbidden"
    with pytest.raises(TransitionError) as exc:
        approve(Status.PENDING_MANAGER, "sales", Tier.MANAGER)
    assert exc.value.code == "forbidden"


def test_manager_can_finish_a_manager_tier_order_and_nobody_reopens_it():
    assert approve(Status.PENDING_MANAGER, "manager", Tier.MANAGER) is Status.APPROVED
    with pytest.raises(TransitionError) as exc:
        approve(Status.APPROVED, "finance", Tier.MANAGER)
    assert exc.value.code == "invalid_state"
    assert reject(Status.PENDING_FINANCE, "finance") is Status.REJECTED
    with pytest.raises(TransitionError) as exc:
        reject(Status.PENDING_FINANCE, "manager")
    assert exc.value.code == "forbidden"
