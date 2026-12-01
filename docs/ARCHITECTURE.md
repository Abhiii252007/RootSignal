# RootSignal architecture

One municipal grievance application. A citizen files and tracks their complaints. An officer handles the municipal queue and reviews patterns. An administrator manages reference data, accounts, imports, and analysis. Data is synthetic for the demonstration.

Browser → React and TypeScript → same-origin FastAPI → SQLAlchemy → SQLite locally, PostgreSQL in production. Vite serves the UI during development and builds static files for production. The [hosted demo](https://rootsignal-c09p.onrender.com) runs on Render with Supabase PostgreSQL. FastAPI serves those files and the API in the deployed container. Alembic manages schema changes. The browser uses a short-lived signed HTTP-only cookie and each request checks current account state and role. Reject cross-origin mutations and require a same-origin custom header on browser writes. Citizens can see their own complaint details and only privacy-safe aggregates or generic metadata for similar tickets owned by other people.

Complaint submission → persist underlying record → authorized analysis run → normalized text and cached embeddings (hash on Render, optional MiniLM locally) → KMeans by department → repeat links, closure quality, weekly alerts, cluster ranking → cached Gemini hypothesis with complaint IDs. A visibly labelled keyword summary is available when Gemini is unavailable. The new-complaint check uses a similarity floor and preserves unrelated or unmatched cases. Complaint data and evaluation labels remain separate.

Analysis uses a single running job, creates results transactionally, preserves review decisions and acknowledged alerts when a stable cluster survives, and publishes a result after successful commit. Keep prior results readable when a run fails. Complaint records and status history remain the system of record. All user dashboards derive their displayed counts from records or the pipeline.

## Delivery priorities

1. Working accounts, role policies, complaint CRUD, seeded data, repeat logic, clustering, root-cause cards, dashboard, and check-a-complaint.
2. Alerts, review feedback, filters, comments, bulk actions, CSV, user and master data admin, audit, and ward heatmap.
3. Optional product-guide ideas are PDF, impact simulation, and external portal integration. Expose the analysis check to authorized app users. Assess public integration separately.

## Integration gates

- Phase 0 checks this document, the schema, and API contract together before implementation.
- Phase 1 boots against migrated data and exercises login and complaint CRUD.
- Phase 2 runs labelled evaluation and verifies the browser can log in and read a complaint from the API.
- Phase 3 exercises all required browser workflows. Phase 4 runs the full suite and verifies role boundaries and phone layout. Phase 5 requires a live deployment and its signed-out smoke checks.
