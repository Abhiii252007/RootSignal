# RootSignal: Grievance Root-Cause Intelligence & Repeat-Complaint Prevention

> **Tagline:** *Stop closing tickets. Start fixing causes.*

A web app that reads thousands of citizen/customer complaints, discovers the **real root causes** behind them, detects **fake or ineffective closures** (repeat complaints), and **warns early** before a problem explodes.

---

## 1. Problem Statement

Organizations (municipal bodies, telecoms, banks, colleges) close tickets with "resolved", yet the same complaints return. Teams fix symptoms, not causes.

**Example:** 200 "no water supply" complaints in Ward 5 over 2 months. Each ticket is closed with "supply restored". Real cause: a faulty pump at Station 3. The complaints keep coming back.

**RootSignal should say:** *"These 200 complaints are ONE problem. Likely cause: pump failure at Station 3. Fix this, not 200 tickets."*

---

## 2. Goals

| Goal | Success looks like |
|---|---|
| Root-cause intelligence | Complaints grouped into clusters, each with an LLM-written likely cause and evidence |
| Repeat-complaint prevention | Complaints flagged when a similar one was "resolved" recently in the same area/user |
| Early warning | Alert when a cluster is growing abnormally fast |
| Actionable output | A recommended fix and priority per cluster |
| Demo-ready | Live demo: type a complaint, instantly see its linked root cause |

**Chosen domain (pick ONE and go deep):** Municipal grievances (water, roads, garbage, electricity). Easy for judges to understand.

---

## 3. Features

### 3.1 Core (MUST build)

1. **Data upload/load:** CSV upload, or load the built-in sample dataset.
2. **Preprocessing:** clean text, parse dates, standardize wards/departments.
3. **Embeddings + clustering:** group similar complaints automatically.
4. **Top recurring problems:** ranked list of the biggest clusters.
5. **Root-cause summary per cluster:** LLM reads sample complaints and outputs likely cause, evidence, and confidence.
6. **Repeat-complaint detector:** flags complaints that are similar to a previously "resolved" one (same user or same ward within N days).

### 3.2 Important (build if time allows)

7. **New complaint check (live demo feature):** user types a complaint → system returns similar count, linked cluster, root cause, expected fix.
8. **Prevention panel:** recommended action per cluster plus priority score.
9. **Early-warning alerts:** flag clusters whose weekly complaint count is rising sharply.
10. **Closure Quality Score:** % of "resolved" tickets that came back (per department or ward).

### 3.3 Bonus (only if everything above works)

11. **Heatmap by ward** (which areas suffer most).
12. **Impact simulator:** "Fixing these 3 root causes would prevent ~X complaints."
13. **Export report** as CSV/PDF for officials.
14. **REST API** endpoint (`/analyze`) to show integration with portals like CPGRAMS.

---

## 4. Users & Use Cases

| User | What they do |
|---|---|
| Department officer | Sees top recurring problems, gets recommended fixes |
| Senior official | Views closure quality, alerts, ward heatmap |
| Citizen (demo) | Submits a complaint, instantly sees it's a known issue with an expected fix |

**Real-world fit:** CPGRAMS, municipal apps, telecom/bank support desks, hostel/mess/fee complaints in colleges.

---

## 5. System Architecture

```
┌────────────────┐   ┌─────────────┐   ┌──────────────────┐
│ Complaints CSV │ → │ Clean text  │ → │ Embeddings       │
└────────────────┘   └─────────────┘   │ (MiniLM)         │
                                       └────────┬─────────┘
                                                ▼
                     ┌───────────────────────────────────────┐
                     │ Clustering (HDBSCAN / KMeans)         │
                     └────────┬──────────────────┬───────────┘
                              ▼                  ▼
                 ┌─────────────────────┐  ┌──────────────────────┐
                 │ LLM root-cause      │  │ Repeat detector      │
                 │ labeling per cluster│  │ (similarity + window)│
                 └──────────┬──────────┘  └──────────┬───────────┘
                            ▼                        ▼
                 ┌───────────────────────────────────────────┐
                 │ Prevention engine: alerts + recommendations│
                 └──────────────────────┬────────────────────┘
                                        ▼
                         ┌──────────────────────────┐
                         │ Streamlit dashboard + API│
                         └──────────────────────────┘
```

---

## 6. Tech Stack

