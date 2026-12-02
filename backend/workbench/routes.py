"""Local API routes for dataset diagnostics and active learning."""

from hmac import compare_digest
from pathlib import Path
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path as PathParameter, Query

from .contracts import AlertUpdate, BaselineRequest, DriftRequest, SelectionRequest, Snapshot
from .demo import demo_snapshot
from .store import WorkbenchStore, WorkbenchUnavailable


Id = Annotated[int, PathParameter(gt=0, le=2**53 - 1)]
Limit = Annotated[int, Query(ge=1, le=100)]
Before = Annotated[int | None, Query(gt=0, le=2**53 - 1)]


def _call(method, *args, invalid_status=422):
    try:
        return method(*args)
    except WorkbenchUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except sqlite3.Error as exc:
        raise HTTPException(503, 'Unable to access the workbench database') from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(invalid_status, str(exc)) from exc


def create_router(path: str | Path | None, token: str) -> APIRouter:
    router = APIRouter(prefix='/api/projects/{project_id}', tags=['local workbench'])
    store = WorkbenchStore(path) if path is not None else None

    def configured_store():
        if store is None:
            raise HTTPException(503, 'Configure DCA_WORKBENCH_DB to use the workbench')
        return store

    def authorize(authorization: Annotated[str | None, Header()] = None):
        if not token:
            raise HTTPException(503, 'Configure DCA_WORKBENCH_TOKEN for writes')
        scheme, _, supplied = (authorization or '').partition(' ')
        if scheme.lower() != 'bearer' or not compare_digest(supplied.encode(), token.encode()):
            raise HTTPException(403, 'Invalid workbench token')

    database = Depends(configured_store)
    write = [Depends(authorize)]

    @router.get('/datasets')
    def list_datasets(project_id: Id, limit: Limit = 30, before: Before = None, db=database):
        return _call(db.datasets, project_id, limit, before)

    @router.post('/datasets', status_code=201, dependencies=write)
    def create_dataset(project_id: Id, body: Snapshot, db=database):
        return _call(db.create_dataset, project_id, body)

    @router.post('/datasets/demo/{scenario}', status_code=201, dependencies=write)
    def create_demo_dataset(project_id: Id, scenario: str, db=database):
        if scenario not in ('reference', 'current'):
            raise HTTPException(404, 'Unknown demo scenario')
        return _call(db.create_dataset, project_id, demo_snapshot(scenario))

    @router.get('/datasets/{dataset_id}/quality')
    def get_quality(project_id: Id, dataset_id: Id, db=database):
        return _call(db.quality, project_id, dataset_id)

    @router.get('/drift-baselines')
    def list_baselines(project_id: Id, limit: Limit = 30, before: Before = None, db=database):
        return _call(db.baselines, project_id, limit, before)

    @router.post('/drift-baselines', status_code=201, dependencies=write)
    def create_baseline(project_id: Id, body: BaselineRequest, db=database):
        return _call(db.create_baseline, project_id, body)

    @router.get('/drift-runs')
    def list_drift_runs(project_id: Id, limit: Limit = 30, before: Before = None, db=database):
        return _call(db.runs, project_id, 'drift', limit, before)

    @router.get('/drift-runs/{run_id}')
    def get_drift_run(project_id: Id, run_id: Id, db=database):
        return _call(db.run, project_id, 'drift', run_id)

    @router.post('/drift-runs', status_code=201, dependencies=write)
    def start_drift_run(project_id: Id, body: DriftRequest, db=database):
        return _call(db.compare, project_id, body)

    @router.get('/selection-runs')
    def list_selection_runs(project_id: Id, limit: Limit = 30, before: Before = None, db=database):
        return _call(db.runs, project_id, 'selection', limit, before)

    @router.get('/selection-runs/{run_id}')
    def get_selection_run(project_id: Id, run_id: Id, db=database):
        return _call(db.run, project_id, 'selection', run_id)

    @router.post('/selection-runs', status_code=201, dependencies=write)
    def start_selection_run(project_id: Id, body: SelectionRequest, db=database):
        return _call(db.select, project_id, body)

    @router.get('/alerts')
    def list_alerts(project_id: Id, limit: Limit = 30, before: Before = None, db=database):
        return _call(db.alerts, project_id, limit, before)

    @router.patch('/alerts/{alert_id}', dependencies=write)
    def update_alert(project_id: Id, alert_id: Id, body: AlertUpdate, db=database):
        return _call(db.update_alert, project_id, alert_id, body.status, invalid_status=409)

    return router
