# Medicine Search Feature

## Overview
The medicine search feature allows you to search across multiple medicine lists to find specific medicines with their discounts from different shops.

## Features

### 1. Multi-file Upload
- Upload multiple medicine list files at once (HTML, TXT, PDF)
- Files are stored in sessions and can be accumulated (upload more files without losing previous ones)

### 2. Improved Search Algorithm
- **Fixed issue**: Prevents partial matches like "500" from matching "650"
- Smart matching that considers medicine names as complete phrases
- Supports both exact and partial matches

### 3. Shop/Company Name Extraction
- Automatically extracts company/shop names from:
  - HTML title tags
  - Headers in text files
  - First pages of PDF files
- Shows which shop carries each medicine in search results

### 4. Multi-format Support
- HTML files (from .htm/.html)
- Text files (from .txt/.text)
- PDF files (from .pdf)

### 5. Batch Search
- Search for multiple medicines at once by separating with commas
- Results show all matches grouped by search term

## How to Use

### Web Interface (Recommended)
1. Start the application: `python3 app.py`
2. Go to `http://localhost:5001/search`
3. Upload medicine list files using the upload button
4. Enter medicine names (comma separated) to search
5. View results with shop names and discount rates

### Manual Testing
You can place your medicine list files in the `medicine_lists` folder and then test the search functionality.

## Technical Details

The search functionality is implemented in:
- `search_medicines.py`: Core search algorithm
- `app.py`: Flask routes and file handling
- `templates/search.html`: Frontend interface

The search algorithm includes:
- Format-specific parsing for HTML, TXT, and PDF files
- Company/shop name extraction from file headers
- Improved word-based matching to prevent incorrect number matches
- Session-based file storage that appends (doesn't replace) files 

## Other Features & Documentation

The app also includes these pages:

| Page | URL | Purpose |
|------|-----|---------|
| Home | `/` | Upload/process medicine lists |
| Make HTML | `/make_html` | Generate HTML offer lists from processed data |
| **Deduplicate** | `/deduplicate` | Remove duplicate list entries, keeping the highest discount |
| Search | `/search` | Search medicines across uploaded lists |
| Compare (Diff) | `/diff` | Compare two lists (added / deleted / changed) |

Full documentation for the deduplication feature is available here:

- **📄 [DEDUPLICATION.md](DEDUPLICATION.md)** — consolidated guide (overview, usage, fuzzy matching, exports, troubleshooting)

## Independent online HTML sharing from Make HTML

Make HTML can publish each generated Old, New, or Fresh HTML file through a small, independent Vercel sharing service. The service is deployed from this repository's `share_service/` directory as a **separate Vercel project** with its own Vercel URL and a dedicated Upstash database. It does not use or modify Med List Online.

### Vercel project setup

Create a second Vercel project connected to this same GitHub repository:

- Project name: choose a name such as `med-list-share`.
- Root Directory: `share_service`.
- Framework Preset: Other.
- Build Command: leave the default/empty (the project uses Vercel Node.js functions).
- The resulting project gets its own `*.vercel.app` URL.

### Environment variables on the sharing-service Vercel project

- `MED_LIST_SHARE_REDIS_REST_URL` — REST URL from the new Upstash database.
- `MED_LIST_SHARE_REDIS_REST_TOKEN` — REST token from the new Upstash database.
- `MED_LIST_SHARE_SECRET` — a random secret of at least 32 characters.
- `MED_LIST_SHARE_PUBLIC_ORIGIN` — optional public origin for the new Vercel project; otherwise the deployment URL is used.

### Environment variables on the main Med List Vercel project

- `MED_LIST_SHARE_SECRET` — exactly the same secret configured on the sharing service.
- `MED_LIST_SHARE_API_URL` — the sharing project's API endpoint, for example `https://YOUR-SHARE-PROJECT.vercel.app/api/publish`.

The secret is used only by Flask and the sharing API; it is never sent to browser JavaScript. The new Upstash database stores each HTML file as one expiring record for 48 hours. The public route reads that record and serves the HTML in an isolated browser context.

**Existing Med List Online code, project, and database credentials are not used or changed by this feature.**
