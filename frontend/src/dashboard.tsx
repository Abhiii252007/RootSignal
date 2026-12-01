import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowRight, Download, Plus, ScanSearch } from "lucide-react";
import { api, download, read, useWrite, type Cluster, type Complaint, type Items, type Match, type Overview, type Page, type Reference, type Week } from "./api";
import { useUser } from "./app";
import type { Alert } from "./intelligence";
import { Choices, choiceName, Empty, Failure, Heading, label, Loading, number, Panel, percent, StatusPill, textField, timestamp } from "./ui";

const shortDate = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

function isPartialWeek(start: string | undefined) {
  if (!start) return false;
  const week = Date.parse(start);
  const now = Date.now();
  return week <= now && now < week + 7 * 24 * 60 * 60 * 1000;
}

export function TrendChart({ weeks }: { weeks: Week[] }) {
  return weeks.length ? <>
    <div className="rs-chart">
      <ResponsiveContainer width="100%" height={200}>
        <AreaChart data={weeks} margin={{ left: -16, right: 12, top: 12, bottom: 0 }} accessibilityLayer>
          <CartesianGrid stroke="#EFE6D6" vertical={false} />
          <XAxis dataKey="week" tickLine={false} minTickGap={35} tick={{ fontSize: 11 }} tickFormatter={week => shortDate.format(new Date(week))} />
          <YAxis allowDecimals={false} tickLine={false} width={48} />
          <Tooltip labelFormatter={(week) => `Week of ${week}`} />
          <Area name="Complaints" type="monotone" dataKey="count" stroke="#5D866C" strokeWidth={2} fill="#EAF0EB" />
        </AreaChart>
      </ResponsiveContainer>
    </div>
    {isPartialWeek(weeks[weeks.length - 1]?.week) && <p className="field-hint">The latest point is a partial week.</p>}
    <details className="rs-details"><summary>View weekly counts</summary>
      <ul className="rs-week-counts">{weeks.map((week) => <li key={week.week}>{week.week} · {number(week.count)}</li>)}</ul>
    </details>
  </> : <Empty>No weekly counts are available yet.</Empty>;
}

