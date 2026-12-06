# Backup and recovery

The database is one SQLite file, `data/<env>/aos.db` (WAL mode). Backups are copies of that file made with
SQLite's online backup API (`src/aos/app/maintenance/backup.py`), which is safe while the service is
writing. A plain file copy of a live WAL database can be torn, so never copy `aos.db` by hand while the
service runs.

## Daily backups

- The running service writes `backups/<env>/aos-YYYY-MM-DD.db` the first time its loop runs on a new UTC
  date (`ServiceHost._backup_if_due`). If today's file exists, it does nothing, so restarts never double it.
- Backups older than **30 days** are deleted after each new one. Today's is never deleted.
- A failed backup is logged and retried on the next tick (about a second later).
- `python run.py --backup` makes one on demand (same file name, so it replaces today's) and prunes.
  Note that it runs setup first, including pending migrations, so do not use it as the pre-migration backup.

What the backups do **not** contain: `config.toml`, `.env`, keyring secrets, `data/<env>/state/` (ON/OFF
state, free-only switch, heartbeat), `data/<env>/marketing/`, `media/`, `eval/`, and logs.

## Manual backup before a migration

Migrations run automatically at the start of almost every `run.py` command (see
[database.md](database.md#migrations)). Before the first `run.py` command after new files appear in
`migrations/versions/`, copy the database to `backups/pre-<next number>/aos.db`, the convention used for every
migration so far (`backups/pre-0010` ... `backups/pre-0030`).

1. Find the next number: the newest file in `migrations/versions/` that the live database does not have yet
   (the current revision is in `select version_num from alembic_version`).
2. Take the copy with the backup API. It works while the service is running:

   ```powershell
   .venv\Scripts\python.exe -c "import sqlite3, pathlib; d = pathlib.Path('backups/pre-0033'); d.mkdir(parents=True, exist_ok=True); s = sqlite3.connect('data/live/aos.db'); t = sqlite3.connect(d / 'aos.db'); s.backup(t); t.close(); s.close()"
   ```

   Replace `0033` with the number from step 1.
3. Check it opens cleanly:

   ```powershell
   .venv\Scripts\python.exe -c "import sqlite3; print(sqlite3.connect('backups/pre-0033/aos.db').execute('PRAGMA integrity_check').fetchone()[0])"
   ```

   It should print `ok`.
4. Now restart the service (or run the command) so the migration applies. See
   [deployment.md](deployment.md#restart-procedure).

Every migration is additive (new tables, columns, indexes, seed rows where absent), so a failed migration
leaves the previous schema in place and the start stops with "Schema migration failed; nothing was changed".

## Restoring a backup

Restoring replaces the whole database: everything recorded after the backup was taken (jobs, approvals,
conversation, usage, events, memory) is lost. Keys in the keyring and `config.toml` are not affected.

1. **Stop the service completely**, loop first, so it is not restarted halfway
   ([deployment.md](deployment.md#restart-procedure), "To stop it completely"). Close the app window too.
   Check that no `python.exe` with `run.py` in its command line is left.
2. **Keep the current files.** Move `aos.db`, `aos.db-wal` and `aos.db-shm` from `data/live/` into a new
   folder, for example `data/live/replaced-2026-12-06/`. Do not delete them, and do not leave an old `-wal`
   or `-shm` file next to the restored database.
3. **Copy the backup in** as `data/live/aos.db`, for example from `backups/live/aos-2026-12-05.db` or
   `backups/pre-0030/aos.db`.
4. **Check it:**

   ```powershell
   .venv\Scripts\python.exe -c "import sqlite3; c = sqlite3.connect('data/live/aos.db'); print(c.execute('PRAGMA integrity_check').fetchone()[0], c.execute('select version_num from alembic_version').fetchone()[0])"
   ```

   It should print `ok` and the schema revision of the backup.
5. **Start the service** (run the startup script again, or sign out and in). If the backup is from an older
   revision, `run.py` migrates it forward to the current one during start.
6. **Confirm:** `python run.py --check`, `GET /api/health`, and the Command Center shows the expected jobs
   and approvals. Approvals pending in the backup may have expired by now; ask again where needed.

To undo the restore, stop the service again and put the files from step 2 back.

## Restore drill

```
python run.py --restore-drill
```

Proves the newest daily backup restores: it copies `backups/<env>/aos-*.db` (the newest) into a scratch file
`data/<env>/restore-drill.db` with the backup API, runs `PRAGMA integrity_check`, counts the rows in
`trigger`, `project`, `task`, `event` and `user_fact`, prints the result ("Restore drill passed for
aos-2026-12-06.db (trigger N, project N, ...)") and deletes the scratch file. Exit code 0 on a pass, 1 on a
failure (no backup, an integrity error or an unreadable file). It never touches the live database. Like
other `run.py` commands it runs setup, including pending migrations, before the drill.

There is no restore command: restoring is the manual procedure above (a gap noted in the PRD validation of
2026-12-06, §16.1).

## Other copies in `backups/`

- `backups/live/`, `backups/dev/`: the daily backups per environment.
- `backups/pre-00NN/`: pre-migration copies; older ones in `data/backups-pre-0012/`, `-0015/`, `-0016/`.
- `backups/pre-nvidia-media/`: taken before the media provider clean-up on 2026-11-29.
- `backups/code/`: a code snapshot zip from 2026-11-28 and media removed on 2026-11-29.
- `backups/removed-2026-12-06/`: stray files moved out of the repo root and `docs/`.
- `backups/logs-archive/`: old logs.
