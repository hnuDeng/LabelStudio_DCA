import type { DashboardState } from './dashboardClient';

export function DashboardView({ state }: { state: DashboardState }) {
  if (state.kind === 'loading') return <p role="status">Loading quality report…</p>;
  if (state.kind === 'empty') return <p>No quality report for this project yet.</p>;
  if (state.kind === 'error') return <p role="alert">Unable to load quality report: {state.message}</p>;
  const { report } = state;
  return <div className="card">
    <h2 className="card-title">Latest annotation event assessment</h2>
    <p>This report covers the task and annotation in one webhook event.</p>
    <dl className="workbench-metrics">
      <div><dt>Completeness</dt><dd>{(report.completeness_score * 100).toFixed(1)}%</dd></div>
      <div><dt>Tasks assessed</dt><dd>{report.tasks_analyzed}</dd></div>
      <div><dt>Annotations assessed</dt><dd>{report.annotations_analyzed}</dd></div>
    </dl>
    <p>Report #{report.report_id} · {report.created_at} UTC</p>
  </div>;
}
