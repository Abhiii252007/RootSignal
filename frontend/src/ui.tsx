import { useEffect, type ReactNode } from "react";
import { Link } from "react-router";
import { AlertCircle, ArrowLeft, ArrowRight } from "lucide-react";
import { ApiError, statuses, type Choice, type Status } from "./api";

export function Heading({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  useEffect(() => {
    document.title = title.endsWith("RootSignal") ? title : `${title} | RootSignal`;
  }, [title]);
  return <header className="rs-heading">
    <div><h1>{title}</h1>{children && <p>{children}</p>}</div>
    {action}
  </header>;
}

export function ErrorPage({ status }: { status: 403 | 500 }) {
  return <main className="rs-main">
    <Panel>
      <p className="rs-muted">Error {status}</p>
      <Heading title={status === 403 ? "Access restricted" : "Something went wrong"}>
        {status === 403 ? "This page requires a different role." : "RootSignal could not load this page. Try again in a moment."}
      </Heading>
      <a href="/" className="rs-btn rs-btn-primary">Return to dashboard</a>
    </Panel>
  </main>;
}

export function Panel({ children, title, className = "" }: { children: ReactNode; title?: string; className?: string }) {
  return <section className={`rs-panel ${className}`}>{title && <h2>{title}</h2>}{children}</section>;
}

export function Failure({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null;
  const fields = error instanceof ApiError ? error.detail.fields : undefined;
  return <div className="rs-state rs-error" role="alert">
    <AlertCircle size={19} aria-hidden="true" />
    <div>
      <p>{error instanceof TypeError ? "Could not reach RootSignal. Check your connection and try again." : error instanceof Error ? error.message : "Something went wrong."}</p>
      {fields && <ul>{Object.entries(fields).map(([field, message]) => <li key={field}>{label(field)}. {message}</li>)}</ul>}
      {retry && <button className="rs-btn rs-btn-secondary" type="button" onClick={retry}>Try again</button>}
      {error instanceof ApiError && error.status === 500 && <Link to="/500">Server error details</Link>}
    </div>
  </div>;
}

export function Loading() {
  return <div className="rs-skeleton" role="status">
    <span className="sr-only">Loading…</span>
    <span aria-hidden="true" /><span aria-hidden="true" /><span aria-hidden="true" />
  </div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="rs-state rs-empty">{children}</p>;
}

export function Notice({ children }: { children: ReactNode }) {
  return <p className="rs-state rs-notice" role="status">{children}</p>;
}

export function PageControls({ page, size, total, change }: { page: number; size: number; total: number; change: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / size));
  return <nav aria-label="Pagination" className="rs-pagination">
    <button type="button" className="rs-btn rs-btn-secondary" disabled={page <= 1} onClick={() => change(page - 1)}>
      <ArrowLeft size={16} aria-hidden="true" /> Previous
    </button>
    <span>Page {page} of {pages}</span>
    <button type="button" className="rs-btn rs-btn-secondary" disabled={page >= pages} onClick={() => change(page + 1)}>
      Next <ArrowRight size={16} aria-hidden="true" />
    </button>
  </nav>;
}

export function Back({ to, children }: { to: string; children: ReactNode }) {
  return <Link className="rs-back" to={to}><ArrowLeft size={16} aria-hidden="true" />{children}</Link>;
}

export function Choices({ name, title, choices, value, empty = "Choose…", required, onChange }:
  { name: string; title: string; choices: Choice[]; value?: number | string | null; empty?: string; required?: boolean; onChange?: (value: string) => void }) {
  return <label>{title}<select name={name} defaultValue={value ?? ""} required={required} onChange={onChange ? (event) => onChange(event.target.value) : undefined}>
    <option value="">{empty}</option>
    {choices.map((item) => <option key={item.id} value={item.id}>{item.name}{item.active === false ? " (inactive)" : ""}</option>)}
  </select></label>;
}

export function StatusSelect({ name = "status", title = "Status", value, empty }: { name?: string; title?: string; value?: string; empty?: string }) {
  return <label>{title}<select name={name} defaultValue={value ?? ""}>
    {empty && <option value="">{empty}</option>}
    {statuses.map((status) => <option key={status} value={status}>{label(status)}</option>)}
  </select></label>;
}

export function StatusPill({ status }: { status: Status | string }) {
  return <span className="rs-pill" data-status={status}>{label(status)}</span>;
}

export function label(value: string) {
  const words = value.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function choiceName(choices: Choice[] | undefined, id: number) {
  return choices?.find((choice) => choice.id === id)?.name ?? `#${id}`;
}

export const date = (value: string) => new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" }).format(new Date(value));
export const timestamp = (value: string) => new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
export const percent = (value: number | null) => value === null ? "—" : new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 }).format(value);
export const number = (value: number) => new Intl.NumberFormat().format(value);
export const textField = (values: FormData, key: string) => String(values.get(key) ?? "");
export const positiveId = (value: string | undefined) => value && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value)) ? Number(value) : null;
