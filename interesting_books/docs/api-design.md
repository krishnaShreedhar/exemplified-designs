# API Design

## Overview

RESTful HTTP API built with **FastAPI**. All endpoints are versioned under `/v1`. Authentication uses short-lived JWT access tokens + refresh tokens. Anonymous users get a session token that can be upgraded to a full account.

Base URL: `https://api.interestingbooks.app/v1`

---

## Authentication

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/auth/register` | Create a pseudonymous account |
| `POST` | `/auth/login` | Exchange credentials for tokens |
| `POST` | `/auth/refresh` | Refresh an expired access token |
| `POST` | `/auth/logout` | Revoke refresh token |
| `POST` | `/auth/session` | Create anonymous session token |

**Token format:** Bearer JWT, 15-minute TTL for access token, 30-day TTL for refresh.

---

## Core Feature — Book Recommendation from Image

### `POST /scans`

Upload an image of books on a shelf and receive ranked recommendations.

**Request**
```
Content-Type: multipart/form-data

file: <image binary>  (JPEG/PNG, max 10 MB)
```

**Response `202 Accepted`**
```json
{
  "scan_id": "uuid",
  "status": "pending",
  "poll_url": "/v1/scans/uuid"
}
```

Processing is async. Client polls or uses WebSocket for status.

---

### `GET /scans/{scan_id}`

Poll scan status and retrieve results when complete.

**Response `200 OK` (completed)**
```json
{
  "scan_id": "uuid",
  "status": "completed",
  "submitted_at": "ISO8601",
  "completed_at": "ISO8601",
  "results": [
    {
      "rank": 1,
      "book": { "id": "uuid", "title": "...", "author": "...", "genre": [...] },
      "metadata": { "goodreads_rating": 4.2, "num_ratings": 84000 },
      "recommendation_score": 0.927,
      "reason": "Matches your preference for dense non-fiction with >4.0 rating"
    }
  ]
}
```

---

### `GET /scans/{scan_id}/stream`

WebSocket endpoint. Streams scan progress events to the client in real time.

**Events**
| Event | Payload |
|---|---|
| `scan.processing` | `{ stage: "ocr" \| "enrichment" \| "ranking" }` |
| `scan.completed` | Full results payload |
| `scan.failed` | `{ error: "..." }` |

---

## Books

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/books` | List/search books with filters |
| `GET` | `/books/{id}` | Get full book detail |
| `POST` | `/books` | Add a book manually (admin) |
| `PATCH` | `/books/{id}` | Update book fields (admin) |
| `DELETE` | `/books/{id}` | Soft-delete a book (admin) |

### `GET /books` — Query Parameters

| Parameter | Type | Description |
|---|---|---|
| `q` | `string` | Full-text search on title/author |
| `genre` | `string[]` | Filter by genre tags |
| `min_rating` | `float` | Minimum Goodreads/Amazon rating |
| `source` | `string` | Rating source (`goodreads`, `amazon`) |
| `page` | `int` | Pagination page (default: 1) |
| `limit` | `int` | Results per page (max: 50, default: 20) |
| `sort` | `string` | `rating`, `num_ratings`, `title`, `year` |

---

## User Preferences

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/users/me/preferences` | Fetch current preference profile |
| `PUT` | `/users/me/preferences` | Fully replace preference profile |
| `PATCH` | `/users/me/preferences` | Partially update preferences |

### Preference Payload

```json
{
  "preferred_genres": ["non-fiction", "science"],
  "disliked_genres": ["romance"],
  "preferred_authors": ["Richard Feynman"],
  "min_rating": 3.8,
  "min_num_ratings": 500,
  "preferred_length": "medium",
  "preferred_vibes": ["dense", "inspiring"]
}
```

---

## Reading List

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/users/me/reading-list` | List all books in user's list |
| `POST` | `/users/me/reading-list` | Add a book to the list |
| `PATCH` | `/users/me/reading-list/{book_id}` | Update status or personal rating |
| `DELETE` | `/users/me/reading-list/{book_id}` | Remove from list |

### `POST /users/me/reading-list` Body

```json
{
  "book_id": "uuid",
  "status": "want_to_read"
}
```

---

## Agent Conversation (Preference Building)

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/conversations` | Start a new preference-building session |
| `POST` | `/conversations/{id}/messages` | Send a message to the agent |
| `GET` | `/conversations/{id}` | Retrieve conversation history |

The agent extracts structured preferences from natural conversation and patches `user_preferences` automatically.

---

## Health & Operations

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Liveness check |
| `GET` | `/health/ready` | Readiness check (DB + Redis reachable) |
| `GET` | `/metrics` | Prometheus metrics scrape endpoint |

---

## Error Format

All errors follow RFC 7807 Problem Details.

```json
{
  "type": "https://api.interestingbooks.app/errors/not-found",
  "title": "Book Not Found",
  "status": 404,
  "detail": "No book with id 'abc' exists.",
  "instance": "/v1/books/abc"
}
```

---

## Rate Limiting

| Tier | Limit |
|---|---|
| Anonymous session | 10 scans/day, 100 req/min |
| Authenticated free | 50 scans/day, 300 req/min |
| Authenticated pro | 500 scans/day, 1000 req/min |

Headers: `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`
