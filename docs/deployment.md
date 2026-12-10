# Deployment

Production runs on two Render services, defined in [`render.yaml`](../render.yaml), and a Neon database:

| Piece | Where | Notes |
|---|---|---|
| Frontend (`voacs`) | Render static site | Free. Serves the built React app over HTTPS. |
| Backend (`voacs-api`) | Render web service, Frankfurt | Free. Sleeps after 15 idle minutes and takes about a minute to wake. |
| Database | Neon, a project separate from dev | Starts empty. Test data stays in the dev project. |

The `main` branch is production: **every push to `main` deploys**, and that includes running any new migrations. Build on `feature/*` branches and merge a milestone when it's finished.

## First-time setup

### 1. Create the production database

You end up with two databases that never mix:

| Database | Used by | Holds | Where its URL goes |
|---|---|---|---|
| Your existing Neon project (dev) | Your PC: `uv run ...`, tests, scripts | Test data you can throw away | `backend/.env`. **Leave it as it is.** |
| `voacs-prod` (new) | The deployed app only | Your real training history | Render only. **Never in `.env`.** |

Keeping them apart means nothing you do locally, such as a broken migration or a test script, can touch real training data.

1. In [Neon](https://console.neon.tech), create a **new project** named `voacs-prod`, in the AWS Frankfurt region. The free plan allows many projects, so this costs nothing.
2. Open **Connect**, turn **connection pooling off**, and copy the connection string. Neon recommends a direct connection for migrations, and production runs its migrations on every deploy. Your dev `.env` can stay pooled.
3. Change the start of the string from `postgresql://` to `postgresql+psycopg://`. The app won't connect without this.

### 2. Put the code on `main`

```
git checkout main
git merge --ff-only feature/frontend
git push origin main feature/frontend
git checkout feature/frontend
```

### 3. Create the Render services

1. Sign in to [Render](https://dashboard.render.com) with GitHub and allow it to access the `gym_app_tracker` repo. If a screen asks for a card, check that both services still say Free before continuing.
2. Choose **New → Blueprint**, pick the repo and the `main` branch.
3. Render asks for four values. Two of them are the services' own web addresses. Render builds each one from the service's name, so the backend `voacs-api` is normally at `https://voacs-api.onrender.com` and the frontend `voacs` at `https://voacs.onrender.com`. The two services point at each other:

| Variable | Set on | Value | Why |
|---|---|---|---|
| `DATABASE_URL` | `voacs-api` | The `voacs-prod` string from step 1 | Where the backend stores data |
| `CORS_ALLOWED_ORIGINS` | `voacs-api` | The **frontend's** address: `https://voacs.onrender.com` | The backend only accepts browser requests from this site |
| `REGISTRATION_ALLOWED_EMAILS` | `voacs-api` | `you@example.com,her@example.com` | Only these emails can create an account |
| `VITE_API_BASE_URL` | `voacs` | The **backend's** address: `https://voacs-api.onrender.com` | Where the app sends its requests |

4. Apply it and wait for both services to go green. The backend's first build also creates the tables and seeds the reference data.

### 4. Confirm the addresses

The two addresses in step 3 are a guess. If someone else on Render already uses a name, Render adds a random suffix, for example `https://voacs-k3f9.onrender.com`. Open each service and read its real address at the top of the page. If both match what you typed, skip to the phone check.

If one differs, update the variable that holds it:

- **The frontend's address differs:** on `voacs-api`, under **Environment**, set `CORS_ALLOWED_ORIGINS` to the real frontend address and save.
- **The backend's address differs:** on `voacs`, under **Environment**, set `VITE_API_BASE_URL` to the real backend address and save. This value is built into the app, so also run **Manual Deploy → Deploy latest commit**.

## Merging a change that migrates the database

Merging to `main` runs any new migration against your real data straight away. When a milestone's notes say it includes a migration, take a snapshot first:

1. In [Neon](https://console.neon.tech), open `voacs-prod` → **Branches** → **New branch**.
2. Create it from the default branch, named after the milestone (e.g. `before-m2`). A branch is an instant copy of the data at that moment; it costs nothing to make.
3. Merge the pull request and let both services finish deploying.

If the migration damaged something, tell Claude before changing anything else. The snapshot can be restored onto the default branch from its page in Neon. Once the milestone is verified, delete the snapshot branch, since the free plan limits how many you can keep.

While the two services redeploy, which takes a few minutes, one may briefly run a newer version than the other, and a migration that renames something (as M3's does) makes the old backend fail on the screens that use it. Avoid using the app until both show as live. Then close the installed app completely and reopen it, so the phone loads the new version instead of the one it already had open.

After the migrations and the seed, every build reruns the progression engine for every draft and active mesocycle (`python -m app.replan`). It writes only what changed, so most deploys report no changes; a release that changes the engine's rules applies them to every week the engine owns. Because it runs before the new version goes live, it also checks the new engine against your real data: if it fails, the deploy stops and the previous version keeps serving.

**M4b's deploy** hands the weeks 2 and later that you typed by hand to the engine, so their numbers change, and the build log shows how many. Don't have a workout open while it deploys. If one is, its targets can change mid-workout, and a logged set whose planned set the engine drops is shown as an extra set. Nothing is lost.

**M4c's deploy** has no migration, so it needs no snapshot. The new app saves a week's plan through a route only the new backend has. The frontend usually goes live first, and until the backend follows, saving a plan fails with "Method Not Allowed" and changes nothing. Once both show as live, close the app completely and reopen it. The other way round is safe: an app still open from before keeps working against the new backend.

**N1's deploy** has no migration either. Changing or removing a logged set uses routes only the new backend has, and logging a forgotten set into a completed workout needs its new rules. Until the backend is live, those fail with "Not Found" or "Session is 'completed', not in progress." and change nothing, while logging during a workout keeps working throughout. Once both show as live, close the app completely and reopen it. An app still open from before keeps working against the new backend, which now refuses a value out of range, such as an RPE of 85, with a message.

**N2's deploy** has no migration, and nothing it changes is stored differently. Until the backend is live, the new app's lengths under 4 or over 12 weeks are refused, in the old backend's words ("Input should be greater than or equal to 4"), and its other refusals keep their old wording, ids included. Everything else, editing a draft's details and renaming included, works against either backend. An app still open from before keeps working against the new backend.

**N3's deploy** has no migration. The only backend change is the start refusal's wording, so the app works against either backend; until the backend is live, a refused start reads as before. Which of Home's sections are open is kept on each phone, so the first time Home opens after the deploy, Drafts are open and History is closed.

**N4's deploy** includes a migration, so take a snapshot first. It changes no tables: it adds the 48 new exercises once, skipping any name already in your library (ignoring case, spaces and punctuation), and the build log says what it did, such as `Added 48 exercises.` The previous version reads the new exercises like any other, so the app keeps working throughout. Exercises can't be deleted in the app, and undoing the migration leaves them in place, which is why the list is reviewed before merging.

## Adding or removing users

`REGISTRATION_ALLOWED_EMAILS` only controls who can **create** an account. To let someone else in, add their email to the list on `voacs-api` (comma-separated, no spaces needed) and save; Render restarts the backend with the new list. They then register normally.

Taking an email off the list doesn't stop an account that already exists from logging in. There's no account deletion yet; it's in the constitution's security baseline but not built.

## Renaming the app later

The display name ("Mesocycle Tracker") is plain text in a few files: `name`/`short_name` in `frontend/public/manifest.webmanifest` (home-screen icon), `<title>` and `apple-mobile-web-app-title` in `frontend/index.html` (browser tab, iPhone icon), and the `<h1>` on the Login, Register and Home pages. Installed apps pick up a new name only after being removed and installed again.

The **address** can't be renamed: Render fixes the `.onrender.com` address when a service is created, and renaming a service doesn't change it. If you want a new address, you have two options:

- **Your own domain (recommended if the name matters):** buy one (about €10 a year) and connect it under the frontend's **Settings → Custom Domains**. Render's free Hobby workspace includes two, with HTTPS. Later name changes then only mean changing the domain.
- **New services:** create the services again under new names. Your data is safe because it lives in Neon, not on Render.

Either way the frontend's address changes, which has two side effects. Each address keeps its own saved login, so everyone logs in once more. Home-screen icons still point at the old address, so everyone reinstalls the app. Also update `CORS_ALLOWED_ORIGINS` for the new frontend address.

## Verify on a phone

1. Open the frontend URL. Wait up to a minute if you see "Waking the server".
2. Try to register with an email that isn't on the list. You should see "Registration is closed."
3. Register with your own email. You should land on Home.
4. Refresh the page. You should stay on Home, not get a "Not Found" page.
5. Install it:
   - **Android:** open the address in **Chrome**, then menu → **Add to Home screen** or **Install app**. Use Chrome even if another browser is your default. Some other browsers, such as Samsung Internet, build the app's Android package themselves, and Google Play Protect blocks it as "built for an older version of Android". Don't override that warning; install from Chrome instead.
   - **iPhone (Safari):** Share → **Add to Home Screen**. iOS never prompts for this by itself.
6. Open it from the icon. It should show the barbell icon and open without a browser address bar.
7. Close it, wait at least 20 minutes, and open it again. It should say the server is waking, then reach Home **still logged in**.
8. Repeat steps 3–6 on the iPhone with the second account.

## Normal log lines that look alarming

| Line | What it is |
|---|---|
| `warning: VIRTUAL_ENV=/opt/render/project/src/.venv does not match the project environment path .venv` | Render expects the virtual environment at the repo root, but the backend lives in `backend/`, so uv uses `backend/.venv`. Build and start both use that same folder, so it's harmless. |
| `"HEAD / HTTP/1.1" 404` or `"GET / HTTP/1.1" 404` | Nothing lives at the API's root address. Render probes it once at startup, and bots scan every public address. The app itself never calls `/`. |
| A steady stream of `GET /health ... 200` from `10.x.x.x` addresses | Render's own health checks, from inside its network. |
| No `Running upgrade` line after `Will assume transactional DDL` | The database is already up to date, so there was no migration to run. |
| `Replan complete: 2 mesocycles checked, 0 weeks taken over from the previous engine, 0 exercise-weeks changed.` | The progression engine's deploy step. Zero changes is normal when the rules didn't change. "Taken over" counts weeks the previous version's engine wrote while the deploy was building. |

Seeing `{"detail":"Not Found"}` at `https://voacs-api.onrender.com/` is expected for the same reason as the 404s. The app lives at the frontend address. `https://voacs-api.onrender.com/health` should answer `{"status":"ok"}`, and `/docs` lists every API endpoint.

## When something goes wrong

| Symptom | Likely cause | Fix |
|---|---|---|
| Backend build fails with `No module named 'psycopg2'` | `DATABASE_URL` still starts with `postgresql://` | Add `+psycopg` |
| "Can't reach the server" on every attempt | Wrong `VITE_API_BASE_URL`, or the backend is down | Check the value, redeploy the frontend, and read the backend's logs |
| The app won't load data, and the browser console mentions CORS | `CORS_ALLOWED_ORIGINS` doesn't match the frontend's URL | It must be `https://` plus the host, with no path |
| Frontend build fails with `VITE_API_BASE_URL must be set` | The variable is missing | Add it and redeploy |
| Play Protect: "Unsafe app blocked … built for an older version of Android" | The install was started from a browser other than Chrome | Remove any half-installed icon, then install from Chrome |
| "Registration is closed" for an invited user | Their email isn't on the list | Fix `REGISTRATION_ALLOWED_EMAILS` on `voacs-api` |
| Backend build fails after `Seed complete.`, with an error from `app.replan` | The new progression engine couldn't handle something in the real data. The migration has run, and the previous version keeps serving and works with it | Tell Claude, with the error. Until it's fixed, train as normal: the next deploy takes over the weeks the old engine writes. But don't edit week 2+ plans, because the old version can't mark them as yours, so the engine would replace them |

## Limits of the free plan

- The free plan has no shell or pre-deploy step, so migrations, the seed and the replan run in the build command. A migration that succeeds followed by a failed deploy leaves the database ahead of the running code, so keep migrations compatible with the previous version.
- Until offline support ships, a sleeping backend also delays logging, not just syncing.
- `JWT_SECRET_KEY` is generated by Render. Changing it logs everyone out but loses no data.
