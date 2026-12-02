const base = (import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');

export type Dataset = { id: number; name: string; task_count: number; source: string };
export type Baseline = { id: number; name: string; dataset_id: number };
export type Quality = {
  tasks: number; annotated_tasks: number; annotations: number; completeness: number;
  pair_agreement: number | null; compared_pairs: number; source: string;
  disagreements: { task_id: number; labels: Record<string, number> }[];
};
export type Feature = {
  method: string | null; reason: string | null; statistic: number | null; adjusted_p_value: number | null;
  wasserstein: number | null; total_variation: number | null; detected: boolean | null;
  reference_count: number; current_count: number;
};
export type DriftRun = {
  id: number; status: string; source: string; reference_source: string; created_at: string; alpha: number;
  features: Record<string, Feature>; detected_count: number; assessed_count: number; current_only_features: string[];
};
export type SelectionRun = {
  id: number; source: string; created_at: string; strategy: string; budget: number; status: string;
  missing_input_count: number; selected: { task_id: number; score: number; uncertainty: number | null; diversity: number | null }[];
};
export type Alert = { id: number; run_id: number; status: 'active' | 'acknowledged' | 'resolved' };

export async function request<T>(project: number, path: string, options: {
  method?: 'POST' | 'PATCH'; data?: unknown; token?: string; signal?: AbortSignal;
} = {}): Promise<T> {
  const { method, data, token, signal } = options;
  const headers = new Headers();
  if (token) headers.set('Authorization', `Bearer ${token}`);
  if (data !== undefined) headers.set('Content-Type', 'application/json');
  const response = await fetch(`${base}/api/projects/${project}/${path}`, {
    method, headers, signal, body: data === undefined ? undefined : JSON.stringify(data),
  });
  const body = await response.json();
  if (!response.ok) {
    throw new Error(Array.isArray(body.detail)
      ? body.detail.slice(0, 5).map((error: { loc: string[]; msg: string }) => `${error.loc.slice(1).join('.')}: ${error.msg}`).join(' · ')
      : body.detail || `Request failed (${response.status})`);
  }
  return body as T;
}

export function parseSnapshot(text: string, jsonLines: boolean): unknown {
  if (!jsonLines) return JSON.parse(text);
  const [metadata, ...tasks] = text.split(/\r?\n/).filter((line) => line.trim()).map((line) => JSON.parse(line));
  if (!metadata || typeof metadata !== 'object' || Array.isArray(metadata) || 'tasks' in metadata || !tasks.length) {
    throw new Error('JSONL needs one metadata line followed by task objects');
  }
  return { ...metadata, tasks };
}

export function saveJson(name: string, value: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }));
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = name;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const formatNumber = (value: number | null) => value === null ? 'Unavailable' : value.toPrecision(4);
