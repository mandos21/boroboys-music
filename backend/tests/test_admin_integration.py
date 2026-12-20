"""PostgreSQL-backed administration read-side authorization coverage."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.admin import (
    RoundUpdate,
    SeriesCreate,
    SeriesUpdate,
    add_series_member,
    create_series,
    get_round_for_administration,
    get_series_for_administration,
    list_series_for_administration,
    search_users_for_series,
    update_round,
    update_series,
)
from app.db.models import (
    ContributorGroup,
    ContributorGroupMember,
    PlatformRole,
    Round,
    RoundMember,
    RoundStatus,
    Series,
    SeriesAdmin,
    User,
)


def test_series_admin_reads_only_assigned_series_and_searches_active_users(db: Session) -> None:
    suffix = uuid.uuid4().hex[:12]
    series_admin = User(
        oidc_issuer="https://issuer.test",
        oidc_subject=f"series-admin-{suffix}",
        display_name="Series Admin",
        platform_role=PlatformRole.MEMBER,
    )
    member = User(
        oidc_issuer="https://issuer.test",
        oidc_subject=f"member-{suffix}",
        email=f"member-{suffix}@example.test",
        display_name="Matched Member",
        platform_role=PlatformRole.MEMBER,
    )
    assigned = Series(
        name=f"Assigned {suffix}",
        slug=f"assigned-{suffix}",
        timezone="UTC",
        default_policies=[],
    )
    other = Series(
        name=f"Other {suffix}",
        slug=f"other-{suffix}",
        timezone="UTC",
        default_policies=[],
    )
    db.add_all((series_admin, member, assigned, other))
    db.flush()
    group = ContributorGroup(series_id=assigned.id, name="Contributors")
    db.add_all(
        (
            SeriesAdmin(series_id=assigned.id, user_id=series_admin.id),
            group,
        )
    )
    db.flush()
    db.add(ContributorGroupMember(group_id=group.id, user_id=member.id))
    db.commit()

    visible = list_series_for_administration(db, series_admin)
    assert [item["id"] for item in visible] == [str(assigned.id)]
    detail = get_series_for_administration(assigned.id, db, series_admin)
    assert detail["groups"] == [
        {
            "id": str(group.id),
            "name": "Contributors",
            "description": None,
            "memberCount": 1,
            "members": [
                {
                    "id": str(member.id),
                    "displayName": "Matched Member",
                    "email": member.email,
                }
            ],
        }
    ]
    assert search_users_for_series(assigned.id, suffix, db, series_admin) == [
        {
            "id": str(member.id),
            "displayName": "Matched Member",
            "email": member.email,
        }
    ]


def test_creating_a_series_adds_its_administrator_as_a_default_member(db: Session) -> None:
    suffix = uuid.uuid4().hex[:12]
    admin = User(
        oidc_issuer="https://issuer.test",
        oidc_subject=f"creator-{suffix}",
        platform_role=PlatformRole.ADMIN,
    )
    db.add(admin)
    db.commit()

    result = create_series(
        SeriesCreate(name="New series", slug=f"new-series-{suffix}"),
        db,
        admin,
    )

    group_member = db.scalar(
        select(ContributorGroupMember)
        .join(ContributorGroup, ContributorGroup.id == ContributorGroupMember.group_id)
        .where(
            ContributorGroup.series_id == uuid.UUID(result["id"]),
            ContributorGroup.name == "Series members",
            ContributorGroupMember.user_id == admin.id,
        )
    )
    assert group_member is not None


def test_adding_a_series_member_enrolls_them_in_the_currently_open_round(db: Session) -> None:
    suffix = uuid.uuid4().hex[:12]
    now = datetime.now(UTC)
    admin = User(
        oidc_issuer="https://issuer.test",
        oidc_subject=f"add-member-admin-{suffix}",
        platform_role=PlatformRole.MEMBER,
    )
    newcomer = User(
        oidc_issuer="https://issuer.test",
        oidc_subject=f"add-member-newcomer-{suffix}",
        platform_role=PlatformRole.MEMBER,
    )
    series = Series(
        name=f"Add member series {suffix}",
        slug=f"add-member-series-{suffix}",
        timezone="UTC",
        default_policies=[],
    )
    db.add_all((admin, newcomer, series))
    db.flush()
    open_round = Round(
        series_id=series.id,
        title="Currently open",
        timezone="UTC",
        submission_limit=1,
        opens_at=now - timedelta(days=1),
        closes_at=now + timedelta(days=1),
        publish_at=now + timedelta(days=2),
        status=RoundStatus.OPEN,
        policy_snapshot=[],
    )
    scheduled_round = Round(
        series_id=series.id,
        title="Not open yet",
        timezone="UTC",
        submission_limit=1,
        opens_at=now + timedelta(days=2),
        closes_at=now + timedelta(days=3),
        publish_at=now + timedelta(days=4),
        status=RoundStatus.SCHEDULED,
        policy_snapshot=[],
    )
    db.add_all((SeriesAdmin(series_id=series.id, user_id=admin.id), open_round, scheduled_round))
    db.commit()

    add_series_member(series.id, newcomer.id, db, admin)

    open_membership = db.scalar(
        select(RoundMember).where(
            RoundMember.round_id == open_round.id, RoundMember.user_id == newcomer.id
        )
    )
    assert open_membership is not None
    assert open_membership.removed_at is None
    # A round that has not opened yet still picks its contributors up front,
    # from the groups selected when it was scheduled.
    scheduled_membership = db.scalar(
        select(RoundMember).where(
            RoundMember.round_id == scheduled_round.id, RoundMember.user_id == newcomer.id
        )
    )
    assert scheduled_membership is None

    # Adding them again is harmless, and does not disturb the membership.
    add_series_member(series.id, newcomer.id, db, admin)
    assert (
        db.scalar(
            select(RoundMember).where(
                RoundMember.round_id == open_round.id, RoundMember.user_id == newcomer.id
            )
        )
        is open_membership
    )


def test_round_administration_exposes_member_limit_overrides_and_removals(db: Session) -> None:
    suffix = uuid.uuid4().hex[:12]
    now = datetime.now(UTC)
    admin = User(
        oidc_issuer="https://issuer.test",
        oidc_subject=f"round-admin-{suffix}",
        platform_role=PlatformRole.MEMBER,
    )
    active = User(
        oidc_issuer="https://issuer.test",
        oidc_subject=f"round-active-{suffix}",
        display_name="Active contributor",
        platform_role=PlatformRole.MEMBER,
    )
    removed = User(
        oidc_issuer="https://issuer.test",
        oidc_subject=f"round-removed-{suffix}",
        display_name="Removed contributor",
        platform_role=PlatformRole.MEMBER,
    )
    series = Series(
        name=f"Round-admin series {suffix}",
        slug=f"round-admin-{suffix}",
        timezone="UTC",
        default_policies=[],
    )
    db.add_all((admin, active, removed, series))
    db.flush()
    round_ = Round(
        series_id=series.id,
        title=f"Round detail {suffix}",
        timezone="UTC",
        submission_limit=2,
        opens_at=now + timedelta(days=1),
        closes_at=now + timedelta(days=2),
        publish_at=now + timedelta(days=3),
        status=RoundStatus.SCHEDULED,
        policy_snapshot=[],
    )
    db.add_all((SeriesAdmin(series_id=series.id, user_id=admin.id), round_))
    db.flush()
    db.add_all(
        (
            RoundMember(
                round_id=round_.id,
                user_id=active.id,
                submission_limit_override=4,
            ),
            RoundMember(
                round_id=round_.id,
                user_id=removed.id,
                removed_at=now,
            ),
        )
    )
    db.commit()

    detail = get_round_for_administration(round_.id, db, admin)
    assert detail["submissionLimit"] == 2
    assert detail["seriesId"] == str(series.id)
    assert detail["members"] == [
        {
            "id": str(active.id),
            "displayName": "Active contributor",
            "email": None,
            "submissionLimitOverride": 4,
            "removedAt": None,
        },
        {
            "id": str(removed.id),
            "displayName": "Removed contributor",
            "email": None,
            "submissionLimitOverride": None,
            "removedAt": now.isoformat(),
        },
    ]


def test_series_admin_can_update_a_scheduled_round_and_its_status_is_recalculated(
    db: Session,
) -> None:
    suffix = uuid.uuid4().hex[:12]
    now = datetime.now(UTC)
    admin = User(
        oidc_issuer="https://issuer.test",
        oidc_subject=f"edit-round-admin-{suffix}",
        platform_role=PlatformRole.MEMBER,
    )
    series = Series(
        name=f"Editable round series {suffix}",
        slug=f"editable-round-{suffix}",
        timezone="UTC",
        default_policies=[],
    )
    db.add_all((admin, series))
    db.flush()
    round_ = Round(
        series_id=series.id,
        title="Before",
        timezone="UTC",
        submission_limit=1,
        opens_at=now + timedelta(days=1),
        closes_at=now + timedelta(days=2),
        publish_at=now + timedelta(days=3),
        status=RoundStatus.SCHEDULED,
        policy_snapshot=[],
    )
    db.add_all((SeriesAdmin(series_id=series.id, user_id=admin.id), round_))
    db.commit()

    result = update_round(
        round_.id,
        RoundUpdate(
            title="Now open",
            opens_at=now - timedelta(hours=1),
            closes_at=now + timedelta(hours=1),
            publish_at=now + timedelta(days=1),
            submission_limit=3,
            policy_snapshot=[{"kind": "duplicate_in_series", "on_match": "warn"}],
        ),
        db,
        admin,
    )

    assert result["title"] == "Now open"
    assert result["submissionLimit"] == 3
    assert result["status"] == "open"
    assert round_.policy_snapshot == [{"kind": "duplicate_in_series", "on_match": "warn"}]

    with pytest.raises(HTTPException, match="opening time cannot be changed"):
        update_round(
            round_.id,
            RoundUpdate(opens_at=now - timedelta(hours=2)),
            db,
            admin,
        )


def test_series_admin_can_replace_a_future_successor_plan_without_rewriting_rounds(
    db: Session,
) -> None:
    suffix = uuid.uuid4().hex[:12]
    now = datetime.now(UTC)
    admin = User(
        oidc_issuer="https://issuer.test",
        oidc_subject=f"plan-admin-{suffix}",
        platform_role=PlatformRole.MEMBER,
    )
    series = Series(
        name=f"Plan series {suffix}",
        slug=f"plan-series-{suffix}",
        timezone="UTC",
        default_policies=[{"kind": "no_duplicate_in_round"}],
        round_plan={"kind": "rolling", "duration_hours": 72},
        auto_start_next_round=True,
    )
    db.add_all((admin, series))
    db.flush()
    round_ = Round(
        series_id=series.id,
        title="Existing snapshot",
        timezone="UTC",
        submission_limit=1,
        opens_at=now,
        closes_at=now + timedelta(days=1),
        publish_at=now + timedelta(days=1),
        status=RoundStatus.SCHEDULED,
        policy_snapshot=[{"kind": "no_duplicate_in_round"}],
    )
    db.add_all((SeriesAdmin(series_id=series.id, user_id=admin.id), round_))
    db.commit()

    result = update_series(
        series.id,
        SeriesUpdate(
            timezone="America/New_York",
            round_plan={
                "kind": "calendar",
                "open_day": 1,
                "duration_days": 7,
                "title_template": "{year}-{month:02d}",
            },
            auto_start_next_round=False,
        ),
        db,
        admin,
    )
    assert result["timezone"] == "America/New_York"
    assert result["autoStartNextRound"] is False
    assert result["roundPlan"] == {
        "kind": "calendar",
        "open_day": 1,
        "duration_days": 7,
        "full_month": False,
        "publish_delay_minutes": 0,
        "submission_limit": None,
        "title_template": "{year}-{month:02d}",
    }
    db.expire_all()
    existing = db.get(Round, round_.id)
    assert existing is not None
    assert existing.timezone == "UTC"
    assert existing.policy_snapshot == [{"kind": "no_duplicate_in_round"}]


def test_guess_who_defaults_and_round_settings_separate_enablement_from_expiry(
    db, make_user, make_series, make_round
):
    from app.api.routes.admin.rounds import RoundCreate, create_round

    admin = make_user(admin=True)
    series = make_series()
    existing = make_round(series, attribution_enabled=True, attribution_reveal_delay_seconds=3600)
    db.commit()
    updated = update_series(series.id, SeriesUpdate(default_attribution_enabled=True), db, admin)
    assert updated["defaultAttributionEnabled"] is True
    assert updated["defaultAttributionRevealDelaySeconds"] is None
    assert existing.attribution_reveal_delay_seconds == 3600

    now = datetime.now(UTC)
    created = create_round(
        RoundCreate(
            series_id=series.id,
            title="New default",
            timezone="UTC",
            opens_at=now,
            closes_at=now + timedelta(days=1),
            publish_at=now + timedelta(days=2),
            submission_limit=3,
        ),
        db,
        admin,
    )
    round_ = db.get(Round, uuid.UUID(created["id"]))
    assert round_.attribution_enabled is True
    assert round_.attribution_reveal_delay_seconds is None
    updated = update_round(
        existing.id,
        RoundUpdate(attribution_enabled=True, attribution_reveal_delay_seconds=None),
        db,
        admin,
    )
    assert updated["attributionEnabled"] is True
    assert updated["attributionRevealDelaySeconds"] is None
    update_round(existing.id, RoundUpdate(attribution_enabled=False), db, admin)
    assert existing.attribution_enabled is False
    assert existing.attribution_reveal_delay_seconds is None
    # Legacy clients can still turn on a timed game by supplying only a delay.
    update_round(existing.id, RoundUpdate(attribution_reveal_delay_seconds=600), db, admin)
    assert existing.attribution_enabled is True
    assert existing.attribution_reveal_delay_seconds == 600
    existing.status = RoundStatus.PUBLISHED
    db.commit()
    with pytest.raises(HTTPException, match="frozen"):
        update_round(
            existing.id,
            RoundUpdate(attribution_enabled=True, attribution_reveal_delay_seconds=None),
            db,
            admin,
        )
