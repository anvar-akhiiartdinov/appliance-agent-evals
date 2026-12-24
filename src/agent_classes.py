from pydantic import BaseModel, Field


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0

    def add(self, u) -> None:
        self.input_tokens += u.input_tokens
        self.output_tokens += u.output_tokens
        self.cache_read_input_tokens += u.cache_read_input_tokens or 0
        self.cache_creation_input_tokens += u.cache_creation_input_tokens or 0


class AgentRun(BaseModel):
    model: str
    answer: str | None = None
    status: str = "running"
    stop_reason: str | None = None
    usage: Usage = Field(default_factory=Usage)
    tool_calls: list[dict] = Field(default_factory=list)
    traces: list[dict] = Field(default_factory=list)
    latency_s: float = 0.0
    turns: int = 0