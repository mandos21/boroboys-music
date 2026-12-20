import { ArtworkMosaic } from "../../components/ArtworkMosaic";
import { useEffect, useState, type CSSProperties } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, ChevronDown, Clock3, Disc3, ListMusic } from "lucide-react";
import { Link, useParams } from "react-router";

import { SeriesEmailPreferences } from "../profiles/SeriesEmailPreferences";
import { api, patch, post } from "../../api/client";
import { queryKeys } from "../../api/queryKeys";
import type { components } from "../../api/schema";
import { ConfirmDialog } from "../../components/ui/ConfirmDialog";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "../../components/ui/collapsible";
import { buttonVariants } from "../../components/ui/button";
import { PageSkeleton } from "../../components/ui/PageSkeleton";
import { StatePanel } from "../../components/ui/StatePanel";
import { useToast } from "../../components/ui/ToastProvider";
import { Switch } from "../../components/ui/switch";
import { AttributionBreakdown } from "../attribution/AttributionBreakdown";
import { AttributionGame } from "../attribution/AttributionGame";
import { AttributionLeaderboard } from "../attribution/AttributionLeaderboard";
import { AttributionMatrix } from "../attribution/AttributionMatrix";
import type { AttributionStatus } from "../attribution/types";
import { avatarStyle } from "../../lib/avatar";
import { formatDate, formatDateOnly, formatDeadline } from "../../lib/format";
import { markPerformance } from "../../lib/performance";
import { DeferredSeriesInsights } from "./DeferredSeriesInsights";
import { GuessWhoPhase } from "./GuessWhoPhase";
import { RoundAwards } from "./RoundAwards";

type Round = components["schemas"]["RoundDetailResponse"];
type Submission = components["schemas"]["SubmissionResponse"];
type ContributorCount = components["schemas"]["ContributorSubmissionCountResponse"];
type SeriesHistory = components["schemas"]["SeriesHistoryResponse"];
type RoundParticipation = components["schemas"]["RoundParticipationResponse"];
type RoundParticipationUpdate = components["schemas"]["RoundParticipationUpdate"];
type Session = components["schemas"]["SessionResponse"];

