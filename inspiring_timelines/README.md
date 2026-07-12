# Inspiring Timelines

A standalone Python tool for planning, tracking and visualising long-term goals — from **months to decades** — for individuals and couples. Built around a **markdown-first** workflow with SQLite persistence and interactive Plotly visualisations.

---

## Motivation

Calendars are great for this week. But what about:

- Saving $100K for your child's education by age 10?
- Solving 250 LeetCode problems before an interview in 5 months?
- Planning a joint home purchase while managing a career transition?

Inspiring Timelines gives you a **broad picture** across years, breaks every long-term goal into daily/weekly/monthly targets, tracks your actual progress, and tells you exactly how much effort is needed to catch up — all from plain markdown files.

---

## Features

| Feature | Description |
|---------|-------------|
| **Markdown-first** | Write goals in `examples/personal_goals.md`, import with one command |
| **Multiple timelines** | Individual, partner, family — maintain separately or merge |
| **4 goal types** | `linear`, `financial` (compound interest), `habit`, `countdown` |
| **Back-calculations** | Daily / weekly / monthly targets auto-computed from deadline + target |
| **Progress history** | Append-only log; see how far you've come |
| **Gap analysis** | Are you on track? If behind, exactly how much to catch up? |
| **Interactive HTML** | Zoomable Gantt + progress charts in a single self-contained HTML file |
| **SQLite backend** | Structural integrity; data survives format changes |
| **Export** | Round-trip any timeline back to markdown |
| **Merge / split** | Combine individual timelines for shared goals |
| **Unit-tested** | 40+ tests covering formulas, parser, and DB layer |

---

## Project Structure

```
inspiring_timelines/
├── cli.py                  # Entry point — all user-facing commands
├── requirements.txt
├── src/
│   ├── db/
│   │   ├── schema.sql      # SQLite schema (persons, timelines, goals, events, milestones, progress)
│   │   └── database.py     # All DB operations (upsert, query, export)
│   ├── parser/
│   │   └── md_parser.py    # Markdown → Python dataclasses; also exports back to markdown
│   ├── engine/
│   │   └── formula.py      # Back-calculation: linear, financial, habit, countdown
│   └── viz/
│       └── renderer.py     # Plotly → self-contained HTML (Gantt + progress charts)
├── tests/
│   ├── test_formula.py
│   ├── test_parser.py
│   └── test_database.py
└── examples/
    ├── personal_goals.md   # Individual goals template
    └── couple_goals.md     # Combined family goals template
```

---

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Import your first timeline
python cli.py import examples/personal_goals.md

# 3. Check goal status & back-calculations
python cli.py status

# 4. Render interactive HTML
python cli.py visualize --output timeline.html --open
```

---

## Markdown Format

Every timeline file starts with YAML front matter followed by four optional sections.

### Front Matter

```markdown
---
timeline: "My Goals 2025"          # required — name must be unique
owner: Shreedhar                    # primary owner
type: individual                    # individual | combined
persons:
  - name: Shreedhar
    color: "#4A90D9"
  - name: Partner                   # add for combined timelines
    color: "#E94B6E"
source_timelines:                   # only for combined type
  - "Shreedhar Personal Goals"
---
```

### `## Goals` section

Each goal is an H3 header + one `yaml` code block:

```markdown
### LeetCode Practice

```yaml
category: career
goal_type: linear          # linear | financial | habit | countdown
start: 2025-01-01
deadline: 2025-06-01
target: 250
unit: problems
current: 45
recurrence: daily          # daily | weekly | monthly | yearly
notes: Interview prep
```
```

**Goal types and their extra parameters:**

| Type | Required extras | What it calculates |
|------|----------------|-------------------|
| `linear` | *(none)* | problems/day, on-track gap, projected finish |
| `financial` | `annual_rate: 7.0` | monthly contribution, compound growth, projected value |
| `habit` | `frequency: 3`, `period: week` | per-day rate, on-track status |
| `countdown` | *(none)* | days / weeks / months remaining |

### `## Events` section

```markdown
### Doctor Appointment

```yaml
event_type: one_time       # one_time | duration | recurring
category: health
date: 2025-03-15           # use 'date' for one_time
duration: 2h               # optional: 2h | 90m | 1d
persons:
  - Shreedhar
notes: Annual checkup
```

### Summer Vacation

```yaml
event_type: duration
category: leisure
start: 2025-07-01          # use 'start'/'end' for duration events
end: 2025-07-14
persons:
  - Shreedhar
  - Partner
```
```

### `## Milestones` section

```markdown
### First 100 Problems

```yaml
date: 2025-04-15
goal: LeetCode Practice    # links to a goal (optional)
achieved: false
notes: ""
```
```

