# FairKV: Fair KV-Cache for Multi-Tenant LLM Inference

**When many users share one LLM, a heavy user can hog the cache and slow everyone else.** FairKV gives each tenant a fair share, lets them borrow when others are idle, and reclaims that share when the other tenant needs it—so you get fairness and better utilization in one layer.

---

## Why This Matters

In multi-tenant LLM serving, the **KV cache** (key–value cache) is the memory that holds attention keys and values during generation. If one tenant sends a burst of long requests, it can fill the shared cache and evict others’ data—leading to high latency and unfairness. FairKV adds:

| Feature | What it does |
|--------|----------------|
| **Quotas** | Each tenant gets a guaranteed slice (e.g. 40k / 40k / 20k tokens). No one can take the whole pool. |
| **Borrowing** | When a tenant is idle, others can use that free space (up to a cap). Idle capacity isn’t wasted. |
| **Reclaim** | When the idle tenant wakes up, their share is given back; the borrower’s extra usage is evicted. |
| **Metrics** | Per-tenant latency, evictions, and usage so you can see fairness in action. |

Runs with **OpenAI** (or stub mode for local benchmarks). **Docker** + **config-driven**.

---

## Quick Start

**1. Run with Docker (recommended)**

```bash
docker build -t fairkv .
docker run -p 8000:8000 --env-file .env fairkv
```

Create a `.env` with `OPENAI_API_KEY=your_key` (see `.env.example`). Set `remote_llm.enabled: false` in `config.yaml` for stub mode (no API calls).

![Docker build](screenshots/docker_build.png)

**2. Run locally**

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Open **http://127.0.0.1:8000/docs** for the API UI.

![FastAPI running](screenshots/fastapi_uvicorn_running.png)

---

## API at a Glance

**POST /generate** — Send `tenant_id`, `prompt`, and `max_tokens`. You get back the generated text plus fairness metrics: usage, evictions, latency, and more.

![Swagger UI](screenshots/swagger_ui.png)

![Generate endpoint response](screenshots/generate_endpoint_response.png)

All metrics (tenant usage, quota, borrowed KV, evictions, global usage) are in the response so you can log or monitor fairness in production.

---

## How We Evaluate It

We compare three cache policies on the same workloads:

- **LRU baseline** — No quotas; whoever used it last can fill the cache.
- **Strict quota** — Per-tenant limits; no borrowing.
- **FairKV** — Quotas + borrowing + reclaim.

Workloads:

- **Balanced** — All tenants send similar traffic.
- **Burst attack** — One heavy tenant (attacker), one light (victim).
- **Idle borrowing** — One tenant active, then the other wakes up (tests reclaim).

**Run the load test** (with API server running):

```bash
py load_test.py
```

Each run appends rows to `benchmark_results.csv`. For a full policy comparison, run the test three times (once per policy: change `config.yaml` and `POLICY_LABEL` in `load_test.py`). See `docs/ANALYSIS_GRAPHS.md` for step-by-step.

![Load test — balanced workload](screenshots/load_test_command_balanced.png)

![Burst attack run](screenshots/burst_attack_run.png)

![Idle borrowing run](screenshots/idle_borrowing.png)

**Generate graphs from the CSV:**

```bash
py -m analysis.plots
```

This reads `benchmark_results.csv` and writes all graphs to `analysis_outputs/`. The script also prints fairness metrics (Jain’s index, P50/P95/P99) per policy and scenario.

![Benchmark CSV](screenshots/benchmark_results_csv.png)

![Analysis plots — success](screenshots/analysis_plots_success.png)

---

## What Each Graph Shows

All graphs are generated from `benchmark_results.csv`. Default setup: quotas **40k / 40k / 20k** (A / B / C), global cap **100k**, borrowing up to ~1.5× quota.

### 1. P95 Latency

**Meaning:** 95th percentile request latency (ms) per tenant. Lower is better; fairness means no tenant has a much higher bar.

| Scenario | What you see |
|----------|----------------|
| **Balanced** | All three policies give similar P95 (system not stressed). |
| **Burst attack** | Strict quota has lowest P95; FairKV does more eviction/reclaim so may have higher tail latency here. |
| **Idle borrowing** | FairKV gives lower P95 for both tenants than LRU and strict quota. |

![P95 — balanced](docs/screenshots/p95_latency_balanced_workload.png)

![P95 — burst attack](docs/screenshots/p95_latency_burst_attack.png)

![P95 — idle borrowing](docs/screenshots/p95_latency_idle_borrowing.png)

---

### 2. Evictions

**Meaning:** How many times each tenant’s cache was evicted (to make room or to reclaim). Shown per tenant.

| Scenario | What you see |
|----------|----------------|
| **Balanced** | Low or zero evictions for everyone. |
| **Burst attack** | Attacker (A) has many evictions; victim (B) has few or none with FairKV. |
| **Idle borrowing** | A has evictions when B wakes up (reclaim); B has few or none. |

![Evictions — balanced](docs/screenshots/evictions_balanced_workload.png)

![Evictions — burst attack](docs/screenshots/evictions_burst_attack.png)

![Evictions — idle borrowing](docs/screenshots/evictions_idle_borrowing.png)

---

### 3. Global KV Usage

**Meaning:** Total cache usage (tokens) over time. Should stay at or below 100k.

