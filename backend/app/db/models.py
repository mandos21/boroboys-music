"""Application-owned persistence model for Music Rounds v2."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PlatformRole(enum.StrEnum):
    MEMBER = "member"
    ADMIN = "admin"


class ExternalProvider(enum.StrEnum):
    SPOTIFY = "spotify"
    LASTFM = "lastfm"


class EvidenceVisibility(enum.StrEnum):
    ROUND_MEMBERS = "round_members"
    SERIES_ADMINS = "series_admins"
    PRIVATE = "private"


class RoundStatus(enum.StrEnum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    OPEN = "open"
    CLOSED = "closed"
    PUBLISHING = "publishing"
    PUBLISHED = "published"
    UNPUBLISHING = "unpublishing"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SubmissionStatus(enum.StrEnum):
    ACCEPTED = "accepted"
    WITHDRAWN = "withdrawn"


class EvaluationDecision(enum.StrEnum):
    ACCEPT = "accept"
    WARN = "warn"
    REJECT = "reject"


class PublicationState(enum.StrEnum):
    PENDING = "pending"
    PUBLISHING = "publishing"
    PUBLISHED = "published"
    UNPUBLISHING = "unpublishing"
    UNPUBLISHED = "unpublished"
    FAILED = "failed"


class UUIDTimestampMixin:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class User(UUIDTimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("oidc_issuer", "oidc_subject", name="uq_users_oidc_identity"),
    )

    oidc_issuer: Mapped[str] = mapped_column(String(500), nullable=False)
    oidc_subject: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320))
    display_name: Mapped[str | None] = mapped_column(String(200))
    platform_role: Mapped[PlatformRole] = mapped_column(default=PlatformRole.MEMBER, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notify_reminder_emails: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notify_round_published_emails: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )


class ServerSession(UUIDTimestampMixin, Base):
    __tablename__ = "server_sessions"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_server_sessions_token_hash"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    csrf_secret_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    oidc_session_id: Mapped[str | None] = mapped_column(String(255))
    oidc_id_token_ciphertext: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class OidcLoginAttempt(UUIDTimestampMixin, Base):
    __tablename__ = "oidc_login_attempts"
    __table_args__ = (UniqueConstraint("state_hash", name="uq_oidc_login_attempts_state_hash"),)

    state_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    nonce_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    nonce_ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    code_verifier_ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    return_path: Mapped[str] = mapped_column(String(2048), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExternalAccount(UUIDTimestampMixin, Base):
    __tablename__ = "external_accounts"
    __table_args__ = (
        UniqueConstraint(
            "provider", "provider_subject", name="uq_external_accounts_provider_subject"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[ExternalProvider] = mapped_column(nullable=False)
    provider_subject: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(200))
    profile_image_url: Mapped[str | None] = mapped_column(String(1000))
    scopes: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    evidence_visibility: Mapped[EvidenceVisibility] = mapped_column(
        default=EvidenceVisibility.ROUND_MEMBERS, nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExternalCredential(UUIDTimestampMixin, Base):
    __tablename__ = "external_credentials"
    __table_args__ = (
        UniqueConstraint("external_account_id", name="uq_external_credentials_account"),
    )

    external_account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("external_accounts.id", ondelete="CASCADE"), nullable=False
    )
    ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    key_version: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExternalLinkAttempt(UUIDTimestampMixin, Base):
    __tablename__ = "external_link_attempts"
    __table_args__ = (UniqueConstraint("state_hash", name="uq_external_link_attempts_state_hash"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[ExternalProvider] = mapped_column(nullable=False)
    state_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    code_verifier_ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Series(UUIDTimestampMixin, Base):
    __tablename__ = "series"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_series_slug"),
        CheckConstraint(
            "default_attribution_reveal_delay_seconds >= 0",
            name="ck_series_attribution_reveal_delay_nonnegative",
        ),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    default_policies: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, nullable=False
    )
    round_plan: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    auto_start_next_round: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cover_image_url: Mapped[str | None] = mapped_column(String(1000))
    accent_color: Mapped[str | None] = mapped_column(String(32))
    mattermost_webhook_ciphertext: Mapped[str | None] = mapped_column(Text)
    mattermost_webhook_key_version: Mapped[str | None] = mapped_column(String(64))
    use_shared_mattermost: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # New rounds snapshot both settings. Enabled with no delay means no expiry.
    default_attribution_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    default_attribution_reveal_delay_seconds: Mapped[int | None] = mapped_column(Integer)


class SeriesNotificationPreference(UUIDTimestampMixin, Base):
    __tablename__ = "series_notification_preferences"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "series_id", name="uq_series_notification_preferences_user_series"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    series_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("series.id", ondelete="CASCADE"), nullable=False, index=True
    )
    notify_reminder_emails: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notify_round_published_emails: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )


class SeriesAdmin(UUIDTimestampMixin, Base):
    __tablename__ = "series_admins"
    __table_args__ = (
        UniqueConstraint("series_id", "user_id", name="uq_series_admins_series_user"),
    )

    series_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("series.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )


class ContributorGroup(UUIDTimestampMixin, Base):
    __tablename__ = "contributor_groups"
    __table_args__ = (
        UniqueConstraint("series_id", "name", name="uq_contributor_groups_series_name"),
    )

    series_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("series.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)


class ContributorGroupMember(UUIDTimestampMixin, Base):
    __tablename__ = "contributor_group_members"
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_group_members_group_user"),)

    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("contributor_groups.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )


class Round(UUIDTimestampMixin, Base):
    __tablename__ = "rounds"
    __table_args__ = (
        CheckConstraint("opens_at < closes_at", name="ck_rounds_open_before_close"),
        CheckConstraint("closes_at <= publish_at", name="ck_rounds_close_before_publish"),
        CheckConstraint("submission_limit >= 0", name="ck_rounds_submission_limit_nonnegative"),
        CheckConstraint(
            "attribution_reveal_delay_seconds >= 0",
            name="ck_rounds_attribution_reveal_delay_nonnegative",
        ),
        UniqueConstraint("successor_of_round_id", name="uq_rounds_successor_of"),
        UniqueConstraint(
            "series_id", "published_sequence", name="uq_rounds_series_published_sequence"
        ),
    )

    series_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("series.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    submission_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    opens_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    publish_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    status: Mapped[RoundStatus] = mapped_column(
        default=RoundStatus.DRAFT, nullable=False, index=True
    )
    publisher_account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("external_accounts.id")
    )
    successor_of_round_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("rounds.id", ondelete="SET NULL")
    )
    policy_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, nullable=False
    )
    published_sequence: Mapped[int | None] = mapped_column(Integer)
    prompt: Mapped[str | None] = mapped_column(Text)
    reminder_48h_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminder_24h_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Claimed by the scheduler when it announces the round opening. A round can
    # become open from several places - the worker, a page load that reconciles
    # its timeline, or a successor created already open - so the announcement
    # keys off the state rather than off whichever code path changed it.
    opened_announced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # An enabled game with no delay keeps identities hidden until the viewer
    # finishes or skips. Snapshotted from the series when the round is created.
    attribution_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    attribution_reveal_delay_seconds: Mapped[int | None] = mapped_column(Integer)


class RoundMember(UUIDTimestampMixin, Base):
    __tablename__ = "round_members"
    __table_args__ = (UniqueConstraint("round_id", "user_id", name="uq_round_members_round_user"),)

    round_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rounds.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_limit_override: Mapped[int | None] = mapped_column(Integer)
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set by the member themselves: "I'm deliberately not submitting any more
    # this round." Distinct from having hit the submission limit, and the
    # reason deadline reminders can target only people who still might submit.
    declined_further_submissions_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )


class Track(UUIDTimestampMixin, Base):
    __tablename__ = "tracks"
    __table_args__ = (UniqueConstraint("spotify_track_id", name="uq_tracks_spotify_track_id"),)

    spotify_track_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    artist: Mapped[str] = mapped_column(String(500), nullable=False)
    album: Mapped[str | None] = mapped_column(String(500))
    spotify_album_id: Mapped[str | None] = mapped_column(String(64))
    spotify_uri: Mapped[str | None] = mapped_column(String(128))
    artwork_url: Mapped[str | None] = mapped_column(String(1000))
    provider_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


class TrackArtist(Base):
    """A canonical Spotify artist credit for a shared track.

    The display string on :class:`Track` remains useful for compact track cards,
    but profile analytics must not infer individual artists by splitting prose.
    """

    __tablename__ = "track_artists"
    __table_args__ = (Index("ix_track_artists_spotify_artist_id", "spotify_artist_id"),)

    track_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tracks.id", ondelete="CASCADE"), primary_key=True
    )
    spotify_artist_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class TrackGenre(Base):
    """Durable, additive genre enrichment for a shared track."""

    __tablename__ = "track_genres"
    __table_args__ = (Index("ix_track_genres_genre_key", "genre_key"),)

    track_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tracks.id", ondelete="CASCADE"), primary_key=True
    )
    genre_key: Mapped[str] = mapped_column(String(200), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)


class Submission(UUIDTimestampMixin, Base):
    __tablename__ = "submissions"
    __table_args__ = (
        Index(
            "ix_submissions_profile_history",
            "contributor_id",
            "status",
            "submitted_at",
        ),
    )

    round_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rounds.id", ondelete="CASCADE"), nullable=False, index=True
    )
    contributor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    track_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tracks.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[SubmissionStatus] = mapped_column(
        default=SubmissionStatus.ACCEPTED, nullable=False, index=True
    )
    note: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SubmissionDraft(UUIDTimestampMixin, Base):
    __tablename__ = "submission_drafts"
    __table_args__ = (
        UniqueConstraint("round_id", "user_id", name="uq_submission_drafts_round_user"),
    )

    round_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rounds.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    track: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    note: Mapped[str | None] = mapped_column(Text)


class SeriesInvite(UUIDTimestampMixin, Base):
    __tablename__ = "series_invites"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_series_invites_token_hash"),)

    series_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("series.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="contributor")
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    max_uses: Mapped[int | None] = mapped_column(Integer)
    use_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PolicyEvaluation(UUIDTimestampMixin, Base):
    __tablename__ = "policy_evaluations"

    round_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rounds.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("submissions.id", ondelete="SET NULL")
    )
    track_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tracks.id", ondelete="RESTRICT"), nullable=False
    )
    policy_kind: Mapped[str] = mapped_column(String(100), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[EvaluationDecision] = mapped_column(nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


class ListeningEvidence(UUIDTimestampMixin, Base):
    __tablename__ = "listening_evidence"
    __table_args__ = (
        UniqueConstraint(
            "external_account_id", "track_id", "source", name="uq_listening_evidence_cache"
        ),
    )

    external_account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("external_accounts.id", ondelete="CASCADE"), nullable=False
    )
    track_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tracks.id", ondelete="CASCADE"), nullable=False
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    playcount: Mapped[int | None] = mapped_column(Integer)
    artist_playcount: Mapped[int | None] = mapped_column(Integer)
    album_playcount: Mapped[int | None] = mapped_column(Integer)
    last_played_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    match_confidence: Mapped[str] = mapped_column(String(32), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    refresh_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    response_status: Mapped[str] = mapped_column(String(32), nullable=False)


class Publication(UUIDTimestampMixin, Base):
    __tablename__ = "publications"
    __table_args__ = (UniqueConstraint("round_id", name="uq_publications_round"),)

    round_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rounds.id", ondelete="CASCADE"), nullable=False
    )
    publisher_account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("external_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    state: Mapped[PublicationState] = mapped_column(
        default=PublicationState.PENDING, nullable=False, index=True
    )
    spotify_playlist_id: Mapped[str | None] = mapped_column(String(128))
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    is_imported: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    retirement_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    unpublished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    execution_token: Mapped[str | None] = mapped_column(String(128))
    execution_lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )


class PublicationItem(UUIDTimestampMixin, Base):
    __tablename__ = "publication_items"
    __table_args__ = (
        UniqueConstraint("publication_id", "position", name="uq_publication_items_position"),
    )

    publication_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("publications.id", ondelete="CASCADE"), nullable=False
    )
    submission_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("submissions.id", ondelete="SET NULL")
    )
    track_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tracks.id", ondelete="RESTRICT"), nullable=False
    )
    contributor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    note_snapshot: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AttributionGame(UUIDTimestampMixin, Base):
    """One viewer's attempt at guessing who submitted what in a published round.

    Finishing or skipping creates a permanent record. Skipped games have no
    score and never appear on the leaderboard.
    """

    __tablename__ = "attribution_games"
    __table_args__ = (
        UniqueConstraint("round_id", "user_id", name="uq_attribution_games_round_user"),
        CheckConstraint(
            "skipped_at IS NULL OR submitted_at IS NULL",
            name="ck_attribution_games_finished_or_skipped",
        ),
    )

    round_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rounds.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    skipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    correct_count: Mapped[int | None] = mapped_column(Integer)
    total_count: Mapped[int | None] = mapped_column(Integer)


class AttributionGuess(UUIDTimestampMixin, Base):
    __tablename__ = "attribution_guesses"
    __table_args__ = (
        UniqueConstraint("game_id", "submission_id", name="uq_attribution_guesses_game_submission"),
    )

    game_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("attribution_games.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False
    )
    guessed_contributor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)


class AuditEvent(UUIDTimestampMixin, Base):
    __tablename__ = "audit_events"

    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


class WorkerHeartbeat(Base):
    """A singleton liveness observation written by the Procrastinate worker."""

    __tablename__ = "worker_heartbeats"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )


class NotificationRule(UUIDTimestampMixin, Base):
    __tablename__ = "notification_rules"
    __table_args__ = (
        CheckConstraint("offset_minutes BETWEEN -43200 AND 43200", name="ck_notification_offset"),
    )

    series_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("series.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    channel: Mapped[str] = mapped_column(String(20))
    milestone: Mapped[str] = mapped_column(String(30))
    offset_minutes: Mapped[int] = mapped_column(Integer, default=0)
    audience: Mapped[str] = mapped_column(String(20), default="members")
    message_template: Mapped[str] = mapped_column(Text)
    # Moving or enabling a rule never backfills events that have already passed.
    active_since: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class NotificationEvent(UUIDTimestampMixin, Base):
    __tablename__ = "notification_events"
    __table_args__ = (UniqueConstraint("rule_id", "round_id", name="uq_notification_event"),)

    rule_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notification_rules.id", ondelete="CASCADE")
    )
    round_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rounds.id", ondelete="CASCADE"), index=True
    )
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rule_name: Mapped[str] = mapped_column(String(100))
    channel: Mapped[str] = mapped_column(String(20))
    # A reason explains events with no deliveries (including migrated legacy claims).
    skip_reason: Mapped[str | None] = mapped_column(String(200))


class NotificationDelivery(UUIDTimestampMixin, Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint("event_id", "recipient_key", name="uq_notification_delivery_recipient"),
        Index("ix_notification_delivery_due", "status", "next_attempt_at"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notification_events.id", ondelete="CASCADE")
    )
    recipient_key: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(200))
    message: Mapped[str | None] = mapped_column(Text)
