# Music Rounds

Music Rounds is a private, self-hosted tool for timed music-submission rounds and Spotify publishing.

This is the clean v2 rebuild. The implementation contract is in
[docs/v2-product-and-architecture.md](docs/v2-product-and-architecture.md); the
previous prototype remains in `main` branch history.

Operational procedures, including the required backup/restore drill and credential
key rotation, are in [docs/operations.md](docs/operations.md).
The final deployment and small-group rehearsal are documented in
[docs/first-live-run.md](docs/first-live-run.md).

## Layout

- `backend/` — FastAPI API, Alembic schema, and Procrastinate tasks.
- `frontend/` — TypeScript React application.
- `docs/` — product and architectural decisions.

## Status

The v2 rebuild has the planned application workflows: generic OIDC sessions, core
administration, submissions and policy evaluation, Last.fm evidence caching, and
durable Spotify publication. Operational checks—including migration drift,
credential rotation, backup restoration, API-contract generation, and local
PostgreSQL integration coverage—are in place. It still needs the configured live
OIDC/provider verification and a small real-round rehearsal before first use; the
implementation contract remains the authoritative checklist.

## Local development

`make setup` (also available as `make dev-setup` or the backwards-compatible
`make bootstrap`) installs Poetry automatically when it is missing, installs
the backend development environment, installs the locked frontend dependencies,
and creates `.env` from `.env.example` if needed. It requires Python 3.14+,
`curl` for automatic Poetry installation, and Node.js/npm for the Vite frontend.

```text
make setup
make db-up
make migrate
make task-schema
```

Run the API, worker, and frontend in separate terminals:

```text
make api
make worker
make web
```

The local frontend is at `http://localhost:5173`; API health is at
`http://localhost:8000/api/v1/health`. OIDC and provider integrations remain
disabled until their values are filled in `.env`.

### Link previews

Production round links include public Open Graph metadata and generated PNG cards.
Cards show relative deadlines with a smaller absolute date in the round's timezone;
published cards may show released album artwork. The public fields and privacy
boundary are documented in the architecture guide's **Public link previews** section.

Vite development serves generic site metadata. To exercise per-round HTML, use
the built web image: its Nginx SSI layer inserts the API's preview fragment into
the initial response. `npm run build` prepares this shell automatically. Set
`APP_BASE_URL` to the externally reachable web origin so crawlers can retrieve
the image URLs. Existing chat messages may keep cached previews after an edit.

CI's image job tests the actual Nginx/API path, authentication, draft redaction,
PNG dimensions, and fallback HTML with the API stopped. Its fixtures are created
by `backend/scripts/seed_preview_smoke.py`, which refuses any database whose name
does not end in `_test`. `frontend/scripts/check-preview-http.py` performs the
HTTP checks; `--fallback` checks the unavailable-API case. The bundled default
card can be regenerated from the backend directory with:

```sh
poetry run python -c 'from pathlib import Path; from app.services.link_previews import Preview; from app.services.preview_images import render_image; Path("../frontend/public/share-default.png").write_bytes(render_image(Preview()))'
```

## Historical playlist import

The private historical bundle is deliberately ignored by Git. It contains one
CSV named after each Spotify playlist ID and a local tab-separated mapping of
historical email addresses to immutable OIDC subjects. The importer never calls
Spotify: it reconstructs the ordered published playlist, repeated entries,
submission timestamps, and per-round contributor limits from that bundle.

First create the target series and add the owner of the selected Spotify account
as a series administrator. The historical import itself makes no Spotify calls,
so its account may be an inactive credential-less historical anchor; use an active
linked account later for live publication. Then validate the
entire bundle before writing anything:

```text
make history-dry-run SERIES_SLUG=your-series \
  PUBLISHER_ACCOUNT_ID=your-spotify-account-uuid \
  IDENTITY_MAP=/private/path/email-to-oidc-subject.tsv
```

The dry run refuses missing identity mappings, duplicate playlist IDs already in
the database, or a publisher that is not a series administrator. When its report
is correct, run the same command as an explicit, one-time transaction:

```text
make history-import CONFIRM_HISTORICAL_IMPORT=yes SERIES_SLUG=your-series \
  PUBLISHER_ACCOUNT_ID=your-spotify-account-uuid \
  IDENTITY_MAP=/private/path/email-to-oidc-subject.tsv
```

The source directory defaults to the ignored `playlist_rounds/` directory at the
repository root. Imported playlists are immutable historical publications and
cannot be retired remotely.

## Docker development stack

Docker does not require Poetry, Python, Node.js, or npm on the host. After
reviewing `.env` and adding any provider credentials needed for the flow being
tested, build and start PostgreSQL, the API, the Procrastinate worker, and the
Nginx-served frontend with:

```text
make docker-up
```

The frontend is available at `http://localhost:5173`, the API at
`http://localhost:8000`, and the API container automatically applies Alembic
migrations and the Procrastinate schema before serving requests. Useful Docker
commands are:

```text
make docker-build   # build images without starting them
make docker-logs    # follow API, worker, and frontend logs
make docker-down   # stop containers; retain the named PostgreSQL volume
```

