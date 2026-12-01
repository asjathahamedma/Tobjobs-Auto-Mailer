"""Add application-specific resume variants.

Revision ID: 20261201_0001
Revises: 20261109_0001
Create Date: 2026-12-01
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261201_0001"
down_revision: Union[str, None] = "20261109_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_unique_constraint("uq_applications_id_user", "applications", ["id", "user_id"])
    op.create_table(
        "resume_variants",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resume_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status in ('draft', 'reviewed')", name="resume_variant_status_valid"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE", name="fk_resume_variants_user_id_users"),
        sa.ForeignKeyConstraint(
            ["application_id", "user_id"],
            ["applications.id", "applications.user_id"],
            ondelete="CASCADE",
            name="fk_resume_variants_application_user",
        ),
        sa.ForeignKeyConstraint(
            ["resume_id", "user_id"],
            ["resume_profiles.id", "resume_profiles.user_id"],
            ondelete="CASCADE",
            name="fk_resume_variants_resume_user",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_resume_variants"),
    )
    op.create_index(
        "ix_resume_variants_user_application",
        "resume_variants",
        ["user_id", "application_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_resume_variants_user_application", table_name="resume_variants")
    op.drop_table("resume_variants")
    op.drop_constraint("uq_applications_id_user", "applications", type_="unique")
