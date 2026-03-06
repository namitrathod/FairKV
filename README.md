# FairKV: Fair KV-Cache for Multi-Tenant LLM Inference

When many users (tenants) share one LLM, a heavy user can hog the cache and slow everyone else. **FairKV** gives each tenant a fair share, lets them borrow when others are idle, and takes that borrowed share back when the other tenant needs it.

---

## What FairKV Does

- **Quotas** — Each tenant gets a limit (e.g. 40k tokens). No one can take the whole cache.
- **Borrowing** — If one tenant is idle, another can use that free space (up to a cap).
- **Reclaim** — When the idle tenant wakes up, their share is given back; the borrower’s extra usage is evicted.
- **Metrics** — Latency, evictions, and usage per tenant so you can see fairness in action.
- **Runs with** — OpenAI (or stub mode for cheap local benchmarks). Docker + config-driven.

---

## Quick Start

**Run locally**

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Open **http://127.0.0.1:8000/docs** for the API UI.

**Run in Docker**

```bash
docker build -t fairkv .
docker run -p 8000:8000 -e OPENAI_API_KEY=your_key fairkv
```

**Configure** — Edit `config.yaml` for quotas, policy (enable/disable quotas and borrowing), and which LLM to use. Set `remote_llm.enabled: false` to use stub mode (no API calls) for benchmarks.

---

## API in One Sentence

**POST /generate** with `tenant_id`, `prompt`, and `max_tokens`. You get back the generated text plus fairness metrics (usage, evictions, latency). See the Swagger page for the full shape.

---

## How We Evaluate It

We compare three ways of managing the cache:

- **LRU** — No quotas; whoever used it last can fill the cache.
- **Strict quota** — Everyone has a limit; no borrowing.
- **FairKV** — Quotas + borrowing + reclaim.

We run three workloads: **balanced** (everyone similar), **burst attack** (one heavy tenant, one light), and **idle borrowing** (one active, then the other wakes up).

**Commands**

```bash
py load_test.py       # Sends requests, writes one row per request to benchmark_results.csv
py -m analysis.plots  # Reads the CSV and saves graphs to analysis_outputs/
```

For a clear comparison of all three policies, use stub mode and run `load_test.py` three times (once per policy). See `docs/ANALYSIS_GRAPHS.md` for the exact steps.

---

## Where the Graphs Come From

Every point on every graph comes from **benchmark_results.csv**. The load test writes one row per successful request (timestamp, tenant, latency, usage, evictions, etc.). The plot script only reads that CSV and draws the lines and bars. So: **run load test → CSV fills up → run plots → graphs**.

---

## The Graphs (What Each One Shows)

Default numbers: quotas **40k / 40k / 20k** for A / B / C, global cap **100k**, borrowing up to about **1.5×** quota. Latency in **ms**, time in **seconds**.

---

### 1. P95 Latency

**Meaning:** For each tenant, the 95th percentile of request latency (ms). Lower is better. Fair = no tenant has a much higher bar than the others.

| Scenario | What you see |
|----------|----------------|
| **Balanced** | Bars for A, B, C in a similar range. |
| **Burst attack** | With FairKV, the victim (B) has a lower bar than with LRU. |
| **Idle borrowing** | Both A and B get reasonable latency when one was borrowing and then gave capacity back. |

![P95 balanced](docs/screenshots/p95_latency_balanced_workload.png)  
![P95 burst](docs/screenshots/p95_latency_burst_attack.png)  
![P95 idle](docs/screenshots/p95_latency_idle_borrowing.png)

---

### 2. Evictions

**Meaning:** How many times each tenant’s cache was evicted (to make room or to reclaim). Shown as a count per tenant.

| Scenario | What you see |
|----------|----------------|
| **Balanced** | Low or zero evictions for everyone. |
| **Burst attack** | Attacker (A) has many evictions; victim (B) has few or none with FairKV. |
| **Idle borrowing** | A has evictions when B wakes up (reclaim); B has few or none. |

![Evictions balanced](docs/screenshots/evictions_balanced_workload.png)  
![Evictions burst](docs/screenshots/evictions_burst_attack.png)  
![Evictions idle](docs/screenshots/evictions_idle_borrowing.png)

---

### 3. Global KV Usage

