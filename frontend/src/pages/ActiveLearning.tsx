import { useState } from 'react';
import { DatasetPicker, LoadMessage } from './WorkbenchControls';
import { formatNumber, request, saveJson } from './workbenchClient';
import type { Dataset, SelectionRun } from './workbenchClient';
import { useAction, useProject, useResource } from './workbenchState';

export default function ActiveLearning() {
  const { projectId, token } = useProject();
  const datasets = useResource<Dataset[]>('datasets');
  const [revision, setRevision] = useState(0);
  const history = useResource<SelectionRun[]>('selection-runs', revision);
  const [dataset, setDataset] = useState<number | null>(null);
  const [strategy, setStrategy] = useState('uncertainty');
  const [budget, setBudget] = useState(10);
  const [seed, setSeed] = useState(0);
  const [result, setResult] = useState<SelectionRun | null>(null);
  const action = useAction();
  return <div className="workbench-stack">
    <section className="card workbench-section">
      <h2>Plan a labeling batch</h2>
      <LoadMessage state={datasets} />
      {datasets?.data?.length === 0 && <p>Import a dataset in Dashboard to start selecting tasks.</p>}
      {!token && <p>Enter the operator token to run selection.</p>}
      <form className="workbench-controls" onSubmit={(event) => {
        event.preventDefault();
        if (dataset === null) return;
        void action.run(async () => {
          const run = await request<SelectionRun>(projectId, 'selection-runs', {
            method: 'POST', token, data: { dataset_id: dataset, strategy, budget, seed },
          });
          setResult(run);
          setRevision((prior) => prior + 1);
        });
      }}>
        <DatasetPicker datasets={datasets?.data ?? []} value={dataset} onChange={setDataset} />
        <label className="workbench-field">Strategy<select value={strategy} onChange={(event) => setStrategy(event.target.value)}>
          <option value="uncertainty">Uncertainty · probabilities</option>
          <option value="diversity">Diversity · embeddings</option>
          <option value="hybrid">Hybrid · both inputs</option>
        </select></label>
        <label className="workbench-field">Budget<input type="number" min="1" max="100" required value={budget} onChange={(event) => setBudget(Number(event.target.value))} /></label>
        <label className="workbench-field">Tie-break seed<input type="number" min="0" max="4294967295" required value={seed} onChange={(event) => setSeed(Number(event.target.value))} /></label>
        <button className="btn btn-outline" disabled={!token || action.pending || dataset === null}>Select tasks</button>
      </form>
      {action.pending && <p role="status">Selecting tasks…</p>}
      {action.error && <p role="alert">{action.error}</p>}
    </section>
    {result && <section className="card workbench-section">
      <div className="workbench-controls">
        <h2>Selection #{result.id} · {result.strategy}</h2>
        <button className="btn btn-outline" onClick={() => saveJson(`selection-report-${result.id}.json`, result)}>Export batch</button>
      </div>
      <p>{result.selected.length} of {result.budget} requested tasks · {result.source === 'synthetic' ? 'Synthetic demo' : 'Imported data'}</p>
      {result.missing_input_count > 0 && <p>{result.missing_input_count} unlabeled tasks lacked inputs for this strategy.</p>}
      {result.status === 'exhausted' && <p>All available tasks are labeled or already selected.</p>}
      <div className="workbench-scroll"><table>
        <thead><tr><th>Task ID</th><th>Rank score</th><th>Uncertainty</th><th>Diversity</th></tr></thead>
        <tbody>{result.selected.map((row) => <tr key={row.task_id}>
          <td>{row.task_id}</td><td>{formatNumber(row.score)}</td><td>{formatNumber(row.uncertainty)}</td><td>{formatNumber(row.diversity)}</td>
        </tr>)}</tbody>
      </table></div>
    </section>}
    <section className="card workbench-section">
      <h2>Selection history</h2>
      <LoadMessage state={history} />
      {history?.data?.length === 0 && <p>No batches have been selected.</p>}
      <ul className="workbench-records">{history?.data?.map((run) => <li key={run.id}>
        <button className="btn btn-outline" onClick={() => setResult(run)}>Selection #{run.id}</button>
        <span>{run.strategy} · {run.selected.length} tasks</span><time dateTime={run.created_at}>{new Date(run.created_at).toLocaleString()}</time>
      </li>)}</ul>
    </section>
  </div>;
}
