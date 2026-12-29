# FootIQ

Football statistics for the five major European leagues: FastAPI + PostgreSQL backend, React + Vite frontend.

Production deployment (Oracle Cloud, Caddy, HTTPS): see [DEPLOY.md](DEPLOY.md).

## Project layout

```text
backend/app/
  main.py          read endpoints
  sync.py          import endpoints and jobs
  pitchapi.py      PitchAPI client (rate limit, retries)
  scheduler.py     weekly update (Tuesday 9:00)
  enrichment.py    BSD profiles (matching in matching.py)
  store.py         writes and import checkpoints
  models.py db.py config.py
  cache.py         in-memory response cache
  appearances.py   latest club and playing time
  clubs.py         current club of each player
  positions.py     positions inferred from lineups
  squads.py player_stats.py team_stats.py
  transform.py     runs dbt when new match data has arrived
backend/dbt/       dbt project: raw PitchAPI JSON -> analytics tables
  models/staging/  JSON flattened into tables (one row per match, player, stat)
  models/marts/    season aggregates read by the backend
  tests/           data tests (uniqueness, plausible minutes, zone shares…)
backend/tests/     unit tests
frontend/src/
  App.tsx          shell and navigation
  pages/           one file per section
  components/      shared UI, player dialog
  api.ts           URLs and cached data loading
  stats.ts         catalogue of displayed statistics
  config.ts        minimum playing time
```

## Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Other scripts: `npm run build`, `npm run lint`.

## Tests

From the project root, in PowerShell, once the backend image is built:

```powershell
docker run --rm -v "${PWD}/backend:/w:ro" -w /w ar_databall-backend python -m unittest discover -s tests
```

## Weekly update

While running, the backend updates players, matches, and profiles from PitchAPI, then current clubs, personal details, contracts, and market values from Bzzoiro Sports Data (BSD), every Tuesday at 9:00 (Europe/Paris). If the computer was off, the update starts the next time the backend runs. A failed update is retried hourly, three attempts at most; saved data is never fetched twice. Each run is recorded in the `scheduled_syncs` table. Day and hour are set in `backend/app/scheduler.py`. The manual commands below remain available.

## Player details and current clubs (BSD)

Set `BSD_API_KEY` in `backend/.env` (free key from sports.bzzoiro.com). Details are stored in `player_profiles`, club links in `team_profiles`, separate from PitchAPI data. Start an import at any time (about 170 requests; the free quota is 7,500 a day):

```powershell
Invoke-RestMethod -Method Post "http://localhost:8000/api/enrichment/sync"
```

Clubs are paired by shared players, then players by name within the club. A player who left is accepted only when BSD shows a transfer or a reserve team linked to that club. Ambiguous players are left empty; exceptions are listed in `PLAYER_ALIASES`. BSD raw data must not be redistributed.

## Data pipeline (dbt)

PitchAPI responses are stored as raw JSON in `match_payloads`. A dbt project
(`backend/dbt`, dbt-core 1.12 + dbt-postgres) turns them into tables in the `analytics`
schema: staging models flatten the JSON, marts hold the season aggregates of every
player and club (sums, weights, minutes, appearances, pitch zones), and 13 data tests
check them. The backend reads these tables instead of re-parsing every match: building
the in-memory dataset takes about 15 s and 0.6 GB instead of about 85 s and 2.5 GB.

The backend runs `dbt build` by itself once new match data has arrived and no import is
running (checked every minute, see `app/transform.py`); each run is logged in
`analytics.dbt_runs`. Without the tables (dbt never ran), the original Python
computation is used. To run it by hand inside the backend container:

```powershell
docker compose --env-file backend/.env exec backend dbt build --project-dir dbt --profiles-dir dbt --vars '{"domestic_leagues": []}'
```

An empty `domestic_leagues` list keeps every competition; the backend passes the
domestic leagues from `app/config.py`. `dbt docs generate` builds the documentation.

## Performance

API responses are cached in memory, gzip-compressed and revalidated with an ETag. Any commit made by the backend invalidates them; restart the backend after editing the database by hand. The cache assumes a single uvicorn worker. Player pages read only the matches of the player's clubs. The ranking accepts `stats=goals,assists` to return only the listed statistics.

## Backend and PostgreSQL

PostgreSQL runs in Docker; it does not need to be installed separately. Install and start Docker Desktop, then make sure `backend/.env` contains the PitchAPI key and PostgreSQL settings. Use a private password for `POSTGRES_PASSWORD`.