export function RoundPage() {
  const { roundId } = useParams();
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const [submissionToWithdraw, setSubmissionToWithdraw] = useState<Submission | null>(null);
  const round = useQuery({
    queryKey: queryKeys.round(roundId),
    queryFn: () => api<Round>(`/rounds/${roundId}`),
    enabled: Boolean(roundId),
    retry: false,
  });
  const submissions = useQuery({
    queryKey: queryKeys.roundSubmissions(roundId),
    queryFn: () => api<Submission[]>(`/rounds/${roundId}/submissions`),
    enabled: Boolean(roundId) && round.isSuccess,
    retry: false,
  });
  const roundIsOpen = round.data?.status === "open";
  // Guess Who also hides counts before publication, so remembering them
  // cannot spoil the game later. The server enforces the same visibility.
  const submissionCounts = useQuery({
    queryKey: queryKeys.roundSubmissionCounts(roundId),
    queryFn: () => api<ContributorCount[]>(`/rounds/${roundId}/submission-counts`),
    enabled: Boolean(roundId) && roundIsOpen && round.data?.submissionCountsVisible === true,
    retry: false,
  });
  // A round that hasn't opened or is still open can't have published, so
  // there is nothing yet for the attribution game to gate.
  const mayHavePublished =
    round.isSuccess &&
    round.data.status !== "open" &&
    round.data.status !== "draft" &&
    round.data.status !== "scheduled";
  const attribution = useQuery({
    queryKey: queryKeys.attribution(roundId),
    queryFn: () => api<AttributionStatus>(`/rounds/${roundId}/attribution`),
    enabled: Boolean(roundId) && mayHavePublished,
    retry: false,
    refetchInterval: (query) =>
      query.state.data?.enabled &&
      query.state.data.published &&
      (!query.state.data.revealAt ||
        Date.parse(query.state.data.revealAt) > Date.now() ||
        !query.state.data.revealed)
        ? 30_000
        : false,
  });
  // A timer or another tab can reveal the answers while this page is open.
  useEffect(() => {
    if (!attribution.data?.revealed) return;
    void queryClient.invalidateQueries({ queryKey: queryKeys.round(roundId) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.roundSubmissions(roundId) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.roundSubmissionCounts(roundId) });
  }, [attribution.data?.revealed, queryClient, roundId]);
  const session = useQuery({
    queryKey: queryKeys.session(),
    queryFn: () => api<Session>("/auth/session"),
    retry: false,
  });
  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: queryKeys.series() });
    queryClient.invalidateQueries({ queryKey: queryKeys.roundSubmissions(roundId) });
    queryClient.invalidateQueries({ queryKey: queryKeys.roundSubmissionCounts(roundId) });
    queryClient.invalidateQueries({ queryKey: queryKeys.round(roundId) });
  };
  const withdraw = useMutation({
    mutationFn: (submissionId: string) =>
      post<void>(`/rounds/submissions/${submissionId}/withdraw`, undefined),
    onSuccess: () => {
      invalidate();
      setSubmissionToWithdraw(null);
      showToast({
        title: "Submission withdrawn",
        description: "You can choose another track while this round is still open.",
      });
    },
    onError: () =>
      showToast({
        title: "Couldn’t withdraw submission",
        description: "Try again in a moment.",
        tone: "error",
      }),
  });
  const updateNote = useMutation({
    mutationFn: ({ submissionId, note }: { submissionId: string; note: string | null }) =>
      patch<void>(`/rounds/submissions/${submissionId}`, { note }),
    onSuccess: () => {
      invalidate();
      showToast({ title: "Note saved", description: "Your submission note is updated." });
    },
    onError: () =>
      showToast({
        title: "Couldn’t save note",
        description: "Try again in a moment.",
        tone: "error",
      }),
  });
  const updateParticipation = useMutation({
    mutationFn: (declined: boolean) => {
      const change: RoundParticipationUpdate = { declined_further_submissions: declined };
      return patch<RoundParticipation>(`/rounds/${roundId}/participation`, change);
    },
    // The response already carries the new flag. Writing it straight into
    // the cached round moves the switch immediately, instead of leaving it
    // stale but re-enabled until a full round refetch lands.
    onMutate: () => queryClient.cancelQueries({ queryKey: queryKeys.round(roundId) }),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.series() });
      queryClient.setQueryData<Round>(queryKeys.round(roundId), (current) =>
        current
          ? { ...current, declinedFurtherSubmissions: data.declinedFurtherSubmissions }
          : current,
      );
    },
    onError: () =>
      showToast({
        title: "Couldn’t save that",
        description: "Try again in a moment.",
        tone: "error",
      }),
  });

  if (round.isLoading) return <PageSkeleton label="Loading this round" />;
  if (round.isError || !round.data) return <UnavailableRound />;

  const item = round.data;
  const showAttributionResults = Boolean(attribution.data?.enabled && attribution.data.revealed);
  const guessingOpen = Boolean(
    attribution.data?.enabled && attribution.data.published && !attribution.data.revealed,
  );
  const mySubmissionCount = submissions.data?.filter(
    (entry) => entry.isMine && entry.status === "accepted",
  ).length;
  return (
    <main className="shell round-page-shell">
      <Link className="back" to={item.seriesId ? `/series/${item.seriesId}` : "/"}>
        ← Back to series
      </Link>
      <nav className="round-section-nav" aria-label="Round sections">
        {item.status === "published" ? (
          <a href="#round-playlist">Release recap</a>
        ) : (
          <a href="#round-overview">Overview</a>
        )}
        <a href="#round-submissions">{guessingOpen ? "Guess Who?" : "Submissions"}</a>
        {showAttributionResults && Boolean(attribution.data?.leaderboard.length) && (
          <a href="#round-leaderboard">Leaderboard</a>
        )}
        {showAttributionResults && <a href="#round-answers">Answers</a>}
        {showAttributionResults && <a href="#round-matrix">Matrix</a>}
      </nav>
      {item.status === "published" ? (
        <ReleaseRecap
          round={item}
          submissions={submissions.data}
          mySubmissionCount={mySubmissionCount}
          onDeclineChange={(declined) => updateParticipation.mutate(declined)}
          isSavingParticipation={updateParticipation.isPending}
        />
      ) : (
        <RoundOverview
          round={item}
          mySubmissionCount={mySubmissionCount}
          onDeclineChange={(declined) => updateParticipation.mutate(declined)}
          isSavingParticipation={updateParticipation.isPending}
        />
      )}
      {mayHavePublished && (attribution.isPending || attribution.isError) ? (
        <div id="round-submissions">
          <StatePanel
            kind={attribution.isError ? "error" : "loading"}
            title={attribution.isError ? "We couldn’t load Guess Who" : "Loading submissions"}
          >
            {attribution.isError
              ? "Refresh the page to try again."
              : "Checking what’s ready for you to see."}
          </StatePanel>
        </div>
      ) : guessingOpen && submissions.isLoading ? (
        <div id="round-submissions">
          <StatePanel kind="loading" title="Loading tracks for Guess Who?">
            Getting the published playlist ready.
          </StatePanel>
        </div>
      ) : guessingOpen && submissions.isError ? (
        <div id="round-submissions">
          <StatePanel kind="error" title="We couldn’t load the tracks">
            Refresh the page to try again.
          </StatePanel>
        </div>
      ) : guessingOpen && attribution.data && submissions.data ? (
        <AttributionGame
          roundId={item.id}
          status={attribution.data}
          tracks={submissions.data}
          viewerId={session.data?.user?.id}
          onRevealed={() => {
            queryClient.invalidateQueries({ queryKey: queryKeys.attribution(roundId) });
            queryClient.invalidateQueries({ queryKey: queryKeys.roundSubmissions(roundId) });
            queryClient.invalidateQueries({ queryKey: queryKeys.roundSubmissionCounts(roundId) });
          }}
        />
      ) : (
        <RoundSubmissions
          roundId={item.id}
          submissions={submissions}
          submissionCounts={submissionCounts}
          roundIsOpen={item.status === "open"}
          countsVisible={item.submissionCountsVisible}
          viewerId={session.data?.user?.id}
          onWithdraw={setSubmissionToWithdraw}
          onSaveNote={(id, note) => updateNote.mutate({ submissionId: id, note })}
        />
      )}
      {item.status === "published" &&
        attribution.data &&
        (!attribution.data.enabled || showAttributionResults) && <RoundAwards roundId={item.id} />}
      {showAttributionResults && <AttributionLeaderboard entries={attribution.data?.leaderboard} />}
      {showAttributionResults && (
        <AttributionBreakdown
          roundId={item.id}
          viewerId={session.data?.user?.id}
          enabled={showAttributionResults}
          liveUntil={attribution.data?.revealAt}
          leaderboard={attribution.data?.leaderboard}
        />
      )}
      {showAttributionResults && (
        <AttributionMatrix roundId={item.id} enabled={showAttributionResults} />
      )}
      <ConfirmDialog
        open={Boolean(submissionToWithdraw)}
        title="Withdraw this submission?"
        description={
          <>
            “{submissionToWithdraw?.track.name}” will no longer be included in the finished
            playlist. You can submit another track while the round is open.
          </>
        }
        confirmLabel="Withdraw submission"
        isPending={withdraw.isPending}
        onOpenChange={(open) => {
          if (!open && !withdraw.isPending) setSubmissionToWithdraw(null);
        }}
        onConfirm={() => {
          if (submissionToWithdraw) withdraw.mutate(submissionToWithdraw.id);
        }}
      />
    </main>
  );
}

