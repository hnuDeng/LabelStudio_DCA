# Local data quality workbench

Run from the repository root with the installed Python and frontend dependencies. The workbench uses a separate SQLite file for snapshots, baselines, run history, selections, and alerts. Set its path to a new file or an existing DCA workbench database.

```powershell
$env:DCA_WORKBENCH_DB = 'workbench-demo.db'
$env:DCA_WORKBENCH_TOKEN = 'local-demo-operator'
$env:DCA_DATABASE_URL = 'sqlite:///./workbench-webhook-demo.db'
python -m uvicorn backend.server:app --host 127.0.0.1 --port 8000
```

In a second terminal, start the browser app.

```powershell
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open `http://127.0.0.1:5173` and enter the local operator token. Use **Add demo reference** and **Add demo current batch** on Dashboard. In **Drift Detection**, save the reference as a named baseline and compare it against the current snapshot. The sample produces changes in measurement spread and channel mix. Review the feature results, then acknowledge and resolve the alert. In **Active Learning**, choose the current snapshot, the hybrid strategy, and a budget of 10. **Data Quality** shows coverage and pair agreement for the selected dataset. Each page can export its analysis as JSON.

The app uses project IDs from the top bar. A baseline, a comparison, and a task selection all remain within that project. SQLite persists reports and alert transitions across restarts. Repeated selection runs on the same immutable snapshot skip previously selected task IDs. Separate snapshots have independent selection histories.

## Bring local data

Import a JSON snapshot from Dashboard. JSONL also works when its first nonempty line contains the top-level metadata and each later line is a task object. All other input fields follow the same contract.

```json
{
  "name": "Review batch",
  "features": {"measurement": "numeric", "channel": "category", "description": "text_length"},
  "tasks": [
    {
      "id": 1,
      "data": {"measurement": 1.5, "channel": "North", "description": "sample observation"},
      "annotations": [{"annotator": "annotator-a", "label": "accept"}]
    },
    {
      "id": 2,
      "data": {"measurement": 2.75, "channel": "South", "description": "next observation"},
      "probabilities": [0.52, 0.48],
      "embedding": [0.25, 0.8]
    }
  ]
}
```

Each dataset has unique positive task IDs, up to 5,000 tasks, 32 declared features and a 20 MiB browser import limit. Task project references, when supplied, must match the active project. Probabilities are finite, consistent in dimension, and must sum to one. Embedding dimensions must also agree within the snapshot. Add `"source": "synthetic"` to explicitly mark generated data. For a full example printed to stdout, run `python -m backend.workbench.demo reference` or `python -m backend.workbench.demo current`.

## Reading the results

- Quality measures task-level label coverage and raw agreement among distinct pairs of annotators on the same task. Agreement is unavailable when there are no comparable pairs. It can vary with label prevalence and the sampled annotators.
- Numeric features use two-sample KS and report Wasserstein distance in the feature's units. Text length is explicit and uses Python's string length. KS p-values are based on a continuous distribution assumption, with an asymptotic approximation used for tied inputs. Results for heavily discretized features need cautious interpretation.
- Categorical features align the observed categories before Pearson chi-square and report total variation distance. The test is unassessed if the cells have insufficient expected counts. Comparisons preserve unavailable values, and Holm correction applies across the assessed features in each run.
- Uncertainty ranks tasks by normalized Shannon entropy. Diversity standardizes the eligible embedding pool and greedily selects distant points, using the closest selected point after the first pick. Hybrid averages entropy and normalized distance. The seed controls score ties. Tasks missing required inputs are counted and skipped.

## Local APIs and configuration

The API documentation at `http://127.0.0.1:8000/docs` describes dataset import, quality, baselines, drift runs, selection runs, and alert transitions. Writes require the workbench operator token. Existing Label Studio webhooks retain their separate token configuration and use the legacy database. The local browser origins on ports 5173 and 4173 are allowed by default. Set `DCA_ALLOWED_ORIGINS` to a comma-separated list if your frontend uses another origin. The workbench is intended for single-operator, loopback use.

The tested demo has 80 tasks per snapshot. It exercises distribution changes, statistics, project-scoped writes, and selection using synthetic labels and predictions.
