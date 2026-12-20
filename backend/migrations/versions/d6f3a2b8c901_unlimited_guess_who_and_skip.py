"""Separate Guess Who enablement from expiry and record permanent skips.

Revision ID: d6f3a2b8c901
Revises: b3e217a8c940
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d6f3a2b8c901"
down_revision: str | None = "b3e217a8c940"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "series",
        sa.Column(
            "default_attribution_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column(
        "rounds",
        sa.Column("attribution_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "attribution_games", sa.Column("skipped_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        "ck_attribution_games_finished_or_skipped",
        "attribution_games",
        "skipped_at IS NULL OR submitted_at IS NULL",
    )
    # Existing rounds retain their exact reveal deadlines. Never hide answers
    # again after a viewer may already have seen them. Enabled series default
    # to unlimited guessing for future rounds; disabled series remain disabled.
    op.execute(
        "UPDATE rounds SET attribution_enabled = attribution_reveal_delay_seconds IS NOT NULL"
    )
    op.execute(
        "UPDATE series SET default_attribution_enabled = default_attribution_reveal_delay_seconds IS NOT NULL, default_attribution_reveal_delay_seconds = NULL"
    )
    op.alter_column("series", "default_attribution_enabled", server_default=None)
    op.alter_column("rounds", "attribution_enabled", server_default=None)


def downgrade() -> None:
    # The old schema cannot represent unlimited games. Reveal them immediately
    # rather than introducing an arbitrary deadline or hiding exposed answers.
    op.execute(
        "UPDATE rounds SET attribution_reveal_delay_seconds = 0 WHERE attribution_enabled AND attribution_reveal_delay_seconds IS NULL"
    )
    op.execute(
        "UPDATE series SET default_attribution_reveal_delay_seconds = 0 WHERE default_attribution_enabled AND default_attribution_reveal_delay_seconds IS NULL"
    )
    op.drop_constraint(
        "ck_attribution_games_finished_or_skipped", "attribution_games", type_="check"
    )
    op.drop_column("attribution_games", "skipped_at")
    op.drop_column("rounds", "attribution_enabled")
    op.drop_column("series", "default_attribution_enabled")
