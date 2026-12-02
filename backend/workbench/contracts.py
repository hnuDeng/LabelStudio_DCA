"""Validated inputs for immutable workbench datasets and analysis runs."""

from math import isclose
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Identifier = Annotated[int, Field(strict=True, gt=0, le=2**53 - 1)]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=-1e100, le=1e100)]
Probability = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=0, le=1)]
FeatureType = Literal['numeric', 'category', 'text_length']
Strategy = Literal['uncertainty', 'diversity', 'hybrid']


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Annotation(Contract):
    annotator: Name
    label: Name


class Task(Contract):
    id: Identifier
    project: Identifier | None = None
    data: dict[Name, Number | str | None] = Field(default_factory=dict, max_length=64)
    annotations: list[Annotation] = Field(default_factory=list, max_length=30)
    probabilities: list[Probability] | None = Field(default=None, min_length=2, max_length=100)
    embedding: list[Number] | None = Field(default=None, min_length=1, max_length=256)

    @model_validator(mode='after')
    def validate_content(self):
        if self.probabilities is not None and not isclose(sum(self.probabilities), 1, abs_tol=1e-6):
            raise ValueError('Task probabilities must sum to one')
        if len({a.annotator for a in self.annotations}) != len(self.annotations):
            raise ValueError('Each annotator may label a task once')
        if any(isinstance(value, str) and len(value) > 4000 for value in self.data.values()):
            raise ValueError('Feature text exceeds 4000 characters')
        return self


class Snapshot(Contract):
    name: Name
    source: Literal['synthetic', 'user_provided'] = 'user_provided'
    features: dict[Name, FeatureType] = Field(default_factory=dict, max_length=32)
    tasks: list[Task] = Field(min_length=1, max_length=5000)

    @model_validator(mode='after')
    def validate_schema(self):
        if len({task.id for task in self.tasks}) != len(self.tasks):
            raise ValueError('Task IDs must be unique within the dataset')
        for field in ('probabilities', 'embedding'):
            lengths = {len(values) for task in self.tasks if (values := getattr(task, field)) is not None}
            if len(lengths) > 1:
                raise ValueError(f'All {field} vectors in a dataset must share a dimension')
        for task in self.tasks:
            for feature, kind in self.features.items():
                value = task.data.get(feature)
                if value is None:
                    continue
                if kind == 'numeric' and not isinstance(value, float):
                    raise ValueError(f'Task {task.id}: {feature} must be numeric')
                if kind != 'numeric' and not isinstance(value, str):
                    raise ValueError(f'Task {task.id}: {feature} must be text')
        return self


class BaselineRequest(Contract):
    name: Name
    dataset_id: Identifier


class DriftRequest(Contract):
    baseline_id: Identifier
    dataset_id: Identifier
    alpha: Annotated[float, Field(strict=True, gt=0, le=0.1)] = 0.05


class SelectionRequest(Contract):
    dataset_id: Identifier
    strategy: Strategy
    budget: Annotated[int, Field(strict=True, ge=1, le=100)] = 10
    seed: Annotated[int, Field(strict=True, ge=0, le=2**32 - 1)] = 0


class AlertUpdate(Contract):
    status: Literal['acknowledged', 'resolved']
