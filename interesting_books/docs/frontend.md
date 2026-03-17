# Frontend — Web & Mobile App

## Overview

A lightweight, mobile-first web app built with **Next.js** (React). No separate native app — the PWA handles mobile usage via the browser. The UI has three primary flows: scan a shelf, browse the results, and manage preferences via conversation.

---

## Technology Stack

| Layer | Choice | Notes |
|---|---|---|
| Framework | Next.js 14 (App Router) | SSR for book detail pages |
| Styling | Tailwind CSS | Utility-first, responsive |
| State | Zustand | Lightweight global store |
| API client | TanStack Query | Async data fetching + caching |
| WebSocket | native `WebSocket` API | Scan progress streaming |
| PWA | `next-pwa` | Installable on mobile |
| Auth | JWT stored in httpOnly cookie | No localStorage for tokens |
| Image upload | Browser `File` API + fetch | Chunked upload to `/scans` |

---

## Pages & Routes

| Route | Page | Description |
|---|---|---|
| `/` | Home | Landing page with scan CTA |
| `/scan` | Scan | Camera/file upload + live progress |
| `/scan/[id]` | Results | Ranked recommendations from a scan |
| `/books` | Browse | Search and filter full book catalog |
| `/books/[id]` | Book Detail | Full metadata, ratings, description |
| `/list` | Reading List | User's personal list with status tabs |
| `/preferences` | Preferences | View + edit structured preferences |
| `/chat` | Agent Chat | Conversation to build/refine preferences |
| `/login` | Login | Auth / anonymous session start |
| `/settings` | Settings | Account, privacy controls |

---

## Core UI Flows

### Flow 1 — Scan a Shelf

```
[Home]
  └─→ Tap "Scan Books"
        └─→ [/scan] Camera opens (or file picker on desktop)
              └─→ Image captured → POST /v1/scans
                    └─→ WebSocket open on scan_id
                          ├─→ Progress bar: OCR → Enrichment → Ranking
                          └─→ [/scan/{id}] Results rendered
```

### Flow 2 — Results Page

```
[/scan/{id}]
  ├── Top pick card (large, prominent)
  ├── Ranked list (rank 2–5)
  │     ├── Book cover (if available)
  │     ├── Title, Author, Genre tags
  │     ├── Rating badge (Goodreads ★)
  │     ├── Recommendation score bar
  │     └── Reason snippet
  └── "Add to Reading List" button on each result
```

### Flow 3 — Preference Chat

```
[/chat]
  ├── Chat bubble UI (WhatsApp-style)
  ├── Agent opens with a warm question
  ├── User types → POST /v1/conversations/{id}/messages
  ├── Agent responds → preferences silently updated in background
  └── "View my preferences" link → [/preferences]
```

---

## Component Structure

```
src/
├── app/                    # Next.js App Router pages
│   ├── layout.tsx
│   ├── page.tsx            # Home
│   ├── scan/
│   │   ├── page.tsx        # Upload flow
│   │   └── [id]/page.tsx   # Results
│   ├── books/
│   │   ├── page.tsx
│   │   └── [id]/page.tsx
│   ├── list/page.tsx
│   ├── chat/page.tsx
│   └── preferences/page.tsx
├── components/
│   ├── ScanUploader/
│   ├── ScanProgress/       # WebSocket-connected progress bar
│   ├── BookCard/           # Reusable book display unit
│   ├── RecommendationCard/ # Scan result with score + reason
│   ├── ChatBubble/
│   ├── PreferenceEditor/
│   └── ReadingListItem/
├── hooks/
│   ├── useScan.ts          # Upload + poll/stream logic
│   ├── useConversation.ts
│   └── useReadingList.ts
├── lib/
│   ├── api.ts              # Typed API client
│   └── auth.ts             # Token management
└── store/
    └── userStore.ts        # Zustand: auth + preferences
```

---

## Mobile Considerations

| Concern | Approach |
|---|---|
| Camera access | `<input type="file" accept="image/*" capture="environment">` |
| Offline support | PWA service worker caches book catalog for browsing |
| Touch targets | Minimum 44×44px tap targets; bottom navigation bar |
| Performance | Images lazy-loaded; book catalog virtualized with `@tanstack/virtual` |
| Install prompt | PWA install banner shown after 2 scan sessions |

---

## Responsive Breakpoints

| Breakpoint | Layout |
|---|---|
| `< 640px` (mobile) | Single column, full-width cards, bottom nav |
| `640–1024px` (tablet) | 2-column grid for book catalog |
| `> 1024px` (desktop) | 3-column grid, sidebar navigation |

---

## Privacy & Anonymity in the UI

- App works fully without creating an account (anonymous session)
- No tracking pixels, no third-party analytics scripts
- Scan images are deleted from S3 after processing completes (24h max)
- A visible "Delete my data" button is present in Settings
- Preference data can be exported as JSON from Settings
