<!--
STAGE 2 — BATCH 12: one issue, ready to post.

Create it after specification revision 1.14 is on main. It should land as #155 (the last issue was
#153; PR #154 took the next shared number).

The specification goes up through Lyell first: the identity contract changes before the code.
-->

---

TITLE: [Transform] Qualify product identity by branch

---

## Why

The hosted PRINTSYNC database was reseeded. It now holds **471 catalogue items instead of 60**, with
one copy of each product at each branch. `dim_item` identifies a product by
`'name:' || normalised(name)` and has no branch in that identity, so Balayan's and Nasugbu's copies
of the same jersey collapse into one row.

A trial run of the full pipeline on 2026-11-21 stopped here:

```
two catalogue items normalise to the same product name ...
The item dimension has no branch column, so it cannot hold both versions;
the contract needs revising before this batch can run.
```

No business date avoids it: inventory is extracted in full on every run.

## Task

- Qualify `item_ref` with the branch code for both catalogue items and sale-line products:
  `name:<branch code>:<normalised name>`. This keeps the name-based matching that serves the 93 % of
  sale lines with no catalogue id, while keeping the two branches' copies apart.
- Apply the same qualification to the two fact joins that look an item up by name — product demand
  and the daily stock snapshot.
- Rewrite T17 for the new rule: every current ref must match its branch and name, and no two current
  rows may share `(branch, normalised name)`. The same name at two branches is legitimate.
- Add analytics migration `006_item_branch_identity.sql` to close the 60 old unqualified versions —
  closing, not deleting, so earlier facts still resolve.
- Add warehouse migration `006_order_status_domain.sql`: the warehouse has its own copy of the
  status constraint, which migration `005` did not reach. Without it the load fails on `In Transit`.
- Update the transformation specification to revision 1.14: S-12, M-03, §6.3, the mapping table and
  T17's description.

## Done when

- [ ] The full pipeline runs for 2026-11-21 and the load reports `APPROVED`.
- [ ] `dim_item` has one current row per branch per product name.
- [ ] Both branches' sales appear in `fct_daily_product_demand` with the right item keys.
- [ ] T17 passes with the new rule, and would still reject two items at one branch with one name.

## Depends on

Nothing.

---

## Result of the trial run (for the PR body)

```
extract   APPROVED — 20 sales, 32 sale lines, 8 orders, 471 inventory items, V1–V8 PASS
transform APPROVED — TRF_20261121_78b6e801, all 17 checks PASS
load      APPROVED — 1082 rows in one transaction, L1–L13 PASS
dashboard 13 KB, self-contained, written to data/dashboard/index.html
```

The warehouse now holds six business days: 22 and 24 October, and 18–21 November.
