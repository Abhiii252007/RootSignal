import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { api, read, useReference, useWrite, type Cluster, type ClusterDetail, type Complaint, type Feedback, type Items, type Report } from "./api";
import { TrendChart } from "./dashboard";
import { Back, choiceName, Choices, date, Empty, Failure, Heading, label, Loading, Notice, number, Panel, percent, positiveId, StatusPill, textField, timestamp } from "./ui";

const root = "/api/intelligence";
type CompactComplaint = Pick<Complaint, "id" | "status" | "ward_id" | "department_id" | "created_at" | "resolved_at" | "repeat_of_id" | "text">;

function ClusterFacts({ item }: { item: Cluster }) {
  const trend = typeof item.trend === "number" ? new Intl.NumberFormat(undefined, { signDisplay: "exceptZero" }).format(item.trend) : typeof item.trend === "string" ? item.trend : "—";
  return <dl className="rs-facts">
    <div><dt>Complaints</dt><dd>{number(item.size)}</dd></div>
    <div><dt>Weekly change</dt><dd>{trend}</dd></div>
    <div><dt>Repeat rate</dt><dd>{percent(item.repeat_rate)}</dd></div>
    <div><dt>Priority score</dt><dd>{number(item.priority_score)}</dd></div>
  </dl>;
}

export function ClusterList() {
  const clusters = useQuery(read<Items<Cluster>>(root + "/clusters"));
  const refs = useReference();
  const [department, setDepartment] = useState("");
  const [sort, setSort] = useState("priority");
  const items = clusters.data?.items.filter((item) => !department || item.department_id === Number(department)).sort((a, b) =>
    sort === "priority" ? b.priority_score - a.priority_score || b.size - a.size : b.size - a.size);
  return <>
    <Heading title="Complaint clusters">Review grouped complaints and prioritize root-cause investigation.</Heading>
    <Panel><div className="rs-actions">
      <Choices name="department_id" title="Department" choices={refs.data?.departments ?? []} empty="All departments" onChange={setDepartment} />
      <label>Sort<select value={sort} onChange={(event) => setSort(event.target.value)}><option value="priority">Priority score</option><option value="size">Complaint count</option></select></label>
    </div><Failure error={refs.error} retry={() => void refs.refetch()} /></Panel>
    {clusters.isPending && <Loading />}
    <Failure error={clusters.error} retry={() => void clusters.refetch()} />
    {items && (items.length ? <div className="rs-card-grid">{items.map((item) => <Panel key={item.id}>
      <div><small>{choiceName(refs.data?.departments, item.department_id)}</small><h2><Link to={`/clusters/${item.id}`}>{item.title}</Link></h2></div>
      <ClusterFacts item={item} />
      {item.analysis ? <>
        <p>{item.analysis.likely_root_cause}</p>
        <p>Hypothesis confidence <strong>{typeof item.analysis.confidence === "number"
          ? percent(item.analysis.confidence) : label(item.analysis.confidence)}</strong></p>
      </> : <p className="rs-muted">Auto-summary unavailable. {item.keywords.length ? `Keywords: ${item.keywords.join(", ")}` : ""}</p>}
      <Link to={`/clusters/${item.id}`}>Review cluster</Link>
    </Panel>)}</div> : <Empty>{department ? "No clusters match this department." : "No clusters are available. A completed analysis run can populate this page."}</Empty>)}
  </>;
}

