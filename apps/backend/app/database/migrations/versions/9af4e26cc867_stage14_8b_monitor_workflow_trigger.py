"""stage14_8b_monitor_workflow_trigger

Allow 'workflow' as a security_monitor_runs trigger value so Stage 14.8
defensive workflows can record monitor passes honestly.

Revision ID: 9af4e26cc867
Revises: aad064ea715f
Create Date: 2026-11-30 02:05:34.302377
"""
from typing import Sequence, Union

from alembic import op


revision: str = '9af4e26cc867'
down_revision: Union[str, None] = 'aad064ea715f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_sec_monitor_trigger", "security_monitor_runs",
        type_="check")
    op.create_check_constraint(
        "ck_sec_monitor_trigger", "security_monitor_runs",
        "trigger IN ('manual','scheduled','workflow')")


def downgrade() -> None:
    op.drop_constraint(
        "ck_sec_monitor_trigger", "security_monitor_runs",
        type_="check")
    op.create_check_constraint(
        "ck_sec_monitor_trigger", "security_monitor_runs",
        "trigger IN ('manual','scheduled')")