function UnavailableRound() {
  return (
    <main className="shell">
      <StatePanel kind="error" title="Round unavailable">
        You may no longer be a contributor in this round. <Link to="/">Return to your rounds</Link>
      </StatePanel>
    </main>
  );
}

function RoundOverview({
  round,
  mySubmissionCount,
  onDeclineChange,
  isSavingParticipation,
  compact = false,
}: {
  round: Round;
  mySubmissionCount: number | undefined;
  onDeclineChange: (declined: boolean) => void;
  isSavingParticipation: boolean;
  compact?: boolean;
}) {
  // Until the submissions have loaded, nobody knows whether this person has
  // room left. Rendering the controls optimistically made them flash for
  // someone already at their limit, and left them up for good if the
  // submissions request failed.
  const capacityKnown = mySubmissionCount !== undefined;
  const hasCapacity = capacityKnown && mySubmissionCount < round.submissionLimit;
  return (
    <section
      id={compact ? undefined : "round-overview"}
      className={compact ? "round-details" : "panel detail round-overview"}
      style={
        !compact
          ? ({
              "--round-cover": round.backgroundArtworkUrl
                ? `url(${round.backgroundArtworkUrl})`
                : "none",
            } as CSSProperties)
          : undefined
      }
    >
      <div className="round-overview-content">
        <span className={`status ${round.status}`}>{round.status}</span>
        {compact ? <h2>{round.title} details</h2> : <h1>{round.title}</h1>}
        {round.status === "open" && (
          <p className="round-deadline">
            {formatDeadline(round.closesAt)} <small>· {formatDate(round.closesAt)}</small>
          </p>
        )}
        {round.prompt && <p className="round-prompt">{round.prompt}</p>}
        <p>
          {compact ? "Contributors could share" : "Share"} up to {round.submissionLimit} track
          {round.submissionLimit === 1 ? "" : "s"} with this group before the release date.
        </p>
        <div className="round-summary" aria-label="Round summary">
          <div>
            <ListMusic aria-hidden="true" size={18} />
            <span>
              <strong>
                {mySubmissionCount === undefined
                  ? "…"
                  : `${mySubmissionCount} of ${round.submissionLimit}`}
              </strong>
              <small>Your submissions</small>
            </span>
          </div>
        </div>
        {round.status !== "open" && (
          <div className="timeline">
            <div>
              <strong>
                <CalendarDays aria-hidden="true" size={14} /> Opens
              </strong>
              <span>{formatDate(round.opensAt)}</span>
            </div>
            <div>
              <strong>
                <Clock3 aria-hidden="true" size={14} /> Closes
              </strong>
              <span>{formatDate(round.closesAt)}</span>
            </div>
            <div>
              <strong>
                <CalendarDays aria-hidden="true" size={14} /> Releases
              </strong>
              <span>{formatDate(round.publishAt)}</span>
            </div>
          </div>
        )}
        <div className="round-overview-actions">
          {round.status !== "open" ? (
            <p className="muted">Submissions are currently closed.</p>
          ) : !round.isMember ? (
            <p className="muted">
              You manage this round but aren&apos;t one of its contributors, so there&apos;s nothing
              for you to submit here.
            </p>
          ) : !capacityKnown ? (
            <p className="muted" aria-busy="true">
              Checking how much room you have left in this round.
            </p>
          ) : hasCapacity ? (
            // The decline toggle lives in the same branch as the submit action:
            // both exist only while there is still something left to submit.
            <>
              <Link
                data-slot="button"
                className={`${buttonVariants()} round-primary-action`}
                to={`/rounds/${round.id}/submit`}
              >
                Choose a track
              </Link>
              <p className="round-note-invitation">
                A quick note about why you chose it will appear with the playlist.
              </p>
              <label className="round-decline-toggle">
                <Switch
                  size="sm"
                  checked={round.declinedFurtherSubmissions}
                  onCheckedChange={onDeclineChange}
                  disabled={isSavingParticipation}
                />
                <span>
                  I&apos;m not submitting any more this round
                  {round.declinedFurtherSubmissions && " — you won’t get deadline reminders for it"}
                </span>
              </label>
            </>
          ) : (
            <p className="round-capacity-note">
              You&apos;re all set! You can still change your mind before the end of the round by
              modifying your submissions below.
            </p>
          )}
          <div className="round-secondary-actions">
            {!compact && round.spotifyPlaylistUrl && (
              <a
                className="history-link"
                href={round.spotifyPlaylistUrl}
                target="_blank"
                rel="noreferrer"
              >
                Open Spotify playlist
              </a>
            )}
            {round.seriesId && (
              <Link className="history-link" to={`/series/${round.seriesId}`}>
                View series history
              </Link>
            )}
            {round.canManage && (
              <Link className="history-link" to={`/admin/rounds/${round.id}`}>
                Manage this round
              </Link>
            )}
          </div>
          {round.status === "open" && (
            <p className="round-release-date">Playlist releases {formatDate(round.publishAt)}</p>
          )}
        </div>
      </div>
    </section>
  );
}

