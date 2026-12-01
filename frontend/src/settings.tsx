import { useEffect, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { NavLink, Route, Routes } from "react-router";
import { api, fileBody, queryPath, read, useWrite, type Choice, type Items, type Page, type Role, type User } from "./api";
import { useUser } from "./app";
import { Empty, Failure, Heading, label, Loading, Notice, number, PageControls, Panel, StatusPill, textField, timestamp } from "./ui";

export function Profile() {
  const user = useUser();
  const client = useQueryClient();
  const update = useWrite((name: string) => api<User>("/api/auth/me", "PATCH", { name }));
  const password = useWrite((form: FormData) => api<void>("/api/auth/password", "POST", {
    current_password: textField(form, "current_password"),
    new_password: textField(form, "new_password"),
  }));
  const [mismatch, setMismatch] = useState(false);
  return <>
    <Heading title="My profile">Manage your account details and password.</Heading>
    <Panel title="Account details">
      <dl className="rs-facts"><div><dt>Email</dt><dd>{user.email}</dd></div><div><dt>Role</dt><dd>{label(user.role)}</dd></div></dl>
      <form key={user.name} className="rs-form" onSubmit={(event) => {
        event.preventDefault();
        update.mutate(textField(new FormData(event.currentTarget), "name").trim(), { onSuccess: (updated) => client.setQueryData(["/api/auth/me"], updated) });
      }}>
        <label>Full name<input name="name" defaultValue={user.name} autoComplete="name" required maxLength={100} /></label>
        <Failure error={update.error} />
        {update.isSuccess && <Notice>Profile saved.</Notice>}
        <button className="rs-btn rs-btn-primary" disabled={update.isPending}>{update.isPending ? "Saving…" : "Save profile"}</button>
      </form>
    </Panel>
    <Panel title="Change password">
      <form className="rs-form" onSubmit={(event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const values = new FormData(form);
        if (textField(values, "new_password") !== textField(values, "confirmation")) {
          password.reset();
          setMismatch(true);
          return;
        }
        setMismatch(false);
        password.mutate(values, { onSuccess: () => form.reset() });
      }}>
        <label>Current password<input name="current_password" type="password" autoComplete="current-password" maxLength={128} required /></label>
        <div className="rs-grid-two">
          <label>New password<input name="new_password" type="password" autoComplete="new-password" minLength={12} maxLength={128} required /></label>
          <label>Confirm new password<input name="confirmation" type="password" autoComplete="new-password" minLength={12} maxLength={128} required /></label>
        </div>
        {mismatch && <p className="rs-state rs-error" role="alert">New passwords must match.</p>}
        <Failure error={password.error} />
        {password.isSuccess && <Notice>Password updated. Other sessions have been signed out.</Notice>}
        <button className="rs-btn rs-btn-primary" disabled={password.isPending}>{password.isPending ? "Updating…" : "Update password"}</button>
      </form>
    </Panel>
  </>;
}

export function Admin() {
  const sections = [
    ["", "Analysis runs"], ["import", "Import CSV"], ["users", "Users"],
    ["departments", "Departments"], ["wards", "Wards"], ["audit", "Audit log"],
  ];
  return <>
    <Heading title="Administration">Manage analysis, data, and user access.</Heading>
    <nav aria-label="Administration sections" className="rs-tabs">{sections.map(([section, title]) =>
      <NavLink key={section} end to={section ? `/admin/${section}` : "/admin"}>{title}</NavLink>)}</nav>
    <Routes>
      <Route index element={<AnalysisRun />} />
      <Route path="import" element={<Import />} />
      <Route path="users" element={<Users />} />
      <Route path="departments" element={<ReferenceAdmin key="departments" collection="departments" />} />
      <Route path="wards" element={<ReferenceAdmin key="wards" collection="wards" />} />
      <Route path="audit" element={<Audit />} />
      <Route path="*" element={<Empty>Administration section not found.</Empty>} />
    </Routes>
  </>;
}

type Run = {
  id: number;
  state: "running" | "succeeded" | "failed";
  created_at?: string;
  finished_at?: string | null;
  error?: string | null;
};

function AnalysisRun() {
  const actor = useUser();
  const storeKey = `rootsignal.latestRun.${actor.id}`;
  const client = useQueryClient();
  const [runId, setRunId] = useState<number | null>(() => Number(sessionStorage.getItem(storeKey)) || null);
  const start = useWrite(() => api<Run>("/api/intelligence/runs", "POST"));
  const result = useQuery({
    ...read<Run>(`/api/intelligence/runs/${runId}`, runId !== null),
    refetchInterval: ({ state }) => state.status !== "error" && (!state.data || state.data.state === "running") ? 2000 : false,
  });
  useEffect(() => {
    if (result.data?.state === "succeeded") {
      void client.invalidateQueries({ predicate: (query) => /^\/api\/(intelligence\/(?!runs)|complaints)/.test(String(query.queryKey[0])) });
    }
  }, [client, result.data?.state, result.data?.id]);
  const running = runId !== null && (!result.data || result.data.state === "running") && !result.isError;
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    start.mutate(undefined, { onSuccess: (run) => {
      client.setQueryData([`/api/intelligence/runs/${run.id}`], run);
      sessionStorage.setItem(storeKey, String(run.id));
      setRunId(run.id);
    } });
  }
  return <Panel title="Analysis runs">
    <p>Run clustering, repeat detection, alerts, and hypothesis generation on the current complaint data.</p>
    <form className="rs-form" onSubmit={submit}>
      <button className="rs-btn rs-btn-primary" disabled={start.isPending || running}>{start.isPending || running ? "Analysis running…" : "Start analysis"}</button>
      <Failure error={start.error} />
    </form>
    {runId !== null && result.isPending && <Loading />}
    <Failure error={result.error} retry={() => void result.refetch()} />
    {result.data && <div className="rs-form" role="status">
      <div className="rs-actions"><strong>Run #{result.data.id}</strong><StatusPill status={result.data.state} /></div>
      {result.data.created_at && <p>Started {timestamp(result.data.created_at)}</p>}
      {result.data.finished_at && <p>Finished {timestamp(result.data.finished_at)}</p>}
      {result.data.error && <p className="rs-state rs-error">{result.data.error}</p>}
    </div>}
  </Panel>;
}

