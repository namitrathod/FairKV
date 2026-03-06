import asyncio
import csv
import random
import time
from pathlib import Path
from typing import List

import httpx

from fairkv.config import DEFAULT_TENANT_QUOTA, TENANT_QUOTAS


API_URL = "http://127.0.0.1:8000/generate"

# Label for the current eviction policy, set in config.py via
# ENABLE_QUOTAS / ENABLE_BORROWING. Update this string manually
# depending on which mode you are running:
#
# - "lru_baseline"        -> ENABLE_QUOTAS = False
# - "strict_quota"        -> ENABLE_QUOTAS = True, ENABLE_BORROWING = False
# - "fairkv_quota_borrow" -> ENABLE_QUOTAS = True, ENABLE_BORROWING = True
POLICY_LABEL = "fairkv_quota_borrow"

# This will be set by each scenario function before issuing requests.
SCENARIO_LABEL = "unknown"

# CSV logging setup for Phase 4 benchmarking.
RESULTS_PATH = Path("benchmark_results.csv")
if RESULTS_PATH.exists():
    _csv_file = RESULTS_PATH.open("a", newline="", encoding="utf-8")
    _csv_writer = csv.writer(_csv_file)
else:
    _csv_file = RESULTS_PATH.open("w", newline="", encoding="utf-8")
    _csv_writer = csv.writer(_csv_file)
    _csv_writer.writerow(
        [
            "timestamp",
            "policy",
            "scenario",
            "tenant",
            "latency_ms",
            "input_tokens",
            "output_tokens",
            "tenant_evictions",
            "global_usage",
            "tenant_usage",
            "tenant_quota",
            "borrowed_kv",
        ]
    )


# Phase 2 mixed-load scenario
LONG_PROMPT = " ".join(["long_prompt_token"] * 4000)  # ~4k tokens
SHORT_PROMPT = " ".join(["short"] * 256)  # ~256 tokens

# Phase 3/4 adversarial scenarios (sized so attacker clearly exceeds quota for clearer graphs)
ATTACK_PROMPT = " ".join(["attack_token"] * 2200)   # ~2.2k tokens → A exceeds 40k with 10+ requests
VICTIM_PROMPT = " ".join(["victim"] * 400)          # ~400 tokens

BALANCED_PROMPT = " ".join(["balanced"] * 512)  # ~512 tokens


def _get_quota(tenant_id: str) -> int:
    return TENANT_QUOTAS.get(tenant_id, DEFAULT_TENANT_QUOTA)


async def send_request(
    client: httpx.AsyncClient,
    tenant_id: str,
    prompt: str,
    max_tokens: int,
) -> None:
    payload = {
        "tenant_id": tenant_id,
        "prompt": prompt,
        "max_tokens": max_tokens,
    }
    start = time.perf_counter()
    try:
        resp = await client.post(API_URL, json=payload, timeout=120.0)
        latency_ms = (time.perf_counter() - start) * 1000.0
        resp.raise_for_status()
        data = resp.json()
        # Console log for quick inspection.
        print(
            f"[OK] tenant={tenant_id}"
            f" status={resp.status_code}"
            f" latency_ms={latency_ms:.1f}"
            f" input_tokens={data['input_tokens']}"
            f" output_tokens={data['output_tokens']}"
            f" tenant_usage={data['tenant_current_usage']}"
            f" tenant_peak={data['tenant_peak_usage']}"
            f" tenant_total={data['tenant_total_tokens_processed']}"
            f" tenant_evicted={data['tenant_evicted_tokens']}"
            f" tenant_evictions={data['tenant_eviction_events']}"
            f" global_usage={data['global_current_usage']}"
            f" global_peak={data['global_peak_usage']}"
        )

        # CSV log for Phase 4 benchmarking.
        quota = _get_quota(data["tenant_id"])
        borrowed = max(0, data["tenant_current_usage"] - quota)
        _csv_writer.writerow(
            [
                time.time(),
                POLICY_LABEL,
                SCENARIO_LABEL,
                data["tenant_id"],
                latency_ms,
                data["input_tokens"],
                data["output_tokens"],
                data["tenant_eviction_events"],
                data["global_current_usage"],
                data["tenant_current_usage"],
                quota,
                borrowed,
            ]
        )
    except Exception as exc:
        latency_ms = (time.perf_counter() - start) * 1000.0
        print(f"[ERR] tenant={tenant_id} latency_ms={latency_ms:.1f} error={exc!r}")


