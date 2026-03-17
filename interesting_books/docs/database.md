# Database Design

## Overview

PostgreSQL is the primary relational store. Redis is used for caching and session state. All tables follow a soft-delete pattern (`deleted_at`) and carry audit columns (`created_at`, `updated_at`).

---

## Entity Relationship Summary

```
users ──< user_preferences
users ──< reading_list
books ──< reading_list
books ──< book_metadata
books ──< book_reviews
image_scans ──< scan_results ──< books
```

---

## Tables

### `books`

Core catalog — one row per unique book (deduplicated by ISBN).

| Column | Type | Notes |
|---|---|---|
| `id` | `UUID` PK | |
| `isbn` | `VARCHAR(13)` UNIQUE | ISBN-13 preferred |
| `title` | `TEXT` NOT NULL | |
| `author` | `TEXT` NOT NULL | |
| `genre` | `TEXT[]` | Array of genres |
| `published_year` | `INT` | |
| `cover_image_url` | `TEXT` | |
| `one_line_summary` | `TEXT` | LLM-generated |
| `one_line_praise` | `TEXT` | LLM-generated |
| `reviewed_by_authors` | `TEXT[]` | Notable endorsers |
| `created_at` | `TIMESTAMPTZ` | |
| `updated_at` | `TIMESTAMPTZ` | |
| `deleted_at` | `TIMESTAMPTZ` | Soft delete |

---

### `book_metadata`

Aggregated ratings from external sources — updated periodically by the data pipeline.

| Column | Type | Notes |
|---|---|---|
| `id` | `UUID` PK | |
| `book_id` | `UUID` FK → `books.id` | |
| `source` | `ENUM('goodreads','amazon','openlibrary')` | |
| `rating` | `NUMERIC(3,2)` | 0.00 – 5.00 |
| `num_ratings` | `INT` | |
| `num_reviews` | `INT` | |
| `fetched_at` | `TIMESTAMPTZ` | Last sync time |

**Index:** `(book_id, source)` UNIQUE

---

### `users`

Minimal user record — privacy-first, no PII required.

| Column | Type | Notes |
|---|---|---|
| `id` | `UUID` PK | |
| `handle` | `VARCHAR(64)` UNIQUE | Pseudonymous username |
| `email_hash` | `TEXT` | SHA-256, optional |
| `created_at` | `TIMESTAMPTZ` | |
| `deleted_at` | `TIMESTAMPTZ` | |

---

### `user_preferences`

Stores the collaborative preference profile built via conversations with the AI agent.

| Column | Type | Notes |
|---|---|---|
| `id` | `UUID` PK | |
| `user_id` | `UUID` FK → `users.id` | |
| `preferred_genres` | `TEXT[]` | |
| `disliked_genres` | `TEXT[]` | |
| `preferred_authors` | `TEXT[]` | |
| `min_rating` | `NUMERIC(3,2)` | Floor rating threshold |
| `min_num_ratings` | `INT` | Minimum social proof |
| `preferred_length` | `ENUM('short','medium','long','any')` | Page count bucket |
| `preferred_vibes` | `TEXT[]` | Free-form tags (e.g. 'cozy', 'dense', 'inspiring') |
| `raw_preference_notes` | `TEXT` | Free-text captured from conversation |
| `version` | `INT` | Incremented on each update |
| `updated_at` | `TIMESTAMPTZ` | |

**Index:** `(user_id)` UNIQUE

---

### `reading_list`

Tracks a user's personal book list with status lifecycle.

| Column | Type | Notes |
|---|---|---|
| `id` | `UUID` PK | |
| `user_id` | `UUID` FK → `users.id` | |
| `book_id` | `UUID` FK → `books.id` | |
| `status` | `ENUM('want_to_read','reading','completed','dropped')` | |
| `personal_rating` | `NUMERIC(3,2)` | User's own rating |
| `personal_notes` | `TEXT` | |
| `added_at` | `TIMESTAMPTZ` | |
| `updated_at` | `TIMESTAMPTZ` | |

**Index:** `(user_id, book_id)` UNIQUE

---

### `image_scans`

Record of each image upload session.

| Column | Type | Notes |
|---|---|---|
| `id` | `UUID` PK | |
| `user_id` | `UUID` FK → `users.id` | nullable for anonymous |
| `s3_key` | `TEXT` | Raw image in object storage |
| `status` | `ENUM('pending','processing','completed','failed')` | |
| `submitted_at` | `TIMESTAMPTZ` | |
| `completed_at` | `TIMESTAMPTZ` | |
| `error_message` | `TEXT` | |

---

### `scan_results`

Books detected from a scan and their recommendation scores.

| Column | Type | Notes |
|---|---|---|
| `id` | `UUID` PK | |
| `scan_id` | `UUID` FK → `image_scans.id` | |
| `book_id` | `UUID` FK → `books.id` | nullable if unresolved |
| `raw_ocr_title` | `TEXT` | Raw text from OCR |
| `raw_ocr_author` | `TEXT` | |
| `confidence_score` | `NUMERIC(4,3)` | OCR match confidence |
| `recommendation_score` | `NUMERIC(4,3)` | Final ranking score |
| `recommendation_rank` | `INT` | Rank within the scan |

**Index:** `(scan_id, recommendation_rank)`

---

## Caching Strategy (Redis)

| Key Pattern | TTL | Contents |
|---|---|---|
| `book:{id}` | 1 hour | Full book + metadata JSON |
| `user_prefs:{user_id}` | 15 min | Serialized preference profile |
| `scan_status:{scan_id}` | 10 min | Scan pipeline status |
| `top_books:{genre}` | 6 hours | Pre-ranked book list by genre |

---

## Migration Strategy

- All schema migrations managed via **Alembic** (Python) or **Flyway** (JVM option)
- Each migration is a numbered, forward-only script
- No destructive DDL in migrations without a corresponding rollback script
- CI gate runs migration dry-run against a test DB on every PR
