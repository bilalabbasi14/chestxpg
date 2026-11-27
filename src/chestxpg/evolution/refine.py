"""One refiner round's proposal (spec v0.8 §7.1, §7.3; decision 0024).

The refiner is asked once. A reply with no JSON object (`too_long` when it reached the output
cap, else `no_json`), or one that is not a valid operation set, is asked again with the
failure's code and the schema error's location (never its own output), at most `retries`
times. After that the round has **no edit** (`refiner_failed`); it still counts toward K.
Guard, structural and lint failures are not retried here: they go to the rejection memory.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from chestxpg.backends.protocols import Refiner
from chestxpg.backends.types import DecodingParams, RefinerRequest, RefinerResponse
from chestxpg.evolution.operations import (
    OperationError,
    OperationSet,
    operation_set_schema,
    parse_operation_set,
)

RETRIES = 2  # decision 45-refiner (2026-11-28)
NO_JSON = "no_json"
TOO_LONG = "too_long"  # cut off at the output cap: no complete JSON object
REFINER_FAILED = "refiner_failed"
MESSAGE_CHARS = 200  # the schema error shown with a retry (where in the reply, what was wrong)


@dataclass(frozen=True)
class Attempt:
    call_id: str
    response: RefinerResponse
    failure: str | None  # None: a valid operation set


@dataclass(frozen=True)
class Proposal:
    operations: OperationSet | None  # None: no edit this round
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def failure(self) -> str | None:
        return None if self.operations is not None else REFINER_FAILED


def propose(
    refiner: Refiner,
    *,
    template_id: str,
    graph: Mapping[str, Any],
    library: Mapping[str, Any],
    statistics: Mapping[str, Any],
    rejections: Sequence[Mapping[str, Any]],
    decoding: DecodingParams,
    new_call_id: Callable[[], str],
    retries: int = RETRIES,
) -> Proposal:
    attempts: list[Attempt] = []
    retry_code: str | None = None
    for _ in range(retries + 1):
        call_id = new_call_id()
        response = refiner.propose(
            RefinerRequest(
                call_id=call_id,
                template_id=template_id,
                graph=dict(graph),
                library=dict(library),
                statistics=dict(statistics),
                rejections=[dict(r) for r in rejections],
                output_schema=operation_set_schema(),
                retry_code=retry_code,
                decoding=decoding,
            )
        )
        if response.parsed is None:
            cap = response.meta.decoding.max_new_tokens
            cut_off = cap is not None and response.meta.tokens_out >= cap
            retry_code = TOO_LONG if cut_off else NO_JSON
        else:
            try:
                parsed = parse_operation_set(response.parsed)
            except OperationError as error:
                retry_code = f"{error.code}: {error.message[:MESSAGE_CHARS]}"
            else:
                attempts.append(Attempt(call_id, response, None))
                return Proposal(parsed, attempts)
        attempts.append(Attempt(call_id, response, retry_code))
    return Proposal(None, attempts)
