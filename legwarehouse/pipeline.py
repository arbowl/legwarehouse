"""
Pipeline ordering via topological sort.

Inspects each adapter's datasets property to determine which axes it defines
(AXIS_DEFINING) and which it requires to already exist (AXIS_POPULATING).
Sorts the pipeline so that all requirements are satisfied before each adapter
runs, preserving relative order among adapters with no dependency between them.

SESSION is always pre-provided since it is seeded before the pipeline runs.
"""

from collections.abc import Callable

from .adapter import BaseAdapter
from .types import Axis, DatasetType

_PRE_PROVIDED: frozenset[str] = frozenset({Axis.SESSION})


def _provides(adapter: BaseAdapter) -> frozenset[str]:
    return frozenset(
        axis
        for decl in adapter.datasets
        for axis in decl.axis_affinity
        if decl.dataset_type == DatasetType.AXIS_DEFINING
    )


def _requires(adapter: BaseAdapter) -> frozenset[str]:
    provided_by_self = _provides(adapter)
    return frozenset(
        axis
        for decl in adapter.datasets
        for axis in decl.axis_affinity
        if decl.dataset_type == DatasetType.AXIS_POPULATING
    ) - provided_by_self


def sort_pipeline(pipeline: list[tuple[BaseAdapter, Callable]]) -> list[tuple[BaseAdapter, Callable]]:
    """
    Return pipeline entries in dependency order.

    Raises RuntimeError if any adapter's requirements cannot be satisfied
    by earlier adapters in the sorted result, naming the missing axes.
    """
    provided: set[str] = set(_PRE_PROVIDED)
    remaining = list(pipeline)
    result: list[tuple[BaseAdapter, Callable]] = []

    while remaining:
        ready = [e for e in remaining if _requires(e[0]) <= provided]
        if not ready:
            msgs = [
                f"  {e[0].__class__.__name__}: needs {sorted(_requires(e[0]) - provided)}"
                for e in remaining
            ]
            raise RuntimeError(
                "Pipeline has unsatisfiable dependencies:\n" + "\n".join(msgs)
            )
        for entry in ready:
            provided |= _provides(entry[0])
        result.extend(ready)
        remaining = [e for e in remaining if e not in ready]

    return result