| Scenario | What you see |
|----------|----------------|
| **Balanced** | Curve grows then levels or wobbles as entries are evicted. |
| **Burst attack** | Rises when attacker runs; can dip when victim runs and attacker is evicted. |
| **Idle borrowing** | High when only A is active (A borrows); drops when B activates and A’s borrowed part is reclaimed. |

![Global usage — balanced](docs/screenshots/global_usage_balanced_workload.png)

![Global usage — burst attack](docs/screenshots/global_usage_burst_attack.png)

![Global usage — idle borrowing](docs/screenshots/global_usage_idle_borrowing.png)

---

### 4. Tenant Usage vs Quota

**Meaning:** Each tenant’s usage over time. The dashed line is their quota (40k or 20k). **Above the line = borrowing**; **dropping back to the line = reclaim**.

| Scenario | What you see |
|----------|----------------|
| **Balanced** | All tenants at or below their quota line. |
| **Burst attack** | A goes above 40k then drops back; B stays below 40k. |
| **Idle borrowing** | A above 40k (borrowing), then A drops back to 40k when B becomes active. |

![Tenant vs quota — balanced (FairKV)](docs/screenshots/tenant_usage_vs_quota_balanced_workload_fairkv_quota_borrow.png)

![Tenant vs quota — burst attack (FairKV)](docs/screenshots/tenant_usage_vs_quota_burst_attack_fairkv_quota_borrow.png)

![Tenant vs quota — idle borrowing (FairKV)](docs/screenshots/tenant_usage_vs_quota_idle_borrowing_fairkv_quota_borrow.png)

**Simple read:** A **rise** = request finished and added KV. A **fall** = eviction or reclaim. **Above 40k** = borrowing; **back to 40k or below** = reclaim.

---

### 5. Borrowed KV Over Time

**Meaning:** How much each tenant is using *above* their quota (borrowed from idle capacity). Only non-zero when borrowing is enabled (FairKV).

| Scenario | What you see |
|----------|----------------|
| **Balanced** | All lines at 0 (no one exceeds quota). |
| **Burst attack** | A’s line spikes (e.g. 8k–17k) then decays to 0; B stays at 0. |
| **Idle borrowing** | A’s line goes up (A borrows), then drops to 0 when B starts (reclaim). B stays at 0. |

![Borrowed KV — balanced (FairKV)](docs/screenshots/borrowed_kv_balanced_workload_fairkv_quota_borrow.png)

![Borrowed KV — burst attack (FairKV)](docs/screenshots/borrowed_kv_burst_attack_fairkv_quota_borrow.png)

![Borrowed KV — idle borrowing (FairKV)](docs/screenshots/borrowed_kv_idle_borrowing_fairkv_quota_borrow.png)

---

### 6. Policy Comparison (LRU vs Strict Quota vs FairKV)

All three policies are run on the same workloads. The graphs check that the implementation matches the design:

- **LRU baseline (no quotas):** Borrowed KV is always 0. Evictions are 0 in these runs (we don’t hit the 100k cap). Usage vs quota is just natural variation.
- **Strict quota (no borrowing):** Each tenant is capped at its quota; borrowed KV = 0. Evictions are rare. Good tail latency but idle capacity is unused.
- **FairKV (quotas + borrowing + reclaim):**
  - **Balanced:** Everyone under quota; borrowed KV = 0.
  - **Burst attack:** A goes above quota, borrowed KV spikes for A only, evictions charged to A; B stays under quota.
  - **Idle borrowing:** When B is idle, A’s usage and borrowed KV go up; when B becomes active, A’s borrowed KV drops to 0 and usage returns to the quota line (reclaim).

We also compute **Jain’s fairness index** over per-tenant throughput (`py -m analysis.plots` prints it). FairKV keeps high throughput and strong fairness (e.g. Jain ≈ 0.9+ in idle borrowing). The main difference between policies is **how** they allocate and reclaim KV cache—the graphs show that quotas, borrowing, and reclaim are wired correctly.

---

## Screenshots and Artifacts

| Folder | Contents |
|--------|----------|
| **screenshots/** | Run-time screenshots: Docker build, Uvicorn, Swagger UI, `/generate` response, load test terminal, analysis plots terminal, benchmark CSV. |
| **docs/screenshots/** | All graphs produced by `py -m analysis.plots` (P95, evictions, global usage, tenant usage vs quota, borrowed KV). Committed so the README displays on GitHub. To refresh: run `py -m analysis.plots`, then copy `analysis_outputs/*.png` here. |


---

## Project Layout

```
FairKV/
├── .env.example          # Env template (copy to .env)
├── .gitignore
├── config.yaml           # Quotas, policy, LLM settings
├── requirements.txt
├── Dockerfile
├── main.py               # FastAPI app entry
├── load_test.py          # Benchmark runner → benchmark_results.csv
├── analysis/
│   ├── __init__.py
│   └── plots.py          # CSV → analysis_outputs/*.png
├── docs/
│   ├── ANALYSIS_GRAPHS.md
│   └── screenshots/      # Optional docs/portfolio images
├── fairkv/               # Core package
│   ├── config.py
│   ├── api/              # Routes
│   ├── core/             # Tenant manager, LLM engine
│   └── schemas/
├── screenshots/          # Run-time screenshots (Docker, Swagger, load test, etc.)
└── tests/
    ├── __init__.py
    └── test_api.py       # API tests (pytest)
```

**Run tests:** `pytest tests/` (install pytest: `pip install pytest`).

---

## License

MIT.
