import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { Download, FilePlus, Plus } from "lucide-react";
import { api, download, fileBody, queryPath, read, useReference, useWrite, type Complaint, type ComplaintDetail, type Page, type Reference } from "./api";
import { useUser } from "./app";
import { Back, Choices, choiceName, Empty, Failure, Heading, Loading, Notice, PageControls, Panel, positiveId, StatusPill, StatusSelect, textField, timestamp } from "./ui";

const path = "/api/complaints";
const refresh = [path, "/api/intelligence/"];
const filterNames = ["q", "status", "ward_id", "department_id", "cluster_id", "repeat_only", "date_from", "date_to", "sort"] as const;

export function ComplaintList() {
  const staff = useUser().role !== "citizen";
  const [search, setSearch] = useSearchParams();
  const reference = useReference();
  const filters = Object.fromEntries(filterNames.map((name) => [name, search.get(name) ?? ""]));
  const page = positiveId(search.get("page") ?? undefined) ?? 1;
  const list = useQuery(read<Page<Complaint>>(queryPath(path, { ...filters, page, page_size: 25 })));
  const exportCsv = useWrite(() => download(queryPath(path + "/export", filters), "complaints.csv"));
  const data = list.data;
  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const values = new URLSearchParams();
    for (const name of filterNames) {
      const value = textField(form, name).trim();
      if (value) values.set(name, value);
    }
    setSearch(values);
  }
  return <>
    <Heading title={staff ? "Complaints" : "My complaints"} action={<Link to="/complaints/new" className="rs-btn rs-btn-primary"><Plus size={18} aria-hidden="true" /> New complaint</Link>}>
      {staff ? "Review and manage the municipal queue." : "Track complaints you’ve submitted."}
    </Heading>
    <Panel title="Filter complaints">
      <Failure error={reference.error} retry={() => void reference.refetch()} />
      <form key={JSON.stringify(filters) + Boolean(reference.data)} className="rs-form" onSubmit={apply}>
        <div className="rs-filters">
          <label>Search<input name="q" type="search" maxLength={10000} defaultValue={filters.q} placeholder="Search complaint text" /></label>
          <StatusSelect value={filters.status} empty="All statuses" />
          <Choices name="ward_id" title="Ward" choices={reference.data?.wards ?? []} value={filters.ward_id} empty="All wards" />
          <Choices name="department_id" title="Department" choices={reference.data?.departments ?? []} value={filters.department_id} empty="All departments" />
          <label>From date<input name="date_from" type="date" defaultValue={filters.date_from} /></label>
          <label>To date<input name="date_to" type="date" defaultValue={filters.date_to} /></label>
          <label>Sort<select name="sort" defaultValue={filters.sort || "newest"}><option value="newest">Newest first</option><option value="oldest">Oldest first</option><option value="status">Status</option></select></label>
          {staff && <label>Cluster ID<input name="cluster_id" type="number" min={1} defaultValue={filters.cluster_id} /></label>}
        </div>
        {staff && <label className="rs-inline"><input name="repeat_only" type="checkbox" value="true" defaultChecked={filters.repeat_only === "true"} /> Repeat candidates only</label>}
        <div className="rs-actions">
          <button className="rs-btn rs-btn-primary">Apply filters</button>
          <button className="rs-btn rs-btn-secondary" type="button" onClick={(event) => { event.currentTarget.form?.reset(); setSearch(new URLSearchParams()); }}>Clear filters</button>
          {staff && <button className="rs-btn rs-btn-secondary" type="button" disabled={exportCsv.isPending} onClick={() => exportCsv.mutate(undefined)}><Download size={17} aria-hidden="true" /> {exportCsv.isPending ? "Exporting…" : "Export CSV"}</button>}
        </div>
        <Failure error={exportCsv.error} />
      </form>
    </Panel>
    <Panel title={data ? `Results (${data.total})` : "Results"}>
      {list.isPending && <Loading />}
      <Failure error={list.error} retry={() => void list.refetch()} />
      {data?.items.length ? <Queue key={search.toString()} data={data.items} staff={staff} reference={reference.data} /> : data && <Empty>No complaints match these filters.</Empty>}
      {data && (data.total > data.page_size || data.page > 1) && <PageControls page={data.page} size={data.page_size} total={data.total} change={(next) => setSearch(queryPath("", { ...filters, page: next }))} />}
    </Panel>
  </>;
}

