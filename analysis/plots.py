from pathlib import Path
from typing import List

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from fairkv.config import TENANT_QUOTAS


CSV_PATH = Path("benchmark_results.csv")
OUTPUT_DIR = Path("analysis_outputs")
OUTPUT_DIR.mkdir(exist_ok=True)


def load_results() -> pd.DataFrame:
    if not CSV_PATH.exists():
        raise FileNotFoundError(f"{CSV_PATH} not found. Run load_test.py first.")
    df = pd.read_csv(CSV_PATH)
    # Basic sanity: drop rows without required columns.
    required = {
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
    }
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns in CSV: {missing}")
    return df


def jains_fairness(values: List[float]) -> float:
    arr = np.asarray(values, dtype=float)
    if arr.size == 0:
        return float("nan")
    num = arr.sum() ** 2
    den = len(arr) * (arr**2).sum()
    if den == 0:
        return float("nan")
    return num / den


def plot_p95_latency(df: pd.DataFrame, scenario: str) -> None:
    subset = df[df["scenario"] == scenario]
    if subset.empty:
        print(f"No data for scenario '{scenario}'")
        return

    stats = (
        subset.groupby(["policy", "tenant"])["latency_ms"]
        .quantile(0.95)
        .reset_index()
    )

    policies = sorted(stats["policy"].unique())
    tenants = sorted(stats["tenant"].unique())

    x = np.arange(len(policies))
    width = 0.2

    plt.figure(figsize=(8, 5))
    for i, tenant in enumerate(tenants):
        tenant_stats = stats[stats["tenant"] == tenant]
        heights = [tenant_stats[tenant_stats["policy"] == p]["latency_ms"].values[0] for p in policies]
        plt.bar(x + i * width, heights, width, label=tenant)

    plt.xticks(x + width * (len(tenants) - 1) / 2, policies, rotation=15)
    plt.ylabel("P95 latency (ms)")
    plt.title(f"P95 latency per tenant per policy ({scenario})")
    plt.legend()
    plt.tight_layout()

    out_path = OUTPUT_DIR / f"p95_latency_{scenario}.png"
    plt.savefig(out_path)
    plt.close()
    print(f"Saved {out_path}")


def plot_evictions(df: pd.DataFrame, scenario: str) -> None:
    subset = df[df["scenario"] == scenario]
    if subset.empty:
        print(f"No data for scenario '{scenario}'")
        return

    # tenant_evictions is cumulative per tenant; take max over the run.
    evictions = (
        subset.groupby(["policy", "tenant"])["tenant_evictions"]
        .max()
        .reset_index()
    )

    policies = sorted(evictions["policy"].unique())
    tenants = sorted(evictions["tenant"].unique())
    x = np.arange(len(policies))
    width = 0.2

    plt.figure(figsize=(8, 5))
    for i, tenant in enumerate(tenants):
        tenant_stats = evictions[evictions["tenant"] == tenant]
        heights = [
            tenant_stats[tenant_stats["policy"] == p]["tenant_evictions"].values[0]
            if not tenant_stats[tenant_stats["policy"] == p].empty
            else 0
            for p in policies
        ]
        plt.bar(x + i * width, heights, width, label=tenant)

    plt.xticks(x + width * (len(tenants) - 1) / 2, policies, rotation=15)
    plt.ylabel("Total eviction events")
    plt.title(f"Evictions per tenant per policy ({scenario})")
    plt.legend()
    plt.tight_layout()

    out_path = OUTPUT_DIR / f"evictions_{scenario}.png"
    plt.savefig(out_path)
    plt.close()
    print(f"Saved {out_path}")


def plot_global_usage(df: pd.DataFrame, scenario: str) -> None:
    subset = df[df["scenario"] == scenario].copy()
    if subset.empty:
        print(f"No data for scenario '{scenario}'")
        return

    subset.sort_values("timestamp", inplace=True)

    plt.figure(figsize=(8, 5))
    for policy, g in subset.groupby("policy"):
        plt.plot(g["timestamp"] - g["timestamp"].min(), g["global_usage"], label=policy)

    plt.xlabel("Time since start (s)")
    plt.ylabel("Global KV usage (tokens)")
    plt.title(f"Global KV usage over time ({scenario})")
    plt.legend()
    plt.tight_layout()

    out_path = OUTPUT_DIR / f"global_usage_{scenario}.png"
    plt.savefig(out_path)
    plt.close()
    print(f"Saved {out_path}")


