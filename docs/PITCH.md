# RootSignal pitch

## Opening

Closing a complaint updates a record. If water pressure drops again next week, the next officer may see a new ticket without seeing the earlier repair. RootSignal helps municipal teams connect those reports, inspect the evidence and prioritize follow-up.

## What to show

- A complaint list and one real synthetic ticket with its status history.
- A cluster with member complaints, keywords, weekly activity and a priority score. If a saved root-cause hypothesis is available, show its linked evidence and explain how an officer can confirm or reject it.
- A candidate repeat linked to an earlier resolution, plus the closure-quality breakdown by department or ward.
- A weekly spike with its observed count and baseline, if one is present, and a live similarity check with the result shown as returned.

## How it works

React and TypeScript provide the role-based portal. FastAPI serves the UI and API. The database stores complaint records, history, analysis outputs and officer actions. The local setup uses SQLite, and the container setup is configured for PostgreSQL.

Analysis uses locally computed text vectors to group complaints and search for similar reports. The repeat detector checks for plausible earlier resolutions, and the alert rule compares weekly cluster volume with a recent baseline. The base workflow can run with deterministic text hashing. Cached MiniLM weights enable local semantic embeddings. Optional Gemini summaries use eligible synthetic excerpts and are shown as hypotheses for officer review.

## Evidence and limits

The seed contains **400 synthetic complaints**, with **four hidden cause labels** and **80 noise reports** in the evaluation fixtures. The app groups complaints from the observed data. The hidden labels are for evaluation.

An early hash-mode run reported **0.975 cluster purity**, with preliminary repeat precision of **0.267** and recall of **0.500**. Repeat calibration is ongoing. These figures describe a synthetic evaluation and should stay in presenter notes until replaced or confirmed for the final build. If asked about the early repeat result, say that it surfaced candidates but had enough false matches to require officer review.

Purity describes the label composition of the evaluated clusters. It does not establish that a proposed cause is correct. Closure quality depends on detected repeat links. A rising weekly count gives officers a reason to investigate, and a verified prevention impact would require follow-up data after an intervention.

## Close and pilot proposal

“Start with one municipal team and its existing complaint feed. Give officers evidence they can review in the same workflow as the ticket. Track how often they confirm suggested repeat links, how long it takes to identify a recurring issue, and whether complaints return after a documented intervention.”

A future integration can use the API or CSV workflow. Live portal integration, regional-language validation and measured field impact remain pilot work. The hackathon demo runs locally. No hosted deployment is currently verified.