function Queue({ data, staff, reference }: { data: Complaint[]; staff: boolean; reference?: Reference }) {
  const [selected, setSelected] = useState<number[]>([]);
  const [message, setMessage] = useState("");
  const bulk = useWrite((body: { ids: number[]; status?: string; assignee_id?: number | null }) =>
    api<{ updated: number }>(path + "/bulk", "POST", body), refresh);
  const ids = selected.filter((id) => data.some((item) => item.id === id));
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const status = textField(values, "status");
    const assignee = textField(values, "assignee_id");
    if (!status && !assignee) {
      setMessage("Choose a status or an assignee.");
      return;
    }
    setMessage("");
    bulk.mutate({ ids, ...(status && { status }), ...(assignee && { assignee_id: assignee === "none" ? null : Number(assignee) }) }, {
      onSuccess: ({ updated }) => { setSelected([]); setMessage(`Updated ${updated} complaint(s).`); form.reset(); },
    });
  }
  return <>
    {staff && <form className="rs-form" onSubmit={submit}>
      <div className="rs-actions rs-align-end">
        <StatusSelect title="Update selected status" empty="Keep current status" />
        <label>Update selected assignee<select name="assignee_id" defaultValue="">
          <option value="">Keep current assignee</option>
          <option value="none">Unassign</option>
          {reference?.officers.map((officer) => <option key={officer.id} value={officer.id}>{officer.name}</option>)}
        </select></label>
        <button className="rs-btn rs-btn-primary" disabled={!ids.length || bulk.isPending}>{bulk.isPending ? "Updating…" : `Update selected (${ids.length})`}</button>
      </div>
      {message && <Notice>{message}</Notice>}
      <Failure error={bulk.error} />
    </form>}
    <div className="rs-table-wrap" tabIndex={0} aria-label="Complaint results table">
      <table className="rs-table">
        <thead><tr>{staff && <th scope="col"><input type="checkbox" aria-label="Select all complaints on this page" checked={ids.length === data.length} onChange={(e) => setSelected(e.target.checked ? data.map((item) => item.id) : [])} /></th>}<th scope="col">Complaint</th><th scope="col">Status</th><th scope="col">Department</th><th scope="col">Ward</th><th scope="col">Filed</th></tr></thead>
        <tbody>{data.map((item) => <tr key={item.id}>
          {staff && <td><input type="checkbox" aria-label={`Select complaint ${item.id}`} checked={ids.includes(item.id)} onChange={(e) => setSelected((current) => e.target.checked ? [...current, item.id] : current.filter((id) => id !== item.id))} /></td>}
          <td><Link className="rs-table-link" to={`/complaints/${item.id}`}><small>#{item.id}</small><span>{item.text}</span></Link></td>
          <td><StatusPill status={item.status} /></td>
          <td>{choiceName(reference?.departments, item.department_id)}</td>
          <td>{choiceName(reference?.wards, item.ward_id)}</td>
          <td>{timestamp(item.created_at)}</td>
        </tr>)}</tbody>
      </table>
    </div>
  </>;
}
function ComplaintFields({ reference, item }: { reference: Reference; item?: Complaint }) {
  return <>
    <label>Complaint description<textarea name="text" maxLength={10000} required rows={5} defaultValue={item?.text} /></label>
    <div className="rs-grid-two">
      <Choices name="department_id" title="Department" choices={reference.departments.filter((choice) => choice.active || choice.id === item?.department_id)} value={item?.department_id} required />
      <Choices name="ward_id" title="Ward" choices={reference.wards.filter((choice) => choice.active || choice.id === item?.ward_id)} value={item?.ward_id} required />
    </div>
  </>;
}

function complaintFields(form: FormData) {
  return { text: textField(form, "text").trim(), department_id: Number(form.get("department_id")), ward_id: Number(form.get("ward_id")) };
}