type ImportResult = { imported: number; errors: { row: number; message: string }[] };

function Import() {
  const upload = useWrite((file: File) => api<ImportResult>("/api/complaints/import", "POST", fileBody(file)), ["/api/complaints", "/api/intelligence/"]);
  return <Panel title="Import complaints from CSV">
    <p>Required columns <code>text, ward, department, email</code>. Optional columns <code>date, status, resolved_date</code>. Valid rows are imported independently.</p>
    <form className="rs-form" onSubmit={(event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const file = new FormData(form).get("file");
      if (file instanceof File && file.size) upload.mutate(file, { onSuccess: () => form.reset() });
    }}>
      <label>CSV file<input type="file" name="file" accept=".csv,text/csv" required /></label>
      <Failure error={upload.error} />
      <button className="rs-btn rs-btn-primary" disabled={upload.isPending}>{upload.isPending ? "Importing…" : "Import complaints"}</button>
    </form>
    {upload.data && <>
      <Notice>{number(upload.data.imported)} imported · {number(upload.data.errors.length)} errors reported.</Notice>
      {!!upload.data.errors.length && <ul className="rs-timeline">{upload.data.errors.map((entry, index) => <li key={`${entry.row}-${index}`}><strong>Row {entry.row}</strong> · {entry.message}</li>)}</ul>}
    </>}
  </Panel>;
}

const roles: Role[] = ["citizen", "officer", "admin"];

