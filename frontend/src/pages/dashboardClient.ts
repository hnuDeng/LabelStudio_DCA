export type Report = {
  project_id: number;
  has_data: true;
  report_id: number;
  completeness_score: number;
  tasks_analyzed: number;
  annotations_analyzed: number;
  created_at: string;
};

export type DashboardState =
  | { kind: 'loading' }
  | { kind: 'empty' }
  | { kind: 'error'; message: string }
  | { kind: 'data'; report: Report };

export async function loadQualityReport(
  projectId: number,
  baseUrl = import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
  signal?: AbortSignal,
): Promise<DashboardState> {
  try {
    const response = await fetch(`${baseUrl}/api/projects/${projectId}/quality-report`, { signal });
    if (!response.ok) throw new Error(`Server returned ${response.status}`);
    const data = await response.json();
    if (data.project_id !== projectId || typeof data.has_data !== 'boolean') throw new Error('Invalid report response');
    if (!data.has_data) return { kind: 'empty' };
    if (
      !Number.isFinite(data.completeness_score)
      || !Number.isInteger(data.tasks_analyzed)
      || !Number.isInteger(data.annotations_analyzed)
      || typeof data.created_at !== 'string'
      || !Number.isInteger(data.report_id)
    ) {
      throw new Error('Invalid report response');
    }
    return { kind: 'data', report: data as Report };
  } catch (error) {
    return { kind: 'error', message: error instanceof Error ? error.message : 'Unable to load report' };
  }
}
