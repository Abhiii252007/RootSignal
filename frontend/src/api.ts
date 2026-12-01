import { useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";

export type Role = "citizen" | "officer" | "admin";
export type User = { id: number; name: string; email: string; role: Role; active: boolean };
export type Choice = { id: number; name: string; active?: boolean };
export type Reference = { departments: Choice[]; wards: Choice[]; officers: Choice[] };
export type Page<T> = { items: T[]; total: number; page: number; page_size: number };
export type Items<T> = { items: T[] };

export const statuses = ["open", "in_progress", "resolved", "reopened"] as const;
export type Status = typeof statuses[number];

export type Complaint = {
  id: number;
  citizen_id: number;
  department_id: number;
  ward_id: number;
  assignee_id: number | null;
  text: string;
  status: Status;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  cluster_id: number | null;
  repeat_of_id: number | null;
  attachment_name: string | null;
};
export type ComplaintDetail = Complaint & {
  comments: { id: number; author_id: number; text: string; created_at: string }[];
  status_history: { id: number; actor_id: number; actor_name: string; previous_status: Status | null; status: Status; created_at: string }[];
};
export type Week = { week: string; count: number };
export type Overview = {
  total_complaints: number;
  cluster_count: number;
  repeat_count: number;
  repeat_rate: number | null;
  closure_quality: number | null;
  weekly: Week[];
};
export type Report = {
  problem: string;
  likely_root_cause: string;
  evidence?: { id: number; reason: string }[];
  confidence: number | string;
  recommended_action: string;
  priority: string;
  created_at: string;
  source?: string;
};
export type Cluster = {
  id: number;
  title: string;
  department_id: number;
  size: number;
  wards: { id: number; name: string; count: number }[];
  trend: number | string | Week[];
  repeat_rate: number | null;
  priority_score: number;
  keywords: string[];
  analysis: Report | null;
};
export type Feedback = { id: number; officer_id: number; decision: "confirm" | "reject"; note?: string | null; created_at: string };
export type ClusterDetail = Cluster & { members: Complaint[]; weekly: Week[]; feedback: Feedback[] };
export type Match = {
  cluster: Cluster | null;
  similar_count: number;
  tickets: { id?: number | null; text?: string | null; status: Status; ward_id: number }[];
};

type ErrorBody = { code?: string; message?: string; fields?: Record<string, string> };

export class ApiError extends Error {
  constructor(public status: number, public detail: ErrorBody) {
    super(detail.message || `Request failed (HTTP ${status}).`);
  }
}

type Method = "GET" | "POST" | "PATCH" | "DELETE";

async function request(path: string, method: Method = "GET", body?: unknown, signal?: AbortSignal) {
  if (!path.startsWith("/api/")) throw new Error("Expected a RootSignal API path.");
  const headers = new Headers();
  if (method !== "GET") headers.set("X-RootSignal-Request", "1");
  if (body !== undefined && !(body instanceof FormData)) headers.set("Content-Type", "application/json");
  const result = await fetch(path, {
    method,
    headers,
    credentials: "same-origin",
    body: body instanceof FormData ? body : JSON.stringify(body),
    signal,
  });
  if (!result.ok) {
    const payload = await result.json().catch(() => null);
    throw new ApiError(result.status, payload?.error ?? {});
  }
  return result;
}

export async function api<T>(path: string, method?: Method, body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await request(path, method, body, signal);
  return response.status === 204 ? undefined as T : await response.json() as T;
}

export function read<T>(path: string, enabled = true) {
  return { queryKey: [path] as const, queryFn: ({ signal }: { signal: AbortSignal }) => api<T>(path, "GET", undefined, signal), enabled };
}

export function useReference() {
  return useQuery(read<Reference>("/api/reference"));
}

export function useWrite<T, V>(write: (value: V) => Promise<T>, refresh: string[] = []) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: write,
    onSuccess: async () => {
      if (refresh.length) {
        await client.invalidateQueries({
          predicate: ({ queryKey }: { queryKey: QueryKey }) =>
            typeof queryKey[0] === "string" && refresh.some((prefix) => String(queryKey[0]).startsWith(prefix)),
        });
      }
    },
  });
}

export function queryPath(path: string, params: Record<string, string | number | boolean | undefined>) {
  const search = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(name, String(value));
  }
  return search.size ? `${path}?${search}` : path;
}

export function fileBody(file: File) {
  const data = new FormData();
  data.set("file", file);
  return data;
}

export async function download(path: string, name: string) {
  const response = await request(path);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
