# BriefReady

Next.js, React and TypeScript frontend for reviewing client requests, tracing evidence and comparing scope revisions.

## Run locally

Use Node.js 20.9 or later. From this folder run:

```sh
npm ci
npm run dev
```

Open http://localhost:3000. Run `npm run build` to verify the production build. To produce an offline HTML demo from the same components, run `npm run demo`.

## Demo

The header’s color picker switches between Ember Desk, Violet Orbit, and Golden Hour. The selected palette is saved locally and applies across the dashboard, workspace, and comparison views.

Paste a request into **Paste a client brief**, then select **Review brief** and name the project. On Dashboard, you can also select a status in the evidence map to open that category in the Northstar Studio sample. Select a source-linked requirement to highlight the client’s wording. Use **Scope compare** to see changes from the original request to the latest revision.

## FastAPI integration

The current implementation has seeded projects, a limited browser-local review, and browser storage under `briefready.frontend.v1`. Replace `reviewProvider.review(source)` in `lib/review.ts` with the agreed FastAPI call. The interface returns the original source and review items. Items that describe the same requirement should have stable IDs across revisions. For exact quote highlighting, pass the matching substring and, when available, its zero-based UTF-16 start offset. The UI verifies any provided offset against the source before using it. The async request form already displays pending and error states.