function ReleaseRecap({
  round,
  submissions,
  mySubmissionCount,
  onDeclineChange,
  isSavingParticipation,
}: {
  round: Round;
  submissions: Submission[] | undefined;
  mySubmissionCount: number | undefined;
  onDeclineChange: (declined: boolean) => void;
  isSavingParticipation: boolean;
}) {
  const artwork = round.artworkUrls;
  const trackCount = submissions?.filter((entry) => entry.status === "accepted").length;
  return (
    <section id="round-playlist" className="panel release-recap">
      <div>
        <p className="eyebrow">Release recap</p>
        <h1>{round.title}</h1>
        <p>
          {round.submissionCountsVisible ? (
            <>
              {round.submittedCount} contributor{round.submittedCount === 1 ? "" : "s"} shared{" "}
              {trackCount === undefined
                ? "tracks in this release."
                : `${trackCount} track${trackCount === 1 ? "" : "s"}.`}
            </>
          ) : (
            "Your playlist is ready. Guess who picked each track, or skip to reveal the submissions."
          )}
        </p>
      </div>
      {artwork.length > 0 && (
        <ArtworkMosaic artworkUrls={artwork} label="Album art from this release" />
      )}
      {submissions && submissions.length > 0 && (
        <NowSpinning
          tracks={submissions
            .slice(0, 4)
            .map((submission) => `${submission.track.name} — ${submission.track.artist}`)}
        />
      )}
      <Collapsible className="release-details">
        <div className="release-recap-actions">
          {round.spotifyPlaylistUrl && (
            <a
              className="history-link"
              href={round.spotifyPlaylistUrl}
              target="_blank"
              rel="noreferrer"
            >
              Open Spotify playlist
            </a>
          )}
          <CollapsibleTrigger className="release-details-trigger">
            Round details <ChevronDown aria-hidden="true" size={16} />
          </CollapsibleTrigger>
        </div>
        <CollapsibleContent>
          <RoundOverview
            round={round}
            mySubmissionCount={mySubmissionCount}
            onDeclineChange={onDeclineChange}
            isSavingParticipation={isSavingParticipation}
            compact
          />
        </CollapsibleContent>
      </Collapsible>
    </section>
  );
}

