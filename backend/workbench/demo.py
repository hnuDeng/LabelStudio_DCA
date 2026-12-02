"""Deterministic synthetic snapshots for the local workbench."""

import argparse

from .contracts import Snapshot


def demo_snapshot(scenario: str) -> Snapshot:
    current = scenario == 'current'
    tasks = []
    for index in range(80):
        value = (index % 20 - 9.5) * (4 if current else 1)
        team = 'North' if index < (16 if current else 44) else 'South'
        label = 'review' if value > 0 else 'accept'
        confidence = 0.5 + min(abs(value) / 100, 0.49)
        labels = [{'annotator': 'A', 'label': label}] if index % 3 == 0 else []
        if labels and index % 2 == 0:
            labels.append({'annotator': 'B', 'label': label if index % 4 == 0 else 'review'})
        tasks.append({
            'id': (101 if current else 1) + index,
            'data': {'measurement': value, 'channel': team, 'description': 'sample ' + 'x' * (index % 12)},
            'annotations': labels,
            'probabilities': [confidence, 1 - confidence],
            'embedding': [value, index % 7, index % 3],
        })
    return Snapshot.model_validate({
        'name': 'Current sample' if current else 'Reference sample',
        'source': 'synthetic',
        'features': {'measurement': 'numeric', 'channel': 'category', 'description': 'text_length'},
        'tasks': tasks,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scenario', choices=('reference', 'current'))
    print(demo_snapshot(parser.parse_args().scenario).model_dump_json(indent=2))


if __name__ == '__main__':
    main()
