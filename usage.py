"""Token accounting and API cost estimation."""


# Standard API rates in USD per million tokens, verified against OpenAI pricing
# on 2026-12-07 and effective since the GPT-6 Luna release on 2026-09-22.
# Update this table when rates change.
MODEL_PRICING = {
    "gpt-6-luna": {
        "input_usd_per_million_tokens": 0.10,
        "output_usd_per_million_tokens": 0.50,
        "effective_date": "2026-09-22",
    }
}


def estimate_model_cost(model: str, input_tokens: int | None, output_tokens: int | None) -> dict:
    """Estimate standard API cost from token usage; return unavailable when unknown."""
    pricing = MODEL_PRICING.get(model)
    if (pricing is None or not isinstance(input_tokens, int) or input_tokens < 0
            or not isinstance(output_tokens, int) or output_tokens < 0):
        return {
            "model": model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "estimated_usd": None,
            "rate_effective_date": pricing["effective_date"] if pricing else None,
        }

    estimated_usd = (
        input_tokens * pricing["input_usd_per_million_tokens"]
        + output_tokens * pricing["output_usd_per_million_tokens"]
    ) / 1_000_000
    return {
        "model": model,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "estimated_usd": estimated_usd,
        "rate_effective_date": pricing["effective_date"],
    }


def aggregate_model_usage(usage_records: list[dict], default_model: str) -> dict:
    """Aggregate successful model calls without treating unknown counts as zero."""
    models = list(dict.fromkeys(record.get("model") for record in usage_records))
    model = models[0] if len(models) == 1 else (", ".join(models) if models else default_model)
    input_counts = [record.get("usage", {}).get("input_tokens") for record in usage_records]
    output_counts = [record.get("usage", {}).get("output_tokens") for record in usage_records]
    input_tokens = sum(input_counts) if input_counts and all(
        isinstance(count, int) and count >= 0 for count in input_counts
    ) else None
    output_tokens = sum(output_counts) if output_counts and all(
        isinstance(count, int) and count >= 0 for count in output_counts
    ) else None
    total_tokens = input_tokens + output_tokens if (
        input_tokens is not None and output_tokens is not None
    ) else None
    cost = estimate_model_cost(model, input_tokens, output_tokens)
    return {
        "model": model,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "estimated_usd": cost["estimated_usd"],
        "rate_effective_date": cost["rate_effective_date"],
        "successful_calls": len(usage_records),
    }