From the project root, start the database and backend:

```powershell
docker compose --env-file backend/.env up --build -d
```

After changing backend code, rebuild and restart it with:

```powershell
docker compose --env-file backend/.env up --build -d backend
```

Fetch the current-season teams (the first request makes one PitchAPI request per league, then saves the results in PostgreSQL):

```powershell
Invoke-RestMethod "http://localhost:8000/api/teams/top-5-leagues?season=2026/2027"
```

Subsequent requests read the saved teams from PostgreSQL without calling PitchAPI. To refresh the data (for example, once a week), add `&refresh=true` to the URL. The importer only requests league matches to identify teams; it does not request player data. PostgreSQL data is kept in the `postgres_data` Docker volume across container restarts.

## Player enrichment

The player importer records a player only when the match payload contains positive playing time or other nonzero in-game statistics; empty statistics and inactive bench players are excluded. PitchAPI provides player statistics per match, not a complete team roster. The first import checks each played match sequentially, saves each match as it completes, and can take several minutes. Already-processed matches are skipped when the importer is run again.

Squads follow the current club given by BSD. A reserve team counts as the first team, and a match played after the last BSD import takes precedence. Players who left for an untracked club stay in the database but no longer appear in a squad. Without BSD data, the club of the last appearance is used.

Select a player card to open the season statistics. `GET /api/players/{player_id}/season-stats?season=2026/2027` aggregates the stored player statistics and advanced analytics, including possession value, passing, carrying progression, creation, defending, and goalkeeping. Volume and distance metrics, including both sides of fractional statistics, are normalized to 90 minutes played; percentages and rates remain averages. Provider match ratings are not used (PitchAPI removed them on 21 Dec 2026). Minutes, matches, and starts remain season totals, with starts counted from confirmed lineups.

Start the import:

```powershell
$job = Invoke-RestMethod -Method Post "http://localhost:8000/api/players/top-5-leagues/sync?season=2026/2027"
$job
```

Check progress using the returned job ID:

```powershell
Invoke-RestMethod "http://localhost:8000/api/players/top-5-leagues/sync/$($job.job_id)"
```

When the job reports `completed`, retrieve the saved player collection:

```powershell
Invoke-RestMethod "http://localhost:8000/api/players/top-5-leagues?season=2026/2027"
```

Run the POST command again for the weekly update; it checks the latest played matches and fetches only match IDs that have not already been processed. If the backend restarts before a job finishes, start it again to resume from the saved match checkpoints.

### Player profiles and positions

PitchAPI also exposes `GET /v1/players/{id}`. This profile sync calls it once per unique player and saves the raw `position_id`; successful and unavailable lookups are checkpointed so a restart resumes and weekly runs only fetch profiles for new players.

The player collection derives a readable `position_label` and broad `position_category` from confirmed match lineups. Starter labels distinguish goalkeeper, central defender, full-back, wing-back (`Piston`), midfielder, attacking midfielder, winger, and centre-forward using the formation and normalized pitch coordinates. For example, a back four has full-backs on the outside; a back three has three central defenders and wide wing-backs; a back five has three central defenders and two wing-backs. In a 4-2-3-1, the wide players behind the centre-forward are wingers and the central player is an attacking midfielder. A front three is classified as two wingers and a centre-forward. Substitutes use PitchAPI's documented broad position categories, such as `Défenseur` or `Attaquant`, when no starter role is available. Starter roles determine the primary label when available; the bench category is the fallback. Full-backs, wing-backs, and wingers also get a side from their place on the pitch (most frequent side in that role, the latest one if tied). Central midfielders are shown as `Milieu central`, the outer players of a flat midfield as `Milieu droit` or `Milieu gauche`; plain `Défenseur`, `Milieu`, and `Attaquant` mean the player has never started. A secondary position is shown when it represents at least 30% of the starts, and two of them. The primary position is the one assigned in the most confirmed lineups; the most recent lineup breaks a tie. These are inferred match roles, not a guarantee of a player's permanent position. The frontend groups players by goalkeeper, defender, midfielder, and attacker, then sorts by detailed role and name.

Start the profile import:

```powershell
$profileJob = Invoke-RestMethod -Method Post "http://localhost:8000/api/players/top-5-leagues/profiles/sync?season=2026/2027"
$profileJob
```

Check progress:

