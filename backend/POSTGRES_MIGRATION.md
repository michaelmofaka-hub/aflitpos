# PostgreSQL migration and Render setup

AflitPOS supports both local SQLite development and PostgreSQL deployment.

## Recommended free PostgreSQL host: Neon

Because the Render web service is on the Free plan, use a separate PostgreSQL provider rather than Render's Free Postgres for any records you want to keep long-term.

1. Create a PostgreSQL project on Neon using its Free plan.
2. In the Neon dashboard, open **Connect** and copy the connection string. Use the pooled connection string for the web service, and keep the direct connection string available for database administration if needed.
3. Open the AflitPOS backend Web Service in Render, then **Environment**.
4. Add an environment variable named `DATABASE_URL` and paste the Neon connection string as its value.
5. Save the environment change and deploy the backend.
6. After deployment, open `https://aflitpos.onrender.com/health/database`. It should return `{"status":"ok","database":"postgresql"}`.

Neon's Free plan currently includes 1 GB of database storage, 100 compute-hours per project each month, and 5 GB of monthly public network transfer. Compute scales to zero after five minutes of inactivity, so the first request after idle time may be slower. Hitting a compute or transfer quota can suspend connections until the allowance resets, but does not delete the database. Check the current limits before relying on the free tier.

Render's own Free Postgres is suitable for temporary testing, not long-term POS records: Render says Free databases expire after 30 days and do not include backups. Upgrade to a paid database plan or arrange verified regular exports before using it for important business records.

Keep the connection URL private. Do not put it in GitHub, frontend code, screenshots, or chat messages. The backend automatically selects PostgreSQL when `DATABASE_URL` is present; without it, local development continues to use `backend/pos.db`.

## Existing SQLite records

Do not switch the live service to PostgreSQL until you have a backup of the actual SQLite database that contains the records you need. The `backend/pos.db` file committed to GitHub is only a repository snapshot; it is not proof that it contains the latest records written by the running Render service.

The migration utility refuses to copy into non-empty PostgreSQL tables, copies the supported user, session, stock, sale, purchase, settings, and stock-movement tables in foreign-key order, restores generated-ID sequences, and verifies row counts.

To migrate a consistent SQLite backup from a machine that can reach the PostgreSQL database:

```bash
python -m pip install -r backend/requirements.txt
DATABASE_URL='YOUR_POSTGRES_CONNECTION_URL' \
  python -m backend.migrate_sqlite_to_postgres /path/to/pos-backup.db
```

Use the provider's external connection URL when running the migration from your own computer. Use the same secret in Render's backend environment. Never commit either URL.

Stop writes to the SQLite database before making the backup. If you cannot obtain the actual live SQLite file, do not pretend the GitHub copy is a current backup; first determine whether there are records that must be recovered.

## Verification

The backend test workflow runs the business API suite against SQLite and an end-to-end suite against PostgreSQL 16. It checks authentication, stock creation, sale deductions, purchase additions, reports, logout/session invalidation, concurrent purchase updates, and SQLite-to-PostgreSQL data migration.