| Layer | Tool | Why |
|---|---|---|
| Language | Python 3.10+ | Fastest for ML + UI |
| Data | `pandas`, `numpy` | Data handling |
| Embeddings | `sentence-transformers` (`all-MiniLM-L6-v2`) | Free, runs on laptop |
| Clustering | `scikit-learn` KMeans (safe) or `hdbscan` (smarter) | Groups complaints |
| LLM | Anthropic API (Claude) or any LLM API | Root-cause labeling |
| UI | `streamlit` | Dashboard in pure Python |
| Charts | `plotly` | Interactive charts |
| API (bonus) | `fastapi` + `uvicorn` | `/analyze` endpoint |

**Install:**
```bash
pip install pandas numpy sentence-transformers scikit-learn hdbscan streamlit plotly anthropic fastapi uvicorn
```

---

## 7. Data Design

### 7.1 Schema (`complaints.csv`)

| Column | Type | Example |
|---|---|---|
| `complaint_id` | int | 1042 |
| `text` | str | "No water since morning in Ward 5" |
| `date` | date | 2026-10-14 |
| `ward` | str | "Ward 5" |
| `department` | str | "Water" |
| `user_id` | str | "U231" |
| `status` | str | "Resolved" / "Open" |
| `resolved_date` | date | 2026-10-16 (empty if open) |

### 7.2 Synthetic data (recommended)

Generate ~300-500 complaints with **hidden root causes** so you can prove the system finds them:

| Hidden root cause | Ward | Symptoms in complaint text |
|---|---|---|
| Faulty pump at Station 3 | Ward 5 | no water, low pressure, supply stopped |
| Blocked drain on Main Rd | Ward 2 | waterlogging, bad smell, mosquitoes |
| Garbage truck route skipped | Ward 8 | garbage piling, stench, stray dogs |
| Transformer overload | Ward 3 | frequent power cuts, voltage drop |

Add noise: 20% random unrelated complaints. Add **repeat patterns**: same user re-complaining days after "Resolved".

**Prompt to generate data:**
```
Generate 400 realistic municipal complaints as CSV with columns:
complaint_id,text,date,ward,department,user_id,status,resolved_date.
Dates between 2026-08-01 and 2026-11-25. Hide 4 root causes:
(1) faulty pump at Station 3 affecting Ward 5, (2) blocked drain on Main Road Ward 2,
(3) skipped garbage route in Ward 8, (4) overloaded transformer in Ward 3.
Make wording varied (Hinglish allowed). 20% noise complaints.
Many complaints should be marked Resolved but the same user complains again within 3-10 days.
```

Public alternatives: CFPB Consumer Complaints (Kaggle), data.gov.in.

---

## 8. Project Structure

```
rootsignal/
├── app.py                  # Streamlit dashboard (main UI)
├── api.py                  # FastAPI endpoint (bonus)
├── requirements.txt
├── data/
│   └── complaints.csv
├── core/
│   ├── preprocess.py       # cleaning + parsing
│   ├── embed.py            # embeddings
│   ├── cluster.py          # clustering + top problems
│   ├── rootcause.py        # LLM labeling
│   ├── repeat.py           # repeat/fake-closure detection
│   └── prevention.py       # alerts + recommendations
├── notebooks/
│   └── explore.ipynb       # quick experiments
└── README.md
```

---

## 9. Implementation Guide (step by step)

### Step 1: Preprocess (`core/preprocess.py`)
```python
import pandas as pd, re

def load(path="data/complaints.csv"):
    df = pd.read_csv(path, parse_dates=["date", "resolved_date"])
    df["clean"] = df["text"].str.lower().apply(lambda t: re.sub(r"[^a-z0-9\s]", " ", t))
    return df
```

### Step 2: Embeddings (`core/embed.py`)
```python
from sentence_transformers import SentenceTransformer
_model = SentenceTransformer("all-MiniLM-L6-v2")

def embed(texts):
    return _model.encode(list(texts), normalize_embeddings=True, show_progress_bar=False)
```