function Hypothesis({ analysis }: { analysis: Report }) {
  return <>
    <p className="rs-muted">Generated {timestamp(analysis.created_at)} · Review against the linked complaints.</p>
    <p className="rs-description">{analysis.likely_root_cause}</p>
    <dl className="rs-facts">
      <div><dt>Confidence</dt><dd>{typeof analysis.confidence === "number" ? percent(analysis.confidence) : label(analysis.confidence)}</dd></div>
      <div><dt>Priority</dt><dd>{label(analysis.priority)}</dd></div>
    </dl>
    <div><h3>Recommended action</h3><p>{analysis.recommended_action}</p></div>
    {!!analysis.evidence?.length && <div><h3>Supporting complaints</h3>
      <ul className="rs-timeline">{analysis.evidence.map((entry) => <li key={entry.id}><Link to={`/complaints/${entry.id}`}>Complaint #{entry.id}</Link><p>{entry.reason}</p></li>)}</ul>
    </div>}
  </>;
}

export function ClusterView() {
  const id = positiveId(useParams().id);
  const endpoint = `${root}/clusters/${id}`;
  const result = useQuery(read<ClusterDetail>(endpoint, id !== null));
  const feedback = useWrite((values: FormData) => {
    const note = textField(values, "note").trim();
    return api<Feedback>(endpoint + "/feedback", "POST", { decision: textField(values, "decision"), ...(note && { note }) });
  }, [endpoint]);
  const item = result.data;
  return <>
    <Back to="/clusters">Clusters</Back>
    <Heading title={item?.title ?? (id === null ? "Cluster not found" : `Cluster #${id}`)} />
    {id !== null && result.isPending && <Loading />}
    <Failure error={result.error} retry={() => void result.refetch()} />
    {item && <>
      <Panel title="Cluster summary">
        <ClusterFacts item={item} />
        {!!item.keywords.length && <div className="rs-actions">{item.keywords.map((keyword) => <span className="rs-pill" key={keyword}>{keyword}</span>)}</div>}
        {!!item.wards.length && <p>{item.wards.map((ward) => `${ward.name} (${ward.count})`).join(" · ")}</p>}
      </Panel>
      <Panel title="Root-cause hypothesis">
        {item.analysis ? <Hypothesis analysis={item.analysis} /> : <Empty>Auto-summary unavailable.</Empty>}
      </Panel>
      <Panel title="Weekly complaint volume"><TrendChart weeks={item.weekly} /></Panel>
      <Panel title="Officer review">
        {item.analysis && <form className="rs-form" onSubmit={(event) => {
          event.preventDefault();
          const form = event.currentTarget;
          feedback.mutate(new FormData(form), { onSuccess: () => form.reset() });
        }}>
          <label>Decision<select name="decision" defaultValue="" required><option value="" disabled>Choose a decision</option><option value="confirm">Confirm hypothesis</option><option value="reject">Reject hypothesis</option></select></label>
          <label>Review note (optional)<textarea name="note" maxLength={1200} rows={3} /></label>
          <Failure error={feedback.error} />
          {feedback.isSuccess && <Notice>Review saved.</Notice>}
          <button className="rs-btn rs-btn-primary" disabled={feedback.isPending}>{feedback.isPending ? "Saving…" : "Save review"}</button>
        </form>}
        {item.feedback.length ? <ul className="rs-timeline">{item.feedback.map((review) => <li key={review.id}><StatusPill status={review.decision} /> <small>Officer #{review.officer_id} · {timestamp(review.created_at)}</small>{review.note && <p>{review.note}</p>}</li>)}</ul> : <Empty>No officer reviews yet.</Empty>}
      </Panel>
      <Panel title="Cluster complaints"><ComplaintLinks items={item.members} /></Panel>
    </>}
  </>;
}

function ComplaintLinks({ items, showRepeat = false }: { items: CompactComplaint[]; showRepeat?: boolean }) {
  return items.length ? <ul className="rs-record-list">{items.map((item) => <li key={item.id}>
    <div><Link className="rs-table-link" to={`/complaints/${item.id}`}><small>#{item.id} · {timestamp(item.created_at)}</small><span>{item.text}</span></Link>
      {showRepeat && item.repeat_of_id !== null && <Link to={`/complaints/${item.repeat_of_id}`}>Previous complaint #{item.repeat_of_id}</Link>}
    </div>
    <StatusPill status={item.status} />
  </li>)}</ul> : <Empty>No complaints to show.</Empty>;
}

type Quality = { kind: "department" | "ward"; id: number; name: string; resolved: number; ineffective: number; score: number | null };

export function Repeats() {
  const result = useQuery(read<{ items: CompactComplaint[]; quality: Quality[] }>(root + "/repeats"));
  const [group, setGroup] = useState<Quality["kind"]>("department");
  return <>
    <Heading title="Repeat complaints">Review candidate links and compare closure quality.</Heading>
    {result.isPending && <Loading />}
    <Failure error={result.error} retry={() => void result.refetch()} />
    {result.data && <>
      <Panel title="Closure quality">
        <p className="rs-muted">Share of resolved complaints with no matched repeat. Each resolved complaint counts once.</p>
        <label>Group by<select value={group} onChange={(event) => setGroup(event.target.value as Quality["kind"])}><option value="department">Department</option><option value="ward">Ward</option></select></label>
        <div className="rs-table-wrap" tabIndex={0} aria-label="Closure quality table"><table className="rs-table">
          <thead><tr><th scope="col">{label(group)}</th><th scope="col">Resolved</th><th scope="col">Matched by a repeat</th><th scope="col">Closure quality</th></tr></thead>
          <tbody>{result.data.quality.filter((row) => row.kind === group).map((row) => <tr key={row.id}><th scope="row">{row.name}</th><td>{number(row.resolved)}</td><td>{number(row.ineffective)}</td><td>{percent(row.score)}</td></tr>)}</tbody>
        </table></div>
      </Panel>
      <Panel title="Repeat candidates"><ComplaintLinks items={result.data.items} showRepeat /></Panel>
    </>}
  </>;
}

export type Alert = { id: number; cluster_id: number; title: string; week: string; current_count: number; baseline_count: number; state: "open" | "acknowledged" | "dismissed"; recommended_action: string; action_source: "hypothesis" | "review" };

export function Alerts() {
  const endpoint = root + "/alerts";
  const result = useQuery(read<Items<Alert>>(endpoint));
  const [filter, setFilter] = useState("all");
  const update = useWrite(({ id, state }: { id: number; state: "acknowledged" | "dismissed" }) => api<Alert>(`${endpoint}/${id}`, "PATCH", { state }), [endpoint]);
  const items = result.data?.items.filter((item) => filter === "all" || filter === item.state);
  return <>
    <Heading title="Alerts">Review clusters with unusually high weekly complaint counts.</Heading>
    <Panel>
      <label>Alert state<select value={filter} onChange={(event) => setFilter(event.target.value)}><option value="all">All states</option><option value="open">Open</option><option value="acknowledged">Acknowledged</option><option value="dismissed">Dismissed</option></select></label>
      <Failure error={update.error} />
      {update.isSuccess && <Notice>Alert marked {update.data.state}.</Notice>}
      {result.isPending && <Loading />}
      <Failure error={result.error} retry={() => void result.refetch()} />
      {items?.length ? <ul className="rs-timeline">{items.map((item) => <li key={item.id}>
        <div className="rs-actions"><h3><Link to={`/clusters/${item.cluster_id}`}>{item.title}</Link></h3><StatusPill status={item.state} /></div>
        <p>Week of {date(item.week)} · {number(item.current_count)} reports · Baseline {number(item.baseline_count)}</p>
        {item.recommended_action && <div className="rs-match">
          <h4>{item.action_source === "hypothesis" ? "Prevention action from the root-cause hypothesis" : "Suggested investigation"}</h4>
          <p>{item.recommended_action}</p>
        </div>}
        {item.state !== "dismissed" && <div className="rs-actions">
          {item.state === "open" && <button className="rs-btn rs-btn-primary" disabled={update.isPending} onClick={() => update.mutate({ id: item.id, state: "acknowledged" })}>Acknowledge</button>}
          <button className="rs-btn rs-btn-secondary" disabled={update.isPending} onClick={() => update.mutate({ id: item.id, state: "dismissed" })}>Dismiss</button>
        </div>}
      </li>)}</ul> : items && <Empty>No alerts match this state.</Empty>}
    </Panel>
  </>;
}

type HeatmapData = { wards: { id: number; name: string }[]; weeks: string[]; cells: { ward_id: number; week: string; count: number }[] };

export function Heatmap() {
  const result = useQuery(read<HeatmapData>(root + "/heatmap"));
  const [range, setRange] = useState("12");
  const data = result.data;
  const weeks = data?.weeks.slice(range === "all" ? 0 : -Number(range)) ?? [];
  const counts = new Map(data?.cells.map((cell) => [`${cell.ward_id}/${cell.week}`, cell.count]));
  const shown = new Set(weeks);
  const peak = data?.cells.reduce((max, cell) => shown.has(cell.week) ? Math.max(max, cell.count) : max, 1) ?? 1;
  return <>
    <Heading title="Ward heatmap">Compare weekly complaint volume across wards.</Heading>
    <Panel>
      <div className="rs-actions">
        <label>Weeks shown<select value={range} onChange={(event) => setRange(event.target.value)}><option value="12">Latest 12 weeks with reports</option><option value="24">Latest 24 weeks with reports</option><option value="all">All available weeks</option></select></label>
        <p className="rs-muted">Darker cells show more complaints. Select a count to view its complaints.</p>
      </div>
      {result.isPending && <Loading />}
      <Failure error={result.error} retry={() => void result.refetch()} />
      {data && (weeks.length && data.wards.length ? <div className="rs-table-wrap" tabIndex={0} aria-label="Ward heatmap table">
        <table className="rs-table rs-heatmap">
          <thead><tr><th scope="col">Ward</th>{weeks.map((week) => <th scope="col" key={week}>{date(week)}</th>)}</tr></thead>
          <tbody>{data.wards.map((ward) => <tr key={ward.id}><th scope="row">{ward.name}</th>{weeks.map((week) => {
            const count = counts.get(`${ward.id}/${week}`) ?? 0;
            const end = new Date(week);
            end.setUTCDate(end.getUTCDate() + 6);
            const search = new URLSearchParams({ ward_id: String(ward.id), date_from: week, date_to: end.toISOString().slice(0, 10) });
            const intensity = count ? 0.12 + 0.45 * count / peak : 0;
            return <td key={week} style={{ backgroundColor: `rgb(48 154 129 / ${intensity})` }}>
              {count ? <Link aria-label={`${number(count)} complaints in ${ward.name}, week of ${date(week)}`} to={`/complaints?${search}`}>{number(count)}</Link> : "0"}
            </td>;
          })}</tr>)}</tbody>
        </table>
      </div> : <Empty>No ward activity is available.</Empty>)}
    </Panel>
  </>;
}