function Users() {
  const endpoint = "/api/admin/users";
  const actor = useUser();
  const result = useQuery(read<Items<User>>(endpoint));
  const change = useWrite(({ id, patch }: { id: number; patch: Partial<Pick<User, "role" | "active">> }) =>
    api<User>(`${endpoint}/${id}`, "PATCH", patch), [endpoint, "/api/reference", "/api/admin/audit"]);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<number | null>(null);
  const filtered = result.data?.items.filter((user) => `${user.name} ${user.email}`.toLowerCase().includes(search.trim().toLowerCase())) ?? [];
  return <Panel title="Users">
    <label>Search users<input type="search" value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }} /></label>
    {result.isPending && <Loading />}
    <Failure error={result.error} retry={() => void result.refetch()} />
    <Failure error={change.error} />
    {change.data && <Notice>Saved changes for {change.data.name}.</Notice>}
    {result.data && (filtered.length ? <>
      <ul className="rs-timeline">{filtered.slice((page - 1) * 25, page * 25).map((user) => <li key={user.id} className="rs-admin-row">
        <div className="rs-admin-row-head">
          <div><h3>{user.name}</h3><p className="rs-muted">{user.email}</p></div>
          <div className="rs-actions"><StatusPill status={user.role} /><StatusPill status={user.active ? "active" : "inactive"} />
            {user.id === actor.id ? <small>Current account</small> : <button className="rs-btn rs-btn-secondary" disabled={change.isPending} onClick={() => { change.reset(); setEditing(editing === user.id ? null : user.id); }}>{editing === user.id ? "Cancel" : "Edit access"}</button>}
          </div>
        </div>
        {editing === user.id && <form className="rs-form" onSubmit={(event) => {
          event.preventDefault();
          const values = new FormData(event.currentTarget);
          const role = textField(values, "role") as Role;
          const active = values.has("active");
          const patch = { ...(role !== user.role && { role }), ...(active !== user.active && { active }) };
          if (!Object.keys(patch).length) { setEditing(null); return; }
          change.mutate({ id: user.id, patch }, { onSuccess: () => setEditing(null) });
        }}>
          <label>Role<select name="role" defaultValue={user.role}>{roles.map((role) => <option key={role} value={role}>{label(role)}</option>)}</select></label>
          <label className="rs-inline"><input type="checkbox" name="active" defaultChecked={user.active} /> Account active</label>
          <button className="rs-btn rs-btn-primary" disabled={change.isPending}>{change.isPending ? "Saving…" : "Save access"}</button>
        </form>}
      </li>)}</ul>
      {filtered.length > 25 && <PageControls page={page} size={25} total={filtered.length} change={setPage} />}
    </> : <Empty>No users match this search.</Empty>)}
  </Panel>;
}

