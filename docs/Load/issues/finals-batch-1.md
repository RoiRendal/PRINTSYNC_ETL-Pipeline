<!--
FINALS — BATCH 1: four issues, ready to post.

Create them in this order; they should land as #143, #144, #145 and #146 (the last number used was
PR #142). Each block below is one issue: post the TITLE line as the title, and everything below the
--- as the description.

They are one PR. The load specification revision 1.6 goes up first: it carries the ERD and the
corrected order-status key together, because the diagram is what exposed the key.
-->

---

TITLE: [Load] Correct the order-status key and the reject predicate that guards it

---

## Why

`fct_daily_order_status` is keyed `(business_date, branch_key, status_key)` and references three
dimensions. §2 of the specification said `(business_date, status_key)` with two, and `PRIMARY_KEY`
and `FK_PREDICATE` in `loader.py` said the same. Drawing the ERD is what exposed it.

Two consequences, neither of which the live batch happened to trigger because its six order-status
rows belong to one branch:

- The reject predicate never checked `dim_branch`, so a row whose branch key does not resolve would
  have passed staging and aborted the entire `COPY` at the constraint — exactly the failure the
  staging exists to prevent.
- L9 counts duplicate keys on the declared key, so two branches' rows on the same day would have
  been reported as duplicates on a batch that is perfectly correct.

## Task

- `PRIMARY_KEY["fct_daily_order_status"]` gains `branch_key`.
- `FK_PREDICATE["fct_daily_order_status"]` gains the `dim_branch` existence check.
- §2 of the load specification corrected in three places: the §2.1 overview table, the §2.3 prose,
  and the §3.1 load-strategy table.
- Recorded as revision 1.6.

## Done when

- [ ] L9 counts uniqueness on `(business_date, branch_key, status_key)`.
- [ ] A staged order-status row with an unresolvable `branch_key` is written to `load_rejects` with
      rule `L-10`, and the batch still loads the rest.
- [ ] Every key and foreign key in §2 matches migration `003`.

## Depends on

Nothing — this is a correction to merged code.

---

TITLE: [Load] Add the entity relationship diagram

---

## Why

The finals rubric asks for a database design "with a schema or ERD showing the tables, keys, and
relationships". §2 describes every table and constraint, but in prose and Markdown tables — a reader
has to assemble the relationships in their head. It is also the artefact that found the order-status
defect above.

## Task

- Add §2.1b to the load specification: a Mermaid `erDiagram` covering the four dimensions, the four
  facts and the three bookkeeping tables, with primary keys, the foreign keys that make each fact's
  composite key, and the relationships drawn between them.
- Keep it to the keys and the two or three columns that explain each table's purpose. A diagram
  carrying every column is unreadable and duplicates §2.2–§2.3.
- State in the prose that the bookkeeping tables are deliberately unanchored, because nothing joins
  to them.

## Done when

- [ ] The diagram renders on GitHub, not as a code block.
- [ ] Every primary key and foreign key in it matches migration `003`.
- [ ] All eleven tables appear, and the eleven relationships are drawn.

## Depends on

#143 — the key it has to show is the corrected one.

---

TITLE: [Load] Build the reporting dashboard

---

## Why

The rubric asks for a dashboard "usable in a business setting, with clear visuals, meaningful
metrics, and insights that a non technical decisionmaker can act on". The warehouse holds the
numbers — revenue, voids, demand, stock, the order funnel — and until now nothing read them.

## Task

- Add `psync_load/dashboard.py` with `build_dashboard(settings, output, day)` and a CLI:
  `python -m psync_load.dashboard [--out PATH] [--day YYYY-MM-DD]`.
- One self-contained HTML file: inline CSS, no JavaScript, no CDN, no build step. It must open with
  no database and no network, and print to A4.
- Panels: revenue by branch, net revenue by day, stock health, the reorder list, top products by
  demand, the order funnel — each with one line saying what it means — and a closing panel showing
  the load ledger: batch, verdict, rows loaded and the thirteen checks, so every figure on the page
  traces to a load.
- **No new business logic.** Where a Stage 2 column is unusable — `recommended_reorder` is zero for
  every flagged item — report the shortfall the data actually supports rather than inventing a
  recommendation.
- Add a README section with the command and a screenshot, so the dashboard is visible in the
  repository even though `data/` is git-ignored.

## Done when

- [ ] One command writes `data/dashboard/index.html`, and it opens with the network disabled.
- [ ] The voided day is visible — a day that took nothing because its sales were cancelled must not
      read as a quiet day.
- [ ] Every panel states what it means in one line.
- [ ] The page prints to A4 without a panel splitting across two sheets.

## Depends on

#143 — the ledger panel reads the same keys.

---

TITLE: [Evidence] Restore the missing evidence-folder placeholders

---

## Why

Five evidence folders have no `.gitkeep`: `logs/load`, `exports`, `snapshots`, `packs` and
`submission`. A fresh clone therefore creates only the three older folders, so the load stage's log
directory does not exist until the first run makes it. The finals rubric asks for a clean repository
structure.

## Task

- Add the five missing `.gitkeep` files, matching the three that already exist.
- No other change: the `.gitignore` already re-admits every directory under `data/` so git can
  descend, and that rule is correct as it stands.

## Done when

- [ ] `find data -name .gitkeep` returns eight paths.
- [ ] A fresh clone of `main` has all eight folders before any stage runs.

## Depends on

Nothing.