function NowSpinning({ tracks }: { tracks: string[] }) {
  const title = tracks.join(" · ");
  const scrolling = tracks.length > 5;
  return (
    <p className="now-spinning">
      <span>Now spinning</span>
      <span className="now-spinning-viewport">
        <span className="sr-only">{title}</span>
        <strong
          className={scrolling ? "scrolling" : undefined}
          aria-hidden="true"
          style={
            scrolling ? { animationDuration: `${Math.max(14, tracks.length * 2)}s` } : undefined
          }
        >
          <span>{title}</span>
          {scrolling && <span>{title}</span>}
        </strong>
      </span>
    </p>
  );
}

function RoundSubmissions({
  roundId,
  submissions,
  submissionCounts,
  roundIsOpen,
  countsVisible,
  viewerId,
  onWithdraw,
  onSaveNote,
}: {
  roundId: string;
  submissions: ReturnType<typeof useQuery<Submission[]>>;
  submissionCounts: ReturnType<typeof useQuery<ContributorCount[]>>;
  roundIsOpen: boolean;
  countsVisible: boolean;
  viewerId: string | undefined;
  onWithdraw: (submission: Submission) => void;
  onSaveNote: (id: string, note: string | null) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  if (submissions.isLoading)
    return (
      <div id="round-submissions">
        <StatePanel kind="loading" title="Loading submissions">
          Checking what the group has shared so far.
        </StatePanel>
      </div>
    );
  if (submissions.isError)
    return (
      <div id="round-submissions">
        <StatePanel kind="error" title="We couldn’t load submissions">
          Refresh the page to try again.
        </StatePanel>
      </div>
    );
  // While a round is open, the API already limits `submissions` to the
  // viewer's own entries - everyone else's picks stay a secret until the
  // round closes, and `submissionCounts` is how the group sees participation
  // in the meantime without spoiling anything.
  const entries = submissions.data ?? [];
  const totalTrackCount = roundIsOpen
    ? (submissionCounts.data ?? []).reduce((sum, entry) => sum + entry.count, 0)
    : entries.filter((entry) => entry.status === "accepted").length;
  return (
    <section
      id="round-submissions"
      className="panel submission-history"
      aria-labelledby="submissions-heading"
    >
      <div className="section-heading">
        <div>
          <p className="eyebrow">{roundIsOpen ? "Shared so far" : "On this release"}</p>
          <h2 id="submissions-heading">Submissions</h2>
        </div>
        {countsVisible && (!roundIsOpen || submissionCounts.isSuccess) && (
          <span className="submission-count">
            {totalTrackCount} track{totalTrackCount === 1 ? "" : "s"}
          </span>
        )}
      </div>
      {roundIsOpen && countsVisible && (
        <RoundParticipantCounts counts={submissionCounts} viewerId={viewerId} />
      )}
      {roundIsOpen && !countsVisible && (
        <p className="field-hint">
          The group’s submission counts stay hidden for Guess Who. Your own picks are below.
        </p>
      )}
      {entries.length === 0 ? (
        !roundIsOpen && (
          <StatePanel title="The playlist is waiting for its first track">
            Be the one to set the tone for this round.
          </StatePanel>
        )
      ) : (
        <ul id="round-submission-list">
          {(expanded ? entries : entries.slice(0, 5)).map((entry) => {
            // Only reached once identities are revealed (or before publish,
            // where every visible entry is the viewer's own) - the game
            // component handles the hidden-contributor state instead.
            if (!entry.contributor) return null;
            const contributor = entry.contributor;
            return (
              <li key={entry.id} className={entry.status === "withdrawn" ? "withdrawn" : ""}>
                {entry.track.artworkUrl ? (
                  <img className="submission-artwork" src={entry.track.artworkUrl} alt="" />
                ) : (
                  <span
                    className="submission-artwork submission-artwork-placeholder"
                    aria-label="Album art unavailable"
                  >
                    <Disc3 aria-hidden="true" size={22} />
                  </span>
                )}
                <div>
                  <strong>{entry.track.name}</strong>
                  <span>
                    {entry.track.artist}
                    {entry.track.album ? ` · ${entry.track.album}` : ""}
                  </span>
                </div>
                <Link
                  className="submission-contributor"
                  to={`/people/${contributor.id}`}
                  aria-label={`Open ${contributor.displayName ?? "this listener"}'s profile`}
                >
                  <small>
                    Submitted by {contributor.displayName ?? "Unknown listener"}
                    {entry.isMine ? " (you)" : ""}
                  </small>
                  {contributor.profileImageUrl ? (
                    <img
                      className="contributor-avatar"
                      src={contributor.profileImageUrl}
                      alt={`${contributor.displayName ?? "Contributor"}'s Spotify profile`}
                    />
                  ) : (
                    <span
                      className="contributor-avatar contributor-avatar-fallback"
                      style={avatarStyle(contributor.displayName)}
                      aria-label={`${contributor.displayName ?? "Unknown listener"}'s profile`}
                    >
                      {(contributor.displayName ?? "?").slice(0, 1).toUpperCase()}
                    </span>
                  )}
                </Link>
                {entry.note && <p>{entry.note}</p>}
                {entry.isMine && entry.status === "accepted" && roundIsOpen && (
                  <SubmissionActions
                    roundId={roundId}
                    submission={entry}
                    onSaveNote={onSaveNote}
                    onWithdraw={onWithdraw}
                  />
                )}
              </li>
            );
          })}
        </ul>
      )}
      {entries.length > 5 && (
        <button
          className="submission-list-toggle"
          type="button"
          aria-controls="round-submission-list"
          aria-expanded={expanded}
          onClick={() => setExpanded((current) => !current)}
        >
          {expanded ? "Show fewer tracks" : `Show all ${entries.length} tracks`}
          <ChevronDown aria-hidden="true" size={14} />
        </button>
      )}
    </section>
  );
}

function SubmissionActions({
  roundId,
  submission,
  onSaveNote,
  onWithdraw,
}: {
  roundId: string;
  submission: Submission;
  onSaveNote: (id: string, note: string | null) => void;
  onWithdraw: (submission: Submission) => void;
}) {
  const [editingNote, setEditingNote] = useState(false);
  return (
    <div className="submission-actions">
      <div className="inline-actions">
        <button type="button" onClick={() => setEditingNote((open) => !open)}>
          {editingNote ? "Cancel" : submission.note ? "Edit note" : "Add a note"}
        </button>
        <Link to={`/rounds/${roundId}/submit?replace=${submission.id}`}>Replace track</Link>
        <button type="button" className="danger" onClick={() => onWithdraw(submission)}>
          Withdraw
        </button>
      </div>
      {editingNote && (
        <form
          className="submission-note-form"
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            onSaveNote(submission.id, String(form.get("note") || "").trim() || null);
            setEditingNote(false);
          }}
        >
          <label htmlFor={`note-${submission.id}`}>Note</label>
          <textarea
            id={`note-${submission.id}`}
            name="note"
            defaultValue={submission.note ?? ""}
            maxLength={4000}
          />
          <div className="inline-actions">
            <button type="submit">Save note</button>
          </div>
        </form>
      )}
    </div>
  );
}