To remove the local database volume as well, use `docker compose down -v` when
you are certain the disposable local data is no longer needed.

## Quality commands

```text
make test
make lint
make typecheck
make verify
make visual
make a11y
```

`make test` and `make verify` create and use `music_rounds_test`, never the
database configured for the running API. Backend pytest also refuses to start
unless `TEST_DATABASE_URL` names a database ending in `_test`; point that value
at a disposable PostgreSQL database when not using the local Compose stack.

## Browser quality checks

The frontend includes deterministic Playwright coverage for the dashboard, series,
round, submission, profile, and administration workspace. It intercepts API requests
with committed fixture data, so it neither requires OIDC nor touches a local database.
Visual comparisons cover phone, tablet, and desktop viewports in light and dark themes; the
same pages also receive a focused axe accessibility smoke check. The first install on
a development machine needs the browser binary once:

```text
cd frontend
npx playwright install chromium
cd ..
make visual
make a11y
```

Review screenshot changes intentionally. Generate approved baselines in the same
`mcr.microsoft.com/playwright:v1.63.0-noble` container as CI, with `fonts-inter`
installed. Host operating-system font rendering produces incompatible baselines.
In that environment, run `cd frontend && npm run test:visual -- --update-snapshots`
and commit the resulting `e2e/*.spec.ts-snapshots/` files with the UI change.

Copy `.env.example` to `.env` before starting local services. Never commit secrets.

## License

AGPL-3.0-only (see [LICENSE](LICENSE)). Running a modified version of this
software as a network service requires offering that version's source to its
users, per AGPL §13.

## Series management and notifications

Series administration has URL-addressable Rounds, Members, History,
and Notifications tabs (`/admin/series/<id>?tab=notifications`). Rounds groups
round-check and Guess Who defaults under Round settings, with the current and
upcoming rounds, scheduling, and automation in a second section. Description,
cover, and accent can be edited from Round settings. Old Automation links open
Rounds. Switching tabs or collapsing sections preserves form drafts for the current visit.

Series administrators can create up to 20 notification rules. Each specifies a
channel, milestone, offset (up to 30 days), audience, and plain-text message.
Milestones are opening, submission closing, scheduled release, and successful
publication. Publication rules use the actual publication time and allow only
zero or positive offsets. Planned-release messages are skipped if the playlist
has already published. Templates accept `{series_name}`, `{round_title}`,
`{round_url}`, `{opens_at}`, `{closes_at}`, and `{publishes_at}`. Previewing a rule
never sends a message; dates are displayed in the series timezone.

Email uses the server SMTP configuration. Non-publication rules honor each
member's round-reminder preference; publication rules honor their publication
preference. Users can set both categories globally and separately per series in
Settings → Email notifications, or open My email notifications on a series page.
Global opt-outs always win. Missing series preferences allow both categories,
so the migration preserves existing behavior. Choices persist across rounds and
rejoining; enabling emails again does not replay skipped notifications. Email
footers link to the series's expanded settings and preserve that destination
through sign-in. Personal preferences never mute shared Mattermost messages. The "members who can still submit" audience also excludes removed or
inactive members, members at their limit, and those who declined further picks.
These checks run again at delivery time. Mattermost can use the optional shared
`MATTERMOST_WEBHOOK_URL`, a series-specific HTTPS incoming webhook, or be disabled.
Series webhooks are encrypted with `CREDENTIAL_ENCRYPTION_KEY`, never returned by
the settings API, and included in the existing credential rotation command.

The minute scheduler commits an event and per-recipient delivery rows before
queueing work. Pending jobs survive enqueue failure and dates are recalculated
when schedules move. Failed recipients retry up to five attempts with increasing
delays; successful recipients are not retried. A provider accepting a message
immediately before a process crash can still cause a duplicate, since SMTP and
incoming webhooks offer no transactional idempotency guarantee.

New or re-enabled rules do not backfill missed milestones. Disabling/removing a
rule stops pending sends, and deleted rules retain their delivery history.
Unconfigured channels and events without eligible members are recorded as
skipped. Historical playlist imports never trigger notifications. Migration seeds
opening/publication announcements and 48/24-hour email reminders for existing
series and preserves old sent markers, preventing repeat announcements.

### Guess Who visibility and timing

Guess Who hides per-person and total submission counts on the round page, both
before and after release, until the viewer finishes guessing or skips. Their own
picks and submission allowance remain visible. After release, anonymous tracks
are available to play the game.

An enabled game has no expiry by default. Series **Round settings → Guess Who
defaults** controls future rounds; **Round settings** on a current round can override
it before publication. An optional automatic reveal timer is still available.
Skipping requires confirmation, permanently reveals submissions for that viewer,
and prevents any later guessing. Skips do not receive scores or enter the leaderboard.

The migration preserves existing rounds’ configured reveal deadlines and switches
enabled series defaults to no expiry for future rounds. Previously disabled games
remain disabled. Series defaults never retroactively rewrite round snapshots.
