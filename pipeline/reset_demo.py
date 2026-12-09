"""Clear the outputs of all three stages so the pipeline can be demonstrated from scratch.

Run from the pipeline/ folder:

    python reset_demo.py             # dry run - shows exactly what would be removed
    python reset_demo.py --execute   # removes it

What is deliberately NOT touched:

* ``schema_migrations`` in either database. Re-applying a migration that the applier thinks is
  already applied would fail, and dropping the ledger would make it re-run files whose contents
  have since changed.
* ``dim_order_status`` in psync_analytics_live. It is seeded by migrations 003 and 005, not by
  a batch; deleting it would break every future load.
* The submission archive in data/submission/ - that is a deliverable, not a stage output.
* All .gitkeep files, so the evidence folder layout survives the reset.
* PRINTSYNC itself. This script only opens the pipeline's own databases.

TRUNCATE is DDL, so the warehouse's nightly psync_loader login cannot do it. The script uses the
owner login there: PSYNC_WAREHOUSE_OWNER_DSN if set, otherwise the analytics DSN's credentials
with the path changed to /psync_warehouse.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from dotenv import load_dotenv

from psync_extract.config import load_settings

# Every table here holds output produced by a run. Listed in no particular order: one TRUNCATE
# with CASCADE clears them together, which avoids foreign-key ordering problems.
ANALYTICS_CLEAR = (
    "stg_branches",
    "stg_business_settings",
    "stg_inventory_items",
    "stg_orders",
    "stg_payments",
    "stg_sales_transaction_items",
    "stg_sales_transactions",
    "dim_date",
    "dim_branch",
    "dim_item",
    "fct_daily_sales",
    "fct_daily_product_demand",
    "fct_daily_stock_snapshot",
    "fct_daily_order_status",
    "quarantine_rows",
    "pipeline_runs",
    "transformation_runs",
    "transformation_rule_counts",
)

WAREHOUSE_CLEAR = (
    "dim_date",
    "dim_branch",
    "dim_item",
    "dim_order_status",
    "fct_daily_sales",
    "fct_daily_product_demand",
    "fct_daily_stock_snapshot",
    "fct_daily_order_status",
    "load_runs",
    "load_rejects",
    "load_validation_results",
)

# Folders whose contents are run output. The folders themselves and every .gitkeep stay.
EVIDENCE_FOLDERS = (
    "logs/extract",
    "logs/transform",
    "logs/load",
    "handover",
    "exports",
    "snapshots",
    "dashboard",
    "packs",
)


def _truncate(dsn: str, tables: tuple[str, ...], label: str, execute: bool) -> None:
    with psycopg.connect(dsn, connect_timeout=10) as conn:
        counts = {
            table: conn.execute(f"select count(*) from public.{table}").fetchone()[0]
            for table in tables
        }
        total = sum(counts.values())
        print(f"\n{label}: {total} row(s) in {len(tables)} output table(s)")
        for table, count in counts.items():
            if count:
                print(f"  {table:<32} {count:>6}")
        if execute and total:
            joined = ", ".join(f"public.{table}" for table in tables)
            conn.execute(f"TRUNCATE TABLE {joined} RESTART IDENTITY CASCADE")
            print("  cleared")
        elif not execute:
            print("  (dry run - nothing changed)")


def _clear_files(data_dir: Path, execute: bool) -> None:
    files = []
    for folder in EVIDENCE_FOLDERS:
        target = data_dir / folder
        if target.is_dir():
            files.extend(p for p in target.rglob("*") if p.is_file() and p.name != ".gitkeep")

    print(f"\ndata/: {len(files)} output file(s)")
    for path in files:
        print(f"  {path.relative_to(data_dir)}")
    if execute:
        for path in files:
            path.unlink()
        print("  removed")
    elif not execute:
        print("  (dry run - nothing changed)")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python reset_demo.py")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="actually remove the output; without it this only reports what would go",
    )
    args = parser.parse_args()

    load_dotenv()
    settings = load_settings(batch_id=None)
    data_dir = settings.psync_data_dir

    # TRUNCATE is DDL, so the warehouse's nightly psync_loader login cannot do it. Use the owner
    # login, exactly as the warehouse migration does. An explicit override is supported; otherwise
    # derive it from the analytics DSN, which uses that same owner role on the same server.
    warehouse_dsn = os.getenv("PSYNC_WAREHOUSE_OWNER_DSN") or urlsplit(
        settings.psync_target_dsn
    )._replace(path="/psync_warehouse").geturl()

    print("Reset PRINTSYNC demo outputs - migration ledgers and the seeded status dimension are kept.")
    _truncate(settings.psync_target_dsn, ANALYTICS_CLEAR, "psync_analytics_live", args.execute)
    _truncate(warehouse_dsn, WAREHOUSE_CLEAR, "psync_warehouse", args.execute)
    _clear_files(data_dir, args.execute)

    if not args.execute:
        print("\nDry run only. Re-run with --execute to clear.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
