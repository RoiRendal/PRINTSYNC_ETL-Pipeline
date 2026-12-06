"""The reporting dashboard (final examination, requirement 11).

Reads ``psync_warehouse`` and writes one self-contained HTML file: inline CSS, no JavaScript, no
CDN, no build step. It opens on a machine with no database, no network and no browser extensions,
and prints to A4 without collapsing.

The panels are chosen for a shop owner rather than an analyst — what was taken, what was voided,
what is running out, what is stuck in the order funnel — and each carries one line saying what it
means. The last panel is the load ledger, because a figure nobody can trace is a figure nobody
should act on.

Usage:
    python -m psync_load.dashboard [--out PATH] [--day YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import html
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import psycopg

from psync_load.config import Settings, code_version, load_settings

__all__ = ["build_dashboard"]

# The shop trades in pesos; every money figure on the page is in this currency.
CURRENCY = "\u20b1"

_DAYS_SQL = """
    select business_date, count(*) as rows,
           coalesce(sum(net_revenue), 0) as net_revenue,
           coalesce(sum(transaction_count), 0) as transactions,
           coalesce(sum(voided_count), 0) as voided,
           coalesce(sum(voided_amount), 0) as voided_amount
    from public.fct_daily_sales
    group by business_date
    order by business_date
"""

_BRANCH_SQL = """
    select b.name, b.code,
           sum(s.net_revenue)      as net_revenue,
           sum(s.transaction_count) as transactions,
           sum(s.voided_count)      as voided,
           sum(s.voided_amount)     as voided_amount,
           sum(s.units_sold)        as units
    from public.fct_daily_sales s
    join public.dim_branch b on b.branch_key = s.branch_key
    where s.business_date = %s
    group by b.name, b.code
    order by net_revenue desc
"""

_STOCK_SQL = """
    select stock_status, count(*) as items,
           coalesce(sum(recommended_reorder), 0) as to_reorder
    from public.fct_daily_stock_snapshot
    where business_date = %s
    group by stock_status
"""

# The shortfall is computed here rather than read from recommended_reorder: that column is 0 for
# every flagged item in the warehouse today, so ordering by it would show an empty panel. Stage 3
# may not add business logic, so the page reports the gap between stock and the reorder level and
# leaves the recommendation to Stage 2.
_REORDER_SQL = """
    select i.item_name, i.category, s.stock_on_hand, s.reorder_level,
           (s.reorder_level - s.stock_on_hand) as units_short
    from public.fct_daily_stock_snapshot s
    join public.dim_item i on i.item_key = s.item_key
    where s.business_date = %s and s.stock_status <> 'healthy'
    order by (s.reorder_level - s.stock_on_hand) desc
    limit 8
"""

_DEMAND_SQL = """
    select i.item_name, i.category,
           sum(d.quantity_sold) as quantity,
           sum(d.revenue)       as revenue
    from public.fct_daily_product_demand d
    join public.dim_item i on i.item_key = d.item_key
    where d.business_date = %s
    group by i.item_name, i.category
    order by quantity desc
    limit 8
"""

_FUNNEL_SQL = """
    select o.status_name, o.status_order,
           sum(f.order_count)  as orders,
           sum(f.order_value)  as value
    from public.fct_daily_order_status f
    join public.dim_order_status o on o.status_key = f.status_key
    where f.business_date = %s
    group by o.status_name, o.status_order
    order by o.status_order
"""

_LEDGER_SQL = """
    select batch_id, decision, load_status, records_inserted, records_rejected,
           code_version, load_start_ts
    from public.load_runs
    where table_name is null
    order by load_start_ts desc
    limit 1
"""

_CHECKS_SQL = """
    select check_id, status, severity
    from public.load_validation_results
    where batch_id = %s
    order by check_id
