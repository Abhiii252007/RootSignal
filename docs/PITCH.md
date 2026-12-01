# RootSignal pitch

## Opening

Closing a complaint updates a record. If water pressure drops again next week, the next officer may see a new ticket without seeing the earlier repair. RootSignal helps municipal teams connect those reports, inspect the evidence and prioritize follow-up.

[Open the live RootSignal demo](https://rootsignal-c09p.onrender.com).

All data in this project is synthetic and for demonstration only.

## What to show

- A complaint list and one real synthetic ticket with its status history.
- A cluster with member complaints, keywords, weekly activity and a priority score. If a saved root-cause hypothesis is available, show its linked evidence and explain how an officer can confirm or reject it.
- A candidate repeat linked to an earlier resolution, plus the closure-quality breakdown by department or ward.
- A weekly spike with its observed count and baseline, if one is present, and a live similarity check with the result shown as returned.

## How it works

React and TypeScript provide the role-based portal. FastAPI serves the UI and API. The database stores complaint records, history, analysis outputs and officer actions. The local setup uses SQLite. The hosted demo runs on Render with Supabase PostgreSQL.

Analysis uses locally computed text vectors to group complaints and search for similar reports. The repeat detector checks for plausible earlier resolutions, and the alert rule compares weekly cluster volume with a recent baseline. The hosted workflow uses deterministic hash embeddings. A local installation can also use cached MiniLM weights. Gemini summaries use eligible synthetic excerpts and are shown as hypotheses for officer review.

## Evidence and limits

The seed contains **400 synthetic complaints**, with **four hidden cause labels** and **80 noise reports** in the evaluation fixtures. The app groups complaints from the observed data. The hidden labels are for evaluation.

Latest run of `& .\.venv\Scripts\python.exe .\ml\evaluate.py`

| Measure | Result |
|---|---|
| Cluster purity | 0.900 |
| Adjusted Rand index | 0.683 |
| Normalized mutual information | 0.764 |
| Repeat precision (all) | 1.000 |
| Repeat recall (all) | 0.863 |
| Repeat F1 (all) | 0.926 |
| Embedding mode | hash (fallback, MiniLM not installed) |

Measured on synthetic data with thresholds tuned on the same fixtures, so these are not real-world accuracy figures. Repeat flags are candidates for officer review.

Purity describes the label composition of the evaluated clusters. It does not establish that a proposed cause is correct. Closure quality depends on detected repeat links. A rising weekly count gives officers a reason to investigate, and a verified prevention impact would require follow-up data after an intervention.

## Close and pilot proposal

“Start with one municipal team and its existing complaint feed. Give officers evidence they can review in the same workflow as the ticket. Track how often they confirm suggested repeat links, how long it takes to identify a recurring issue, and whether complaints return after a documented intervention.”

A future integration can use the API or CSV workflow. Live portal integration, regional-language validation and measured field impact remain pilot work.
