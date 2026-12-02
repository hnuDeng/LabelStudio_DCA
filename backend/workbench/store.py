"""Project-scoped workbench storage. Connections are opened on use."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from .analysis import assess_quality, compare_snapshots, select_tasks
from .contracts import BaselineRequest, DriftRequest, SelectionRequest, Snapshot


APPLICATION_ID = 0x44434157
SCHEMA = """
CREATE TABLE IF NOT EXISTS workbench_datasets (
    id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, name TEXT NOT NULL,
    source TEXT NOT NULL, task_count INTEGER NOT NULL, created_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workbench_baselines (
    id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, name TEXT NOT NULL,
    dataset_id INTEGER NOT NULL REFERENCES workbench_datasets(id), created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workbench_runs (
    id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, kind TEXT NOT NULL,
    dataset_id INTEGER NOT NULL REFERENCES workbench_datasets(id),
    baseline_id INTEGER REFERENCES workbench_baselines(id),
    created_at TEXT NOT NULL, data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workbench_alerts (
    id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL,
    run_id INTEGER NOT NULL REFERENCES workbench_runs(id),
    status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workbench_selections (
    dataset_id INTEGER NOT NULL REFERENCES workbench_datasets(id),
    task_id INTEGER NOT NULL, run_id INTEGER NOT NULL REFERENCES workbench_runs(id),
    PRIMARY KEY(dataset_id, task_id)
);
CREATE INDEX IF NOT EXISTS workbench_dataset_project ON workbench_datasets(project_id, id);
CREATE INDEX IF NOT EXISTS workbench_baseline_project ON workbench_baselines(project_id, id);
CREATE INDEX IF NOT EXISTS workbench_run_project ON workbench_runs(project_id, kind, id);
CREATE INDEX IF NOT EXISTS workbench_alert_project ON workbench_alerts(project_id, id);
"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _encoded(result: dict) -> str:
    return json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def _required(row):
    if row is None:
        raise LookupError('Record not found in this project')
    return row


def _public_run(row):
    record = dict(row)
    return {**json.loads(record.pop('data')), **record}


class WorkbenchUnavailable(RuntimeError):
    """The configured database cannot be used as a workbench store."""


class WorkbenchStore:
    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()

    @contextmanager
    def _connect(self, write=False):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute('PRAGMA foreign_keys = ON')
            if conn.execute('PRAGMA application_id').fetchone()[0] != APPLICATION_ID:
                self._initialize(conn)
            if write:
                conn.execute('BEGIN IMMEDIATE')
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _initialize(conn):
        conn.execute('BEGIN IMMEDIATE')
        current = conn.execute('PRAGMA application_id').fetchone()[0]
        if current == APPLICATION_ID:
            conn.commit()
            return
        if current or conn.execute('SELECT 1 FROM sqlite_master LIMIT 1').fetchone():
            raise WorkbenchUnavailable('Choose a new file or an existing DCA workbench database')
        for statement in SCHEMA.strip().rstrip(';').split(';'):
            conn.execute(statement)
        conn.execute(f'PRAGMA application_id = {APPLICATION_ID}')
        conn.commit()

    @staticmethod
    def _dataset(conn, project_id, dataset_id) -> Snapshot:
        row = _required(conn.execute(
            'SELECT data FROM workbench_datasets WHERE project_id = ? AND id = ?',
            (project_id, dataset_id),
        ).fetchone())
        return Snapshot.model_validate_json(row['data'])

    def datasets(self, project_id, limit, before):
        with self._connect() as conn:
            return [dict(row) for row in conn.execute(
                '''SELECT id, project_id, name, source, task_count, created_at
                   FROM workbench_datasets WHERE project_id = ? AND (? IS NULL OR id < ?)
                   ORDER BY id DESC LIMIT ?''', (project_id, before, before, limit),
            )]

    def create_dataset(self, project_id, dataset: Snapshot):
        if any(task.project not in (None, project_id) for task in dataset.tasks):
            raise ValueError('Task project must match the dataset project')
        with self._connect(write=True) as conn:
            created_at = _utc_now()
            cur = conn.execute(
                '''INSERT INTO workbench_datasets(project_id, name, source, task_count, created_at, data)
                   VALUES (?, ?, ?, ?, ?, ?)''',
                (project_id, dataset.name, dataset.source, len(dataset.tasks), created_at, dataset.model_dump_json()),
            )
            return {'id': cur.lastrowid, 'project_id': project_id, 'name': dataset.name,
                    'source': dataset.source, 'task_count': len(dataset.tasks), 'created_at': created_at}

    def quality(self, project_id, dataset_id):
        with self._connect() as conn:
            dataset = self._dataset(conn, project_id, dataset_id)
        return {'dataset_id': dataset_id, 'source': dataset.source, **assess_quality(dataset)}

    def baselines(self, project_id, limit, before):
        with self._connect() as conn:
            return [dict(row) for row in conn.execute(
                '''SELECT id, project_id, name, dataset_id, created_at FROM workbench_baselines
                   WHERE project_id = ? AND (? IS NULL OR id < ?) ORDER BY id DESC LIMIT ?''',
                (project_id, before, before, limit),
            )]

    def create_baseline(self, project_id, request: BaselineRequest):
        with self._connect(write=True) as conn:
            self._dataset(conn, project_id, request.dataset_id)
            created_at = _utc_now()
            cur = conn.execute(
                'INSERT INTO workbench_baselines(project_id, name, dataset_id, created_at) VALUES (?,?,?,?)',
                (project_id, request.name, request.dataset_id, created_at),
            )
            return {'id': cur.lastrowid, 'project_id': project_id, 'name': request.name,
                    'dataset_id': request.dataset_id, 'created_at': created_at}

    @staticmethod
    def _save_run(conn, project_id, kind, dataset_id, baseline_id, result):
        created_at = _utc_now()
        cur = conn.execute(
            '''INSERT INTO workbench_runs(project_id, kind, dataset_id, baseline_id, created_at, data)
               VALUES (?,?,?,?,?,?)''',
            (project_id, kind, dataset_id, baseline_id, created_at, _encoded(result)),
        )
        return {'id': cur.lastrowid, 'project_id': project_id, 'kind': kind, 'dataset_id': dataset_id,
                'baseline_id': baseline_id, 'created_at': created_at, **result}

    def compare(self, project_id, request: DriftRequest):
        with self._connect() as conn:
            baseline = _required(conn.execute(
                'SELECT dataset_id FROM workbench_baselines WHERE project_id = ? AND id = ?',
                (project_id, request.baseline_id),
            ).fetchone())
            if baseline['dataset_id'] == request.dataset_id:
                raise ValueError('Use a separate current snapshot')
            reference = self._dataset(conn, project_id, baseline['dataset_id'])
            current = self._dataset(conn, project_id, request.dataset_id)
        result = compare_snapshots(reference, current, request.alpha)
        result.update(reference_dataset_id=baseline['dataset_id'], reference_source=reference.source, source=current.source)
        with self._connect(write=True) as conn:
            run = self._save_run(conn, project_id, 'drift', request.dataset_id, request.baseline_id, result)
            if result['status'] == 'detected':
                conn.execute(
                    '''INSERT INTO workbench_alerts(project_id, run_id, status, created_at, updated_at)
                       VALUES (?,?,?,?,?)''',
                    (project_id, run['id'], 'active', run['created_at'], run['created_at']),
                )
            return run

    def select(self, project_id, request: SelectionRequest):
        with self._connect(write=True) as conn:
            dataset = self._dataset(conn, project_id, request.dataset_id)
            excluded = {row['task_id'] for row in conn.execute(
                'SELECT task_id FROM workbench_selections WHERE dataset_id = ?', (request.dataset_id,),
            )}
            result = select_tasks(dataset, request.strategy, request.budget, request.seed, excluded)
            result['source'] = dataset.source
            run = self._save_run(conn, project_id, 'selection', request.dataset_id, None, result)
            conn.executemany(
                'INSERT INTO workbench_selections(dataset_id, task_id, run_id) VALUES (?,?,?)',
                [(request.dataset_id, item['task_id'], run['id']) for item in result['selected']],
            )
            return run

    def runs(self, project_id, kind, limit, before):
        with self._connect() as conn:
            return [_public_run(row) for row in conn.execute(
                '''SELECT * FROM workbench_runs WHERE project_id = ? AND kind = ? AND (? IS NULL OR id < ?)
                   ORDER BY id DESC LIMIT ?''', (project_id, kind, before, before, limit),
            )]

    def run(self, project_id, kind, run_id):
        with self._connect() as conn:
            return _public_run(_required(conn.execute(
                'SELECT * FROM workbench_runs WHERE project_id = ? AND kind = ? AND id = ?',
                (project_id, kind, run_id),
            ).fetchone()))

    def alerts(self, project_id, limit, before):
        with self._connect() as conn:
            return [dict(row) for row in conn.execute(
                '''SELECT * FROM workbench_alerts WHERE project_id = ? AND (? IS NULL OR id < ?)
                   ORDER BY id DESC LIMIT ?''', (project_id, before, before, limit),
            )]

    def update_alert(self, project_id, alert_id, status):
        with self._connect(write=True) as conn:
            row = dict(_required(conn.execute(
                'SELECT * FROM workbench_alerts WHERE project_id = ? AND id = ?', (project_id, alert_id),
            ).fetchone()))
            if row['status'] == status:
                return row
            if {'active': 'acknowledged', 'acknowledged': 'resolved'}.get(row['status']) != status:
                raise ValueError('Acknowledge an active alert before resolving it')
            updated_at = _utc_now()
            conn.execute('UPDATE workbench_alerts SET status = ?, updated_at = ? WHERE id = ?',
                         (status, updated_at, alert_id))
            return dict(row, status=status, updated_at=updated_at)
