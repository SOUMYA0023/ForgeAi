"""Declarative, versioned agent definition. Exported as schemas/agent_definition.schema.json."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator

SECTION_ORDER = [
    "role",
    "scope_rules",
    "grounding_rules",
    "citation_rules",
    "refusal_rules",
    "conflict_rules",
    "clarification_rules",
    "format_rules",
    "safety_rules",
]


class AgentMeta(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: str = ""
    purpose: str = ""
    version: int = 1
    created_by_build: str = ""


class Scope(BaseModel):
    must_answer: list[str] = Field(default_factory=list)
    must_refuse: list[str] = Field(default_factory=list)
    acknowledge_gaps: list[str] = Field(default_factory=list)
    out_of_scope_response: str = "I can only help with questions covered by my documents."


class PromptSections(BaseModel):
    role: str
    scope_rules: str
    grounding_rules: str
    citation_rules: str
    refusal_rules: str
    conflict_rules: str
    clarification_rules: str
    format_rules: str
    safety_rules: str


class SystemPrompt(BaseModel):
    sections: PromptSections

    def render(self) -> str:
        titles = {k: k.replace("_", " ").title() for k in SECTION_ORDER}
        parts = []
        for key in SECTION_ORDER:
            body = getattr(self.sections, key).strip()
            parts.append(f"## {titles[key]}\n{body}")
        return "\n\n".join(parts)


class ChunkingSpec(BaseModel):
    strategy: str = "heading_recursive"
    size: int = Field(500, ge=100, le=1500)
    overlap: int = Field(80, ge=0, le=400)
    csv_rows_per_chunk: int = Field(5, ge=1, le=50)


class Knowledge(BaseModel):
    document_ids: list[str] = Field(default_factory=list)
    documents: list[dict] = Field(default_factory=list, description="[{id, filename, title}] for readability")
    chunking: ChunkingSpec = Field(default_factory=ChunkingSpec)


class Retrieval(BaseModel):
    mode: Literal["hybrid", "dense", "lexical"] = "hybrid"
    top_k: int = Field(6, ge=3, le=12)
    rrf_k: int = Field(60, ge=1, le=200)
    min_relevance: float = Field(0.0, ge=0.0, le=0.9)
    query_rewrite: bool = False
    lexical_weight: float = Field(1.0, ge=0.25, le=3.0)


class ToolBinding(BaseModel):
    name: str
    justification: str
    requirement_ref: str
    permissions: dict = Field(default_factory=dict)


class ModelSpec(BaseModel):
    provider: str = ""
    model: str = ""
    temperature: float = Field(0.2, ge=0, le=1)
    max_tokens: int = Field(700, ge=100, le=2000)


class OutputContract(BaseModel):
    type: Literal["json"] = "json"
    fields: dict = Field(
        default_factory=lambda: {
            "answer": "string",
            "citations": "list[{document, chunk_id, page_or_rows}]",
            "refused": "bool",
            "refusal_reason": "string|null",
            "needs_clarification": "bool",
            "tool_calls": "list",
        }
    )


class ErrorHandling(BaseModel):
    on_no_context: Literal["refuse_with_reason", "acknowledge_gap"] = "refuse_with_reason"
    on_tool_error: Literal["report_and_continue", "refuse"] = "report_and_continue"


class AgentDefinition(BaseModel):
    schema_version: Literal["1.0"] = "1.0"
    agent: AgentMeta
    audience: str = ""
    tone: str = ""
    scope: Scope
    system_prompt: SystemPrompt
    knowledge: Knowledge
    retrieval: Retrieval = Field(default_factory=Retrieval)
    tools: list[ToolBinding] = Field(default_factory=list)
    model: ModelSpec = Field(default_factory=ModelSpec)
    output_contract: OutputContract = Field(default_factory=OutputContract)
    error_handling: ErrorHandling = Field(default_factory=ErrorHandling)

    @field_validator("tools")
    @classmethod
    def unique_tools(cls, v: list[ToolBinding]):
        names = [t.name for t in v]
        if len(names) != len(set(names)):
            raise ValueError("duplicate tool bindings")
        return v


class Citation(BaseModel):
    document: str
    chunk_id: str
    page_or_rows: str | None = None
    source: str | None = None  # S1.. label used in the prompt


class AgentResponse(BaseModel):
    """The runtime output contract."""

    answer: str
    citations: list[Citation] = Field(default_factory=list)
    refused: bool = False
    refusal_reason: str | None = None
    needs_clarification: bool = False
    tool_calls: list[dict] = Field(default_factory=list)
