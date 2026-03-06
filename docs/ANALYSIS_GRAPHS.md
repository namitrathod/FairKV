# FairKV Analysis Graphs — Explanation

This document explains what each type of graph in `analysis_outputs/` shows and how to get **clear, readable graphs** for the README, LinkedIn, or portfolio.

---

## Getting clear comparison graphs

The test cases are tuned so that:

1. **Burst attack** and **idle borrowing** run **sequentially** (attacker/victim or phase1/phase2), so time-series plots show clear “phases” instead of mixed completion order.
2. **Burst:** 12 attacker (A) requests complete first, then 5 victim (B) requests — so P95/evictions and borrowed KV show a clear “A then B” story.
3. **Idle:** 15 A-only requests, then a 2s gap, then 8 B requests — so “A borrows” plateau is visible, then “reclaim when B activates”.

**For the clearest policy comparison (LRU vs strict_quota vs FairKV):**

- Run benchmarks with **stub LLM** (no API calls) so latency and evictions are not swamped by OpenAI variance:
  - In `config.yaml` set `remote_llm.enabled: false`. Restart the server, then run `load_test.py`.
- Run **load_test.py three times**, each time with a **different policy** and matching config:
  1. **LRU baseline:** In `config.yaml` set `policy.enable_quotas: false`. In `load_test.py` set `POLICY_LABEL = "lru_baseline"`. Restart server, run `py load_test.py`.
  2. **Strict quota:** Set `policy.enable_quotas: true`, `policy.enable_borrowing: false`, `POLICY_LABEL = "strict_quota"`. Restart server, run `py load_test.py`.
  3. **FairKV:** Set `policy.enable_borrowing: true`, `POLICY_LABEL = "fairkv_quota_borrow"`. Restart server, run `py load_test.py`.
- Keep appending to the same `benchmark_results.csv` (load_test appends by default).
- Run `py -m analysis.plots`.

Then **P95 latency** and **Evictions** will have **three bars per tenant** (one per policy), making it obvious that FairKV protects the victim and evicts the attacker.

**For “real LLM” screenshots:** Use OpenAI once with FairKV only for the Swagger/API screenshot; use stub + three policies for the comparison graphs.

---

## 1. Borrowed KV over time

**What it plots:** For each tenant, **Borrowed KV (tokens)** = `max(0, tenant_usage − tenant_quota)`. So it’s how much a tenant is using **above** their quota (i.e. borrowed from idle capacity).

**Policy:** Only meaningful when policy is **fairkv_quota_borrow** (quotas + borrowing enabled). Other policies keep usage at or below quota, so borrowed KV stays 0.

---

### 1a. Borrowed KV — **balanced_workload** (fairkv_quota_borrow)

**What you see:** All three lines (tenant_A, tenant_B, tenant_C) are flat at **0** for the whole run.

**Explanation:**  
In a balanced workload, no tenant exceeds their quota. Requests are spread across A, B, and C with similar-sized prompts (e.g. 512 tokens) and modest `max_tokens`, so each tenant’s usage stays within their quota (e.g. A/B = 40k, C = 20k). There is no need to borrow, so **Borrowed KV = 0** for everyone. This shows that under fair, balanced load, the system doesn’t need to use the borrowing mechanism.

**Portfolio line:** *“Under balanced load, all tenants stay within quota; no borrowing.”*

---

### 1b. Borrowed KV — **burst_attack** (fairkv_quota_borrow)

**What you see:**  
- **tenant_A (attacker):** Sharp spikes (e.g. up to ~16k–17.5k tokens), then a long decay back to 0.  
- **tenant_B (victim):** Stays at or near 0.

**Explanation:**  
- **Tenant A** sends many large requests (e.g. 1.5k input tokens, high `max_tokens`) and quickly goes over its quota (e.g. 40k). The policy allows A to **borrow** from the global pool (idle capacity), so A’s borrowed KV spikes.  
- As time passes, A’s usage is **evicted or reclaimed** (oldest-first eviction when global capacity is needed, or reclaim when B becomes active), so borrowed KV gradually drops back to 0.  
- **Tenant B** only sends smaller requests and stays within its quota, so B’s borrowed KV stays 0.

**Portfolio line:** *“Under burst attack, the attacker (A) borrows heavily; the victim (B) stays within quota. Borrowed KV then decays as the system evicts/reclaims.”*

---

### 1c. Borrowed KV — **idle_borrowing** (fairkv_quota_borrow)

**What you see:**  
- **tenant_A:** Spikes up to ~16k borrowed, then drops (sometimes in steps) back to 0; pattern can repeat.  
- **tenant_B:** Stays at 0 for most of the run.

**Explanation:**  
- **Phase 1 — A active, B idle:** Only A is sending requests. A uses its quota and then **borrows** the unused (idle) capacity that would have been B’s. So A’s borrowed KV jumps up.  
- **Phase 2 — B becomes active:** When B starts sending requests, the system **reclaims** the capacity A had borrowed. A’s borrowed KV drops back to 0 so B can use its quota.  
- The spikes and decays show “borrow when others are idle, give back when they need it.”

**Portfolio line:** *“Idle borrowing: A uses idle capacity when B is idle; when B becomes active, A’s borrowed KV is reclaimed so B gets its share.”*

---

## 2. Other graph types (in `analysis_outputs/`)

| Graph | What it shows |
|-------|----------------|
| **P95 latency** (per scenario) | 95th percentile request latency (ms) per tenant and per policy. Use **burst_attack** to show FairKV protecting the victim (B’s P95 stays lower than with LRU). |
| **Evictions** (per scenario) | Total eviction events per tenant per policy. In **burst_attack**, attacker (A) has evictions; victim (B) has few or none with FairKV. |
| **Global usage** (per scenario) | Total KV cache usage (tokens) over time. Shows how close the system is to global capacity. |
| **Tenant usage vs quota** (per scenario + policy) | Each tenant’s KV usage over time with a horizontal dashed line for their quota. Usage above the line = borrowing; reclaim shows as usage dropping back to the quota line. |

---

## 3. Which graphs to use in README / portfolio

- **Borrowed KV (idle_borrowing)** — Best single graph to show “borrow when idle, reclaim when active.”  
- **Borrowed KV (burst_attack)** — Good to show attacker borrowing and then decay.  
- **P95 latency (burst_attack)** — Best to show fairness: victim’s latency protected under FairKV.  
- **Evictions (burst_attack)** — Shows attacker evicted, victim not.  
- **Tenant usage vs quota (idle_borrowing, fairkv_quota_borrow)** — Complements borrowed KV by showing usage vs quota line.

You can add 1–2 sentence captions under each screenshot using the “Portfolio line” text above.
