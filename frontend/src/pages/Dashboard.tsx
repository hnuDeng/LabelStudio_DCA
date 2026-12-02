import { useEffect, useRef, useState } from 'react';
import { loadQualityReport } from './dashboardClient';
import type { DashboardState } from './dashboardClient';
import { parseSnapshot, request } from './workbenchClient';
import type { Dataset } from './workbenchClient';
import { useAction, useProject, useResource } from './workbenchState';
import { LoadMessage } from './WorkbenchControls';
import { DashboardView } from './DashboardView';

function SnapshotLibrary() {
  const { projectId, token } = useProject();
  const [revision, setRevision] = useState(0);
  const [message, setMessage] = useState('');
  const fileInput = useRef<HTMLInputElement>(null);
  const datasets = useResource<Dataset[]>('datasets', revision);
  const action = useAction();
  async function loadDemo(scenario: 'reference' | 'current') {
    const dataset = await request<Dataset>(projectId, 'datasets/demo/' + scenario, { method: 'POST', token });
    setMessage('Imported ' + dataset.name);
    setRevision((prior) => prior + 1);
  }
  return <section className="card workbench-section" aria-labelledby="datasets-title">
    <h2 id="datasets-title">Dataset snapshots</h2>
    <div className="workbench-controls">
      <button className="btn btn-outline" disabled={action.pending || !token} onClick={() => action.run(() => loadDemo('reference'))}>Add demo reference</button>
      <button className="btn btn-outline" disabled={action.pending || !token} onClick={() => action.run(() => loadDemo('current'))}>Add demo current batch</button>
    </div>
    <form className="workbench-controls" onSubmit={(event) => {
      event.preventDefault();
      const file = fileInput.current?.files?.[0];
      if (!file) return;
      void action.run(async () => {
        if (file.size > 20 * 1024 * 1024) throw new Error('Dataset files may be up to 20 MiB');
        const data = parseSnapshot(await file.text(), file.name.toLowerCase().endsWith('.jsonl'));
        const dataset = await request<Dataset>(projectId, 'datasets', { method: 'POST', token, data });
        setMessage('Imported ' + dataset.name);
        setRevision((prior) => prior + 1);
        if (fileInput.current) fileInput.current.value = '';
      });
    }}>
      <label className="workbench-field">Import a local snapshot
        <input ref={fileInput} type="file" accept=".json,.jsonl" required />
      </label>
      <button className="btn btn-outline" disabled={action.pending || !token} type="submit">Import</button>
    </form>
    {!token && <p>Enter the operator token to import datasets.</p>}
    {action.pending && <p role="status">Saving snapshot…</p>}
    {action.error ? <p role="alert">{action.error}</p> : message && <p role="status">{message}</p>}
    <LoadMessage state={datasets} />
    {datasets?.data?.length === 0 && <p>No datasets have been imported for this project.</p>}
    {Boolean(datasets?.data?.length) && <div className="workbench-scroll"><table>
      <thead><tr><th>Snapshot</th><th>Tasks</th><th>Source</th></tr></thead>
      <tbody>{datasets?.data?.map((dataset) => <tr key={dataset.id}>
        <td>#{dataset.id} {dataset.name}</td><td>{dataset.task_count}</td><td>{dataset.source === 'synthetic' ? 'Synthetic demo' : 'Imported'}</td>
      </tr>)}</tbody>
    </table></div>}
  </section>;
}

export default function Dashboard() {
  const { projectId } = useProject();
  const [state, setState] = useState<DashboardState>({ kind: 'loading' });
  useEffect(() => {
    const controller = new AbortController();
    loadQualityReport(projectId, undefined, controller.signal).then((result) => {
      if (!controller.signal.aborted) setState(result);
    });
    return () => controller.abort();
  }, [projectId]);
  return <div className="workbench-stack"><SnapshotLibrary /><DashboardView state={state} /></div>;
}