"""


@dataclass(frozen=True)
class Day:
    day: date
    net_revenue: float
    transactions: int
    voided: int
    voided_amount: float


def _money(value: Any) -> str:
    return f"{CURRENCY}{float(value or 0):,.2f}"


def _thousands(value: Any) -> str:
    return f"{int(value or 0):,}"


def _pct(part: float, whole: float) -> float:
    return 0.0 if not whole else round(100 * part / whole, 1)


def _read(conn: psycopg.Connection, sql: str, params: tuple = ()) -> list[tuple]:
    return conn.execute(sql, params).fetchall()


# --------------------------------------------------------------------------------------------
# Fragments
# --------------------------------------------------------------------------------------------


def _bar_rows(rows: list[tuple[str, str, float, str]], total: float) -> str:
    """Horizontal bars. ``rows`` is (label, sub-label, value, value-text)."""
    out = []
    for label, sub, value, text in rows:
        width = _pct(value, total) if total else 0
        out.append(
            '<div class="bar-row">'
            f'<div class="bar-label"><span>{html.escape(label)}</span>'
            f'<em>{html.escape(sub)}</em></div>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{width}%"></div></div>'
            f'<div class="bar-value">{text}</div>'
            "</div>"
        )
    return "".join(out)


def _column_chart(days: list[Day]) -> str:
    """One column per business day, height proportional to net revenue."""
    if not days:
        return '<p class="empty">No sales rows in the warehouse.</p>'
    peak = max((d.net_revenue for d in days), default=0) or 1
    columns = []
    for d in days:
        height = max(2, round(100 * d.net_revenue / peak))
        void_note = (
            f'<div class="col-void">{d.voided} voided</div>' if d.voided else ""
        )
        columns.append(
            '<div class="col">'
            f'<div class="col-value">{_money(d.net_revenue)}</div>'
            f'<div class="col-bar" style="height:{height}%"></div>'
            f'<div class="col-label">{d.day.strftime("%d %b")}</div>'
            f"{void_note}"
            "</div>"
        )
    return '<div class="columns">' + "".join(columns) + "</div>"


def _donut(segments: list[tuple[str, int, str]]) -> str:
    """A conic-gradient donut. ``segments`` is (label, count, colour)."""
    total = sum(count for _, count, _ in segments) or 1
    stops, cursor = [], 0.0
    for _, count, colour in segments:
        end = cursor + 100 * count / total
        stops.append(f"{colour} {cursor:.2f}% {end:.2f}%")
        cursor = end
    gradient = ", ".join(stops)
    legend = "".join(
        f'<li><span class="dot" style="background:{colour}"></span>'
        f"{html.escape(label)} <strong>{count}</strong></li>"
        for label, count, colour in segments
    )
    return (
        f'<div class="donut" style="background:conic-gradient({gradient})">'
        f'<div class="donut-hole"><strong>{total}</strong><span>items</span></div></div>'
        f'<ul class="legend">{legend}</ul>'
    )


def _panel(title: str, insight: str, body: str, wide: bool = False) -> str:
    return (
        f'<section class="panel{" wide" if wide else ""}">'
        f'<h2>{html.escape(title)}</h2>'
        f'<p class="insight">{insight}</p>'
        f"{body}</section>"
    )


def _kpi(label: str, value: str, note: str) -> str:
    return (
        f'<div class="kpi"><span class="kpi-label">{html.escape(label)}</span>'
        f'<strong>{value}</strong><span class="kpi-note">{html.escape(note)}</span></div>'
    )


# --------------------------------------------------------------------------------------------
# The page
# --------------------------------------------------------------------------------------------


def _render(
    settings: Settings,
    days: list[Day],
    branches: list[tuple],
    stock: list[tuple],
    reorder: list[tuple],
    demand: list[tuple],
    funnel: list[tuple],
    ledger: tuple | None,
    checks: list[tuple],
) -> str:
    latest = days[-1] if days else None
    day_rows = [d for d in branches]
    net = sum(float(r[2] or 0) for r in day_rows) if latest else 0
    txns = sum(int(r[3] or 0) for r in day_rows) if latest else 0
    voided = sum(d.voided for d in days)
    voided_amount = sum(d.voided_amount for d in days)
    basket = net / txns if txns else 0

    branch_rows = [
        (row[0], f"{row[1]} · {_thousands(row[3])} sales", float(row[2] or 0), _money(row[2]))
        for row in branches
    ]
    top_branch = branches[0][0] if branches else None
    share = _pct(float(branches[0][2] or 0), net) if branches and net else 0

    stock_segments = []
    stock_map = {status: (count, to_reorder) for status, count, to_reorder in stock}
    for status, colour in (
        ("healthy", "#2f7d5d"),
        ("warning", "#b5761f"),
        ("critical", "#a4342b"),
    ):
        count = stock_map.get(status, (0, 0))[0]
        stock_segments.append((status.title(), count, colour))
    critical = stock_map.get("critical", (0, 0))[0]
    warning = stock_map.get("warning", (0, 0))[0]

    reorder_rows = [
        (row[0], f"{row[1]} · {row[2]} on hand, reorder at {row[3]}", float(row[4] or 0),
         f"{_thousands(row[4])} short")
        for row in reorder
    ]
    demand_peak = max((float(r[2] or 0) for r in demand), default=0)
    demand_rows = [
        (row[0], f"{row[1]} · {_money(row[3])}", float(row[2] or 0), f"{_thousands(row[2])} units")
        for row in demand
    ]
    funnel_peak = max((int(r[2] or 0) for r in funnel), default=0)
    funnel_rows = [
        (row[0], f"{_money(row[3])} in orders", float(row[2] or 0), _thousands(row[2]))
        for row in funnel
    ]

    ledger_html = '<p class="empty">No load has been recorded.</p>'
    if ledger:
        batch, decision, status, inserted, rejected, version, started = ledger
        check_chips = "".join(
            f'<span class="chip {status.lower()}">{html.escape(check_id)} {status}</span>'
            for check_id, status, _severity in checks
        )
        ledger_html = (
            '<dl class="ledger">'
            f"<div><dt>Batch</dt><dd>{html.escape(batch)}</dd></div>"
            f"<div><dt>Verdict</dt><dd><strong>{html.escape(str(decision))}</strong></dd></div>"
            f"<div><dt>Rows loaded</dt><dd>{_thousands(inserted)}</dd></div>"
            f"<div><dt>Rows rejected</dt><dd>{_thousands(rejected)}</dd></div>"
            f"<div><dt>Loaded at</dt><dd>{started:%d %b %Y %H:%M}</dd></div>"
            f"<div><dt>Code</dt><dd>{html.escape(version)}</dd></div>"
            "</dl>"
            f'<div class="chips">{check_chips}</div>'
        )

    generated = datetime.now().strftime("%d %B %Y, %H:%M")
    span = (
        f"{days[0].day:%d %b %Y} – {days[-1].day:%d %b %Y}" if len(days) > 1
        else (f"{days[0].day:%d %b %Y}" if days else "no data")
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PRINTSYNC — daily operations</title>
<style>
  :root {{
    --ink:#1b1b19; --muted:#6b6a64; --line:#e2e0d8; --surface:#ffffff; --page:#f7f6f2;
    --accent:#1f3a5f; --good:#2f7d5d; --warn:#b5761f; --bad:#a4342b;
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--page); color:var(--ink);
         font:15px/1.55 "Segoe UI", system-ui, -apple-system, sans-serif; }}
  .sheet {{ max-width:1120px; margin:0 auto; padding:36px 28px 64px; }}
  header.top {{ display:flex; justify-content:space-between; align-items:flex-end;
                border-bottom:2px solid var(--ink); padding-bottom:14px; margin-bottom:8px; }}
  header.top h1 {{ margin:0; font-size:26px; font-weight:600; letter-spacing:-.2px; }}
  header.top .sub {{ color:var(--muted); font-size:13px; margin-top:4px; }}
  header.top .stamp {{ text-align:right; color:var(--muted); font-size:12px; line-height:1.6; }}
  .kpis {{ display:grid; grid-template-columns:repeat(4,1fr); gap:14px; margin:22px 0 6px; }}
  .kpi {{ background:var(--surface); border:1px solid var(--line); border-radius:10px;
          padding:16px 18px; }}
  .kpi-label {{ display:block; font-size:12px; text-transform:uppercase; letter-spacing:.6px;
                color:var(--muted); }}
  .kpi strong {{ display:block; font-size:26px; font-weight:600; margin:6px 0 2px;
                 letter-spacing:-.4px; }}
  .kpi-note {{ font-size:12px; color:var(--muted); }}
  .grid {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-top:16px; }}
  .panel {{ background:var(--surface); border:1px solid var(--line); border-radius:10px;
            padding:18px 20px 22px; }}
  .panel.wide {{ grid-column:1 / -1; }}
  .panel h2 {{ margin:0 0 4px; font-size:15px; font-weight:600; }}
  .insight {{ margin:0 0 16px; font-size:13px; color:var(--muted); }}
  .bar-row {{ display:grid; grid-template-columns:1fr 140px 92px; gap:10px;
              align-items:center; margin-bottom:10px; }}
  .bar-label span {{ display:block; font-size:13px; }}
  .bar-label em {{ font-style:normal; font-size:11px; color:var(--muted); }}
  .bar-track {{ background:#efeee8; border-radius:4px; height:9px; overflow:hidden; }}
  .bar-fill {{ background:var(--accent); height:100%; border-radius:4px; }}
  .bar-value {{ text-align:right; font-size:13px; font-variant-numeric:tabular-nums; }}
  .columns {{ display:flex; align-items:flex-end; gap:18px; height:190px; padding-top:8px; }}
  .col {{ flex:1; display:flex; flex-direction:column; justify-content:flex-end;
          align-items:center; height:100%; }}
  .col-value {{ font-size:11px; color:var(--muted); margin-bottom:6px; }}
  .col-bar {{ width:100%; max-width:70px; background:var(--accent); border-radius:4px 4px 0 0;
              min-height:2px; }}
  .col-label {{ font-size:11px; color:var(--muted); margin-top:8px; }}
  .col-void {{ font-size:10px; color:var(--bad); margin-top:2px; }}
  .donut-wrap {{ display:flex; align-items:center; gap:26px; }}
  .donut {{ width:150px; height:150px; border-radius:50%; position:relative; flex:0 0 auto; }}
  .donut-hole {{ position:absolute; inset:26px; background:var(--surface); border-radius:50%;
                 display:flex; flex-direction:column; align-items:center; justify-content:center; }}
  .donut-hole strong {{ font-size:22px; }}
  .donut-hole span {{ font-size:11px; color:var(--muted); }}
  .legend {{ list-style:none; margin:0; padding:0; font-size:13px; }}
  .legend li {{ margin-bottom:8px; display:flex; align-items:center; gap:8px; }}
  .dot {{ width:9px; height:9px; border-radius:50%; display:inline-block; }}
  .ledger {{ display:grid; grid-template-columns:repeat(3,1fr); gap:12px 24px; margin:0; }}
  .ledger dt {{ font-size:11px; text-transform:uppercase; letter-spacing:.5px;
                color:var(--muted); }}
  .ledger dd {{ margin:2px 0 0; font-size:14px; }}
  .chips {{ margin-top:16px; display:flex; flex-wrap:wrap; gap:6px; }}
  .chip {{ font-size:11px; padding:3px 8px; border-radius:20px; border:1px solid var(--line);
           color:var(--muted); }}
  .chip.pass {{ border-color:#c9ddd2; color:var(--good); background:#f2f8f5; }}
  .chip.warn {{ border-color:#e6d3b3; color:var(--warn); background:#fbf6ee; }}
  .chip.fail {{ border-color:#e3c2be; color:var(--bad); background:#fbf1f0; }}
  .empty {{ color:var(--muted); font-size:13px; }}
  footer {{ margin-top:26px; padding-top:14px; border-top:1px solid var(--line);
            font-size:11px; color:var(--muted); }}
  @media print {{
    body {{ background:#fff; }} .sheet {{ padding:0; max-width:none; }}
    .panel, .kpi {{ break-inside:avoid; }}
    @page {{ size:A4; margin:14mm; }}
  }}
</style>
</head>
<body>
<div class="sheet">
  <header class="top">
    <div>
      <h1>PRINTSYNC — daily operations</h1>
      <div class="sub">Loaded from <code>psync_warehouse</code> · {html.escape(span)}</div>
    </div>
    <div class="stamp">Generated {generated}<br>{html.escape(code_version())}</div>
  </header>

  <div class="kpis">
    {_kpi("Net revenue", _money(net), "for the latest business day")}
    {_kpi("Transactions", _thousands(txns), f"average basket {_money(basket)}")}
    {_kpi("Voided sales", _thousands(voided), f"{_money(voided_amount)} cancelled, all loaded days")}
    {_kpi("Days loaded", _thousands(len(days)), "in the reporting warehouse")}
  </div>

  <div class="grid">
    {_panel("Revenue by branch", f"{html.escape(top_branch or 'No branch')} carries {share}% of the day.", _bar_rows(branch_rows, net) if branch_rows else '<p class="empty">No sales for this day.</p>')}
    {_panel("Net revenue by day", "A flat line means steady trading; a spike is worth a look at what sold.", _column_chart(days))}
    {_panel("Stock health", f"{critical} item(s) are out of stock and {warning} are at or below the reorder level — both need an order today." if (critical or warning) else "Nothing is at the reorder level.", _donut(stock_segments))}
    {_panel("Reorder list", "The items with the largest gap between stock and its reorder level.", _bar_rows(reorder_rows, max((r[4] for r in reorder), default=0)) if reorder_rows else '<p class="empty">Every item is above its reorder level.</p>')}
    {_panel("Top products by demand", "What customers actually took, by quantity.", _bar_rows(demand_rows, demand_peak) if demand_rows else '<p class="empty">No product demand recorded for this day.</p>')}
    {_panel("Order funnel", "Where orders sit between placement and completion.", _bar_rows(funnel_rows, funnel_peak) if funnel_rows else '<p class="empty">No order status rows for this day.</p>')}
    {_panel("Where these numbers come from", "Every figure above is traceable to one load, its verdict and its checks.", ledger_html, wide=True)}
  </div>

  <footer>
    Source: <code>psync_warehouse</code> (PostgreSQL) · Extracted from PRINTSYNC, transformed, then
    loaded in one transaction and verified before commit. Regenerate with
    <code>python -m psync_load.dashboard</code>.
  </footer>
</div>
</body>
</html>
"""


