"""resume fact kind achievement

Revision ID: 12405712f1a6
Revises: 59c565cad9ee
Create Date: 2026-12-10 13:32:07.759558
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '12405712f1a6'
down_revision: Union[str, None] = '59c565cad9ee'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_resume_facts_kind"), "resume_facts", type_="check")
    op.create_check_constraint(op.f("ck_resume_facts_kind"), "resume_facts", "kind IN ('summary', 'experience', 'project', 'skill', 'education', 'certification', 'achievement')")


def downgrade() -> None:
    op.execute("DELETE FROM resume_facts WHERE kind = 'achievement'")
    op.drop_constraint(op.f("ck_resume_facts_kind"), "resume_facts", type_="check")
    op.create_check_constraint(op.f("ck_resume_facts_kind"), "resume_facts", "kind IN ('summary', 'experience', 'project', 'skill', 'education', 'certification')")
