# RootSignal ML

Run these PowerShell commands from the RootSignal directory after installing the dependencies in [requirements-ml.txt](../../../requirements-ml.txt) or exposing the existing local dependency folders.

```powershell
$env:PYTHONPATH = '.deps;.model-deps'
$env:ROOTSIGNAL_EMBEDDING_MODEL = '.model-deps/minilm'
$env:ROOTSIGNAL_EMBEDDING_MODE = 'minilm'
python ml/evaluate.py --sweep
$env:ROOTSIGNAL_EMBEDDING_MODE = 'hash'
python ml/evaluate.py --sweep
```

| Setting | Behavior |
| --- | --- |
| `ROOTSIGNAL_EMBEDDING_MODE` | `auto` by default. Try the local SentenceTransformer and log a labelled hash fallback if loading fails. `minilm` makes missing weights or dependencies fail explicitly. `hash` selects the lexical fallback directly. |
| `ROOTSIGNAL_EMBEDDING_MODEL` | Local SentenceTransformer snapshot directory or pre-cached Hub model ID. Default is `sentence-transformers/all-MiniLM-L6-v2`. Use the downloaded `.model-deps/minilm` directory or an absolute path at startup. Runtime model loading is offline. |
| `ROOTSIGNAL_EMBEDDING_REVISION` | Revision for a pre-cached model ID. Default `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. For a snapshot directory, the version is derived from its model, tokenizer and configuration files. Restart workers after replacing weights. |
| `ROOTSIGNAL_REPEAT_THRESHOLD` | Score cutoff for the same user, including a user reporting in a different ward. |
| `ROOTSIGNAL_WARD_REPEAT_THRESHOLD` | Separate and stricter score cutoff for reports by different users in the same ward. |
| `ROOTSIGNAL_REPEAT_WINDOW_DAYS` | 14 days lookback from the new report to the resolved transition. The closure must predate the new report. |
| `ROOTSIGNAL_MATCH_THRESHOLD` | Cosine minimum for matching. Defaults to 0.48 with MiniLM and 0.30 with hash. |
| `ROOTSIGNAL_MAX_CLUSTERS_PER_DEPARTMENT` | Maximum KMeans candidates per department. Defaults to 8. |

The cache stores unit vectors by model version and digest of normalized text. Normalization preserves combining marks and both English and Hindi text. The fallback uses hashed word and character features and must be identified as lexical when presenting its metrics. An English-focused MiniLM model and the lexical fallback both need validation on representative multilingual complaints.

KMeans runs per department. Cluster count selection uses silhouette with minimum support and a penalty for extra clusters. Member overlap reconciles old and new groups one-to-one. A sufficiently similar centroid helps when some members overlap in the same embedding space. A split can retain one previous ID. Historical IDs, feedback, and alert decisions remain in the database. The matcher narrows to the supplied ward and department when present, checks the nearest live cluster against a floor, and ranks individual tickets by similarity. It recomputes the centroid if a live member set or active embedding model differs from the published fingerprint. The API is responsible for privacy-safe serialization.

The repeat detector considers earlier resolved transitions even after a ticket reopens. An eligible predecessor must be in the same department and have the same user or ward. Explicit numbered location cues can affect the similarity score alongside embeddings. Results are candidates for officer review. The evaluator reports repeat flag precision and recall separately from accuracy of the exact predecessor link. Threshold sweeps use the first five synthetic fixture weeks. The last three give a temporal check on those same fixtures. Clustering runs on the full synthetic set, which has one planted issue per department and distinct recurring templates. Purity alone can reward fragmented clusters, so the report also prints adjusted Rand index and normalized mutual information.

Alerts evaluate the last completed Monday-to-Sunday UTC week. A spike must include at least five reports and exceed 1.5 times the average of up to four earlier weeks, counting gaps as zero. Corrections can remove a current-week prediction that is still open. Acknowledged or dismissed alerts and earlier weeks remain as history.

## Recovering an interrupted run

The run row is committed before scheduling so the API can identify it and reject overlaps. A worker holds a database write lock while publishing the result. If the worker process dies, the database rolls back incomplete work and the committed run row can stay in `running`. Recovery is manual because model load and labeling time vary.

1. Confirm the run ID via `GET /api/intelligence/runs/{id}`. Stop all service workers that could still execute that run and wait for their database connections to close.
2. In the application database, mark that specific running row failed in a transaction. Bind the observed run ID and a naive UTC timestamp using the database client's parameter syntax. Confirm that exactly one row changed.

   ```sql
   UPDATE analysis_runs
   SET state = 'failed', finished_at = :finished_at,
       error = 'Analysis worker interrupted. Previous results are still available.'
   WHERE id = :run_id AND state = 'running';
   ```

3. Restart the application and start a fresh analysis through the admin API. The most recent committed cluster, feedback, and alert records are available while the replacement runs.