```powershell
Invoke-RestMethod "http://localhost:8000/api/players/top-5-leagues/profiles/sync/$($profileJob.job_id)"
```

## FootIQ match rating

The **FootIQ match rating** (out of 10) rates each league match on its own (`backend/app/analysis/match_ratings.py`): match stats per 90 minutes (defensive stats adjusted to that match's opponent possession), percentiles against every performance of the season at the **position held that day** (from the confirmed lineup; a substitute keeps his usual position unless he came on in another line) and in the same tier, then the weights of the position's key stats (`KEY_STATS` in `backend/app/analysis/catalog.py`). The gap to the position average becomes the rating: 6.5 is an average match, about 0.9 point per standard deviation, plus a bonus at every position for what decides a match (+0.8 per goal, +0.5 per assist); above 8 each extra point counts less, so 10 stays exceptional (floor 3). Short appearances weigh less and matches under 30 minutes are not rated. It replaces the provider rating, which PitchAPI removed on 21 Dec 2026. There is no season-level score: no player or club index and no average of the match ratings, as such a single number depends too much on subjective weights.

## Matches tab

`GET /api/analysis/matches?league=<key>` lists the played league matches (round read from the match summary), and `GET /api/analysis/matches/{match_id}` returns the match sheet built from the stored PitchAPI payloads (`backend/app/analysis/matches.py`): header, goals and cards (score recomputed after each goal; goals that did not change the score are dropped, and a sheet whose events miss a goal is flagged), lineups placed on the pitch, team stats, and each player's match stats with the same labels as the rest of the site plus his FootIQ match rating. In the frontend, `/matchs` lists matches by round, `/matchs/<id>?joueur=<id>` opens a match with a player's detail, and every row of a player's or club's season form links to its match.

## Match and statistics enrichment

The match importer saves every fixture in the season, including upcoming fixtures. For finished matches it stores the raw PitchAPI responses for the match summary, team/player stats, advanced team/player analytics and network, shots, events, lineups, momentum, player stats by half, and heatmaps. Data is saved endpoint by endpoint; already-saved endpoints are skipped if a sync is restarted or run again.

The player season-stats view aggregates player-level statistics and advanced analytics. Passing-network, shot, and event data remain available in the stored raw payloads. Player volume statistics and heatmap actions are normalized to 90 minutes played; percentages and rates remain averages. It also displays a heatmap by pitch zone. Team-only metrics and momentum are not attributed to individual players; individual shot coordinates remain available in the stored raw match payloads rather than the summary view.

Selecting a club displays its season record and stored team metrics. `GET /api/teams/{team_id}/season-stats?league_key=serie-a&season=2026/2027` returns matches, wins, draws, losses, points, goals for/against, and team-stat averages. Team volume metrics are expressed per 90-minute match (equivalent to per match for these league fixtures); percentages, rates, and other averages remain averages. `GET /api/teams/top-5-leagues/season-stats?season=2026/2027` returns those metrics for the clubs in all five leagues and powers the complete club ranking. Only full-match (`All`) statistics are aggregated; first-half and second-half values are not included. Momentum remains available only in the stored raw match payloads.

`GET /api/players/top-5-leagues/ranking?season=2026/2027` aggregates player metrics over the whole season in all five leagues. Volume metrics are normalized using each player's recorded minutes (`value × 90 / minutes_played`); rates, percentages, and other averages remain averages. Each player appears once, under the current club and league described above; players who left the tracked clubs are excluded. The frontend filters by current league. Position labels come from confirmed lineups; the frontend displays them and supports filtering by multiple positions.

The initial import is large: at the current schedule it may make several thousand API requests and take a long time. Requests are serialized and paced to avoid the PitchAPI burst limit; rate-limit responses and temporary connection errors are retried with backoff. Start it with:

```powershell
$matchJob = Invoke-RestMethod -Method Post "http://localhost:8000/api/sync/matches/top-5-leagues?season=2026/2027"
$matchJob
```

Check progress:

```powershell
Invoke-RestMethod "http://localhost:8000/api/sync/matches/top-5-leagues/$($matchJob.job_id)"
```

The `matches` table contains fixture details; `match_payloads` stores one JSON payload per match and data endpoint, with unavailable optional analytics recorded explicitly. Rerun the POST periodically to add newly finished matches; previously stored endpoint data is not fetched again.

Stop the containers without deleting the database:

```powershell
docker compose down
```