### Step 3: Clustering (`core/cluster.py`)
```python
from sklearn.cluster import KMeans

def cluster(embeddings, k=8):
    return KMeans(n_clusters=k, n_init=10, random_state=42).fit_predict(embeddings)

def top_problems(df, n=5):
    return (df.groupby("cluster")
              .agg(count=("complaint_id", "count"),
                   wards=("ward", lambda s: s.value_counts().head(2).to_dict()),
                   first=("date", "min"), last=("date", "max"))
              .sort_values("count", ascending=False).head(n))
```
*Tip:* Start with KMeans (k=6-10). Switch to HDBSCAN later if time allows (it finds the number of clusters itself and marks noise).

### Step 4: Root-cause labeling (`core/rootcause.py`)
```python
import anthropic, json
client = anthropic.Anthropic()   # set ANTHROPIC_API_KEY env var

PROMPT = """You are a municipal grievance analyst.
Below are {n} complaints from one cluster. Locations: {wards}. Date range: {dates}.

{samples}

Return ONLY JSON:
{{"problem": "short title",
  "likely_root_cause": "...",
  "evidence": ["...", "..."],
  "confidence": "low|medium|high",
  "recommended_action": "...",
  "priority": "low|medium|high|critical"}}"""

def label_cluster(samples, wards, dates):
    msg = client.messages.create(
        model="claude-sonnet-4-6", max_tokens=600,
        messages=[{"role": "user", "content": PROMPT.format(
            n=len(samples), wards=wards, dates=dates,
            samples="\n".join(f"- {s}" for s in samples))}])
    return json.loads(msg.content[0].text)
```
- Send only 10-20 samples per cluster (cheap and fast).
- **Cache results** in a dict/JSON file so the demo never waits on the API.
- Wrap in `try/except` and keep a pre-saved fallback JSON in case the API or WiFi fails.

### Step 5: Repeat-complaint detector (`core/repeat.py`)
```python
import numpy as np

def detect_repeats(df, emb, sim_threshold=0.70, window_days=14):
    flags = []
    for i, row in df.iterrows():
        prior = df[(df.status == "Resolved") &
                   (df.resolved_date < row.date) &
                   ((row.date - df.resolved_date).dt.days <= window_days) &
                   ((df.user_id == row.user_id) | (df.ward == row.ward))]
        if prior.empty:
            flags.append(False); continue
        sims = emb[prior.index] @ emb[i]
        flags.append(bool(sims.max() >= sim_threshold))
    df["is_repeat"] = flags
    return df
```
**Closure Quality Score** = `1 − (repeat complaints / resolved tickets)` per department/ward.

### Step 6: Prevention engine (`core/prevention.py`)
- **Early warning:** count complaints per cluster per week. If this week's count is more than 1.5x the previous week's average → raise an alert.
- **Priority score:** `size × repeat_rate × growth_rate`, normalized 0-100.
- **Recommendations:** taken from the LLM's `recommended_action` per cluster.

```python
def growth_alerts(df):
    df["week"] = df["date"].dt.to_period("W")
    w = df.groupby(["cluster", "week"]).size().unstack(fill_value=0)
    alerts = []
    for c, row in w.iterrows():
        if len(row) > 2 and row.iloc[-1] > 1.5 * row.iloc[:-1].mean():
            alerts.append((c, int(row.iloc[-1]), round(row.iloc[:-1].mean(), 1)))
    return alerts
```

### Step 7: New complaint check
1. Embed the new text.
2. Compute cosine similarity to all cluster centroids → nearest cluster.
3. Count complaints in that cluster, show its root cause and recommended fix.
4. Show the 3 most similar past complaints and whether they were "resolved".

### Step 8: Streamlit dashboard (`app.py`)

**Pages / tabs:**

| Tab | Contents |
|---|---|
| **Overview** | KPIs: total complaints, # clusters, repeat rate, closure quality score |
| **Top Problems** | Table/bar chart of top 5 clusters with root cause cards |
| **Repeat Complaints** | Flagged tickets, "fake closure" list, per-department closure score |
| **Prevention** | Alerts + recommended actions + priority ranking |
| **Ward Heatmap** | Complaints by ward/time (Plotly) |
| **Check a Complaint** | Live input box → linked root cause |

Skeleton:
```python
import streamlit as st, plotly.express as px
from core import preprocess, embed, cluster, rootcause, repeat, prevention

st.set_page_config(page_title="RootSignal", layout="wide")
st.title("RootSignal: Fix causes, not tickets")

@st.cache_data
def run_pipeline(path):
    df = preprocess.load(path)
    emb = embed.embed(df["clean"])
    df["cluster"] = cluster.cluster(emb, k=8)
    df = repeat.detect_repeats(df, emb)
    return df, emb

df, emb = run_pipeline("data/complaints.csv")
tabs = st.tabs(["Overview", "Top Problems", "Repeats", "Prevention", "Heatmap", "Check Complaint"])
# fill each tab with st.metric / st.dataframe / px charts
```
Run: `streamlit run app.py`

