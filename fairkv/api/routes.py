import time

from fastapi import APIRouter, HTTPException

from fairkv.config import (
    MODEL_NAME,
    REMOTE_LLM_MODEL,
    REMOTE_LLM_PROVIDER,
    USE_REMOTE_LLM,
    USE_VLLM,
)
from fairkv.core.llm_engine import SamplingParams, generate_with_remote_llm, get_llm
from fairkv.core.tenant_manager import TenantUsageTracker
from fairkv.schemas.generate import GenerateRequest, GenerateResponse


router = APIRouter()

tenant_tracker = TenantUsageTracker()


def estimate_tokens_from_text(text: str) -> int:
    """
    Very rough token estimator based on whitespace-split words.
    For Phase 1 we just need a stable heuristic.
    """
    if not text:
        return 0
    # Simple heuristic: 1 word ~= 1 token.
    return len(text.split())


@router.post("/generate", response_model=GenerateResponse)
async def generate(request: GenerateRequest) -> GenerateResponse:
    start_time = time.perf_counter()

    if not request.tenant_id:
        raise HTTPException(status_code=400, detail="tenant_id is required")

    input_tokens = estimate_tokens_from_text(request.prompt)

    # Track that this tenant has an active request.
    tenant_tracker.start_request(request.tenant_id, input_tokens)

    try:
        if USE_VLLM:
            llm = get_llm()
            sampling_params = SamplingParams(max_tokens=request.max_tokens)
            vllm_outputs = llm.generate(
                [request.prompt], sampling_params=sampling_params
            )
            output_text = vllm_outputs[0].outputs[0].text
            llm_provider, llm_model = "vllm", MODEL_NAME
        elif USE_REMOTE_LLM:
            output_text = generate_with_remote_llm(
                request.prompt, request.max_tokens
            )
            llm_provider, llm_model = REMOTE_LLM_PROVIDER, REMOTE_LLM_MODEL
        else:
            # Stubbed response when no LLM backend is enabled.
            output_text = f"(stubbed response) You said: {request.prompt[:100]}"
            llm_provider, llm_model = None, None

        output_tokens = estimate_tokens_from_text(output_text)

        usage_snapshot = tenant_tracker.finish_request(
            tenant_id=request.tenant_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )

        latency_ms = (time.perf_counter() - start_time) * 1000.0

        # Basic console logging for observability.
        llm_label = f"{llm_provider}/{llm_model}" if (llm_provider and llm_model) else "stub"
        print(
            "[REQUEST]"
            f" llm={llm_label}"
            f" tenant={request.tenant_id}"
            f" input_tokens={input_tokens}"
            f" output_tokens={output_tokens}"
            f" estimated_kv_for_request={usage_snapshot['estimated_kv_for_request']}"
            f" tenant_current_usage={usage_snapshot['tenant_current_usage']}"
            f" tenant_peak_usage={usage_snapshot['tenant_peak_usage']}"
            f" tenant_total_tokens_processed={usage_snapshot['tenant_total_tokens_processed']}"
            f" tenant_evicted_tokens={usage_snapshot['tenant_evicted_tokens']}"
            f" tenant_eviction_events={usage_snapshot['tenant_eviction_events']}"
            f" global_current_usage={usage_snapshot['global_current_usage']}"
            f" global_peak_usage={usage_snapshot['global_peak_usage']}"
            f" latency_ms={latency_ms:.2f}"
        )

        return GenerateResponse(
            tenant_id=request.tenant_id,
            prompt=request.prompt,
            output=output_text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            tenant_current_usage=usage_snapshot["tenant_current_usage"],
            tenant_active_requests=usage_snapshot["tenant_active_requests"],
            tenant_peak_usage=usage_snapshot["tenant_peak_usage"],
            tenant_total_tokens_processed=usage_snapshot[
                "tenant_total_tokens_processed"
            ],
            tenant_evicted_tokens=usage_snapshot["tenant_evicted_tokens"],
            tenant_eviction_events=usage_snapshot["tenant_eviction_events"],
            global_current_usage=usage_snapshot["global_current_usage"],
            global_peak_usage=usage_snapshot["global_peak_usage"],
            estimated_kv_for_request=usage_snapshot["estimated_kv_for_request"],
            latency_ms=latency_ms,
            llm_provider=llm_provider,
            llm_model=llm_model,
        )
    except Exception as exc:
        # Make sure we always release usage even on failure.
        tenant_tracker.finish_request(
            tenant_id=request.tenant_id,
            input_tokens=input_tokens,
            output_tokens=0,
        )
        raise HTTPException(
            status_code=500,
            detail=f"Generation failed: {exc}",
        ) from exc

