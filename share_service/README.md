# Med List Share Service

This directory is deployed as a **separate Vercel project** from the same GitHub repository. It provides a separate Vercel-generated URL for published HTML and uses a dedicated Upstash database.

## Vercel setup

Create a new Vercel project connected to `jashanlal25/Advaned_med_list_processor`:

- Project name: for example, `med-list-share`.
- Root Directory: `share_service`.
- Framework Preset: Other.
- Build Command: leave empty/default.
- Output Directory: leave empty/default.

Vercel will deploy the Node.js functions in `api/`. The `/s/:id` route is rewritten to the HTML viewer function.

## Environment variables

Configure these on the new sharing-service project (Preview and Production as needed):

- `MED_LIST_SHARE_REDIS_REST_URL`: REST URL from the new Upstash database.
- `MED_LIST_SHARE_REDIS_REST_TOKEN`: REST token from the new Upstash database.
- `MED_LIST_SHARE_SECRET`: a random secret of at least 32 characters.
- `MED_LIST_SHARE_PUBLIC_ORIGIN`: optional; the public origin of this Vercel project. If omitted, the deployment URL is used.

Configure the same `MED_LIST_SHARE_SECRET` on the main Med List project, plus:

- `MED_LIST_SHARE_API_URL`: `https://YOUR-SHARE-PROJECT.vercel.app/api/publish`

The publishing API accepts authenticated HTML POST requests up to 4 MiB. Each file is stored as one Redis value with a 48-hour expiry. The public viewer returns the HTML and an expired-link page after the Redis key expires.

The Upstash REST credentials and secret must never be exposed to browser JavaScript or committed to Git.