**Meaning:** Total cache usage (tokens) over time. Should stay at or below 100k.

| Scenario | What you see |
|----------|----------------|
| **Balanced** | Curve grows then levels or wobbles as entries are evicted. |
| **Burst attack** | Rises when the attacker runs; can dip when the victim runs and the attacker is evicted. |
| **Idle borrowing** | High when only A is active (A borrows); can drop when B activates and A’s borrowed part is reclaimed. |

![Global balanced](docs/screenshots/global_usage_balanced_workload.png)  
![Global burst](docs/screenshots/global_usage_burst_attack.png)  
![Global idle](docs/screenshots/global_usage_idle_borrowing.png)

---

### 4. Tenant Usage vs Quota

**Meaning:** Each tenant’s usage over time. The dashed line is their quota (40k or 20k). Above the line = borrowing; dropping back to the line = reclaim.

| Scenario | What you see |
|----------|----------------|
| **Balanced** | All tenants at or below their quota line. |
| **Burst attack** | A goes above 40k then drops back; B stays below 40k. |
| **Idle borrowing** | A above 40k (borrowing), then A drops back to 40k when B becomes active. |

![Tenant vs quota balanced](docs/screenshots/tenant_usage_vs_quota_balanced_workload_fairkv_quota_borrow.png)  
![Tenant vs quota burst](docs/screenshots/tenant_usage_vs_quota_burst_attack_fairkv_quota_borrow.png)  
![Tenant vs quota idle](docs/screenshots/tenant_usage_vs_quota_idle_borrowing_fairkv_quota_borrow.png)

**Reading the idle-borrowing graph:** A **rise** = a request finished and added KV. A **fall** = eviction or reclaim removed KV. **Above 40k** = borrowing; **back to 40k or below** = reclaim. Around 25k seconds, A and B both rise because both had a request complete around the same time (same clock, not one causing the other). Simple version: two kids sharing a toy box — rise = kid added toys, fall = we took toys out; both rise at 25k because both “finished a game” at that time.

---

### 5. Borrowed KV Over Time

**Meaning:** How much each tenant is using *above* their quota (borrowed from idle capacity). Only non-zero when borrowing is enabled.

| Scenario | What you see |
|----------|----------------|
| **Balanced** | All lines at 0 (no one exceeds quota). |
| **Burst attack** | A’s line spikes (e.g. 8k–17k) then decays to 0; B stays at 0. |
| **Idle borrowing** | A’s line goes up (A borrows), then drops to 0 when B starts (reclaim). B stays at 0. |

![Borrowed balanced](docs/screenshots/borrowed_kv_balanced_workload_fairkv_quota_borrow.png)  
![Borrowed burst](docs/screenshots/borrowed_kv_burst_attack_fairkv_quota_borrow.png)  
![Borrowed idle](docs/screenshots/borrowed_kv_idle_borrowing_fairkv_quota_borrow.png)

---

## Screenshots for Portfolio / LinkedIn

1. Swagger: one successful POST /generate with real output and `llm_provider` / `llm_model` visible.  
2. Response body: same request, showing metrics.  
3. Docker: terminal with `docker run ... fairkv` and “Uvicorn running”.

The graphs above can be used as-is or copied to `docs/screenshots/`.

---

## Project Layout

```
FairKV/
├── .env.example          # Env template (copy to .env)
├── .gitignore
├── LICENSE               # MIT
├── README.md
├── config.yaml           # Quotas, policy, LLM settings
├── requirements.txt
├── Dockerfile
├── main.py               # FastAPI app entry
├── load_test.py          # Benchmark runner → benchmark_results.csv
├── analysis/
│   ├── __init__.py
│   └── plots.py          # CSV → analysis_outputs/*.png (copy to docs/screenshots/ for README)
├── docs/
│   ├── ANALYSIS_GRAPHS.md
│   └── screenshots/      # Optional portfolio images
├── fairkv/               # Core package
│   ├── __init__.py
│   ├── config.py
│   ├── api/              # Routes
│   ├── core/             # Tenant manager, LLM engine
│   └── schemas/
└── tests/
    ├── __init__.py
    └── test_api.py       # API tests (pytest)
```

Run tests: `pytest tests/` (install pytest first: `pip install pytest`).

---

## License

MIT.

