"""Autonomy levels and always-approval action classes (Stage 6).

Levels are enforced at run creation AND inside the orchestrator:

- 0 observe    — research + findings only
- 1 recommend  — + ranked opportunities
- 2 plan       — + strategy draft (plans, never execution)
- 3 approved execution — reserved; requires per-action approval through
  the existing Integrations approval flow (not implemented in this slice)
- 4 bounded autonomy — reserved for a future, separately approved policy

Actions that ALWAYS require explicit human authorization regardless of
level (money, publishing, contact, security, deletion) are enumerated in
ALWAYS_APPROVAL_ACTIONS. Intelligence output may *propose* them; nothing
in this layer executes them.
"""

from __future__ import annotations

LEVEL_OBSERVE = 0
LEVEL_RECOMMEND = 1
LEVEL_PLAN = 2
LEVEL_APPROVED_EXECUTION = 3
LEVEL_BOUNDED_AUTONOMY = 4

MAX_SUPPORTED_LEVEL = LEVEL_PLAN  # slice implements 0-2 only

ALWAYS_APPROVAL_ACTIONS: frozenset[str] = frozenset({
    "spend_money",
    "purchase_advertising",
    "publish_public_content",
    "send_bulk_messages",
    "contact_customers",
    "modify_production_systems",
    "delete_user_data",
    "change_account_security",
    "create_paid_subscription",
})


class AutonomyError(Exception):
    pass


def steps_for_level(level: int) -> list[str]:
    """Which orchestrator steps a run at `level` may execute."""
    steps = ["context", "research", "synthesis"]
    if level >= LEVEL_RECOMMEND:
        steps.append("opportunities")
    if level >= LEVEL_PLAN:
        steps.append("strategy")
    return steps


def validate_level(level: int, cap: int) -> int:
    if not (0 <= level <= 4):
        raise AutonomyError(f"autonomy_level must be 0-4, got {level}")
    if level > MAX_SUPPORTED_LEVEL:
        raise AutonomyError(
            f"autonomy_level {level} is reserved for a future stage; "
            f"maximum supported is {MAX_SUPPORTED_LEVEL}"
        )
    if level > cap:
        raise AutonomyError(
            f"autonomy_level {level} exceeds configured cap {cap} "
            "(UGA_MAX_AUTONOMY_LEVEL)"
        )
    return level