export function Dashboard() {
  const user = useUser();
  const staff = user.role !== "citizen";
  const overview = useQuery(read<Overview>("/api/intelligence/overview", staff));
  const recent = useQuery(read<Page<Complaint>>("/api/complaints?page=1&page_size=5"));
  const problems = useQuery(read<Items<Cluster>>("/api/intelligence/clusters", staff));
  const alerts = useQuery(read<Items<Alert>>("/api/intelligence/alerts", staff));
  const exportCsv = useWrite(() => download("/api/complaints/export", "complaints.csv"));
  const currentAlerts = alerts.data?.items.filter(alert => alert.state !== "dismissed");
  const newest = currentAlerts && [...currentAlerts].sort((a, b) => b.week.localeCompare(a.week) || b.id - a.id).slice(0, 3);
  const ranked = problems.data && [...problems.data.items].sort((a, b) =>
    b.priority_score - a.priority_score || b.size - a.size).slice(0, 3);
  const metrics = [
    { title: "Complaints", value: overview.data?.total_complaints },
    { title: "Recurring problems", value: overview.data?.cluster_count },
    { title: "Possible reopened issues", value: overview.data?.repeat_count, hint: "Needs an officer check" },
    { title: "Active alerts", value: currentAlerts?.length },
  ];
  return <>
    <Heading title={staff ? "Overview" : "My dashboard"} action={staff ? <div className="rs-actions">
      <button type="button" className="rs-btn rs-btn-secondary" disabled={exportCsv.isPending} onClick={() => exportCsv.mutate(undefined)}><Download size={17} aria-hidden="true" /> {exportCsv.isPending ? "Exporting…" : "Export CSV"}</button>
      <Link to="/check" className="rs-btn rs-btn-primary"><ScanSearch size={17} aria-hidden="true" /> Check a complaint</Link>
    </div> : <Link to="/complaints/new" className="rs-btn rs-btn-primary"><Plus size={18} aria-hidden="true" /> New complaint</Link>}>
      {staff ? "Where complaints are piling up, and what is probably causing it." : `Welcome, ${user.name}. Track your reported issues here.`}
    </Heading>
    {staff && <>
      <Failure error={exportCsv.error} />
      <p className="rs-demo-note">Demo data: every complaint here is synthetic.</p>
      <ol className="rs-overview-steps" aria-label="How RootSignal works">
        {["Complaints come in", "Similar ones are grouped", "Fix the cause"].map((step, index) =>
          <li key={step} className="rs-panel"><span className="rs-step-number">{index + 1}</span><strong>{step}</strong></li>)}
      </ol>
      {overview.isPending && <Loading />}
      <Failure error={overview.error} retry={() => void overview.refetch()} />
      <div className="rs-metrics rs-overview-metrics">{metrics.map(({ title, value, hint }) => <div className="rs-panel rs-metric" key={title}>
        <span>{title}</span><strong>{value === undefined ? "—" : number(value)}</strong>{hint && <small>{hint}</small>}
      </div>)}</div>
      <div className="rs-overview-columns">
        <Panel title="Top recurring problems">
          {problems.isPending && <Loading />}
          <Failure error={problems.error} retry={() => void problems.refetch()} />
          {ranked && (ranked.length ? <ul className="rs-overview-records">{ranked.map((item, index) => <li key={item.id}>
            <div className="rs-overview-record-head">
              <div><h3><Link to={`/clusters/${item.id}`}>{item.title}</Link></h3><p className="field-hint">
                {item.wards.map(ward => ward.name).join(", ")}{item.wards.length > 0 ? " · " : ""}{number(item.size)} complaints
              </p></div>
              <div className="rs-overview-pills">
                {item.analysis && <span className="rs-pill" data-status={item.analysis.confidence}>{typeof item.analysis.confidence === "number" ? percent(item.analysis.confidence) : label(item.analysis.confidence)} confidence</span>}
                <span className="rs-pill" data-status={item.analysis?.priority}>{item.analysis ? `${label(item.analysis.priority)} priority` : `Priority ${number(item.priority_score)}`}</span>
              </div>
            </div>
            {index === 0 && <div className="rs-likely-cause">
              {item.analysis ? <>
                <h4>Likely cause</h4><p>{item.analysis.likely_root_cause}</p>
                <h4>Suggested action</h4><p>{item.analysis.recommended_action}</p>
              </> : <p>No likely cause has been saved yet.</p>}
              <Link to={`/clusters/${item.id}`}>See the evidence <ArrowRight size={15} aria-hidden="true" /></Link>
            </div>}
          </li>)}</ul> : <Empty>No recurring problems to review yet.</Empty>)}
          <Link className="rs-overview-link" to="/clusters">View all recurring problems <ArrowRight size={16} aria-hidden="true" /></Link>
        </Panel>
        <Panel title="Alerts">
          {alerts.isPending && <Loading />}
          <Failure error={alerts.error} retry={() => void alerts.refetch()} />
          {newest && (newest.length ? <ul className="rs-overview-records">{newest.map(alert => <li key={alert.id}>
            <StatusPill status={alert.state === "open" ? "new" : "watch"} />
            <h3><Link to={`/clusters/${alert.cluster_id}`}>{alert.title}</Link></h3>
            <p className="field-hint">{alert.recommended_action}</p>
          </li>)}</ul> : <Empty>No active alerts to review.</Empty>)}
          <Link className="rs-overview-link" to="/alerts">Open all alerts <ArrowRight size={16} aria-hidden="true" /></Link>
        </Panel>
      </div>
      <Check compact />
      {overview.data && <Panel title="Weekly complaint volume">
        <TrendChart weeks={overview.data.weekly} />
        <p className="field-hint">Closure quality {percent(overview.data.closure_quality)} · Possible reopened issues {percent(overview.data.repeat_rate)} of complaints</p>
      </Panel>}
    </>}
    <Panel title={staff ? "Recent complaints" : "My recent complaints"}>
      {recent.isPending && <Loading />}
      <Failure error={recent.error} retry={() => void recent.refetch()} />
      {recent.data && (recent.data.items.length ? <ul className="rs-record-list">{recent.data.items.map((item) => <li key={item.id}>
        <Link className="rs-table-link" to={`/complaints/${item.id}`}><small>#{item.id} · {timestamp(item.created_at)}</small><span>{item.text}</span></Link><StatusPill status={item.status} />
      </li>)}</ul> : <Empty>No complaints have been filed yet.</Empty>)}
      <div className="rs-actions">
        <Link className="rs-btn rs-btn-secondary" to="/complaints">View complaint list <ArrowRight size={17} aria-hidden="true" /></Link>
        {staff ? <Link className="rs-btn rs-btn-secondary" to="/complaints/new">New complaint</Link> : <Link to="/check">Check a complaint</Link>}
      </div>
    </Panel>
  </>;
}