export function ComplaintCreate() {
  const reference = useReference();
  const navigate = useNavigate();
  const create = useWrite((values: FormData) => api<Complaint>(path, "POST", complaintFields(values)), refresh);
  return <>
    <Back to="/complaints">Complaints</Back>
    <Heading title="New complaint">Describe the issue and where it happened.</Heading>
    <Panel>
      {reference.isPending && <Loading />}
      <Failure error={reference.error} retry={() => void reference.refetch()} />
      {reference.data && <form className="rs-form" onSubmit={(event) => {
        event.preventDefault();
        create.mutate(new FormData(event.currentTarget), { onSuccess: (item) => navigate(`/complaints/${item.id}`, { state: { created: true } }) });
      }}>
        <ComplaintFields reference={reference.data} />
        <Failure error={create.error} />
        <button className="rs-btn rs-btn-primary" disabled={create.isPending}>{create.isPending ? "Submitting…" : "Submit complaint"}</button>
      </form>}
    </Panel>
  </>;
}

export function ComplaintView() {
  const id = positiveId(useParams().id);
  const detail = useQuery(read<ComplaintDetail>(`${path}/${id}`, id !== null));
  return <>
    <Back to="/complaints">Complaints</Back>
    <Heading title={id !== null ? `Complaint #${id}` : "Complaint not found"} />
    {id !== null && detail.isPending && <Loading />}
    <Failure error={detail.error} retry={() => void detail.refetch()} />
    {detail.data && <ComplaintRecord key={detail.data.id} item={detail.data} />}
  </>;
}

