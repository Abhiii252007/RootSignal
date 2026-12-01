# RootSignal live demo

**Target time** 4 minutes 10 seconds. Open the [hosted demo](https://rootsignal-c09p.onrender.com) and sign in as the demo officer before sharing your screen. The free Render instance can take about a minute to wake up.

All data in this project is synthetic and for demonstration only.

## Rehearsal checklist

- Open the hosted demo ahead of time. Confirm the cluster cards show saved Gemini hypotheses and keep an officer tab open. See the [README](../README.md) for local rehearsal and evaluation.
- On **Dashboard**, check the total, repeat-candidate count, weekly volume chart and recent complaints. A fresh seed has 400 complaints. Take the displayed counts from the rehearsal build if you have added or removed tickets.
- Open **Complaints**, **Clusters**, **Repeat complaints**, **Alerts**, **Ward heatmap**, and **Check a complaint** from the sidebar. Confirm each heading loads. A sidebar item alone does not confirm that the page is ready. Keep the exact complaint and cluster links open as backup tabs once you find them.
- Choose one cluster with readable complaint evidence, one repeat candidate with an earlier ticket you can open, and one alert showing a count and baseline, if available. For the live check, paraphrase a real synthetic complaint in your chosen cluster and rehearse the exact description, ward and department. Keep the returned result handy.
- In **Check a complaint**, try “no water in my street since morning, Ward 5”. In the hosted demo, this links to the Ward 5 Water Supply cluster.
- If using generated hypotheses, check that your chosen cluster has one, that its evidence links open and that **Officer review** is available. Otherwise rehearse using the cluster keywords, trend and complaint links.
- Save local screenshots or a short recording of the rehearsed sequence. Capture synthetic data only. Hide credentials, keys, environment files, terminal history and browser autofill.

## Walkthrough

| Time | On screen | What to say and verify |
|---|---|---|
| 0:00–0:20 | **Dashboard** | “An officer can close a ticket, but the same underlying issue may surface in another report. RootSignal helps officers see those patterns.” Point to the live complaint total and weekly volume chart. |
| 0:20–0:45 | **Complaints** | Filter by the ward or department you rehearsed using **Apply filters**. Open one report and point to its text, current status and status history. “This is the record an officer normally works from.” |
| 0:45–1:35 | **Clusters** → **Review cluster** | Sort by **Priority score** or **Complaint count**. Read the selected cluster's actual count, weekly change, repeat rate and priority score, then open **Cluster complaints** to show what the grouping is based on. If a **Root-cause hypothesis** exists, show a supporting complaint and the recommended action. In a disposable demo, show **Save review** only if you have rehearsed a confirmation or rejection. If the summary is unavailable, use the keywords, member complaints and weekly chart to explain what you would investigate. |
| 1:35–2:15 | **Repeat complaints** | In **Repeat candidates**, open a candidate and its linked earlier ticket. Check the earlier resolution against the newer report date. In **Closure quality**, toggle **Group by** from Department to Ward and read one displayed row. “Closure quality is the share of resolved complaints with no matched repeat. These links are candidates for review.” |
| 2:15–2:50 | **Alerts** | Open the rehearsed alert. Read the displayed weekly count and baseline, then follow the cluster link if time allows. “An increase like this helps an officer decide where to investigate first.” You can acknowledge an open alert on a disposable demo copy and check the displayed state. If the list is empty, show the cluster’s weekly counts or drill into a nonzero **Ward heatmap** cell. Label the view accurately. |
| 2:50–3:40 | **Check a complaint** | Paste the rehearsed paraphrase, set the optional ward and department if applicable, then click **Search for similar complaints**. Read the actual similar-report count and open a returned cluster or ticket if available. For a no-match result, show the empty state and **File a complaint**. The similarity check does not create a ticket by itself. |
| 3:40–4:10 | Return to **Dashboard** | “We seeded 400 synthetic complaints, including reports from four hidden causes and 80 noise reports. We would pilot this with one municipal team, track confirmed repeat links and measure recurrence after interventions. The API and CSV workflow provide a path to connect an existing grievance portal.” Use [pitch notes](PITCH.md) for the evidence and caveats. |

## Evaluation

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

## If the demo stalls

| Symptom | Recovery |
|---|---|
| Signup, sign-in or a screen fails | Use the already signed-in officer tab. If the app itself fails, switch to the local screenshots or recording and say they are from rehearsal. |
| A staff page opens to **Page not found** | Use the verified **Dashboard**, **Complaints** and **Check a complaint** screens. For intelligence that you have verified through the API, describe it as backend output. Skip any staff UI interaction that has not passed rehearsal. |
| Analysis is slow or fails | Use the pre-analyzed local database and already checked views. If those are unavailable, show the saved capture and state when it was taken. |
| Summary unavailable | Show the cluster keywords and linked complaints. Explain that officers can inspect the evidence and that generated summaries are optional. |
| Repeat link or alert is missing | Check the selected filter once. If the data is absent, explain the widget with rehearsal evidence or continue with the heatmap and the new complaint check. |
| The live input has no match | Show that result and the filing option. Use the saved rehearsal view to illustrate a previous match if useful. |
| Internet or hosted demo unavailable | Use the local build or offline rehearsal captures. |
