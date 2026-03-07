# LinkedIn Post: Fair-KV Cache (LLM Multi-Tenancy) (Detailed, with Image)

**Attach this image:** `docs/screenshots/Fair-KV Cache (LLM Multi-Tenancy)_linkedin_infographic.png`

---

## Post Text (copy below)

Multi-tenant LLM inference has a fairness problem.

When many users share one model, a single heavy tenant can monopolize the KV cache — the memory that stores key-value pairs during generation. That tenant gets fast responses; everyone else gets starved, evicted, and slow.

I built **Fair-KV Cache (LLM Multi-Tenancy)** to fix that.

Fair-KV Cache (LLM Multi-Tenancy) is a fairness layer that sits on top of your inference stack and does three things:

**1. Quotas** — Each tenant gets a guaranteed share of the cache (e.g., 40k / 40k / 20k tokens). No one can take the whole pool.

**2. Borrowing** — When a tenant is idle, others can temporarily use that free space (up to a cap). Idle capacity doesn’t go to waste.

**3. Reclaim** — When the idle tenant wakes up, their share is given back immediately. The borrower’s extra usage is evicted. Fairness is restored.

We benchmark it against an LRU baseline (no quotas) and a strict-quota policy (no borrowing) across balanced, burst-attack, and idle-borrowing workloads. In the attack and idle scenarios, Fair-KV Cache (LLM Multi-Tenancy) is the only policy that both lets active tenants borrow idle KV and then evicts the attacker's KV when other tenants become active, so everyone eventually returns to their fair share of the cache.

The project is open source on GitHub — API, load tests, and analysis scripts included. If you’re working on LLM serving, multi-tenancy, or resource fairness, I’d love to hear your thoughts.

🔗 Link in comments

#LLM #MachineLearning #OpenSource #AI #MultiTenant #Inference #Fairness

---

## First Comment (paste your repo link here)

GitHub: https://github.com/namitrathod/FairKV
