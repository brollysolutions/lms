# SkillForge LMS — Google Drive links and folder synchronization

## What changed
The original Django/React project remains intact. The new `lms` Django app, additive migration, classroom page, navigation entries and optional Docker Compose worker add the following features:
- Admins and assigned trainers connect one Google Drive folder per active batch.
- A separate worker polls each connected active batch every five minutes (plus processing time). The classroom refreshes every minute; managers can also use Sync now.
- Direct video files are discovered across all result pages, imported without downloading, and deduplicated by Drive file ID. Renames are reflected and removed/trashed/moved videos become unavailable after a successful sync. Failed syncs retain the last successful catalogue. Replacing a folder immediately hides its old catalogue. Disconnecting deletes only the synced catalogue and its completion history; manual recordings remain.
- Students see only active batches with an active membership, play recordings in a Google Drive preview iframe, and manually mark completion. Sales role has no LMS access. Existing assignment, material, reporting and user-management routes are retained.

## Before deployment: important security limitation
The original platform signs in using an email address alone, without verifying ownership. This upgrade intentionally preserves that behavior to avoid breaking existing workflows; it is **not safe for production paid content or private student records**. Replace email-only authentication with verified OTP/SSO/password authentication before exposing the portal to untrusted users. Existing API role checks are not a substitute for authentication. Keep Drive sharing restricted: share each batch folder only with the service account and intended students/trainers (or a controlled Google Group). LMS membership does not automatically grant/revoke Google Drive permissions; administrators must maintain both. Never choose “Anyone with the link” for private recordings. An authorized user may still copy or download recordings depending on Drive settings; this is not DRM. Google sign-in and browser third-party cookie settings can affect embedded playback.

## Option 1 — Manual video links (no credentials)
Start the application using the original local README or base Docker compose file. Create a course, batch and enrollment. In Class recordings select the batch, enter a title and a regular HTTPS Google Drive file link, then click Add video. Authorized students can watch in My classroom. No Drive API credentials or sync worker are required. Links are syntactically validated, not checked against Drive; confirm that the file is a processed video and viewers have access. Resource-key links are not supported. Removing a manual recording deletes its completion history; if it is still inside the connected folder, the next sync can import it again. Adding a link to an already synced file makes it manual without duplicating it. Manual recordings survive folder changes and sync removal.

## Option 2 — Google Cloud configuration (one time)
1. Create/select a project in Google Cloud Console and enable Google Drive API.
2. Create a dedicated service account. It does not require a broad Google Cloud IAM role. Create a JSON credential if your organization permits service account keys; otherwise use an approved ADC identity and adapt the deployment configuration. Keep the credential outside the repository and never paste it into the UI.
3. In Google Drive create a separate folder for each batch. Share each folder with the service account email as Viewer and intended users as Viewer. Put the Zoom MP4 files directly inside the folder (nested folders and shortcuts are not imported). Prefer ordinary shareable folders without resource-key-only access. The worker uses read-only Drive scope.
4. For Docker, set `DRIVE_CREDENTIALS_FILE=/absolute/path/to/service-account.json` in the existing root `.env`. Ensure the file is readable by container UID 10001 but not by unrelated users; keep it outside the project tree. Never commit the JSON. Both API and worker use this same read-only bind mount. For local development instead set `GOOGLE_APPLICATION_CREDENTIALS` to the absolute credential path in the shell running backend and worker.

## Docker upgrade
Back up your existing SQLite database and media before deployment. Retain the existing `.env`, project name `skillforge`, database volume and deployment settings. Do not run `docker compose down -v`.

```sh
docker compose -f docker-compose.yml -f docker-compose.lms.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.lms.yml logs -f drive-sync
```

The existing API entrypoint applies migrations automatically; the worker waits for API health. The base compose file alone will still start the legacy application plus LMS UI, but automatic sync requires the LMS overlay (or an independently scheduled management command). Do not run multiple sync workers against the same SQLite DB.

## Local development
Use the project's original README setup, then install updated backend requirements and run `python manage.py migrate` from `backend/`. Start the existing API and frontend. In a separate terminal with the same backend environment, run:

```sh
python manage.py sync_drive_recordings --watch --interval 300
```

For one pass use `python manage.py sync_drive_recordings`. Schedule externally if you prefer cron. Credentials must also be available to the API process for Sync now.

## Admin/trainer and student workflow
1. Use existing Team, Students, Courses and Batches screens to create users and enroll students in batches.
2. Admin or assigned trainer opens Class recordings, chooses a batch, pastes the Drive folder link, and saves. Sync now is optional; the worker will pick it up automatically.
3. Upload a recording directly into the connected folder. Wait for Drive to process it and the next successful sync. Check last sync and error status in the manager screen.
4. Student signs in and opens My classroom, chooses their batch, selects a video and watches using their authorized Google account. Mark as completed is self-reported; Drive iframe does not expose reliable watch-time/seek/finish events.

## Verification
Run `python manage.py test tests.test_lms` and `python manage.py test` from backend; run `npm ci`, `npm test`, `npm run build` from frontend. New tests cover validation, deduplication, removal, upstream failure, batch membership, completion and role restrictions using mocked Drive results. Live acceptance: test a real folder with two users, upload/rename/remove a video, confirm automatic updates, revoke membership and Drive access, and confirm unrelated accounts cannot see or play it. No live credentials are included. Static checks only were possible in the delivery environment because Django/npm dependencies could not be installed (network unavailable).