export function Check({ compact = false }: { compact?: boolean }) {
  const user = useUser();
  const reference = useQuery(read<Reference>("/api/reference", !compact));
  const match = useWrite((fields: FormData) => {
    const ward = textField(fields, "ward_id");
    const department = textField(fields, "department_id");
    return api<Match>("/api/intelligence/check", "POST", {
      text: textField(fields, "text").trim(),
      ...(ward && { ward_id: Number(ward) }),
      ...(department && { department_id: Number(department) }),
    });
  });
  return <>
    {!compact && <Heading title="Check a complaint">Look for similar reports before filing or reviewing a complaint.</Heading>}
    <Panel title={compact ? "Check a complaint" : undefined}>
      {compact && <p className="field-hint">Describe an issue to see whether similar complaints have been filed.</p>}
      <form className="rs-form" onSubmit={(event) => { event.preventDefault(); match.mutate(new FormData(event.currentTarget)); }}>
        <label>Complaint description{compact
          ? <input name="text" type="text" minLength={10} maxLength={4000} required />
          : <textarea name="text" rows={5} minLength={10} maxLength={4000} required />}</label>
        {!compact && <div className="rs-grid-two">
          <Choices name="ward_id" title="Ward (optional)" choices={reference.data?.wards.filter((item) => item.active) ?? []} empty="Any ward" />
          <Choices name="department_id" title="Department (optional)" choices={reference.data?.departments.filter((item) => item.active) ?? []} empty="Any department" />
        </div>}
        <Failure error={reference.error} retry={() => void reference.refetch()} />
        <Failure error={match.error} />
        <button className="rs-btn rs-btn-primary" disabled={match.isPending}><ScanSearch size={18} aria-hidden="true" /> {match.isPending ? "Checking…" : compact ? "Check" : "Search for similar complaints"}</button>
      </form>
    </Panel>
    {match.data && <Panel title="Similarity results">
      {match.data.cluster || match.data.similar_count > 0 ? <>
        <p role="status">{number(match.data.similar_count)} similar {match.data.similar_count === 1 ? "report" : "reports"} found.</p>
        {match.data.cluster && <div className="rs-match">
          <h3>{user.role === "citizen" ? match.data.cluster.title : <Link to={`/clusters/${match.data.cluster.id}`}>{match.data.cluster.title}</Link>}</h3>
          {user.role !== "citizen" && match.data.cluster.analysis && <>
            <p>{match.data.cluster.analysis.likely_root_cause}</p>
            <dl><dt>Expected fix</dt><dd>{match.data.cluster.analysis.recommended_action}</dd></dl>
          </>}
        </div>}
        {!!match.data.tickets.length && <ul className="rs-record-list">{match.data.tickets.map((ticket, index) => <li key={ticket.id ?? index}>
          <div>{ticket.id ? <Link to={`/complaints/${ticket.id}`}>{ticket.text || `Complaint #${ticket.id}`}</Link> : <span>{choiceName(reference.data?.wards, ticket.ward_id)}</span>}</div>
          <StatusPill status={ticket.status} />
        </li>)}</ul>}
      </> : <Empty>No similar complaints were found.</Empty>}
      <Link to="/complaints/new" className="rs-btn rs-btn-secondary">File a complaint <ArrowRight size={17} aria-hidden="true" /></Link>
    </Panel>}
  </>;
}
