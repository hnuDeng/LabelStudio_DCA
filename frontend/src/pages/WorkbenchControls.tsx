import type { Dataset } from './workbenchClient';

export function DatasetPicker({ datasets, value, onChange, label = 'Dataset' }: {
  datasets: Dataset[]; value: number | null; onChange: (id: number) => void; label?: string;
}) {
  return <label className="workbench-field">{label}
    <select required value={value ?? ''} onChange={(event) => onChange(Number(event.target.value))}>
      <option value="" disabled>Select a dataset</option>
      {datasets.map((dataset) => <option key={dataset.id} value={dataset.id}>
        {dataset.name} · {dataset.task_count} tasks{dataset.source === 'synthetic' ? ' · demo' : ''}
      </option>)}
    </select>
  </label>;
}

export function LoadMessage({ state }: { state: { error?: string } | undefined }) {
  if (!state) return <p role="status">Loading…</p>;
  if (state.error) return <p role="alert">{state.error}</p>;
  return null;
}
