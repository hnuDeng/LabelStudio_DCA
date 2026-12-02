import importlib
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest


def workbench_client(path):
    routes = importlib.import_module('backend.workbench.routes')
    app = FastAPI()
    app.include_router(routes.create_router(path, 'test-operator'))
    return TestClient(app, headers={'Authorization': 'Bearer test-operator'})


def snapshot(name, spread):
    return {
        'name': name,
        'source': 'synthetic',
        'features': {'value': 'numeric', 'group': 'category', 'note': 'text_length'},
        'tasks': [
            {'id': i, 'data': {'value': spread * (i % 2 * 2 - 1),
                               'group': 'first' if i < 30 else 'second', 'note': 'x'},
             'annotations': [{'annotator': 'a', 'label': 'yes'}] if i <= 4 else [],
             'probabilities': [0.5 + i / 200, 0.5 - i / 200], 'embedding': [i, i % 3]}
            for i in range(1, 61)
        ],
    }


def post(client, route, payload, project=1):
    response = client.post(f'/api/projects/{project}/{route}', json=payload)
    assert response.status_code in (200, 201), response.text
    return response.json()


def test_drift_and_alerts_persist_with_actual_reference_distribution(tmp_path):
    path = tmp_path / 'workbench.db'
    with workbench_client(path) as client:
        ref = post(client, 'datasets', snapshot('Reference', 1))
        cur = post(client, 'datasets', snapshot('Current', 4))
        base = post(client, 'drift-baselines', {'name': 'October reference', 'dataset_id': ref['id']})
        run = post(client, 'drift-runs', {'baseline_id': base['id'], 'dataset_id': cur['id']})
        assert run['features']['value']['detected'] is True
        assert run['features']['value']['wasserstein'] == pytest.approx(3)
        assert run['features']['note']['detected'] is None
        assert run['features']['group']['detected'] is False
        assert run['features']['group']['p_value'] == pytest.approx(1)
        assert client.get(f"/api/projects/2/drift-runs/{run['id']}").status_code == 404
        assert client.post('/api/projects/2/drift-runs', json={
            'baseline_id': base['id'], 'dataset_id': cur['id'],
        }).status_code == 404
        alert = client.get('/api/projects/1/alerts').json()[0]
        assert alert['run_id'] == run['id']
        assert client.patch(f"/api/projects/1/alerts/{alert['id']}", json={'status': 'resolved'}).status_code == 409
        assert client.patch(f"/api/projects/1/alerts/{alert['id']}", json={'status': 'acknowledged'}).status_code == 200
        assert client.patch(f"/api/projects/1/alerts/{alert['id']}", json={'status': 'resolved'}).status_code == 200
    with workbench_client(path) as reopened:
        assert reopened.get(f"/api/projects/1/drift-runs/{run['id']}").json() == run
        assert reopened.get('/api/projects/1/alerts').json()[0]['status'] == 'resolved'


def test_selection_excludes_labeled_and_previously_selected_tasks(tmp_path):
    with workbench_client(tmp_path / 'workbench.db') as client:
        dataset = post(client, 'datasets', snapshot('Selection pool', 1))
        request = {'dataset_id': dataset['id'], 'strategy': 'uncertainty', 'budget': 3}
        first = post(client, 'selection-runs', request)
        second = post(client, 'selection-runs', request)
        assert [row['task_id'] for row in first['selected']] == [5, 6, 7]
        assert [row['task_id'] for row in second['selected']] == [8, 9, 10]
        assert client.get(f"/api/projects/1/datasets/{dataset['id']}/quality").json()['annotated_tasks'] == 4


def test_invalid_snapshots_and_unauthorized_writes_are_rejected(tmp_path):
    with workbench_client(tmp_path / 'workbench.db') as client:
        route = '/api/projects/1/datasets'
        payload = snapshot('Invalid pool', 1)
        assert client.post(route, json=payload, headers={'Authorization': 'Bearer wrong'}).status_code == 403
        payload['tasks'][1]['id'] = 1
        assert client.post(route, json=payload).status_code == 422
        payload['tasks'][1]['id'] = 2
        payload['tasks'][1]['project'] = 2
        assert client.post(route, json=payload).status_code == 422
        payload['tasks'][1].pop('project')
        payload['tasks'][1]['probabilities'] = [0.9, 0.7]
        assert client.post(route, json=payload).status_code == 422
        payload['tasks'][1]['probabilities'] = [0.7, 0.3]
        payload['tasks'][1]['data']['value'] = 'not numeric'
        assert client.post(route, json=payload).status_code == 422
        assert client.get(route).json() == []


