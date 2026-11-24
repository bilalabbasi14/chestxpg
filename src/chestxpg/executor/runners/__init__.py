"""Standard node runners (module 7b; decision 0010). Node behaviour behind the executor's
`NodeRunner` contract; every model call goes through `NodeContext` and stub/fake backends."""

from chestxpg.executor.runners._classifier import (
    DEFAULT_CLASSIFIER_TABLE,
    ClassifierTableError,
    load_classifier_table,
)
from chestxpg.executor.runners._config import (
    PROBE_TEMPERATURE,
    PROBE_TEMPLATE_PREFIX,
    STRICT_SUFFIX,
    TARGETED_SCHEMA_ID,
    ZOOM_TEMPLATE_PREFIX,
    ClassifierLabel,
    QualityFlagUse,
    RunnerConfig,
)
from chestxpg.executor.runners._factory import standard_runners
from chestxpg.executor.runners._final import CheckedTemplateWriter
from chestxpg.executor.runners._items import NOT_SEEN, IssueKind, ParseIssue
from chestxpg.executor.runners._other_text import (
    DEFAULT_OTHER_TEXT,
    OTHER_PLACEHOLDERS_KEY,
    OtherTextError,
    load_other_placeholders,
    recorded_placeholders,
)
from chestxpg.executor.runners._reads import PROBE_AGREEMENT, TARGETED_SCHEMA
from chestxpg.executor.runners._replay import (
    TARGETED_FIELDS,
    RegionReplay,
    region_template,
    replay_region_reply,
    replay_targeted_reply,
    reply_issue,
)
from chestxpg.executor.runners._writer import (
    TemplateWriter,
    plan_report,
    render_finding,
    render_negative,
)

__all__ = [
    "DEFAULT_CLASSIFIER_TABLE",
    "DEFAULT_OTHER_TEXT",
    "NOT_SEEN",
    "OTHER_PLACEHOLDERS_KEY",
    "PROBE_AGREEMENT",
    "PROBE_TEMPERATURE",
    "PROBE_TEMPLATE_PREFIX",
    "STRICT_SUFFIX",
    "TARGETED_FIELDS",
    "TARGETED_SCHEMA",
    "TARGETED_SCHEMA_ID",
    "ZOOM_TEMPLATE_PREFIX",
    "CheckedTemplateWriter",
    "ClassifierLabel",
    "ClassifierTableError",
    "IssueKind",
    "OtherTextError",
    "ParseIssue",
    "QualityFlagUse",
    "RegionReplay",
    "RunnerConfig",
    "TemplateWriter",
    "load_classifier_table",
    "load_other_placeholders",
    "plan_report",
    "recorded_placeholders",
    "region_template",
    "render_finding",
    "render_negative",
    "replay_region_reply",
    "replay_targeted_reply",
    "reply_issue",
    "standard_runners",
]
