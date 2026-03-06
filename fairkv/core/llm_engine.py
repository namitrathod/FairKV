import os
from typing import Optional

from fairkv.config import MODEL_NAME, REMOTE_LLM_MODEL, REMOTE_LLM_PROVIDER

try:
    from vllm import LLM, SamplingParams
except ImportError:  # pragma: no cover - import-time failure path
    LLM = None  # type: ignore
    SamplingParams = None  # type: ignore

from openai import OpenAI


llm_instance: Optional["LLM"] = None
_openai_client: Optional[OpenAI] = None


def get_llm() -> "LLM":
    """
    Lazily initialize the vLLM engine.
    """
    global llm_instance
    if llm_instance is None:
        if LLM is None:
            raise RuntimeError(
                "vLLM is not installed. Please run `pip install vllm`."
            )
        llm_instance = LLM(model=MODEL_NAME)
    return llm_instance


def generate_with_remote_llm(prompt: str, max_tokens: int) -> str:
    """
    Generate text using a hosted LLM API.

    Currently supports OpenAI via OPENAI_API_KEY environment variable.
    """
    global _openai_client

    if REMOTE_LLM_PROVIDER != "openai":
        raise RuntimeError(f"Unsupported remote LLM provider: {REMOTE_LLM_PROVIDER}")

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Please export it or pass it to Docker "
            "with -e OPENAI_API_KEY=..."
        )

    if _openai_client is None:
        _openai_client = OpenAI(api_key=api_key)

    # Simple completion-style call; adjust if you want chat semantics.
    response = _openai_client.responses.create(
        model=REMOTE_LLM_MODEL,
        input=prompt,
        max_output_tokens=max_tokens,
    )

    # Extract the text from the first output.
    try:
        text = response.output[0].content[0].text
    except Exception as exc:  # pragma: no cover - defensive
        raise RuntimeError(f"Unexpected OpenAI response format: {exc}") from exc

    return text


__all__ = ["get_llm", "SamplingParams", "generate_with_remote_llm"]