function ComplaintRecord({ item }: { item: ComplaintDetail }) {
  const staff = useUser().role !== "citizen";
  const reference = useReference();
  const navigate = useNavigate();
  const endpoint = `${path}/${item.id}`;
  const edit = useWrite((body: object) => api<Complaint>(endpoint, "PATCH", body), refresh);
  const post = useWrite((text: string) => api(endpoint + "/comments", "POST", { text }), refresh);
  const attachment = useWrite((file: File) => api<Complaint>(endpoint + "/attachment", "POST", fileBody(file)), refresh);
  const getFile = useWrite(() => download(endpoint + "/attachment", item.attachment_name ?? "attachment"));
  const remove = useWrite(() => api<void>(endpoint, "DELETE"), refresh);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const editable = staff || item.status === "open";

  return <>
    <Panel>
      <div className="rs-actions"><StatusPill status={item.status} /> <span className="rs-muted">Filed {timestamp(item.created_at)}</span></div>
      <p className="rs-description">{item.text}</p>
      <dl className="rs-facts">
        <div><dt>Department</dt><dd>{choiceName(reference.data?.departments, item.department_id)}</dd></div>
        <div><dt>Ward</dt><dd>{choiceName(reference.data?.wards, item.ward_id)}</dd></div>
        {staff && <div><dt>Assigned to</dt><dd>{item.assignee_id === null ? "Unassigned" : choiceName(reference.data?.officers, item.assignee_id)}</dd></div>}
        {item.resolved_at && <div><dt>Resolved</dt><dd>{timestamp(item.resolved_at)}</dd></div>}
      </dl>
      {staff && <div className="rs-actions">
        {item.cluster_id !== null && <Link to={`/clusters/${item.cluster_id}`}>View cluster</Link>}
        {item.repeat_of_id !== null && <Link to={`/complaints/${item.repeat_of_id}`}>Possible repeat of #{item.repeat_of_id}</Link>}
      </div>}
      <Failure error={reference.error} retry={() => void reference.refetch()} />
      {editable && reference.data && <>
        <button type="button" className="rs-btn rs-btn-secondary" onClick={() => setEditing(!editing)}>{editing ? "Close editor" : "Edit complaint"}</button>
        {editing && <form className="rs-form" onSubmit={(event) => {
          event.preventDefault();
          const fields = new FormData(event.currentTarget);
          const values = complaintFields(fields);
          const changes: Record<string, string | number> = {};
          for (const field of ["text", "ward_id", "department_id"] as const) {
            if (values[field] !== item[field]) changes[field] = values[field];
          }
          if (!Object.keys(changes).length) { setEditing(false); return; }
          edit.mutate(changes, { onSuccess: () => setEditing(false) });
        }}>
          <ComplaintFields reference={reference.data} item={item} />
          <button className="rs-btn rs-btn-primary" disabled={edit.isPending}>Save complaint</button>
        </form>}
      </>}
    </Panel>
    {staff && <Panel title="Status and assignment">
      <form key={`${item.status}-${item.assignee_id}-${Boolean(reference.data)}`} className="rs-form" onSubmit={(event) => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        const status = textField(fields, "status");
        const assignee = textField(fields, "assignee_id");
        const assigneeId = assignee ? Number(assignee) : null;
        const changes: Record<string, number | string | null> = {};
        if (status !== item.status) changes.status = status;
        if (reference.data && assigneeId !== item.assignee_id) changes.assignee_id = assigneeId;
        if (Object.keys(changes).length) edit.mutate(changes);
      }}>
        <div className="rs-grid-two">
          <StatusSelect value={item.status} />
          {reference.data && <Choices name="assignee_id" title="Assignee" choices={item.assignee_id && !reference.data.officers.some((officer) => officer.id === item.assignee_id) ? [...reference.data.officers, { id: item.assignee_id, name: `Current assignee #${item.assignee_id}`, active: false }] : reference.data.officers} value={item.assignee_id} empty="Unassigned" />}
        </div>
        <button className="rs-btn rs-btn-primary" disabled={edit.isPending}>{edit.isPending ? "Saving…" : "Save status and assignment"}</button>
      </form>
    </Panel>}
    <Failure error={edit.error} />
    <div className="rs-grid-two">
      <Panel title="Comments">
        {item.comments.length ? <ul className="rs-timeline">{item.comments.map((comment) => <li key={comment.id}><p>{comment.text}</p><small>{comment.author_id === item.citizen_id ? "Reporter" : "Municipal staff"} · {timestamp(comment.created_at)}</small></li>)}</ul> : <Empty>No comments yet.</Empty>}
        <form className="rs-form" onSubmit={(event) => {
          event.preventDefault();
          const form = event.currentTarget;
          post.mutate(textField(new FormData(form), "text").trim(), { onSuccess: () => form.reset() });
        }}>
          <label>Add a comment<textarea name="text" maxLength={4000} required rows={3} /></label>
          <Failure error={post.error} />
          <button className="rs-btn rs-btn-primary" disabled={post.isPending}>{post.isPending ? "Posting…" : "Post comment"}</button>
        </form>
      </Panel>
      <Panel title="Status history">
        {item.status_history.length ? <ol className="rs-timeline">{item.status_history.map((change) => <li key={change.id}>
          <div className="rs-actions">{change.previous_status && <><StatusPill status={change.previous_status} /><span aria-label="changed to">→</span></>}<StatusPill status={change.status} /></div>
          <small>{change.actor_name || `User #${change.actor_id}`} · {timestamp(change.created_at)}</small>
        </li>)}</ol> : <Empty>No status history is available.</Empty>}
      </Panel>
    </div>
    <Panel title="Attachment">
      {item.attachment_name ? <button className="rs-btn rs-btn-secondary" disabled={getFile.isPending} onClick={() => getFile.mutate(undefined)}><Download size={17} aria-hidden="true" /> {item.attachment_name}</button> : <Empty>No attachment uploaded.</Empty>}
      <Failure error={getFile.error} />
      {editable && <form className="rs-form" onSubmit={(event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const file = new FormData(form).get("file");
        if (file instanceof File && file.name) attachment.mutate(file, { onSuccess: () => form.reset() });
      }}>
        <label>{item.attachment_name ? "Replace attachment" : "Choose attachment"}<input name="file" type="file" accept=".jpg,.jpeg,.png,.pdf" required /></label>
        <p className="rs-muted">PNG, JPEG, or PDF. Maximum 2 MB.</p><Failure error={attachment.error} />
        <button className="rs-btn rs-btn-secondary" disabled={attachment.isPending}><FilePlus size={17} aria-hidden="true" /> {attachment.isPending ? "Uploading…" : "Upload attachment"}</button>
      </form>}
    </Panel>
    {staff && <Panel title="Remove complaint">
      {deleteOpen ? <>
        <p>Remove this complaint from the active queue?</p>
        <div className="rs-actions"><button className="rs-btn rs-btn-danger" disabled={remove.isPending} onClick={() => remove.mutate(undefined, { onSuccess: () => navigate("/complaints") })}>{remove.isPending ? "Removing…" : "Confirm removal"}</button>
        <button className="rs-btn rs-btn-secondary" disabled={remove.isPending} onClick={() => setDeleteOpen(false)}>Cancel</button></div>
      </> : <button className="rs-btn rs-btn-secondary" onClick={() => setDeleteOpen(true)}>Remove complaint</button>}
      <Failure error={remove.error} />
    </Panel>}
  </>;
}
