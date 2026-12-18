"""Type hints for UMA response dictionaries."""

from typing import TypedDict

class OperationResult(TypedDict):
    version_new: str | None
    error: str | None
    msg: str | None

class Operation(TypedDict):
    id: str
    started_at: str
    origin: str
    action: str
    status: str
    stage: str
    result: OperationResult

class UnitState(TypedDict):
    state: str
    enabled: bool | None

class Restrictions(TypedDict):
    update: list[str]

class Diagnostics(TypedDict):
    name: str
    distribution: str
    version_installed: str | None
    updated_at: str | None
    source_type: str
    source_url: str | None
    units: dict[str, UnitState]
    restrictions: Restrictions
    operations: list[Operation]
