<!--
EVIDENCE — BATCH 11: one issue, ready to post.

Post the TITLE line as the title and everything below the --- as the description. It should land as
#147 (the last issue was #146; PR #147 is a different numbering sequence).

No specification upload is needed for this one: .env.example is a configuration template, not a
contract, so it goes with the code rather than through Lyell's documentation commit.
-->

---

TITLE: [Evidence] Document the remote-Postgres option in .env.example

---

## Why

Moving the extracted data to another Supabase project is a configuration change — the pipeline reads
all three DSNs from `.env` and hardcodes no host. But the template does not say so. It still names
`psync_analytics`, the old dev database that was dropped, and it knows nothing about
`PSYNC_ANALYTICS_DSN` or `PSYNC_WAREHOUSE_DSN`, which Stages 2 and 3 need.

A reader trying to point the pipeline at a remote target would have to work all of this out from the
source. That is the wrong place to have to find it.

## Task

- Rewrite `pipeline/.env.example` around the three databases: SOURCE (read-only), ANALYTICS
  (Stages 1 and 2, one database behind both `PSYNC_TARGET_DSN` and `PSYNC_ANALYTICS_DSN`) and
  WAREHOUSE (Stage 3, a different database).
- Add a commented Supabase session-pooler example with `sslmode=require`, and a checklist covering:
  source and target on different projects (the migration guard), DDL and DML rights, applying
  migrations before the first run, keeping the warehouse separate, re-running Stages 1 and 2 rather
  than copying rows, and outbound port 5432 reachability.
- Include both retry variables: `RETRY_COUNT` for Stages 1 and 2, `MAX_RETRIES` for Stage 3. The
  old template listed only `RETRY_COUNT`, and the backoff example was 300 seconds where Stage 3 uses
  30.
- Correct the stale docstring in `psync_extract/config.py` that still names `psync_analytics`.

## Done when

- [ ] All three settings models parse from the template with placeholder DSNs.
- [ ] No real credential appears in `.env.example`.
- [ ] No connection logic changes — only the template and one comment.

## Depends on

Nothing.
