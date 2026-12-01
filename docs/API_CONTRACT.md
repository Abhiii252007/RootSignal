# RootSignal API contract

JSON except attachment download, CSV upload/export, and built assets. POST/PATCH/DELETE requests require the X-RootSignal-Request header set to 1, including login and registration. Authentication uses an HTTP-only cookie. Return errors as {"error":{"code":"invalid_input","message":"…","fields":{"field":"…"}}}, with fields optional. Use 401 for missing session, 403 for role denial, 404 for missing or non-owned resources, 409 for duplicate/conflicting requests, 422 for invalid input, 413 for oversized uploads, and 429 for rate limiting. No password hashes or session tokens appear in responses.

## Accounts and reference data

| Method and path | Access | JSON contract |
| --- | --- | --- |
| GET /health | Public | {"status":"ok"} after DB read. |
| POST /api/auth/register | Public | {email,name,password} → user. Always citizen. |
| POST /api/auth/login | Public | {email,password} → user and cookie. |
| POST /api/auth/logout | Signed in | Empty → 204 and cleared session. |
| GET /api/auth/me | Signed in | User {id,email,name,role,active}. |
| PATCH /api/auth/me | Signed in | {name} → user. |
| POST /api/auth/password | Signed in | {current_password,new_password} → 204, invalidate other sessions. |
| GET /api/reference | Signed in | {departments:[{id,name,active}],wards:[…],officers:[{id,name}]}; officer choices staff only. |
| GET/POST /api/admin/departments and /api/admin/wards | Admin | List → {items}; create {name} → item. |
| PATCH/DELETE /api/admin/departments/{id} and /api/admin/wards/{id} | Admin | {name?,active?} → item; DELETE → 204 and deactivate. |
| GET /api/admin/users | Admin | {items} safe user fields. |
| PATCH /api/admin/users/{id} | Admin | {role?,active?} → user. Preserve current and last active administrator. |
| GET /api/admin/audit | Admin | {items,total,page,page_size}; newest first. |

## Complaints

| Method and path | Access | JSON contract |
| --- | --- | --- |
| GET /api/complaints | Signed in, own records only for citizen | Filters q,status,ward_id,department_id,cluster_id,repeat_only,date_from,date_to; sort newest, oldest, or status; page and page_size. Returns {items,total,page,page_size}. |
| POST /api/complaints | Signed in | {text,department_id,ward_id} → complaint with 201. Attachment is optional and uploaded separately. |
| GET /api/complaints/{id} | Signed in, own or staff | Complaint plus comments and status_history. |
| PATCH /api/complaints/{id} | Own citizen while open; staff | {text?,department_id?,ward_id?,status?,assignee_id?}; status and assignment staff only. Returns complaint. |
| DELETE /api/complaints/{id} | Staff | Soft-deletes record, 204. |
| POST /api/complaints/{id}/comments | Own or staff | {text} → comment. |
| POST/GET /api/complaints/{id}/attachment | Own or staff, citizen upload while open | Multipart file → complaint; GET → attachment download. |
| POST /api/complaints/bulk | Staff | {ids,status?,assignee_id?} → {updated}. Atomic for requested IDs. |
| POST /api/complaints/import | Admin | Multipart file → {imported,errors:[{row,message}]}. Import valid rows independently. Header text,ward,department,email with optional date,status,resolved_date. |
| GET /api/complaints/export | Staff | CSV filtered by list filter rules and protected against spreadsheet formula interpretation. |

Complaint fields include id, citizen_id, department_id, ward_id, assignee_id, text, status, created_at, updated_at, resolved_at, cluster_id, repeat_of_id, and attachment_name. Detail adds comments {id,author_id,text,created_at} and status_history {id,actor_id,actor_name,previous_status,status,created_at}.

## Intelligence

Staff endpoints below include officer and admin. No citizen receives another person's raw complaint text, identifier, or link from the matcher.

| Method and path | Access | JSON contract |
| --- | --- | --- |
| GET /api/intelligence/overview | Staff | {total_complaints,cluster_count,repeat_count,repeat_rate,closure_quality,weekly:[{week,count}]}. Rates use 0–1 or null for an empty denominator. |
| GET /api/intelligence/clusters | Staff | {items:[cluster]}. |
| GET /api/intelligence/clusters/{id} | Staff | Cluster plus members, weekly, feedback. |
| POST /api/intelligence/clusters/{id}/feedback | Staff | {decision:confirm or reject,note?} → saved feedback. |
| GET /api/intelligence/repeats | Staff | {items,quality:[{kind,id,name,resolved,ineffective,score}]}; repeated complaint items have repeat_of_id. |
| GET /api/intelligence/alerts | Staff | {items:[{id,cluster_id,title,week,current_count,baseline_count,state,recommended_action,action_source}]}. Action source is hypothesis or review. |
| PATCH /api/intelligence/alerts/{id} | Staff | {state:acknowledged or dismissed} → updated alert. |
| GET /api/intelligence/heatmap | Staff | {wards:[{id,name}],weeks:[date],cells:[{ward_id,week,count}]}. |
| POST /api/intelligence/check | Signed in | {text,ward_id?,department_id?} → {cluster:cluster or null,similar_count,tickets:[{id?,text?,status,ward_id}]}. An unambiguous Ward N name in text can supply an omitted ward filter. Citizen results omit other users’ evidence IDs and private details. |
| POST /api/intelligence/runs | Admin | Empty → 202 {id,state}. |
| GET /api/intelligence/runs/{id} | Admin | {id,state,created_at,finished_at,error}. |

Cluster fields: id, title, department_id, size, wards:[{id,name,count}], trend, repeat_rate, priority_score, keywords, and analysis. Analysis is null or {problem,likely_root_cause,evidence:[{id,reason}],confidence,recommended_action,priority,created_at}. A null analysis explicitly means auto-summary unavailable. Detected repeats are candidates for review. Closure quality divides distinct resolved tickets matched by a repeat by eligible resolved tickets and subtracts from one. One resolved ticket contributes at most once.
