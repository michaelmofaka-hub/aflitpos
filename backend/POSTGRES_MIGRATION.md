# PostgreSQL migration and Render setup

AflitPOS supports both local SQLite development and PostgreSQL deployment.

## Configure Render

1. Create a PostgreSQL database in Render.
2. Open the database's connection details and copy its **Internal Database URL**.
3. Open the AflitPOS backend Web Service, then **Environment**.
4. Add an environment variable named `DATABASE_URL` and paste the Internal Database URL as its value.
5. Save the environment change and deploy the backend.

Keep the connection URL private. Do not put it in GitHub, frontend code, screenshots, or chat messages. The backend automatically selects PostgreSQL when `DATABASE_URL` is present; without it, local development continues to use `backend/pos.db`.

## Existing SQLite records

Do not switch the live service to PostgreSQL until you have a backup of the actual SQLite database that contains the records you need. The `backend/pos.db` file committed to GitHub is only a repository snapshot; it is not proof that it contains the latest records written by the running Render service.

The migration utility refuses to copy into non-empty PostgreSQL tables, copies the supported user, session, stock, sale, purchase, settings, and stock-movement tables in foreign-key order, restores generated-ID sequences, and verifies row counts.

To migrate a consistent SQLite backup from a machine that can reach the PostgreSQL database:

```bash
python -m pip install -r backend/requirements.txt
DATABASE_URL='YOUR_EXTERNAL_POSTGRES_CONNECTION_URL' \
  python -m backend.migrate_sqlite_to_postgres /path/to/pos-backup.db
```

Use Render's **External Database URL** only for a migration machine outside Render. Use the Internal Database URL for the backend service. Never commit either URL.

Stop writes to the SQLite database before making the backup. If you cannot obtain the actual live SQLite file, do not pretend the GitHub copy is a current backup; first determine whether there are records that must be recovered.

## Verification

The backend test workflow runs the business API suite against SQLite and a separate end-to-end suite against PostgreSQL 16. It checks authentication, stock creation, sale deductions, purchase additions, reports, and logout/session invalidation.
