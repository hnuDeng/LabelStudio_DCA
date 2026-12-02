"""Dataset metrics, distribution comparisons, and budgeted task selection."""

from collections import Counter
import math

import numpy as np
from scipy.stats import chi2_contingency, ks_2samp, wasserstein_distance

from .contracts import Snapshot, Strategy, Task


def assess_quality(dataset: Snapshot) -> dict:
    annotated = 0
    annotations = 0
    compared_pairs = 0
    agreeing_pairs = 0
    disagreements = []
    for task in dataset.tasks:
        counts = Counter(annotation.label for annotation in task.annotations)
        count = sum(counts.values())
        annotations += count
        annotated += bool(count)
        compared_pairs += math.comb(count, 2)
        agreeing_pairs += sum(math.comb(amount, 2) for amount in counts.values())
        if len(counts) > 1:
            disagreements.append({'task_id': task.id, 'labels': dict(sorted(counts.items()))})
    return {
        'tasks': len(dataset.tasks),
        'annotated_tasks': annotated,
        'annotations': annotations,
        'completeness': annotated / len(dataset.tasks),
        'pair_agreement': agreeing_pairs / compared_pairs if compared_pairs else None,
        'compared_pairs': compared_pairs,
        'disagreements': disagreements,
    }


def _feature_values(dataset: Snapshot, feature: str, kind: str) -> list:
    values = [task.data.get(feature) for task in dataset.tasks]
    if kind == 'text_length':
        return [len(value) for value in values if value is not None]
    return [value for value in values if value is not None]


def _compare_feature(ref: list, current: list, kind: str) -> dict:
    categorical = kind == 'category'
    result = {
        'kind': kind, 'method': 'pearson_chi_square' if categorical else 'ks_two_sample',
        'reference_count': len(ref), 'current_count': len(current),
        'status': 'insufficient', 'reason': 'At least five observed values per snapshot are required',
        'statistic': None, 'p_value': None, 'adjusted_p_value': None, 'detected': None,
        'wasserstein': None, 'total_variation': None,
    }
    if not ref or not current:
        return result
    if categorical:
        labels = sorted(set(ref) | set(current))
        ref_counts, current_counts = Counter(ref), Counter(current)
        table = [[counts[label] for label in labels] for counts in (ref_counts, current_counts)]
        result['total_variation'] = sum(abs(ref_counts[label] / len(ref) - current_counts[label] / len(current))
                                        for label in labels) / 2
        if len(labels) < 2:
            return dict(result, reason='Only one observed category')
        if min(len(ref), len(current)) < 5:
            return result
        statistic, p_value, _, expected = chi2_contingency(table, correction=False)
        if np.any(expected < 5):
            return dict(result, reason='Expected category counts below five')
    else:
        result['wasserstein'] = float(wasserstein_distance(ref, current))
        if len(set(ref + current)) == 1:
            return dict(result, reason='Feature is constant across both snapshots')
        if min(len(ref), len(current)) < 5:
            return result
        statistic, p_value = ks_2samp(ref, current, method='asymp' if len(set(ref + current)) < len(ref + current) else 'auto')
    return dict(result, status='assessed', reason=None, statistic=float(statistic), p_value=float(p_value))


def compare_snapshots(reference: Snapshot, current: Snapshot, alpha: float) -> dict:
    features = {}
    for name, kind in sorted(reference.features.items()):
        if current.features.get(name) != kind:
            features[name] = {
                'kind': kind, 'method': None, 'status': 'insufficient',
                'reason': 'Current feature is absent or declared with a different type',
                'reference_count': len(_feature_values(reference, name, kind)), 'current_count': 0,
                'statistic': None, 'p_value': None, 'adjusted_p_value': None,
                'detected': None, 'wasserstein': None, 'total_variation': None,
            }
            continue
        features[name] = _compare_feature(
            _feature_values(reference, name, kind), _feature_values(current, name, kind), kind,
        )
    assessed = sorted((item for item in features.values() if item['p_value'] is not None),
                      key=lambda item: item['p_value'])
    correction = 0.0
    for index, result in enumerate(assessed):
        correction = max(correction, min(1.0, (len(assessed) - index) * result['p_value']))
        result.update(adjusted_p_value=correction, detected=correction <= alpha)
    count = sum(item['detected'] is True for item in assessed)
    return {
        'alpha': alpha, 'correction': 'holm', 'features': features,
        'assessed_count': len(assessed), 'detected_count': count,
        'status': 'detected' if count else 'no_detection' if assessed else 'insufficient',
        'current_only_features': sorted(current.features.keys() - reference.features.keys()),
    }


def _uncertainty(task: Task) -> float:
    probabilities = task.probabilities or []
    return -sum(p * math.log(p) for p in probabilities if p > 0) / math.log(len(probabilities))


def select_tasks(dataset: Snapshot, strategy: Strategy, budget: int, seed: int, excluded: set[int]) -> dict:
    available = sorted((task for task in dataset.tasks if not task.annotations and task.id not in excluded),
                       key=lambda task: task.id)
    candidates = [
        task for task in available
        if (strategy == 'diversity' or task.probabilities is not None)
        and (strategy == 'uncertainty' or task.embedding is not None)
    ]
    chosen = []
    if candidates:
        uncertainty = np.array([_uncertainty(task) for task in candidates]) if strategy != 'diversity' else None
        diversity = None
        if strategy != 'uncertainty':
            vectors = np.array([task.embedding for task in candidates], dtype=float)
            center = vectors.mean(axis=0)
            scale = vectors.std(axis=0)
            vectors = (vectors - center) / np.where(scale > 0, scale, 1)
            diversity = np.linalg.norm(vectors, axis=1)
            extent = np.linalg.norm(np.ptp(vectors, axis=0)) or 1.0
        remaining = np.ones(len(candidates), dtype=bool)
        # A stable default resolves ties by task ID. A nonzero seed permutes only ties.
        tie_order = np.arange(len(candidates)) if seed == 0 else np.random.default_rng(seed).permutation(len(candidates))
        for _ in range(min(budget, len(candidates))):
            distance_score = diversity / extent if diversity is not None else None
            if strategy == 'hybrid':
                rank = (uncertainty + distance_score) / 2
            else:
                rank = uncertainty if strategy == 'uncertainty' else distance_score
            indices = tie_order[remaining[tie_order]]
            index = indices[np.argmax(rank[indices])]
            chosen.append({
                'task_id': candidates[index].id, 'score': float(rank[index]),
                'uncertainty': float(uncertainty[index]) if uncertainty is not None else None,
                'diversity': float(distance_score[index]) if distance_score is not None else None,
            })
            remaining[index] = False
            if diversity is not None:
                distances = np.linalg.norm(vectors - vectors[index], axis=1)
                diversity = distances if len(chosen) == 1 else np.minimum(diversity, distances)
    return {
        'strategy': strategy, 'budget': budget, 'seed': seed, 'selected': chosen,
        'eligible_count': len(candidates), 'missing_input_count': len(available) - len(candidates),
        'status': 'selected' if chosen else 'unavailable' if available else 'exhausted',
    }