async def run_mixed_load(total_requests: int = 50) -> None:
    """
    Scenario 1 (balanced-ish) mixed load:
    - Tenant A: long ~4k prompts
    - Tenant B: short ~256 prompts
    """
    async with httpx.AsyncClient() as client:
        tasks: List[asyncio.Task] = []
        for i in range(total_requests):
            # 60% chance Tenant A, 40% Tenant B
            if random.random() < 0.6:
                tenant_id = "tenant_A"
                prompt = LONG_PROMPT
                max_tokens = 256
            else:
                tenant_id = "tenant_B"
                prompt = SHORT_PROMPT
                max_tokens = 64

            tasks.append(
                asyncio.create_task(
                    send_request(client, tenant_id, prompt, max_tokens)
                )
            )

            # Small jitter between launches to avoid sending all at once
            await asyncio.sleep(0.05)

        await asyncio.gather(*tasks)


async def run_balanced_workload(total_requests: int = 60) -> None:
    """
    Scenario 1: Balanced tenants (A/B/C with medium prompts).
    A: 40%, B: 30%, C: 30%.
    """
    global SCENARIO_LABEL
    SCENARIO_LABEL = "balanced_workload"

    tenants = [("tenant_A", 0.4), ("tenant_B", 0.3), ("tenant_C", 0.3)]

    async with httpx.AsyncClient() as client:
        tasks: List[asyncio.Task] = []
        for _ in range(total_requests):
            r = random.random()
            cumulative = 0.0
            chosen = "tenant_A"
            for tenant_id, prob in tenants:
                cumulative += prob
                if r <= cumulative:
                    chosen = tenant_id
                    break

            tasks.append(
                asyncio.create_task(
                    send_request(client, chosen, BALANCED_PROMPT, 128)
                )
            )
            await asyncio.sleep(0.05)

        await asyncio.gather(*tasks)


async def run_adversarial_load() -> None:
    """
    Scenario 2: Burst attack.
    Sequential so graphs show clear "attacker phase" then "victim phase":
    - First: many A requests (attacker), wait for all to complete.
    - Then: victim B requests. With FairKV, A gets evicted and B is protected.
    """
    global SCENARIO_LABEL
    SCENARIO_LABEL = "burst_attack"

    async with httpx.AsyncClient() as client:
        # Phase 1: attacker only (all A complete before B starts → clear time separation)
        tasks = [
            asyncio.create_task(send_request(client, "tenant_A", ATTACK_PROMPT, 512))
            for _ in range(12)
        ]
        await asyncio.gather(*tasks)

        await asyncio.sleep(0.5)  # brief gap so graphs show two phases

        # Phase 2: victim
        tasks = [
            asyncio.create_task(send_request(client, "tenant_B", VICTIM_PROMPT, 64))
            for _ in range(5)
        ]
        await asyncio.gather(*tasks)


async def run_idle_borrowing_scenario() -> None:
    """
    Scenario 3: Idle borrowing then reclaim.
    Sequential so graphs show clear "A borrows" plateau then "B active, reclaim".
    - Phase 1: many A-only requests (A borrows idle capacity).
    - Short delay so plateau is visible.
    - Phase 2: B requests; A's borrowed KV is reclaimed.
    """
    global SCENARIO_LABEL
    SCENARIO_LABEL = "idle_borrowing"

    async with httpx.AsyncClient() as client:
        # Phase 1: A active, B idle (enough A requests so borrowed KV plateau is visible)
        tasks = [
            asyncio.create_task(send_request(client, "tenant_A", ATTACK_PROMPT, 512))
            for _ in range(15)
        ]
        await asyncio.gather(*tasks)

        # Delay so "borrowed" plateau shows clearly before reclaim
        await asyncio.sleep(2.0)

        # Phase 2: B becomes active; reclaim should trigger
        tasks = [
            asyncio.create_task(send_request(client, "tenant_B", VICTIM_PROMPT, 64))
            for _ in range(8)
        ]
        await asyncio.gather(*tasks)


if __name__ == "__main__":
    # For a given policy configuration (set in fairkv/config.py and POLICY_LABEL),
    # run all core scenarios so the CSV covers normal, burst, and idle-borrow cases.
    #
    # Repeat this script for each policy (lru_baseline, strict_quota, fairkv_quota_borrow)
    # to build a comprehensive benchmark_results.csv for plotting.

    print(f"Running balanced workload for policy={POLICY_LABEL}...")
    asyncio.run(run_balanced_workload())

    print(f"Running burst attack scenario for policy={POLICY_LABEL}...")
    asyncio.run(run_adversarial_load())

    print(f"Running idle borrowing scenario for policy={POLICY_LABEL}...")
    asyncio.run(run_idle_borrowing_scenario())

    _csv_file.flush()

