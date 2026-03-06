from pathlib import Path
from typing import Dict, Any

import yaml


BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.yaml"


def _load_config() -> Dict[str, Any]:
    if CONFIG_PATH.exists():
        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {}


_cfg = _load_config()


GLOBAL_KV_CAPACITY: int = int(_cfg.get("global_kv_capacity", 100_000))

TENANT_QUOTAS: Dict[str, int] = {
    **{
        "tenant_A": 40_000,
        "tenant_B": 40_000,
        "tenant_C": 20_000,
    },
    **{
        k: int(v)
        for k, v in (_cfg.get("tenants") or {}).items()
    },
}
DEFAULT_TENANT_QUOTA: int = 0  # 0 means "no explicit quota" for unknown tenants.

policy_cfg = _cfg.get("policy") or {}

# Fairness / quota feature flags.
ENABLE_QUOTAS: bool = bool(policy_cfg.get("enable_quotas", True))

# When True, tenants can temporarily borrow unused capacity
# from others up to BORROWING_LIMIT_FACTOR * base_quota.
ENABLE_BORROWING: bool = bool(policy_cfg.get("enable_borrowing", True))

# How far above base quota a tenant can go via borrowing.
BORROWING_LIMIT_FACTOR: float = float(
    policy_cfg.get("borrowing_limit_factor", 1.5)
)

# Local vLLM model (only used when USE_VLLM is True and environment supports it).
MODEL_NAME = "facebook/opt-125m"
USE_VLLM: bool = False

# Remote LLM configuration (hosted API, e.g. OpenAI).
remote_llm_cfg = _cfg.get("remote_llm") or {}
REMOTE_LLM_PROVIDER: str = str(remote_llm_cfg.get("provider", "openai"))
REMOTE_LLM_MODEL: str = str(remote_llm_cfg.get("model", "gpt-4o-mini"))
USE_REMOTE_LLM: bool = bool(remote_llm_cfg.get("enabled", True))