function RoundParticipantCounts({
  counts,
  viewerId,
}: {
  counts: ReturnType<typeof useQuery<ContributorCount[]>>;
  viewerId: string | undefined;
}) {
  const entries = counts.data ?? [];
  if (entries.length === 0) return null;
  return (
    <ul className="round-participant-counts" aria-label="Who has shared so far">
      {entries.map((entry) => (
        <li key={entry.contributor.id}>
          <Link
            className="round-participant-link"
            to={`/people/${entry.contributor.id}`}
            aria-label={`Open ${entry.contributor.displayName}'s profile`}
          >
            {entry.contributor.profileImageUrl ? (
              <img className="contributor-avatar" src={entry.contributor.profileImageUrl} alt="" />
            ) : (
              <span
                className="contributor-avatar contributor-avatar-fallback"
                style={avatarStyle(entry.contributor.displayName)}
                aria-hidden="true"
              >
                {entry.contributor.displayName.slice(0, 1).toUpperCase()}
              </span>
            )}
            <span>
              {entry.contributor.displayName}
              {entry.contributor.id === viewerId ? " (you)" : ""}
            </span>
          </Link>
          <strong>
            {entry.count} track{entry.count === 1 ? "" : "s"}
          </strong>
        </li>
      ))}
    </ul>
  );
}

