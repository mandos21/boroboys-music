"""Preserve existing round deadlines while changing future series defaults."""

import uuid

from alembic import command
from alembic.config import Config
from sqlalchemy import text


def test_existing_enabled_rounds_keep_deadlines_but_future_rounds_have_no_expiry(engine):
    config = Config("alembic.ini")
    command.downgrade(config, "b3e217a8c940")
    ids = []
    try:
        with engine.begin() as connection:
            for delay in (None, 0, 3600):
                series_id, round_id = uuid.uuid4(), uuid.uuid4()
                ids.append((series_id, round_id, delay))
                connection.execute(
                    text("""
                    INSERT INTO series (id, name, slug, timezone, default_policies,
                        auto_start_next_round, is_archived, use_shared_mattermost,
                        default_attribution_reveal_delay_seconds)
                    VALUES (:id, 'Migration series', :slug, 'UTC', '[]', false, false, true, :delay)
                """),
                    {"id": series_id, "slug": str(series_id), "delay": delay},
                )
                connection.execute(
                    text("""
                    INSERT INTO rounds (id, series_id, title, timezone, status, submission_limit,
                        opens_at, closes_at, publish_at, policy_snapshot,
                        attribution_reveal_delay_seconds)
                    VALUES (:id, :series, 'Existing round', 'UTC', 'PUBLISHED', 3,
                        now() - interval '3 days', now() - interval '2 days',
                        now() - interval '1 day', '[]', :delay)
                """),
                    {"id": round_id, "series": series_id, "delay": delay},
                )
        command.upgrade(config, "head")
        with engine.connect() as connection:
            for series_id, round_id, delay in ids:
                series = connection.execute(
                    text(
                        "SELECT default_attribution_enabled, "
                        "default_attribution_reveal_delay_seconds "
                        "FROM series WHERE id = :id"
                    ),
                    {"id": series_id},
                ).one()
                round_ = connection.execute(
                    text(
                        "SELECT attribution_enabled, attribution_reveal_delay_seconds "
                        "FROM rounds WHERE id = :id"
                    ),
                    {"id": round_id},
                ).one()
                assert tuple(series) == (delay is not None, None)
                assert tuple(round_) == (delay is not None, delay)
    finally:
        command.upgrade(config, "head")
