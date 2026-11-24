"""The text-model backends (spec v0.7 §2, §4.3, §5.4, §5.5; decision 0016) behind the existing
protocols: guidance, controller, and the text LLM of the verifier and final-check reviews
(no writer: the report is rendered in code, spec v0.7.3 W-1). Each is given the engine of
its role's model; several roles may share one
engine. Text models never see an image (I3). The text LLM names entries and regions with the
vocabulary's display names (decision 0017).
"""

from collections.abc import Mapping, Sequence

from chestxpg.backends.types import (
    AgentControllerContext,
    AgentControllerResponse,
    ControllerContext,
    ControllerResponse,
    GuidanceContext,
    GuidanceResponse,
    TextLLMRequest,
    TextLLMResponse,
    TextLLMRole,
)
from chestxpg.models.calls import run_call
from chestxpg.models.engine import Engine
from chestxpg.models.fields import (
    EntryAliases,
    controller_fields,
    guidance_fields,
    text_fields,
)
from chestxpg.models.parsing import parse_agent_controller, parse_controller, parse_json_object
from chestxpg.models.templates import TemplateSet
from chestxpg.vocab.vocabulary import Vocabulary

NO_IMAGES: tuple[()] = ()


class ModelTextLLM:
    """One role's text LLM: the raw reply as written, and the first JSON object in it with
    the prompt's entry aliases read back to the real IDs (decision 0017 amendment
    2026-11-10)."""

    def __init__(self, engine: Engine, templates: TemplateSet, vocabulary: Vocabulary) -> None:
        self.engine = engine
        self.templates = templates
        self.vocabulary = vocabulary

    def generate(self, request: TextLLMRequest) -> TextLLMResponse:
        aliases = EntryAliases()
        generation, meta = run_call(
            self.engine,
            self.templates,
            request.template_id,
            text_fields(request, self.vocabulary, self.templates, aliases),
            NO_IMAGES,
            request.decoding,
        )
        parsed = aliases.restore(parse_json_object(generation.text))
        return TextLLMResponse(raw_output=generation.text, parsed=parsed, meta=meta)


class RoleTextLLM:
    """The `TextLLM` the executor is given: each request goes to its role's model."""

    def __init__(self, by_role: Mapping[TextLLMRole, ModelTextLLM]) -> None:
        missing = [role.value for role in TextLLMRole if role not in by_role]
        if missing:
            raise ValueError(f"no text model for roles {missing}")
        self.by_role = dict(by_role)

    def generate(self, request: TextLLMRequest) -> TextLLMResponse:
        return self.by_role[request.role].generate(request)


class ModelGuidance:
    """Free-text advice, as written; the executor reads its "Suggested action" line (§4.3)."""

    def __init__(self, engine: Engine, templates: TemplateSet) -> None:
        self.engine = engine
        self.templates = templates

    def generate(self, context: GuidanceContext) -> GuidanceResponse:
        generation, meta = run_call(
            self.engine,
            self.templates,
            context.template_id,
            guidance_fields(context, self.templates),
            NO_IMAGES,
            context.decoding,
        )
        return GuidanceResponse(advice_text=generation.text, meta=meta)


class ModelController:
    """The action and reason read from the reply, and the reply itself for the log (§12.3)."""

    def __init__(self, engine: Engine, templates: TemplateSet) -> None:
        self.engine = engine
        self.templates = templates

    def choose(self, context: ControllerContext, admissible: Sequence[str]) -> ControllerResponse:
        generation, meta = run_call(
            self.engine,
            self.templates,
            context.template_id,
            controller_fields(context, admissible, self.templates),
            NO_IMAGES,
            context.decoding,
        )
        if isinstance(context, AgentControllerContext):
            action, finding, reason = parse_agent_controller(generation.text)
            return AgentControllerResponse(
                action=action, finding=finding, reason=reason, meta=meta, raw_output=generation.text
            )
        action, reason = parse_controller(generation.text)
        return ControllerResponse(
            action=action, reason=reason, meta=meta, raw_output=generation.text
        )