export function SeriesPage() {
  const { seriesId } = useParams();
  const series = useQuery({
    queryKey: queryKeys.seriesDetail(seriesId),
    queryFn: () => api<SeriesHistory>(`/series/${seriesId}`),
    enabled: Boolean(seriesId),
    retry: false,
  });
  useEffect(() => {
    if (seriesId) markPerformance("series-route-start");
  }, [seriesId]);
  useEffect(() => {
    if (series.isSuccess) markPerformance("series-core-ready", "series-route-start");
  }, [series.isSuccess]);
  if (series.isLoading) return <PageSkeleton label="Loading series history" variant="detail" />;
  if (series.isError || !series.data)
    return (
      <main className="shell narrow-page-shell">
        <StatePanel kind="error" title="Series unavailable">
          You do not have access to this series. <Link to="/">Return to your series</Link>
        </StatePanel>
      </main>
    );
  const item = series.data;
  const currentRound =
    item.rounds.find((round) => round.status === "open") ??
    item.rounds.find((round) => round.status !== "published");
  const latestRelease = item.rounds.find((round) => round.status === "published");
  const publishedRounds = item.rounds.filter(
    (round) => round.status === "published" && round.id !== latestRelease?.id,
  );
  const upcomingRounds = item.rounds.filter(
    (round) => round.status !== "published" && round.id !== currentRound?.id,
  );
  return (
    <main className="shell">
      <Link className="back" to="/">
        ← Your series
      </Link>
      <section
        className="panel detail series-overview"
        style={
          {
            "--series-cover":
              (item.coverImageUrl ?? item.fallbackArtworkUrl)
                ? `url(${item.coverImageUrl ?? item.fallbackArtworkUrl})`
                : "none",
          } as CSSProperties
        }
      >
        <div className="series-page-heading">
          <div>
            <p className="eyebrow">Series · {item.timezone}</p>
            <h1>{item.name}</h1>
            {item.description && <p>{item.description}</p>}
          </div>
          <div className="series-page-actions">
            <SeriesEmailPreferences seriesId={item.id} seriesName={item.name} />
            {item.isAdmin && (
              <Link
                data-slot="button"
                className={buttonVariants({ variant: "secondary" })}
                to={`/admin/series/${item.id}`}
              >
                Manage series
              </Link>
            )}
          </div>
        </div>
        <p className="muted">A record of the rounds and releases your group has made together.</p>
        <section className="series-stats" aria-label="Series statistics">
          <div>
            <strong>{item.stats.roundCount}</strong>
            <span>rounds</span>
          </div>
          <div>
            <strong>{item.stats.songCount}</strong>
            <span>songs</span>
          </div>
          <div>
            <strong>{item.stats.artistCount}</strong>
            <span>artists</span>
          </div>
          <SeriesContributors contributors={item.stats.contributors} />
        </section>
      </section>
      {item.rounds.length === 0 && (
        <StatePanel title="No rounds yet">
          {item.isAdmin ? (
            <>
              Set up the first round when you are ready.{" "}
              <Link to={`/admin/series/${item.id}`}>Open the series workspace</Link>
            </>
          ) : (
            "When this series starts a round, it will appear here."
          )}
        </StatePanel>
      )}
      {(latestRelease || currentRound) && (
        <section className="series-spotlight" aria-label="Latest playlist and current round">
          {latestRelease && <FeaturedRound round={latestRelease} />}
          {currentRound && <FeaturedRound round={currentRound} />}
        </section>
      )}
      {item.stats.songCount > 0 && <DeferredSeriesInsights seriesId={item.id} />}
      {(publishedRounds.length > 0 || upcomingRounds.length > 0) && (
        <section className="panel series-release-list">
          <div className="section-heading">
            <div>
              <p className="eyebrow">The archive</p>
              <h2>Rounds</h2>
            </div>
          </div>
          {upcomingRounds.length > 0 && (
            <div className="series-timeline" aria-label="Upcoming round timeline">
              {upcomingRounds.slice(0, 4).map((round) => (
                <Link key={round.id} to={`/rounds/${round.id}`}>
                  <span className={`status ${round.status}`}>{round.status}</span>
                  <strong>{round.title}</strong>
                  <small>
                    {round.status === "open"
                      ? `Closes ${formatDate(round.closesAt)}`
                      : `Opens ${formatDate(round.opensAt)}`}
                  </small>
                </Link>
              ))}
            </div>
          )}
          <div className="series-round-list">
            {publishedRounds.map((round) => (
              <Link className="series-round-item" key={round.id} to={`/rounds/${round.id}`}>
                {round.artworkUrls.length > 0 && (
                  <ArtworkMosaic
                    artworkUrls={round.artworkUrls}
                    label={`Album art from ${round.title}`}
                  />
                )}
                <div>
                  <h2>{round.title}</h2>
                  <p>
                    Opened {formatDateOnly(round.opensAt)} · Published{" "}
                    {formatDateOnly(round.publishAt)}
                  </p>
                </div>
              </Link>
            ))}
          </div>
        </section>
      )}
    </main>
  );
}