function ReferenceAdmin({ collection }: { collection: "wards" | "departments" }) {
  const endpoint = `/api/admin/${collection}`;
  const refresh = [endpoint, "/api/reference", "/api/admin/audit", "/api/intelligence/"];
  const result = useQuery(read<Items<Required<Choice>>>(endpoint));
  const create = useWrite((name: string) => api<Choice>(endpoint, "POST", { name }), refresh);
  const edit = useWrite(({ id, name, active }: { id: number; name?: string; active?: boolean }) => api<Choice>(`${endpoint}/${id}`, "PATCH", { name, active }), refresh);
  const remove = useWrite((id: number) => api<void>(`${endpoint}/${id}`, "DELETE"), refresh);
  const [editing, setEditing] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<number | null>(null);
  const singular = collection === "wards" ? "ward" : "department";
  const busy = create.isPending || edit.isPending || remove.isPending;
  return <Panel title={label(collection)}>
    <form className="rs-form" onSubmit={(event) => {
      event.preventDefault();
      const form = event.currentTarget;
      create.mutate(textField(new FormData(form), "name").trim(), { onSuccess: () => form.reset() });
    }}>
      <label>New {singular} name<input name="name" minLength={2} maxLength={100} required /></label>
      <button className="rs-btn rs-btn-primary" disabled={busy}>{create.isPending ? "Adding…" : `Add ${singular}`}</button>
      <Failure error={create.error} />
    </form>
    {result.isPending && <Loading />}
    <Failure error={result.error} retry={() => void result.refetch()} />
    <Failure error={edit.error || remove.error} />
    {result.data && (result.data.items.length ? <ul className="rs-timeline">{result.data.items.map((item) => <li key={item.id} className="rs-admin-row">
      <div className="rs-admin-row-head">
        <h3>{item.name} <StatusPill status={item.active ? "active" : "inactive"} /></h3>
        <div className="rs-actions">
          <button className="rs-btn rs-btn-secondary" disabled={busy} onClick={() => { setConfirm(null); setEditing(editing === item.id ? null : item.id); }}>{editing === item.id ? "Cancel rename" : "Rename"}</button>
          {item.active ? <button className="rs-btn rs-btn-secondary" disabled={busy} onClick={() => { setEditing(null); setConfirm(item.id); }}>Deactivate</button> :
            <button className="rs-btn rs-btn-secondary" disabled={busy} onClick={() => edit.mutate({ id: item.id, active: true })}>Reactivate</button>}
        </div>
      </div>
      {editing === item.id && <form className="rs-form" onSubmit={(event) => {
        event.preventDefault();
        const name = textField(new FormData(event.currentTarget), "name").trim();
        if (name === item.name) { setEditing(null); return; }
        edit.mutate({ id: item.id, name }, { onSuccess: () => setEditing(null) });
      }}>
        <label>{label(singular)} name<input name="name" defaultValue={item.name} minLength={2} maxLength={100} required /></label>
        <button className="rs-btn rs-btn-primary" disabled={busy}>Save name</button>
      </form>}
      {confirm === item.id && <div className="rs-form">
        <p>Deactivate {item.name} for new complaints?</p>
        <div className="rs-actions">
          <button className="rs-btn rs-btn-danger" disabled={busy} onClick={() => remove.mutate(item.id, { onSuccess: () => setConfirm(null) })}>Confirm deactivation</button>
          <button className="rs-btn rs-btn-secondary" disabled={busy} onClick={() => setConfirm(null)}>Cancel</button>
        </div>
      </div>}
    </li>)}</ul> : <Empty>No {collection} are configured.</Empty>)}
  </Panel>;
}

type AuditRow = {
  id: number;
  actor_id: number | null;
  action: string;
  entity_type: string;
  entity_id: number | null;
  detail: Record<string, unknown> | null;
  created_at: string;
};

function Audit() {
  const [page, setPage] = useState(1);
  const result = useQuery(read<Page<AuditRow>>(queryPath("/api/admin/audit", { page, page_size: 25 })));
  return <Panel title="Audit log">
    {result.isPending && <Loading />}
    <Failure error={result.error} retry={() => void result.refetch()} />
    {result.data && (result.data.items.length ? <div className="rs-table-wrap" tabIndex={0} aria-label="Audit log table"><table className="rs-table">
      <thead><tr><th scope="col">Time</th><th scope="col">Action</th><th scope="col">Actor</th><th scope="col">Record</th><th scope="col">Details</th></tr></thead>
      <tbody>{result.data.items.map((item) => <tr key={item.id}><td>{timestamp(item.created_at)}</td><td>{item.action}</td><td>{item.actor_id ?? "System"}</td><td>{label(item.entity_type)} {item.entity_id === null ? "" : `#${item.entity_id}`}</td><td>{item.detail && Object.keys(item.detail).length ? <details className="rs-details"><summary>View details</summary><pre>{JSON.stringify(item.detail, null, 2)}</pre></details> : "—"}</td></tr>)}</tbody>
    </table></div> : <Empty>No audit entries are available.</Empty>)}
    {result.data && (result.data.total > result.data.page_size || page > 1) && <PageControls page={page} size={result.data.page_size} total={result.data.total} change={setPage} />}
  </Panel>;
}