def build_dashboard(settings: Settings, output: Path, day: date | None = None) -> Path:
    """Query the warehouse and write the dashboard. Returns the file written."""
    with psycopg.connect(
        settings.psync_warehouse_dsn, connect_timeout=settings.connect_timeout_seconds
    ) as conn:
        raw_days = _read(conn, _DAYS_SQL)
        if not raw_days:
            raise RuntimeError(
                "psync_warehouse holds no sales rows. Run the load stage before the dashboard."
            )
        days = [
            Day(row[0], float(row[2]), int(row[3]), int(row[4]), float(row[5]))
            for row in raw_days
        ]
        target = day or days[-1].day

        branches = _read(conn, _BRANCH_SQL, (target,))
        stock = _read(conn, _STOCK_SQL, (target,))
        reorder = _read(conn, _REORDER_SQL, (target,))
        demand = _read(conn, _DEMAND_SQL, (target,))
        funnel = _read(conn, _FUNNEL_SQL, (target,))
        ledger = conn.execute(_LEDGER_SQL).fetchone()
        checks = _read(conn, _CHECKS_SQL, (ledger[0],)) if ledger else []

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        _render(settings, days, branches, stock, reorder, demand, funnel, ledger, checks),
        encoding="utf-8",
    )
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m psync_load.dashboard")
    parser.add_argument(
        "--out", default=None, help="where to write the page; defaults to data/dashboard/index.html"
    )
    parser.add_argument("--day", default=None, help="business day to report, YYYY-MM-DD")
    args = parser.parse_args(argv)

    settings = load_settings(batch_id=None)
    output = Path(args.out) if args.out else settings.psync_data_dir / "dashboard" / "index.html"
    chosen = date.fromisoformat(args.day) if args.day else None

    path = build_dashboard(settings, output, chosen)
    print(f"dashboard: {path}")
    print(f"size     : {path.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