function SeriesContributors({
  contributors,
}: {
  contributors: SeriesHistory["stats"]["contributors"];
}) {
  return (
    <div className="series-contributors">
      <strong>Contributors</strong>
      <div className="contributor-stack">
        {contributors.length ? (
          contributors.map((contributor) =>
            contributor.profileImageUrl ? (
              <Link
                key={contributor.id}
                className="contributor-profile-link"
                to={`/people/${contributor.id}`}
                title={contributor.displayName}
                aria-label={`Open ${contributor.displayName}'s profile`}
              >
                <img src={contributor.profileImageUrl} alt="" />
              </Link>
            ) : (
              <Link
                key={contributor.id}
                className="contributor-profile-link"
                to={`/people/${contributor.id}`}
                title={contributor.displayName}
                style={avatarStyle(contributor.displayName)}
                aria-label={contributor.displayName}
              >
                {contributor.displayName.slice(0, 1).toUpperCase()}
              </Link>
            ),
          )
        ) : (
          <small>No submissions yet</small>
        )}
      </div>
    </div>
  );
}

function FeaturedRound({ round }: { round: SeriesHistory["rounds"][number] }) {
  const active = round.status !== "published";
  return (
    <Link
      className={`series-featured-round${active ? " series-featured-round-next" : ""}`}
      to={`/rounds/${round.id}`}
      style={
        {
          "--featured-round-artwork": round.artworkUrls[0]
            ? `url(${round.artworkUrls[0]})`
            : "none",
        } as CSSProperties
      }
    >
      <div className="featured-round-copy">
        <p className="eyebrow">
          {active
            ? round.status === "open"
              ? "Up next · open now"
              : "Up next"
            : "Latest playlist"}
        </p>
        <h2>{round.title}</h2>
        {!active && <GuessWhoPhase roundId={round.id} />}
        <p>
          {active
            ? `${formatDeadline(round.closesAt)} · ${formatDate(round.closesAt)}`
            : `Released ${formatDate(round.publishAt)}`}
        </p>
        {round.prompt && <p className="featured-prompt">Prompt: {round.prompt}</p>}
        {active && <span className="featured-round-cta">Explore this round →</span>}
      </div>
      {round.artworkUrls.length > 0 && (
        <div className="featured-round-artwork">
          <ArtworkMosaic artworkUrls={round.artworkUrls} label={`Album art from ${round.title}`} />
        </div>
      )}
    </Link>
  );
}
