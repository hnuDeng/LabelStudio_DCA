import { useState } from 'react';
import { DatasetPicker, LoadMessage } from './WorkbenchControls';
import { saveJson } from './workbenchClient';
import type { Dataset, Quality } from './workbenchClient';
import { useResource } from './workbenchState';

export default function DataQuality() {
  const datasets = useResource<Dataset[]>('datasets');
  const [selected, setSelected] = useState<number | null>(null);
  const quality = useResource<Quality>(selected === null ? null : `datasets/${selected}/quality`);
  const result = quality?.data;
  return <div className="workbench-stack">
    <section className="card workbench-section">
      <h2>Snapshot quality</h2>
      <LoadMessage state={datasets} />
      {datasets?.data?.length === 0 && <p>Import a dataset in Dashboard to assess quality.</p>}
      {Boolean(datasets?.data?.length) && <DatasetPicker datasets={datasets?.data ?? []} value={selected} onChange={setSelected} />}
      {selected !== null && <LoadMessage state={quality} />}
    </section>
    {result && <section className="card workbench-section">
      <div className="workbench-controls">
        <h2>Dataset #{selected}</h2>
        <span>{result.source === 'synthetic' ? 'Synthetic demo' : 'Imported data'}</span>
        <button className="btn btn-outline" onClick={() => saveJson(`quality-report-${selected}.json`, result)}>Export report</button>
      </div>
      <dl className="workbench-metrics">
        <div><dt>Completeness</dt><dd>{(result.completeness * 100).toFixed(1)}%</dd></div>
        <div><dt>Annotated tasks</dt><dd>{result.annotated_tasks} / {result.tasks}</dd></div>
        <div><dt>Annotations</dt><dd>{result.annotations}</dd></div>
        <div><dt>Pair agreement</dt><dd>{result.pair_agreement === null ? 'Unavailable' : `${(result.pair_agreement * 100).toFixed(1)}%`}</dd></div>
      </dl>
      <p>{result.compared_pairs} pairs of annotators compared across tasks.</p>
      <h3>Tasks with conflicting labels</h3>
      {result.disagreements.length === 0 ? <p>No disagreements in this snapshot.</p> :
        <div className="workbench-scroll"><table><thead><tr><th>Task ID</th><th>Label counts</th></tr></thead><tbody>
          {result.disagreements.map(({ task_id, labels }) => <tr key={task_id}><td>{task_id}</td>
            <td>{Object.entries(labels).map(([label, count]) => `${label}: ${count}`).join(' · ')}</td></tr>)}
        </tbody></table></div>}
    </section>}
  </div>;
}