### `## Progress` section

```markdown
### 2025-03-10

```yaml
goal: LeetCode Practice
value: 45                  # cumulative total (not delta)
notes: "Good week"
```
```

---

## CLI Reference

```
python cli.py <command> [options]

Commands:
  init                      Initialise the database
  import <file.md>          Parse markdown and load into DB
  list [--timeline <name>]  List all timelines, or detail one
  status [--timeline] [--goal]  Show back-calculations
  log <goal> <value>        Log progress (cumulative value)
    --timeline, -t          Timeline name (auto-detected if unique)
    --date, -d              Recording date (default: today)
    --notes, -n             Optional note
  achieve <milestone>       Mark milestone as achieved
    --timeline, -t          (required)
  visualize                 Render interactive HTML
    --timeline, -t          One timeline (all if omitted)
    --output, -o            Output file (default: timeline.html)
    --open                  Open in browser after rendering
  export <timeline>         Export timeline back to markdown
    --output, -o            Output .md file (stdout if omitted)
  merge <t1> <t2> ...       Merge timelines into combined
    --name, -n              Name for the combined timeline

Global option:
  --db PATH                 SQLite file path (default: timelines.db)
```

---

## Formula Reference

### Linear (`goal_type: linear`)

For any goal that increases as a count over time.

```
required_rate_per_day = (target - current) / days_remaining
gap                   = current - (target * days_elapsed / total_days)
on_track              = gap >= 0
projected_completion  = today + (remaining / current_pace)
```

**Example**: 250 LeetCode problems in 151 days. After 60 days with 45 done:
- Required pace: ≈ 1.45 / day (10.1 / week, 43.5 / month)
- Expected by now: 99.3 → gap: −54.3 → ⚠️ Behind
- At current pace (45/60 = 0.75/day): finishes in 273 days (late)

### Financial (`goal_type: financial`)

Uses the **future value of annuity** formula:

```
FV = PV·(1+r)ⁿ + PMT·((1+r)ⁿ − 1)/r

Solving for PMT (monthly contribution):
PMT = (FV − PV·(1+r)ⁿ) · r / ((1+r)ⁿ − 1)

where:
  FV  = target_value
  PV  = current_value
  r   = annual_rate / 100 / 12   (monthly rate)
  n   = months_remaining
  PMT = required monthly contribution
```

**Example**: $100K in 10 years, $5K today, 7% annual return:
- Monthly PMT ≈ $485 / month
- Yearly ≈ $5,820 / year

Without interest (rate=0): PMT = (100,000 − 5,000) / 120 ≈ $791 / month

### Habit (`goal_type: habit`)

```
required_rate = frequency / period_days
on_track      = current >= frequency · days_elapsed / period_days
```

### Countdown (`goal_type: countdown`)

No quantity. Simply tracks days / weeks / months remaining to a fixed date.

---

## Running Tests

```bash
cd inspiring_timelines
python -m pytest tests/ -v

# Or run individual suites
python -m unittest tests.test_formula -v
python -m unittest tests.test_parser -v
python -m unittest tests.test_database -v
```

---

## Workflow Examples

### Individual workflow

```bash
# Edit your goals in a markdown file
vim examples/personal_goals.md

# Import (re-importing is idempotent — updates existing records)
python cli.py import examples/personal_goals.md

# Log weekly progress
python cli.py log "LeetCode Practice" 60 --notes "Completed trees section"

# Check where you stand
python cli.py status --goal "LeetCode"

# Render timeline
python cli.py visualize --open
```

### Couple workflow

```bash
# Import each person's file separately
python cli.py import examples/personal_goals.md
python cli.py import examples/partner_goals.md

# Merge for shared view
python cli.py merge "Shreedhar Personal Goals" "Partner Goals" --name "Family Goals 2025"

# Visualise combined
python cli.py visualize --timeline "Family Goals 2025" --open

# Mark a milestone
python cli.py achieve "Down Payment Goal Hit" --timeline "Family Goals 2025"
```

### Adjust a goal without losing history

Edit the markdown file and re-import. The `current_value` and all formula params update, but the `goal_progress` log is preserved (append-only).

---

## Design Decisions

- **Markdown as source of truth**: human-readable, versionable with git, no app lock-in.
- **SQLite for structural integrity**: foreign keys, typed schema, efficient queries.
- **Append-only progress log**: progress history is never deleted — you always see how far you've come.
- **Self-contained HTML output**: the visualisation works offline and can be shared as a single file.
- **Formula engine is pure Python**: no external math libs needed for the core calculations; numpy available for extensions.
