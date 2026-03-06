from typing import Optional

from pydantic import BaseModel


class GenerateRequest(BaseModel):
    tenant_id: str
    prompt: str
    max_tokens: int = 200


class GenerateResponse(BaseModel):
    tenant_id: str
    prompt: str
    output: str
    input_tokens: int
    output_tokens: int
    tenant_current_usage: int
    tenant_active_requests: int
    global_current_usage: int
    tenant_peak_usage: int
    tenant_total_tokens_processed: int
    tenant_evicted_tokens: int
    tenant_eviction_events: int
    global_peak_usage: int
    estimated_kv_for_request: int
    latency_ms: float
    # So screenshots clearly show which LLM was used (e.g. OpenAI).
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None


__all__ = ["GenerateRequest", "GenerateResponse"]