def print_fairness_metrics(df: pd.DataFrame, scenario: str) -> None:
    subset = df[df["scenario"] == scenario]
    if subset.empty:
        print(f"No data for scenario '{scenario}'")
        return

    print(f"=== Fairness metrics for scenario '{scenario}' ===")
    for policy, g in subset.groupby("policy"):
        # Throughput per tenant: number of requests.
        counts = g.groupby("tenant").size()
        fairness = jains_fairness(counts.values.tolist())
        p50 = g["latency_ms"].quantile(0.5)
        p95 = g["latency_ms"].quantile(0.95)
        p99 = g["latency_ms"].quantile(0.99)
        print(
            f"Policy={policy}: "
            f"throughputs={dict(counts)}, "
            f"Jain={fairness:.3f}, "
            f"P50={p50:.1f}ms, P95={p95:.1f}ms, P99={p99:.1f}ms"
        )


def plot_tenant_usage_vs_quota(df: pd.DataFrame, scenario: str) -> None:
    """
    For each policy and tenant, plot KV usage over time with a horizontal
    quota line. Focus on the scenario to show quota enforcement/borrowing.
    """
    subset = df[df["scenario"] == scenario].copy()
    if subset.empty:
        print(f"No data for scenario '{scenario}'")
        return

    for policy, g in subset.groupby("policy"):
        g = g.sort_values("timestamp")
        t0 = g["timestamp"].min()
        plt.figure(figsize=(8, 5))

        for tenant_id, tg in g.groupby("tenant"):
            times = tg["timestamp"] - t0
            plt.plot(times, tg["tenant_usage"], label=f"{tenant_id} usage")

            quota = TENANT_QUOTAS.get(tenant_id)
            if quota:
                plt.axhline(
                    quota,
                    linestyle="--",
                    alpha=0.5,
                    label=f"{tenant_id} quota ({quota})",
                )

        plt.xlabel("Time since start (s)")
        plt.ylabel("Tenant KV usage (tokens)")
        plt.title(f"Tenant KV usage vs quota ({scenario}, policy={policy})")
        plt.legend()
        plt.tight_layout()

        out_path = OUTPUT_DIR / f"tenant_usage_vs_quota_{scenario}_{policy}.png"
        plt.savefig(out_path)
        plt.close()
        print(f"Saved {out_path}")


def plot_borrowed_kv(df: pd.DataFrame, scenario: str) -> None:
    """
    Plot borrowed KV (usage - quota) over time per tenant for each policy.
    Use distinct linestyles/markers so all tenants stay visible when values overlap (e.g. all zero).
    """
    subset = df[df["scenario"] == scenario].copy()
    if subset.empty:
        print(f"No data for scenario '{scenario}'")
        return

    linestyles = ["-", "--", "-."]
    markers = ["o", "s", "^"]

    for policy, g in subset.groupby("policy"):
        g = g.sort_values("timestamp")
        t0 = g["timestamp"].min()
        plt.figure(figsize=(8, 5))

        tenants = sorted(g["tenant"].unique())
        for idx, tenant_id in enumerate(tenants):
            tg = g[g["tenant"] == tenant_id]
            times = tg["timestamp"] - t0
            ls = linestyles[idx % len(linestyles)]
            mk = markers[idx % len(markers)]
            plt.plot(
                times,
                tg["borrowed_kv"],
                label=tenant_id,
                linestyle=ls,
                marker=mk,
                markevery=max(1, len(times) // 15),
                markersize=4,
            )

        plt.xlabel("Time since start (s)")
        plt.ylabel("Borrowed KV (tokens)")
        plt.title(f"Borrowed KV over time ({scenario}, policy={policy})")
        plt.legend()
        plt.tight_layout()

        out_path = OUTPUT_DIR / f"borrowed_kv_{scenario}_{policy}.png"
        plt.savefig(out_path)
        plt.close()
        print(f"Saved {out_path}")


def main() -> None:
    df = load_results()

    scenarios = sorted(df["scenario"].unique())
    for scenario in scenarios:
        print_fairness_metrics(df, scenario)
        plot_p95_latency(df, scenario)
        plot_evictions(df, scenario)
        plot_global_usage(df, scenario)
        plot_tenant_usage_vs_quota(df, scenario)
        plot_borrowed_kv(df, scenario)


if __name__ == "__main__":
    main()

