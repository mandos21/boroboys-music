"""Viewer-specific, one-shot guessing or skipping before revealing submitters.

Enabled games have no expiry unless an optional reveal delay is configured.
A completed or skipped game permanently unlocks answers for that viewer.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AttributionGame,
    AttributionGuess,
    Publication,
    Round,
    RoundMember,
    Submission,
    SubmissionStatus,
    User,
)


class AttributionError(Exception):
    pass


@dataclass(frozen=True)
class GuessOutcome:
    submission_id: uuid.UUID
    guessed_contributor_id: uuid.UUID
    actual_contributor_id: uuid.UUID
    is_correct: bool


@dataclass(frozen=True)
class AttributionResult:
    game: AttributionGame
    outcomes: list[GuessOutcome]


def get_publication(db: Session, round_id: uuid.UUID) -> Publication | None:
    return db.scalar(select(Publication).where(Publication.round_id == round_id))


def is_game_enabled(round_: Round) -> bool:
    return round_.attribution_enabled


def reveal_at(round_: Round, publication: Publication | None) -> datetime | None:
    if publication is None or publication.published_at is None:
        return None
    if not is_game_enabled(round_):
        return publication.published_at
    delay = round_.attribution_reveal_delay_seconds
    if delay is None:
        return None
    return publication.published_at + timedelta(seconds=delay)


def get_game(db: Session, round_id: uuid.UUID, user_id: uuid.UUID) -> AttributionGame | None:
    return db.scalar(
        select(AttributionGame).where(
            AttributionGame.round_id == round_id, AttributionGame.user_id == user_id
        )
    )


def leaderboard(db: Session, round_id: uuid.UUID) -> list[tuple[User, int, int]]:
    """Everyone who has finished guessing this round, most accurate first."""
    rows = db.execute(
        select(User, AttributionGame.correct_count, AttributionGame.total_count)
        .join(User, User.id == AttributionGame.user_id)
        .where(
            AttributionGame.round_id == round_id,
            AttributionGame.submitted_at.is_not(None),
        )
    ).all()
    # Both columns are set together with `submitted_at` in `submit_guesses`,
    # so this filter guarantees they are integers - the `or 0` is only to
    # satisfy the column's nullable type.
    entries = [(user, correct or 0, total or 0) for user, correct, total in rows]
    return sorted(
        entries,
        key=lambda entry: (
            -(entry[1] / entry[2]) if entry[2] else 0.0,
            -entry[2],
            (entry[0].display_name or entry[0].email or "").lower(),
        ),
    )


def is_revealed_for(
    db: Session, round_: Round, publication: Publication | None, user_id: uuid.UUID
) -> bool:
    """Published answers unlock on completion, skip, or an optional deadline."""
    if publication is None or publication.published_at is None:
        return False
    if not is_game_enabled(round_):
        return True
    reveal_time = reveal_at(round_, publication)
    if reveal_time is not None and datetime.now(UTC) >= reveal_time:
        return True
    game = get_game(db, round_.id, user_id)
    return game is not None and (game.submitted_at is not None or game.skipped_at is not None)


def submission_counts_visible(
    db: Session, round_: Round, publication: Publication | None, user_id: uuid.UUID
) -> bool:
    # Hide counts even while submissions are open: remembering them would
    # make it possible to solve the game by elimination after publication.
    return not is_game_enabled(round_) or is_revealed_for(db, round_, publication, user_id)


def _lock_published_game(db: Session, round_: Round) -> Publication:
    # Serialize submit and skip, including requests from separate browser tabs.
    # Refresh the already-loaded round after obtaining its lock.
    db.execute(
        select(Round)
        .where(Round.id == round_.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()
    if not is_game_enabled(round_):
        raise AttributionError("the guessing game is not enabled for this round")
    publication = get_publication(db, round_.id)
    if publication is None or publication.published_at is None:
        raise AttributionError("the round has not published yet")
    return publication


def skip_game(db: Session, round_: Round, user: User) -> None:
    """Permanently reveal answers without creating a score. Safe to retry."""
    _lock_published_game(db, round_)
    if get_game(db, round_.id, user.id) is not None:
        return
    db.add(AttributionGame(round_id=round_.id, user_id=user.id, skipped_at=datetime.now(UTC)))
    db.flush()


def _guessable_submissions(
    db: Session, round_id: uuid.UUID, user_id: uuid.UUID
) -> list[Submission]:
    return list(
        db.scalars(
            select(Submission).where(
                Submission.round_id == round_id,
                Submission.status == SubmissionStatus.ACCEPTED,
                Submission.contributor_id != user_id,
            )
        )
    )


def guessable_contributor_ids(db: Session, round_id: uuid.UUID) -> set[uuid.UUID]:
    """Round members who actually submitted something - the only valid guess targets.

    A member who submitted nothing can never be the right answer, so letting
    someone spend a guess on them would only ever be a free wrong guess.
    """
    return set(
        db.scalars(
            select(Submission.contributor_id)
            .where(Submission.round_id == round_id, Submission.status == SubmissionStatus.ACCEPTED)
            .distinct()
        )
    )


def _member_limits(db: Session, round_: Round) -> dict[uuid.UUID, int]:
    submitter_ids = guessable_contributor_ids(db, round_.id)
    members = list(
        db.scalars(
            select(RoundMember).where(
                RoundMember.round_id == round_.id, RoundMember.user_id.in_(submitter_ids)
            )
        )
    )
    return {
        member.user_id: (
            member.submission_limit_override
            if member.submission_limit_override is not None
            else round_.submission_limit
        )
        for member in members
    }


@dataclass(frozen=True)
class SongGuess:
    guesser_id: uuid.UUID
    guessed_contributor_id: uuid.UUID
    is_correct: bool


@dataclass(frozen=True)
class SongBreakdown:
    submission: Submission
    guesses: list[SongGuess]


@dataclass(frozen=True)
class SubmitterBreakdown:
    contributor_id: uuid.UUID
    songs: list[SongBreakdown]


def submitter_breakdown(db: Session, round_id: uuid.UUID) -> list[SubmitterBreakdown]:
    """Every submitter's songs, with everyone's completed guesses for each one.

    Powers the post-reveal "by person" review - who actually submitted what,
    how the group did guessing them, and who guessed who - as opposed to the
    one-shot scored reveal shown right after a player submits their guesses.
    """
    submissions = list(
        db.scalars(
            select(Submission)
            .where(Submission.round_id == round_id, Submission.status == SubmissionStatus.ACCEPTED)
            .order_by(Submission.created_at)
        )
    )
    submission_ids = [submission.id for submission in submissions]
    guess_rows = db.execute(
        select(AttributionGuess, AttributionGame.user_id)
        .join(AttributionGame, AttributionGame.id == AttributionGuess.game_id)
        .where(
            AttributionGuess.submission_id.in_(submission_ids),
            AttributionGame.submitted_at.is_not(None),
        )
    )
    guesses_by_submission: dict[uuid.UUID, list[SongGuess]] = {}
    for guess, guesser_id in guess_rows:
        guesses_by_submission.setdefault(guess.submission_id, []).append(
            SongGuess(
                guesser_id=guesser_id,
                guessed_contributor_id=guess.guessed_contributor_id,
                is_correct=guess.is_correct,
            )
        )

    songs_by_contributor: dict[uuid.UUID, list[SongBreakdown]] = {}
    for submission in submissions:
        songs_by_contributor.setdefault(submission.contributor_id, []).append(
            SongBreakdown(
                submission=submission, guesses=guesses_by_submission.get(submission.id, [])
            )
        )
    return [
        SubmitterBreakdown(contributor_id=contributor_id, songs=songs)
        for contributor_id, songs in songs_by_contributor.items()
    ]


def submit_guesses(
    db: Session,
    round_: Round,
    user: User,
    guesses: dict[uuid.UUID, uuid.UUID],
) -> AttributionResult:
    """Score and permanently record one attempt. Raises on any invalid or repeat attempt."""
    publication = _lock_published_game(db, round_)
    game = get_game(db, round_.id, user.id)
    if game is not None:
        if game.skipped_at is not None:
            raise AttributionError("you skipped this game and can no longer submit guesses")
        raise AttributionError("guesses have already been submitted for this round")
    deadline = reveal_at(round_, publication)
    if deadline is not None and datetime.now(UTC) >= deadline:
        raise AttributionError("answers have already been revealed for this round")

    submissions = _guessable_submissions(db, round_.id, user.id)
    guessable_ids = {submission.id for submission in submissions}
    if set(guesses) != guessable_ids:
        raise AttributionError("guesses must cover exactly the round's other submissions")

    limits = _member_limits(db, round_)
    guessed_counts: dict[uuid.UUID, int] = {}
    for guessed_contributor_id in guesses.values():
        if guessed_contributor_id not in limits:
            raise AttributionError("a guess must name someone who submitted to this round")
        guessed_counts[guessed_contributor_id] = guessed_counts.get(guessed_contributor_id, 0) + 1
    for contributor_id, count in guessed_counts.items():
        if count > limits[contributor_id]:
            raise AttributionError(
                "a guess would assign more tracks to a member than their submission limit"
            )

    game = AttributionGame(round_id=round_.id, user_id=user.id)
    db.add(game)
    db.flush()

    outcomes: list[GuessOutcome] = []
    correct_count = 0
    for submission in submissions:
        guessed_contributor_id = guesses[submission.id]
        is_correct = guessed_contributor_id == submission.contributor_id
        if is_correct:
            correct_count += 1
        db.add(
            AttributionGuess(
                game_id=game.id,
                submission_id=submission.id,
                guessed_contributor_id=guessed_contributor_id,
                is_correct=is_correct,
            )
        )
        outcomes.append(
            GuessOutcome(
                submission_id=submission.id,
                guessed_contributor_id=guessed_contributor_id,
                actual_contributor_id=submission.contributor_id,
                is_correct=is_correct,
            )
        )
    game.submitted_at = datetime.now(UTC)
    game.correct_count = correct_count
    game.total_count = len(submissions)
    return AttributionResult(game=game, outcomes=outcomes)
