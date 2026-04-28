import threading
from collections import defaultdict
from typing import Any, DefaultDict, Dict, List

_metrics_lock = threading.Lock()
metrics: DefaultDict[str, List[float]] = defaultdict(list)

# ── Contagem de Tokens ────────────────────────────────────────────────────────────
_token_lock = threading.Lock()
_token_usage: DefaultDict[str, int] = defaultdict(int)


def record_time(operation: str, duration: float) -> None:
    with _metrics_lock:
        metrics[operation].append(float(duration))


def record_tokens(backend: str, tokens_in: int, tokens_out: int) -> None:
    """Thread-safe accumulation of token counts per backend and globally."""
    with _token_lock:
        _token_usage[f"{backend}_tokens_in"] += tokens_in
        _token_usage[f"{backend}_tokens_out"] += tokens_out
        _token_usage["total_tokens_in"] += tokens_in
        _token_usage["total_tokens_out"] += tokens_out
        _token_usage["total_tokens"] += tokens_in + tokens_out
        _token_usage["llm_calls"] += 1


def report() -> Dict[str, Dict[str, float]]:
    snapshot: Dict[str, Dict[str, float]] = {}
    with _metrics_lock:
        for op, times in metrics.items():
            if not times:
                snapshot[op] = {"avg": 0.0, "count": 0}
                continue
            avg = sum(times) / len(times)
            snapshot[op] = {"avg": round(avg, 4), "count": len(times)}
    return snapshot


def get_token_report() -> Dict[str, int]:
    """Retorna um snapshot dos contadores de tokens acumulados."""
    with _token_lock:
        return dict(_token_usage)


def get_metrics() -> Dict[str, Any]:
    """Retorna métricas combinadas de tempo e uso de tokens para exposição via API."""
    token_data = get_token_report()
    # Helper de comparação de custo (estimativa aproximada: GPT-4o ≈ $5/1M tokens de entrada + $15/1M tokens de saída)
    total_in = token_data.get("total_tokens_in", 0)
    total_out = token_data.get("total_tokens_out", 0)
    estimated_gpt4o_cost_usd = round((total_in * 5 + total_out * 15) / 1_000_000, 6)
    return {
        "timing": report(),
        "tokens": token_data,
        "cost_comparison": {
            "note": "Custo estimado se processado com GPT-4o (USD)",
            "gpt4o_input_price_per_1m": 5.0,
            "gpt4o_output_price_per_1m": 15.0,
            "estimated_gpt4o_cost_usd": estimated_gpt4o_cost_usd,
            "local_agent_cost_usd": 0.0,
            "savings_usd": estimated_gpt4o_cost_usd,
        },
    }


def reset() -> None:
    with _metrics_lock:
        metrics.clear()
    with _token_lock:
        _token_usage.clear()