def test_imports_server_without_creating_either_database(tmp_path):
    legacy = tmp_path / 'legacy.db'
    workbench = tmp_path / 'workbench.db'
    env = dict(os.environ, DCA_DATABASE_URL=f'sqlite:///{legacy.as_posix()}', DCA_WORKBENCH_DB=str(workbench),
               PYTHONPATH=str(Path(__file__).resolve().parents[1]), PYTHONDONTWRITEBYTECODE='1')
    env.pop('TESTING', None)
    subprocess.run([sys.executable, '-c', 'import backend.server'], cwd=tmp_path, env=env, check=True, timeout=30)
    assert not legacy.exists()
    assert not workbench.exists()


def test_demo_datasets_are_marked_synthetic_and_complete_flow(tmp_path):
    with workbench_client(tmp_path / 'workbench.db') as client:
        reference = post(client, 'datasets/demo/reference', None)
        current = post(client, 'datasets/demo/current', None)
        assert reference['source'] == current['source'] == 'synthetic'
        baseline = post(client, 'drift-baselines', {'name': 'Demo', 'dataset_id': reference['id']})
        run = post(client, 'drift-runs', {'baseline_id': baseline['id'], 'dataset_id': current['id']})
        assert run['features']['measurement']['detected']
        assert run['features']['channel']['detected']
        assert not run['features']['description']['detected']
        selection = post(client, 'selection-runs', {'dataset_id': current['id'], 'strategy': 'hybrid', 'budget': 10})
        assert len(selection['selected']) == 10
        assert len({task['task_id'] for task in selection['selected']}) == 10


def test_parallel_selection_commits_distinct_tasks(tmp_path):
    path = tmp_path / 'workbench.db'
    with workbench_client(path) as client:
        dataset = post(client, 'datasets', snapshot('Concurrent pool', 1))
    payload = {'dataset_id': dataset['id'], 'strategy': 'uncertainty', 'budget': 5}

    def select(_):
        with workbench_client(path) as client:
            return {row['task_id'] for row in post(client, 'selection-runs', payload)['selected']}

    with ThreadPoolExecutor(2) as executor:
        first, second = executor.map(select, range(2))
    assert len(first) == len(second) == 5
    assert not first & second


def test_unavailable_inputs_remain_unknown(tmp_path):
    with workbench_client(tmp_path / 'workbench.db') as client:
        ref = post(client, 'datasets', {'name': 'Reference', 'features': {'value': 'numeric'},
                                        'tasks': [{'id': 1, 'data': {'value': 0}}]})
        cur = post(client, 'datasets', {'name': 'Current', 'features': {'value': 'numeric'},
                                        'tasks': [{'id': 2, 'data': {'value': 4}}]})
        base = post(client, 'drift-baselines', {'name': 'Tiny reference', 'dataset_id': ref['id']})
        run = post(client, 'drift-runs', {'baseline_id': base['id'], 'dataset_id': cur['id']})
        assert run['status'] == 'insufficient'
        assert run['features']['value']['detected'] is None
        assert run['features']['value']['p_value'] is None
        assert client.get('/api/projects/1/alerts').json() == []
        selection = post(client, 'selection-runs', {'dataset_id': cur['id'], 'strategy': 'uncertainty'})
        assert selection['status'] == 'unavailable' and selection['missing_input_count'] == 1


def test_refuses_unrelated_database_without_changing_it(tmp_path):
    path = tmp_path / 'existing.db'
    connection = sqlite3.connect(path)
    try:
        connection.execute('CREATE TABLE existing (name TEXT)')
        connection.execute("INSERT INTO existing VALUES ('preserve')")
        connection.commit()
    finally:
        connection.close()
    original = path.read_bytes()
    with workbench_client(path) as client:
        response = client.get('/api/projects/1/datasets')
        assert response.status_code == 503
    assert path.read_bytes() == original