### Step 9: API (bonus)
```python
# api.py
from fastapi import FastAPI
app = FastAPI()

@app.post("/analyze")
def analyze(payload: dict):
    # embed payload["text"], find nearest cluster, return root cause + similar count
    return {"cluster": 3, "similar_complaints": 47,
            "root_cause": "Pump failure at Station 3", "expected_fix": "48 hours"}
```
Run: `uvicorn api:app --reload`

---

## 10. Evaluation (shows judges you're rigorous)

Since you know the hidden root causes in synthetic data:
- **Cluster purity:** % of complaints in each cluster belonging to one true cause (target >80%).
- **Repeat detection:** precision/recall vs the repeats you planted.
- **Before/after table:**

| Metric | Without RootSignal | With RootSignal |
|---|---|---|
| Tickets to handle | 200 | 1 root-cause action |
| Repeat complaint rate | ~35% | estimated ~10% |
| Time to detect problem | weeks | days (early alert) |

(Label estimated numbers as simulation-based.)

---

## 11. Hackathon Timeline

| Time | Task |
|---|---|
| **Tonight (1-2 hrs)** | Install libs, generate dataset, get embeddings + clustering working in a notebook |
| **Hour 0-2** | Finalize data, folder structure, pipeline script |
| **Hour 2-6** | Clustering tuned, top problems table |
| **Hour 6-10** | LLM root-cause labeling + repeat detector |
| **Hour 10-16** | Streamlit dashboard, all tabs |
| **Last 3-4 hrs** | Check-a-complaint demo, polish, slides, rehearse demo |

**Rule:** Features 1-6 first. Do not start bonus features until the core demo runs end to end.

---

## 12. Demo Script (3-5 minutes)

1. **Hook (20s):** "Every complaint gets closed. Nothing gets fixed. 200 'no water' tickets in Ward 5, closed 200 times."
2. **Show data (20s):** raw complaints table, messy and repetitive.
3. **Run RootSignal (60s):** Top Problems → "These 200 complaints = 1 root cause: pump failure at Station 3."
4. **Repeat detector (40s):** show tickets marked Resolved that came back; closure quality score is low.
5. **Prevention (30s):** early warning on a growing cluster plus recommended action.
6. **Live moment (40s):** type a new complaint → instantly linked to the known root cause.
7. **Impact + close (30s):** before/after table, integration with CPGRAMS/city apps via API.

---

## 13. Pitch Points (what wins)

- One domain, done deeply (municipal).
- Clear before/after numbers.
- Live, working demo, not just slides.
- Real-world fit: plug into existing portals via an API.
- Honest about limits and future scope.

---

## 14. Risks & Fallbacks

| Risk | Fallback |
|---|---|
| LLM API fails / no WiFi | Pre-saved JSON of cluster labels |
| Clusters look messy | Lower k, remove noise, use HDBSCAN, or label by department first |
| Slow embedding | Use only ~500 rows; cache embeddings to `.npy` |
| Dashboard bugs | Keep a notebook version of the pipeline as a backup demo |
| Running out of time | Ship features 1-6 only, polish the story |

---

## 15. Future Scope (mention in the pitch)

- Real-time streaming from live complaint portals
- Multilingual support (Hindi and regional languages)
- Geo-mapping with actual coordinates and IoT sensor data (pump pressure, etc.)
- Feedback loop: officers confirm or reject root causes to improve the model
- Automatic ticket merging and escalation workflows

---

## 16. Checklist

- [ ] Dataset generated (400+ rows, hidden root causes)
- [ ] Embeddings + clustering working
- [ ] Top 5 recurring problems displayed
- [ ] LLM root cause per cluster (cached)
- [ ] Repeat detector + closure quality score
- [ ] Check-a-complaint live demo
- [ ] Prevention alerts + recommendations
- [ ] Dashboard polished (clean titles, KPIs, charts)
- [ ] Demo script rehearsed, slides ready
- [ ] README + repo pushed
