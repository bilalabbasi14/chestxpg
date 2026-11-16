"""Meta and graph endpoints: registry index, graph with header, validation, structured diff
(decisions 0008, 0009, 0012, 0013). Every value comes from the pipeline's own loaders and
checks (W2)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from chestxpg.executor import reserve_at_start
from chestxpg.graph.models import Graph
from chestxpg.validation import (
    PLACEHOLDER_CAP_MESSAGE,
    CheckFailure,
    CheckId,
    validate,
    worst_case_calls,
)
from chestxpg.viz import GraphDiff, graph_diff
from chestxpg.webapi.models import (
    API_VERSION,
    BOUNDS_NOTE,
    DISCLAIMER,
    PLACEHOLDER_CAP,
    CheckIssue,
    CheckReport,
    CheckStatus,
    GraphDetail,
    GraphHeader,
    GraphList,
    Meta,
    ValidationReport,
)
from chestxpg.webapi.safety import registered_graph_id
from chestxpg.webapi.settings import Resources, app_version

router = APIRouter()


def resources(request: Request) -> Resources:
    res: Resources = request.app.state.resources
    return res


Res = Annotated[Resources, Depends(resources)]


@router.get("/meta", response_model=Meta)
def get_meta(res: Res) -> Meta:
    return Meta(
        api_version=API_VERSION,
        app_version=app_version(),
        code_version=res.settings.code_version or "unknown",
        vocabulary_version=res.vocabulary.version,
        vocabulary_sha256=res.vocabulary.sha256,
        disclaimer=DISCLAIMER,
    )


@router.get("/graphs", response_model=GraphList)
def list_graphs(res: Res) -> GraphList:
    registry = res.registry
    return GraphList(graphs=[registry.entry(graph_id) for graph_id in registry.ids()])


def _graph(res: Resources, graph_id: str) -> Graph:
    return res.registry.get(registered_graph_id(res.registry, graph_id))


# Declared before /graphs/{graph_id}, so "diff" is never read as a graph ID.
@router.get("/graphs/diff", response_model=GraphDiff)
def diff_graphs(
    res: Res,
    old: Annotated[str, Query(description="registered graph ID")],
    new: Annotated[str, Query(description="registered graph ID")],
) -> GraphDiff:
    return graph_diff(_graph(res, old), _graph(res, new))


@router.get("/graphs/{graph_id}", response_model=GraphDetail)
def get_graph(res: Res, graph_id: str) -> GraphDetail:
    graph = _graph(res, graph_id)
    entry = res.registry.entry(graph_id)
    header = GraphHeader(
        graph_id=graph.graph_id,
        parent_id=graph.parent_id,
        sha256=entry.sha256,
        status=entry.status,
        schema_version=graph.schema_version,
        vocabulary_version=graph.vocabulary_version,
        vocabulary_sha256=graph.vocabulary_sha256,
        cycle_policy=graph.cycle_policy,
        budget=graph.budget,
        coverage_list=graph.coverage_list,
    )
    return GraphDetail(header=header, graph=graph)


def _issue(graph: Graph, failure: CheckFailure) -> CheckIssue:
    placeholder = (
        failure.check is CheckId.B5
        and not isinstance(graph.budget.max_calls, int)
        and failure.message.startswith(PLACEHOLDER_CAP_MESSAGE)
    )
    return CheckIssue(
        message=failure.message,
        location=failure.location,
        reason=PLACEHOLDER_CAP if placeholder else None,
    )


@router.get("/graphs/{graph_id}/validation", response_model=ValidationReport)
def validate_graph(res: Res, graph_id: str) -> ValidationReport:
    graph = _graph(res, graph_id)
    vocabulary = res.vocabulary
    result = validate(
        graph, vocabulary, res.template_ids, classifier_concepts=res.classifier_concepts
    )
    skipped = {s.check: s.reason for s in result.skipped}
    checks = []
    for check in CheckId:
        failures = [_issue(graph, f) for f in result.failed if f.check is check]
        if failures:
            status = CheckStatus.FAILED
        elif check in skipped:
            status = CheckStatus.SKIPPED
        else:
            status = CheckStatus.PASSED
        checks.append(
            CheckReport(
                check=check, status=status, failures=failures, skipped_reason=skipped.get(check)
            )
        )
    return ValidationReport(
        graph_id=graph.graph_id,
        ok=result.ok,
        checks=checks,
        call_cap=graph.budget.max_calls,
        worst_case_calls=worst_case_calls(graph),
        reserve_at_start=reserve_at_start(graph, vocabulary),
        note=BOUNDS_NOTE,
    )
