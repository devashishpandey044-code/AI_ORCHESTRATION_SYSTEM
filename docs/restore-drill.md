# Restore drill

A backup is only real once it has been restored. This is how the database is restored, and the
record of the last time it was actually done.

## Where the backups are

The database is on Neon, which keeps a history of every change for the plan's restore window
(see Settings, then Storage, in the Neon console). Any moment inside that window can be restored.
There are no separate dump files to manage.

## Drill: restore to a branch, never over main

1. In the Neon console open the project, then **Branches**, then **Create branch**.
2. Parent: `main`. Choose **Past data / point in time** and pick a moment, e.g. one hour ago.
   Name it `restore-drill-YYYY-MM-DD`.
3. Open the new branch, **Connect**, turn connection pooling off, and copy its connection string.
4. Check it from the Codespace, in the repo folder. First store the string (paste it at the
   hidden prompt; it never touches a file):

   ```bash
   read -rs RESTORE_URL; export RESTORE_URL; echo "stored ${#RESTORE_URL} characters"
   ```

   Then save this to `/tmp/restore_check.py` and run it from the
   repo root so `app` imports:

   ```python
   import os
   from sqlalchemy import create_engine, text
   from app.core.config import normalize_database_url

   engine = create_engine(normalize_database_url(os.environ["RESTORE_URL"]))
   with engine.connect() as c:
       print("migration:", c.execute(text("select version_num from alembic_version")).scalar())
       for t in ("users", "obstacles", "practice_assignments", "practice_logs", "plans"):
           print(t, c.execute(text(f"select count(*) from {t}")).scalar())
   ```

   ```bash
   PYTHONPATH=. python /tmp/restore_check.py; unset RESTORE_URL; alembic heads
   ```

   The migration should match `alembic heads`, and the counts should be plausible for that
   moment.
5. Delete the branch in the Neon console.

## Real restore

The same steps, then point Render's `DATABASE_URL` at the restored branch (or use Neon's
**Restore** on `main` to roll it back in place, which keeps a backup branch of the state it
replaced). Render restarts the service and the container runs `alembic upgrade head`, which is a
no-op when the migration already matches.

## Last drill

- Date: 2026-11-29
- Restored to: about 18:30 IST the same day, from `production`, to a branch set to auto-delete
  after 1 day
- Migration on the branch: `dca4d617ee05`, the same as `alembic heads`
- Row counts: users 5, plans 7, obstacles 0, practice_assignments 0, practice_logs 0 (test
  accounts delete their own rows, so the zeros are expected)
- Time from start to checked: about 15 minutes, most of it finding the Neon options the first
  time
- Lesson: run the check from the repo root with `PYTHONPATH=.`, and store the string in its own
  step, because a long paste can be swallowed by the hidden prompt
