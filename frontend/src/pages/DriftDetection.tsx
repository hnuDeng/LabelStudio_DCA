import { useState } from 'react';
import { DatasetPicker, LoadMessage } from './WorkbenchControls';
import { formatNumber, request, saveJson } from './workbenchClient';
import type { Alert, Baseline, Dataset, DriftRun } from './workbenchClient';
import { useAction, useProject, useResource } from './workbenchState';

const statuses: Record<string, string> = { detected: 'Drift detected', no_detection: 'No significant drift detected', insufficient: 'Insufficient data' };

function RunDetail({ run }: { run: DriftRun }) {
  return <section className="card workbench-section">
    <div className="workbench-controls">
      <h2>Run #{run.id} · {statuses[run.status]}</h2>
      <button className="btn btn-outline" onClick={() => saveJson(`drift-report-${run.id}.json`, run)}>Export report</button>
    </div>
    <p>{run.detected_count} of {run.assessed_count} assessed features detected at α = {run.alpha} after Holm correction.</p>
    <p>Reference: {run.reference_source === 'synthetic' ? 'Synthetic demo' : 'Imported'} · Current: {run.source === 'synthetic' ? 'Synthetic demo' : 'Imported'}</p>
    <div className="workbench-scroll"><table>
      <thead><tr><th>Feature</th><th>Ref / current</th><th>Test statistic</th><th>Holm p</th><th>Effect size</th><th>Result</th></tr></thead>
      <tbody>{Object.entries(run.features).map(([name, feature]) => <tr key={name}>
        <th scope="row">{name}<br /><small>{feature.method?.replaceAll('_', ' ')}</small></th>
        <td>{feature.reference_count} / {feature.current_count}</td><td>{formatNumber(feature.statistic)}</td>
        <td>{formatNumber(feature.adjusted_p_value)}</td>
        <td>{feature.wasserstein === null
          ? feature.total_variation === null ? 'Unavailable' : `TV ${formatNumber(feature.total_variation)}`
          : `W₁ ${formatNumber(feature.wasserstein)}`}</td>
        <td>{feature.detected === null ? feature.reason : feature.detected ? 'Detected' : 'Not detected'}</td>
      </tr>)}</tbody>
    </table></div>
    {run.current_only_features.length > 0 && <p>Current-only features: {run.current_only_features.join(', ')}</p>}
  </section>;
}

export default function DriftDetection() {
  const { projectId, token } = useProject();
  const [revision, setRevision] = useState(0);
  const datasets = useResource<Dataset[]>('datasets');
  const baselines = useResource<Baseline[]>('drift-baselines', revision);
  const runs = useResource<DriftRun[]>('drift-runs', revision);
  const alerts = useResource<Alert[]>('alerts', revision);
  const [reference, setReference] = useState<number | null>(null);
  const [name, setName] = useState('');
  const [baseline, setBaseline] = useState<number | null>(null);
  const [current, setCurrent] = useState<number | null>(null);
  const [report, setReport] = useState<DriftRun | null>(null);
  const action = useAction();
  const update = () => setRevision((version) => version + 1);
  const usedReference = baselines?.data?.find((item) => item.id === baseline)?.dataset_id;
  return <div className="workbench-stack">
    <section className="card workbench-section">
      <h2>Compare dataset snapshots</h2>
      {!token && <p>Enter the operator token to create baselines and comparisons.</p>}
      <LoadMessage state={datasets} />
      {datasets?.data?.length === 0 && <p>Import two datasets in Dashboard to begin.</p>}
      <form className="workbench-controls" onSubmit={(event) => {
        event.preventDefault();
        if (reference === null) return;
        void action.run(async () => {
          const result = await request<Baseline>(projectId, 'drift-baselines', { method: 'POST', data: { dataset_id: reference, name }, token });
          setBaseline(result.id);
          setCurrent(null);
          update();
        });
      }}>
        <DatasetPicker datasets={datasets?.data ?? []} value={reference} onChange={setReference} label="Reference snapshot" />
        <label className="workbench-field">Baseline name<input required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} /></label>
        <button className="btn btn-outline" disabled={!token || action.pending || reference === null}>Save baseline</button>
      </form>
      {baselines?.error && <p role="alert">{baselines.error}</p>}
      <form className="workbench-controls" onSubmit={(event) => {
        event.preventDefault();
        if (baseline === null || current === null) return;
        void action.run(async () => {
          setReport(await request<DriftRun>(projectId, 'drift-runs', { method: 'POST', data: { baseline_id: baseline, dataset_id: current }, token }));
          update();
        });
      }}>
        <label className="workbench-field">Saved baseline
          <select required value={baseline ?? ''} onChange={(event) => { setBaseline(Number(event.target.value)); setCurrent(null); }}>
            <option value="" disabled>Choose a baseline</option>
            {baselines?.data?.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </label>
        <DatasetPicker datasets={(datasets?.data ?? []).filter((item) => item.id !== usedReference)}
          value={current} onChange={setCurrent} label="Current snapshot" />
        <button className="btn btn-outline" disabled={!token || action.pending || baseline === null || current === null}>Run comparison</button>
      </form>
      {action.pending && <p role="status">Saving workbench changes…</p>}
      {action.error && <p role="alert">{action.error}</p>}
    </section>
    {report && <RunDetail run={report} />}
    <section className="card workbench-section">
      <h2>Run history</h2>
      <LoadMessage state={runs} />
      {runs?.data?.length === 0 && <p>No comparisons yet.</p>}
      <ul className="workbench-records">{runs?.data?.map((run) => <li key={run.id}>
        <button className="btn btn-outline" onClick={() => setReport(run)}>Run #{run.id}</button>
        <span>{statuses[run.status]}</span><time dateTime={run.created_at}>{new Date(run.created_at).toLocaleString()}</time>
      </li>)}</ul>
    </section>
    <section className="card workbench-section">
      <h2>Alerts</h2>
      <LoadMessage state={alerts} />
      {alerts?.data?.length === 0 && <p>No alerts for this project.</p>}
      <ul className="workbench-records">{alerts?.data?.map((alert) => <li key={alert.id}>
        <span>Run #{alert.run_id} · {alert.status}</span>
        {alert.status !== 'resolved' && <button className="btn btn-outline" disabled={!token || action.pending} onClick={() => action.run(async () => {
          await request(projectId, `alerts/${alert.id}`, {
            method: 'PATCH', token, data: { status: alert.status === 'active' ? 'acknowledged' : 'resolved' },
          });
          update();
        })}>{alert.status === 'active' ? 'Acknowledge' : 'Resolve'}</button>}
      </li>)}</ul>
    </section>
  </div>;
}
