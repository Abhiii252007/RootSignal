import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowRight, ClipboardList, Layers, Plus, Repeat2, ScanSearch, ShieldCheck } from "lucide-react";
import { api, read, useReference, useWrite, type Complaint, type Match, type Overview, type Page, type Week } from "./api";
import { useUser } from "./app";
import { Choices, choiceName, Empty, Failure, Heading, Loading, number, Panel, percent, StatusPill, textField, timestamp } from "./ui";

export function TrendChart({ weeks }: { weeks: Week[] }) {
  return weeks.length ? <>
    <div className="rs-chart">
      <ResponsiveContainer width="100%" height={250}>
        <AreaChart data={weeks} margin={{ left: -16, right: 12, top: 12, bottom: 0 }} accessibilityLayer>
          <CartesianGrid stroke="#d9e3df" vertical={false} />
          <XAxis dataKey="week" tickLine={false} minTickGap={35} tick={{ fontSize: 11 }} />
          <YAxis allowDecimals={false} tickLine={false} width={48} />
          <Tooltip labelFormatter={(week) => `Week of ${week}`} />
          <Area name="Complaints" type="monotone" dataKey="count" stroke="#147a69" strokeWidth={2} fill="#d6eee7" />
        </AreaChart>
      </ResponsiveContainer>
    </div>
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
  const metrics = overview.data ? [
    { title: "Complaints", value: number(overview.data.total_complaints), icon: ClipboardList },
    { title: "Active clusters", value: number(overview.data.cluster_count), icon: Layers },
    { title: "Repeat candidates", value: number(overview.data.repeat_count), detail: percent(overview.data.repeat_rate), icon: Repeat2 },
    { title: "Closure quality", value: percent(overview.data.closure_quality), icon: ShieldCheck },
  ] : [];
  return <>
    <Heading title={staff ? "Dashboard" : "My dashboard"} action={<Link to="/complaints/new" className="rs-btn rs-btn-primary"><Plus size={18} aria-hidden="true" /> New complaint</Link>}>
      {staff ? "Municipal complaint activity and recurrence." : `Welcome, ${user.name}. Track your reported issues here.`}
    </Heading>
    {staff && <>
      {overview.isPending && <Loading />}
      <Failure error={overview.error} retry={() => void overview.refetch()} />
      {overview.data && <>
        <div className="rs-metrics">{metrics.map(({ title, value, detail, icon: Icon }) => <div className="rs-panel rs-metric" key={title}>
          <Icon size={19} aria-hidden="true" /><span>{title}</span><strong>{value}</strong>{detail && <small>{detail} of complaints</small>}
        </div>)}</div>
        <Panel title="Weekly complaint volume"><TrendChart weeks={overview.data.weekly} /></Panel>
      </>}
    </>}
    <Panel title={staff ? "Recent complaints" : "My recent complaints"}>
      {recent.isPending && <Loading />}
      <Failure error={recent.error} retry={() => void recent.refetch()} />
      {recent.data && (recent.data.items.length ? <ul className="rs-record-list">{recent.data.items.map((item) => <li key={item.id}>
        <Link className="rs-table-link" to={`/complaints/${item.id}`}><small>#{item.id} · {timestamp(item.created_at)}</small><span>{item.text}</span></Link><StatusPill status={item.status} />
      </li>)}</ul> : <Empty>No complaints have been filed yet.</Empty>)}
      <Link className="rs-btn rs-btn-secondary" to="/complaints">View complaint list <ArrowRight size={17} aria-hidden="true" /></Link>
    </Panel>
  </>;
}

export function Check() {
  const user = useUser();
  const reference = useReference();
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
    <Heading title="Check a complaint">Look for similar reports before filing or reviewing a complaint.</Heading>
    <Panel>
      <form className="rs-form" onSubmit={(event) => { event.preventDefault(); match.mutate(new FormData(event.currentTarget)); }}>
        <label>Complaint description<textarea name="text" rows={5} minLength={10} maxLength={4000} required /></label>
        <div className="rs-grid-two">
          <Choices name="ward_id" title="Ward (optional)" choices={reference.data?.wards.filter((item) => item.active) ?? []} empty="Any ward" />
          <Choices name="department_id" title="Department (optional)" choices={reference.data?.departments.filter((item) => item.active) ?? []} empty="Any department" />
        </div>
        <Failure error={reference.error} retry={() => void reference.refetch()} />
        <Failure error={match.error} />
        <button className="rs-btn rs-btn-primary" disabled={match.isPending}><ScanSearch size={18} aria-hidden="true" /> {match.isPending ? "Checking…" : "Search for similar complaints"}</button>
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
