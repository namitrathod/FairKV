import time
from dataclasses import dataclass
from typing import Dict, List, Tuple

from fairkv.config import (
    BORROWING_LIMIT_FACTOR,
    DEFAULT_TENANT_QUOTA,
    ENABLE_BORROWING,
    ENABLE_QUOTAS,
    GLOBAL_KV_CAPACITY,
    TENANT_QUOTAS,
)


@dataclass
class TenantStats:
    current_usage: int = 0
    active_requests: int = 0
    peak_usage: int = 0
    total_tokens_processed: int = 0
    evicted_tokens: int = 0
    eviction_events: int = 0


class TenantUsageTracker:
    """
    Simple in-memory tracker for simulated KV usage.

    estimated_kv_usage = input_tokens + output_tokens

    Phase 2 adds:
    - Peak global usage
    - Per-tenant peak usage
    - Per-tenant cumulative tokens processed
    - Optional simple KV TTL simulation so usage persists
      for a configurable number of seconds after a request.
    """

    def __init__(
        self,
        global_capacity: int = GLOBAL_KV_CAPACITY,
        kv_ttl_seconds: float = 5.0,
    ) -> None:
        self.global_capacity = global_capacity
        self.tenant_usage: Dict[str, TenantStats] = {}
        self.current_global_usage: int = 0
        self.peak_global_usage: int = 0

        self.tenant_quotas: Dict[str, int] = TENANT_QUOTAS
        self.default_tenant_quota: int = DEFAULT_TENANT_QUOTA

        # If > 0, we keep KV "alive" for this many seconds
        # after a request finishes before releasing usage.
        self.kv_ttl_seconds = kv_ttl_seconds
        # Each entry: (tenant_id, tokens, expires_at)
        self._pending_releases: List[Tuple[str, int, float]] = []

    def _get_or_create_tenant(self, tenant_id: str) -> TenantStats:
        if tenant_id not in self.tenant_usage:
            self.tenant_usage[tenant_id] = TenantStats()
        return self.tenant_usage[tenant_id]

    def _get_quota(self, tenant_id: str) -> int:
        return self.tenant_quotas.get(tenant_id, self.default_tenant_quota)

    def _cleanup_expired(self) -> None:
        """
        Release KV usage whose simulated lifetime has expired.
        """
        if self.kv_ttl_seconds <= 0:
            return

        now = time.monotonic()
        remaining: List[Tuple[str, int, float]] = []

        for tenant_id, tokens, expires_at in self._pending_releases:
            if expires_at <= now:
                tenant = self._get_or_create_tenant(tenant_id)
                tenant.current_usage = max(tenant.current_usage - tokens, 0)
                self.current_global_usage = max(self.current_global_usage - tokens, 0)
            else:
                remaining.append((tenant_id, tokens, expires_at))

        self._pending_releases = remaining

    def _enforce_tenant_quota(self, tenant_id: str) -> None:
        """
        Evict this tenant's oldest KV "segments" until its
        current_usage is within its quota (if any).
        """
        quota = self._get_quota(tenant_id)
        if quota <= 0:
            # No explicit quota configured.
            return

        tenant = self._get_or_create_tenant(tenant_id)
        if tenant.current_usage <= quota:
            return

        # Oldest-first eviction among this tenant's pending segments.
        remaining: List[Tuple[str, int, float]] = []
        for seg_tenant, tokens, expires_at in self._pending_releases:
            if tenant.current_usage <= quota:
                remaining.append((seg_tenant, tokens, expires_at))
                continue

            if seg_tenant == tenant_id:
                # Evict this segment.
                tenant.current_usage = max(tenant.current_usage - tokens, 0)
                self.current_global_usage = max(
                    self.current_global_usage - tokens,
                    0,
                )
                tenant.evicted_tokens += tokens
                tenant.eviction_events += 1
            else:
                remaining.append((seg_tenant, tokens, expires_at))

        self._pending_releases = remaining

    def _reclaim_borrowed_for_new_tenant(self, tenant_id: str) -> None:
        """
        When a tenant becomes active, reclaim borrowed capacity
        from other tenants by forcing them back to their base quota.
        """
        if not ENABLE_QUOTAS or not ENABLE_BORROWING:
            return

        # For every other tenant that is above its quota,
        # strictly enforce its own quota.
        for other_id in list(self.tenant_usage.keys()):
            if other_id == tenant_id:
                continue
            other_tenant = self._get_or_create_tenant(other_id)
            quota = self._get_quota(other_id)
            if quota <= 0:
                continue
            if other_tenant.current_usage > quota:
                self._enforce_tenant_quota(other_id)

    def start_request(self, tenant_id: str, input_tokens: int) -> None:
        """
        Called when a request is accepted.
        We treat "becoming active" as a signal to reclaim borrowed
        capacity from other tenants if needed.
        """
        self._cleanup_expired()
        self._reclaim_borrowed_for_new_tenant(tenant_id)

        tenant = self._get_or_create_tenant(tenant_id)
        tenant.active_requests += 1

    def finish_request(
        self,
        tenant_id: str,
        input_tokens: int,
        output_tokens: int,
    ) -> dict:
        """
        Called when a request finishes.

        We estimate KV usage as input + output tokens.
        If kv_ttl_seconds > 0, we keep this usage "alive" for that
        duration before releasing it; otherwise we release it
        immediately.
        """
        self._cleanup_expired()

        tenant = self._get_or_create_tenant(tenant_id)

        estimated_kv = input_tokens + output_tokens

        tenant.active_requests = max(tenant.active_requests - 1, 0)
        tenant.total_tokens_processed += estimated_kv

        if self.kv_ttl_seconds > 0:
            # Simulate KV segment staying resident for a while.
            tenant.current_usage += estimated_kv
            self.current_global_usage += estimated_kv
            expires_at = time.monotonic() + self.kv_ttl_seconds
            self._pending_releases.append((tenant_id, estimated_kv, expires_at))
        else:
            # No TTL simulation: just bump usage briefly and drop it.
            tenant.current_usage += estimated_kv
            self.current_global_usage += estimated_kv
            tenant.current_usage = max(tenant.current_usage - estimated_kv, 0)
            self.current_global_usage = max(
                self.current_global_usage - estimated_kv,
                0,
            )

        # Enforce quotas and borrowing policy.
        if ENABLE_QUOTAS:
            quota = self._get_quota(tenant_id)
            if quota > 0:
                if ENABLE_BORROWING:
                    borrowing_cap = int(quota * BORROWING_LIMIT_FACTOR)
                    if (
                        tenant.current_usage > borrowing_cap
                        or self.current_global_usage > self.global_capacity
                    ):
                        # Too far above quota or global capacity is tight:
                        # fall back to strict quota for this tenant.
                        self._enforce_tenant_quota(tenant_id)
                else:
                    # Strict quotas: always enforce immediately.
                    self._enforce_tenant_quota(tenant_id)

        # Clean up any expired segments after eviction.
        self._cleanup_expired()

        # Update peaks
        if tenant.current_usage > tenant.peak_usage:
            tenant.peak_usage = tenant.current_usage
        if self.current_global_usage > self.peak_global_usage:
            self.peak_global_usage = self.current_global_usage

        return {
            "tenant_id": tenant_id,
            "tenant_current_usage": tenant.current_usage,
            "tenant_active_requests": tenant.active_requests,
            "tenant_peak_usage": tenant.peak_usage,
            "tenant_total_tokens_processed": tenant.total_tokens_processed,
            "tenant_evicted_tokens": tenant.evicted_tokens,
            "tenant_eviction_events": tenant.eviction_events,
            "global_current_usage": self.current_global_usage,
            "global_peak_usage": self.peak_global_usage,
            "estimated_kv_for_request": estimated_kv,
            "global_capacity": self.global_capacity,
        }

