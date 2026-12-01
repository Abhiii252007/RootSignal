# RootSignal database contract

Integer identity primary keys except where stated. Timestamps are UTC, normalized at serialization, and grouped into ISO weeks for this synthetic pilot. Use foreign keys and SQLite foreign-key enforcement. Mutations and their audit history share a transaction. Use stable URL-safe labels for roles and statuses.

| Table | Columns and invariants |
| --- | --- |
| users | id, email unique normalized, name, password_hash, role (citizen, officer, admin), active, auth_epoch default 0, created_at. |
| departments | id, name unique, active; deactivate when referenced. |
| wards | id, name unique, active; deactivate when referenced. |
| complaints | id, citizen_id FK users, department_id FK, ward_id FK, assignee_id nullable FK users, text, status (open, in_progress, resolved, reopened), created_at, updated_at, resolved_at nullable, deleted_at nullable, cluster_id nullable FK clusters, repeat_of_id nullable FK complaints, attachment_name/content_type/data nullable. Index status, ward, department, created_at, cluster, citizen, repeat, and deletion state. Restrict attachments to validated small files. |
| complaint_comments | id, complaint_id FK, author_id FK, text, created_at. |
| complaint_status_history | id, complaint_id FK, actor_id FK, previous_status nullable, status, created_at. Retain resolved transitions after reopening. |
| clusters | id, stable_key unique, department_id FK, title, fingerprint, centroid JSON, keywords JSON, active, updated_at. Retain inactive rows for historical references. |
| cluster_analysis | id, cluster_id FK, fingerprint, problem, likely_root_cause, evidence JSON, confidence, recommended_action, priority, created_at; unique cluster/fingerprint for successful cache. |
| cluster_feedback | id, cluster_id FK, analysis_id nullable FK, officer_id FK, decision, note, created_at. |
| alerts | id, cluster_id FK, week, current_count, baseline_count, state (open, acknowledged, dismissed), actor_id nullable FK, created_at, updated_at; unique cluster/week. |
| audit_log | id, actor_id nullable FK, action, entity_type, entity_id nullable, detail JSON with minimal metadata, created_at. |
| embedding_cache | cache_key text primary key includes model/version and normalized-text digest, vector JSON, created_at. |
| analysis_runs | id, actor_id nullable FK, state (running, succeeded, failed), created_at, finished_at, error nullable. Enforce at most one active run using a unique conditional index. |

Hidden evaluation labels belong in the seed/evaluation workflow and do not feed production features. Use reproducible unique fixture identities so reseeding never resets credentials or changes tickets edited by users. Create synthetic citizen, officer, and admin identities via the documented local command. Keep public protected-role credentials private.
