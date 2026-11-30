#!/usr/bin/env python3
"""Fixed-choice benchmark. Run with: uv run --with httpx bench.py selftest.

Accuracy includes failed decisions as incorrect; calibration is valid-only.
Ties choose the first option in dataset order. Warmups never enter scores.
Docs: https://openrouter.ai/docs/guides/features/decisions
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import math
import os
from pathlib import Path
import random
import statistics
import subprocess
import tempfile
import time

import httpx

# Public catalogs checked 2026-11-29, including ?output_modalities=decisions.
MODELS = {
    # "liquid/d1.3-ultra": "decisions",  # Absent from both public catalogs.
    "baseten/bison-1": "decisions",
    "liquid/d1.2-ultra": "decisions",
    "nace-ai/drex-max": "decisions",
    "baseten/mammoth-1": "decisions",
    "perplexity/pplx-decider-v1.3:free": "decisions",  # Paid slug absent.
    "liquid/d1.2": "decisions",
    "microsoft/microsoft-decision-1.1": "decisions",
    "baseten/elephant-1": "decisions",
    "google/gemini-decision-1": "decisions",
    "typesafe/jev-1.14": "decisions",
    "perplexity/pplx-decider-flash-v1.3:free": "decisions",  # Paid slug absent.
    # "inception/mercury-decide": "decisions",  # Absent from both catalogs.
    "cloudflare/clef": "decisions",
    "openai/gpt-6-luna-decisions": "decisions",
    "baseten/groundhog-1": "decisions",
    "baseten/joey-1": "decisions",
    "subq/subq-snap-1.2": {
        "base_url": "https://api.subq.ai", "endpoint": "/v1/systemone",
        "model": "subq-snap-1.2", "keychain": "subq-key", "input_price": .04,
    },
    # returns bit-identical probabilities to snap-1.2 on all 200 pilot items (same checkpoint behind both ids, 2026-11-29)
    # "subq/subq-snap-1.1": {
    #     "base_url": "https://api.subq.ai", "endpoint": "/v1/systemone",
    #     "model": "subq-snap-1.1", "keychain": "subq-key", "input_price": .04,
    # },
    "liquid-direct/d1.2-ultra": {
        "base_url": "https://api.liquid.ai", "endpoint": "/decisions/v1/systemone",
        "model": "d1.2-ultra", "keychain": "liquid-key", "input_price": .042,
    },
    # Probabilities come rounded to 2 decimals.
    "celeris/celeris-1.1-decision": {
        "base_url": "https://inference.celeris.ai", "endpoint": "/celeris-1-decision/v1/systemone",
        "model": "celeris-1.1-decision", "keychain": "celeris-key", "input_price": .004,
    },
    "anthropic-direct/claude-haiku-5.5": {
        "backend": "anthropic", "base_url": "https://api.anthropic.com", "endpoint": "/v1/messages",
        "model": "claude-haiku-5-5", "keychain": "anthropic-api-key",
        "input_price": 0.1, "output_price": 0.5, "max_tokens": 1024,
        "thinking": {"type": "disabled"},
    },
    "anthropic-direct/claude-sonnet-5.5": {
        "backend": "anthropic", "base_url": "https://api.anthropic.com", "endpoint": "/v1/messages",
        "model": "claude-sonnet-5-5", "keychain": "anthropic-api-key",
        "input_price": 2, "output_price": 10, "max_tokens": 1024,
        "thinking": {"type": "between_tools"},
    },
    # "anthropic-direct/claude-opus-5.5": {
    #     "backend": "anthropic", "base_url": "https://api.anthropic.com", "endpoint": "/v1/messages",
    #     "model": "claude-opus-5-5", "keychain": "anthropic-api-key",
    #     "input_price": 4, "output_price": 20, "max_tokens": 4096,
    #     "effort": "low",
    # },
    # "anthropic-direct/claude-fable-5.2": {
    #     "backend": "anthropic", "base_url": "https://api.anthropic.com", "endpoint": "/v1/messages",
    #     "model": "claude-fable-5-2", "keychain": "anthropic-api-key",
    #     "input_price": 8, "output_price": 40, "max_tokens": 4096,
    #     "effort": "low",
    # },
    # Low-cost current chat baselines; USD/M input/output at verification time.
    "google/gemini-3.1-flash-lite": "chat",  # 0.25 / 1.50; stable Flash Lite.
    "openai/gpt-6-luna": "chat",  # 0.10 / 0.50; current small GPT.
    "anthropic/claude-haiku-5.5": "chat",  # 0.10 / 0.50.
    "deepseek/deepseek-v4.1-flash": "chat",  # 0.051 / 0.567.
    # Stronger mid/frontier baselines, to test whether only cheap LLMs lose.
    "anthropic/claude-sonnet-5.5": "chat",  # 2 / 10.
    "openai/gpt-6.1-terra": "chat",  # 1 / 5.
}

# Tier experiments are explicitly named; group selections retain the baselines.
FAST_BASES = ("openai/gpt-6-luna", "openai/gpt-6.1-terra", "google/gemini-3.1-flash-lite")
for _base in FAST_BASES:
    for _tier in ("fast", "std"):
        MODELS[f"{_base}~{_tier}"] = "chat"


def base_slug(model):
    return model.partition("~")[0]


ROOT = Path(__file__).resolve().parent
TASKS = ("banking10", "when2call", "mmlupro", "mind2web")
BASE = "https://openrouter.ai"
TIMEOUT = 120
SYSTEM = (
    "Estimate the probability each option is the correct choice given the supplied "
    "information. Return only a JSON object mapping every supplied option id to its "
    "probability, in the supplied option order. Probabilities must be finite, "
    "nonnegative, and sum to one. Do not include rationale or any other fields."
)


def now():
    return datetime.now(timezone.utc).isoformat()


def read_rows(path):
    if not path.exists():
        return []
    rows = []
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError as exc:
                raise ValueError(f"{path}:{number}: invalid JSON; repair truncated line before resuming") from exc
    return rows


def append(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        f.flush()


def api_key(service="openrouter-key"):
    key = os.environ.get("OPENROUTER_API_KEY", "").strip() if service == "openrouter-key" else ""
    if not key:
        try:
            result = subprocess.run(
                ["security", "find-generic-password", "-s", service, "-w"],
                capture_output=True, text=True, timeout=15,
            )
            if result.returncode == 0:
                key = result.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    if not key:
        raise ValueError("Set OPENROUTER_API_KEY or add Keychain service openrouter-key."
                         if service == "openrouter-key" else f"Add Keychain service {service}.")
    return key


def prices(results):
    path = results / "prices.json"
    if path.exists():
        return json.loads(path.read_text())["models"]
    catalog = {}
    with httpx.Client(timeout=TIMEOUT) as client:
        # The default catalog omits decision models.
        for params in ({}, {"output_modalities": "decisions"}):
            response = client.get(BASE + "/api/v1/models", params=params)
            response.raise_for_status()
            for model in response.json()["data"]:
                catalog[model["id"]] = model
    results.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps({"fetched_at": now(), "models": catalog}, indent=2))
    temp.replace(path)
    return catalog


def validate(probs, ids):
    if not isinstance(probs, dict) or set(probs) != set(ids):
        raise ValueError("probability keys must exactly match option ids")
    if any(isinstance(v, bool) or not isinstance(v, (int, float))
           or not math.isfinite(v) or v < 0 for v in probs.values()):
        raise ValueError("probabilities must be finite nonnegative numbers")
    total = sum(probs.values())
    if not 0.98 <= total <= 1.02:
        raise ValueError("probability sum outside [0.98, 1.02]")
    return {k: probs[k] / total for k in ids}, total != 1.0


def backend_kind(backend):
    return ("chat" if backend.get("backend") == "anthropic" else "decisions") if isinstance(backend, dict) else backend


def request_headers(backend, key):
    if isinstance(backend, dict) and backend.get("backend") == "anthropic":
        return {"x-api-key": key, "anthropic-version": "2026-10-21",
                "content-type": "application/json"}
    return {"Authorization": f"Bearer {key}"}


def direct_info(backend):
    return {"pricing": {"prompt": backend["input_price"] / 1_000_000,
                        "completion": backend.get("output_price", 0) / 1_000_000},
            "price_source": "list_price", "usage_source": "vendor_usage"}


def prefer_direct(models):
    replaced = {m.replace("anthropic-direct/", "anthropic/", 1)
                for m in models if m.startswith("anthropic-direct/")}
    return [m for m in models if m not in replaced]


def request_body(model, backend, item, info):
    ids = [o["id"] for o in item["options"]]
    if backend_kind(backend) == "decisions":
        direct = backend if isinstance(backend, dict) else {}
        return direct.get("endpoint", "/api/alpha/decisions"), {
            "model": direct.get("model", model), "state": item["question"],
            "questions": {"decision": {"type": "choice",
                "instructions": "Choose the correct option given the supplied information.",
                "criteria": {o["id"]: o["text"] for o in item["options"]}}},
        }
    schema = {"type": "object", "properties": {k: {"type": "number"} for k in ids},
              "required": ids, "additionalProperties": False}
    user = json.dumps({"question": item["question"], "options": item["options"]}, ensure_ascii=False)
    if isinstance(backend, dict) and backend.get("backend") == "anthropic":
        body = {"model": backend["model"], "system": SYSTEM,
                "messages": [{"role": "user", "content": user}],
                "max_tokens": backend["max_tokens"],
                "output_config": {"format": {"type": "json_schema", "schema": schema}}}
        if "thinking" in backend:
            body["thinking"] = backend["thinking"]
        if "effort" in backend:
            body["output_config"]["effort"] = backend["effort"]
        return backend["endpoint"], body
    body = {"model": base_slug(model), "stream": False,
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": json.dumps({
                             "question": item["question"], "options": item["options"]},
                             ensure_ascii=False)}],
            "provider": {"require_parameters": True}}
    if "~" in model:
        fast = model.endswith("~fast")
        provider = "google-ai-studio" if model.startswith("google/") else "openai"
        tag = "/priority" if provider == "google-ai-studio" else "/fast"
        body["service_tier"] = "priority" if fast else "default"
        body["provider"] = {"order": [provider + tag if fast else provider],
                            "allow_fallbacks": False, "require_parameters": True}
    supported = info.get("supported_parameters", [])
    if "max_completion_tokens" in supported:
        body["max_completion_tokens"] = 1024
    elif "max_tokens" in supported:
        body["max_tokens"] = 1024
    if "temperature" in supported:
        body["temperature"] = 0
    if "reasoning" in supported:
        reasoning = info.get("reasoning") or {}
        efforts = reasoning.get("supported_efforts", [])
        if efforts is None:
            efforts = ["minimal"]
        if not reasoning.get("mandatory", False):
            body["reasoning"] = {"enabled": False, "exclude": True}
        else:
            effort = next((e for e in ("minimal", "low", "medium", "high", "xhigh", "max")
                           if e in (efforts or [])), None)
            if effort:
                body["reasoning"] = {"effort": effort, "exclude": True}
            else:
                raise ValueError("mandatory reasoning has no advertised minimal effort")
    if "structured_outputs" in supported:
        body["response_format"] = {"type": "json_schema", "json_schema": {
            "name": "probabilities", "strict": True,
            "schema": schema}}
    elif "response_format" in supported:
        body["response_format"] = {"type": "json_object"}
    return "/api/v1/chat/completions", body


def usage_cost(data, info):
    usage = data.get("usage") or {}
    inp = usage.get("input_tokens", usage.get("prompt_tokens"))
    out = usage.get("output_tokens", usage.get("completion_tokens"))
    if usage.get("cost") is not None:
        cost = float(usage["cost"])
        if math.isfinite(cost) and cost >= 0:
            return inp, out, cost, info.get("usage_source", "openrouter_usage")
        return inp, out, None, "unknown"
    price = info.get("pricing", {})
    if inp is None or out is None or not {"prompt", "completion"} <= price.keys():
        return inp, out, None, "unknown"
    # Fallback is a list-price estimate; reported cost includes actual discounts.
    cost = inp * float(price["prompt"]) + out * float(price["completion"])
    cost += float(price.get("request", 0))
    return inp, out, cost, info.get("price_source", "public_model_prices_estimate")


def decide(client, model, backend, item, info, attempts=2, secret=""):
    ids = [o["id"] for o in item["options"]]
    endpoint, body = request_body(model, backend, item, info)
    row = dict(id=item["id"], model=model, returned_model=None, provider=None, service_tier=None, choice=None, probs={},
               correct=False, latency_ms=None, first_attempt_ms=None, input_tokens=0,
               output_tokens=0, cost_usd=0.0, retries=0, error=None, repaired=False,
               wait_ms=0.0, rate_limit_retries=0, backoff_retries=0,
               cost_source=[], attempts=[], task=item["task"], started_at=now(),
               endpoint=endpoint, settings={k: v for k, v in body.items()
                   if k not in ("model", "messages", "state", "questions")})
    malformed = 0
    while True:
        entry = {"started_at": now()}
        attempt_start = time.perf_counter()
        data = None
        retryable = True
        transient = False
        retry_after = None
        try:
            response = client.post(endpoint, json=body)
            entry["status"] = response.status_code
            transient = response.status_code in (408, 429) or response.status_code >= 500
            retry_after = response.headers.get("Retry-After")
            try:
                data = response.json()
            except ValueError:
                entry["raw_text"] = response.text
            if isinstance(data, dict):
                row["provider"] = entry["provider"] = data.get("provider")
                row["service_tier"] = entry["service_tier"] = data.get("service_tier") or (data.get("usage") or {}).get("service_tier")
            if response.is_error and not (isinstance(data, dict) and data.get("usage")):
                row["cost_source"].append("unbilled_error")
                if data is not None:
                    entry["response_text"] = response.text
            elif isinstance(data, dict):
                # Keep malformed/nonfinite vendor JSON as text, not JSONL numbers.
                entry["response_text"] = response.text
                # Base catalog prices cannot estimate a priority-tier bill.
                inp, out, cost, source = usage_cost(data, {} if "~" in model else info)
                for field, value in (("input_tokens", inp), ("output_tokens", out), ("cost_usd", cost)):
                    row[field] = None if value is None or row[field] is None else row[field] + value
                row["cost_source"].append(source)
                row["returned_model"] = data.get("model", row["returned_model"])
            else:
                row["input_tokens"] = row["output_tokens"] = row["cost_usd"] = None
                row["cost_source"].append("unknown")
            if response.is_error:
                retryable = transient
                raise ValueError(f"HTTP {response.status_code}")
            if backend_kind(backend) == "decisions":
                answer = data["answers"]["decision"]
                if answer.get("type") != "choice":
                    raise ValueError("missing choice answer or refusal")
                raw = answer["probabilities"]
                row["vendor_choice"] = answer.get("choice")
            elif isinstance(backend, dict) and backend.get("backend") == "anthropic":
                if data.get("stop_reason") in ("refusal", "max_tokens"):
                    retryable = False
                    raise ValueError(data["stop_reason"])
                text = next((block["text"] for block in data["content"] if block.get("type") == "text"), None)
                raw = json.loads(text)
            else:
                raw = json.loads(data["choices"][0]["message"]["content"])
            probs, repaired = validate(raw, ids)
            choice = max(ids, key=probs.get)
            row.update(choice=choice, probs=probs, correct=choice == item["answer"],
                       repaired=repaired, error=None,
                       ties=sum(v == probs[choice] for v in probs.values()) > 1)
            if backend_kind(backend) == "decisions":
                row["vendor_choice_differs"] = row["vendor_choice"] != choice
        except (ValueError, KeyError, IndexError, TypeError, httpx.HTTPError) as exc:
            # Never interpolate headers, request bodies or a transport exception's text.
            entry["error"] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
            row["error"] = entry["error"]
            if isinstance(exc, httpx.HTTPError):
                transient = isinstance(exc, (httpx.TimeoutException, httpx.NetworkError))
                retryable = transient
                row["cost_source"].append("unbilled_error")
        entry["latency_ms"] = (time.perf_counter() - attempt_start) * 1000
        row["attempts"].append(entry)
        if len(row["attempts"]) == 1:
            row["first_attempt_ms"] = entry["latency_ms"]
        row["retries"] = len(row["attempts"]) - 1
        if row["error"] is None or not retryable:
            break
        if transient:
            if row["backoff_retries"] >= 5:
                break
            delay = None
            if retry_after is not None:
                try:
                    delay = float(retry_after)
                except ValueError:
                    try:
                        delay = (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds()
                    except (ValueError, TypeError, OverflowError):
                        pass
            if delay is None or not math.isfinite(delay):
                delay = 2 ** row["backoff_retries"] * random.uniform(1, 1.25)
            row["backoff_retries"] += 1
            row["rate_limit_retries"] += entry.get("status") == 429
            wait_start = time.perf_counter()
            time.sleep(max(0, delay))
            row["wait_ms"] += (time.perf_counter() - wait_start) * 1000
        else:
            malformed += 1
            if malformed >= attempts:
                break
    row["latency_ms"] = sum(a["latency_ms"] for a in row["attempts"])
    row["finished_at"] = now()
    # Responses are retained for auditing; redact the credential even if echoed.
    encoded = json.dumps(row, ensure_ascii=False)
    if secret:
        encoded = encoded.replace(secret, "[REDACTED]")
    return json.loads(encoded)


def result_path(results, model, task, split):
    return results / model / f"{task}.{split}.jsonl"


def run_model(model, backend, tasks, split, limit, data_dir, results, catalog,
              key="", transport=None):
    items = {task: read_rows(data_dir / f"{task}.{split}.jsonl") for task in tasks}
    if any(not rows for rows in items.values()):
        raise ValueError("missing or empty task data")
    pending = []
    for task, rows in items.items():
        path = result_path(results, model, task, split)
        done = {r["id"] for r in read_rows(path) if not r.get("error")}
        pending.extend((path, r) for r in rows[:limit] if r["id"] not in done)
    if not pending:
        print(f"{model}: already complete", flush=True)
        return
    # Separate dev examples avoid warming on test prompts.
    warm = [r for task in tasks for r in read_rows(data_dir / f"{task}.dev.jsonl")]
    if len(warm) < 3:
        raise ValueError("need at least three dev examples for warmup")
    base = backend["base_url"] if isinstance(backend, dict) else BASE
    with httpx.Client(base_url=base, timeout=TIMEOUT, transport=transport,
                      headers=request_headers(backend, key)) as client:
        for item in warm[-3:]:
            row = decide(client, model, backend, item, catalog[base_slug(model)], secret=key)
            row["warmup"] = True
            append(results / model / "warmup.jsonl", row)
        for path, item in pending:
            append(path, decide(client, model, backend, item, catalog[base_slug(model)], secret=key))
    print(f"{model}: {len(pending)} decisions saved", flush=True)


def run(models, tasks, split, limit, data_dir, results, catalog, key="", transport=None):
    with ThreadPoolExecutor(max_workers=len(models)) as pool:
        jobs = [pool.submit(run_model, m, b, tasks, split, limit, data_dir, results,
                            catalog, key[m] if isinstance(key, dict) else key, transport)
                for m, b in models.items()]
        for job in jobs:
            job.result()


def wilson(successes, n):
    if not n:
        return None, None
    z = 1.959963984540054
    p = successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0, center - half), min(1, center + half)


def percentile(values, q):
    if not values:
        return None
    values = sorted(values)
    index = (len(values) - 1) * q
    lo = math.floor(index)
    return values[lo] + (values[math.ceil(index)] - values[lo]) * (index - lo)


def metrics(rows):
    # A resumed success wins; every saved invocation still contributes to billing.
    chosen = {}
    for row in rows:
        old = chosen.get(row["id"])
        if old is None or old.get("error"):
            chosen[row["id"]] = row
    decisions = list(chosen.values())
    valid = [r for r in decisions if not r.get("error")]
    pairs = [(r["probs"][r["choice"]], int(r["correct"])) for r in valid]
    n, nv = len(decisions), len(valid)
    wins = sum(z for _, z in pairs)
    acc = wins / n if n else None
    brier = statistics.mean((c - z) ** 2 for c, z in pairs) if nv else None
    bins = [[] for _ in range(10)]
    for c, z in pairs:
        bins[min(9, int(c * 10))].append((c, z))
    ece = sum(abs(sum(c - z for c, z in bucket)) for bucket in bins) / nv if nv else None
    cost = sum(r["cost_usd"] for r in rows) if all(r.get("cost_usd") is not None for r in rows) else None
    result = dict(n=n, n_valid=nv, saved_attempts=len(rows), accuracy=acc,
                  accuracy_ci_low=wilson(wins, n)[0], accuracy_ci_high=wilson(wins, n)[1],
                  top_brier=brier, ece=ece,
                  valid_accuracy=wins / nv if nv else None,
                  valid_decision_score=50 * (1 + wins / nv - brier) if nv else None,
                  n_errors=n - nv,
                  decision_score=50 * (1 + acc - brier) if nv else None,
                  error_rate=(n - nv) / n if n else None,
                  p50_latency_ms=percentile([r["latency_ms"] for r in valid], .5),
                  p95_latency_ms=percentile([r["latency_ms"] for r in valid], .95),
                  p50_first_attempt_ms=percentile([r["first_attempt_ms"] for r in valid], .5),
                  p95_first_attempt_ms=percentile([r["first_attempt_ms"] for r in valid], .95),
                  cost_usd=cost, cost_per_1k=1000 * cost / len(rows) if rows and cost is not None else None,
                  cost_per_valid=cost / nv if nv and cost is not None else None,
                  ties=sum(r.get("ties", False) for r in valid))
    for i, bucket in enumerate(bins):
        result[f"bin_{i}_n"] = len(bucket)
        result[f"bin_{i}_confidence"] = statistics.mean(c for c, _ in bucket) if bucket else None
        result[f"bin_{i}_accuracy"] = statistics.mean(z for _, z in bucket) if bucket else None
    for threshold in (.7, .8, .9, .95):
        accepted = [z for c, z in pairs if c >= threshold]
        prefix = f"select_{threshold}"
        result[prefix + "_n"] = len(accepted)
        result[prefix + "_coverage"] = len(accepted) / n if n else None
        result[prefix + "_accuracy"] = statistics.mean(accepted) if accepted else None
        low, high = wilson(sum(accepted), len(accepted))
        result[prefix + "_ci_low"], result[prefix + "_ci_high"] = low, high
    return result


def score(results, split, quiet=False):
    summary = []
    for model_dir in sorted(results.glob("*/*")):
        if not model_dir.is_dir():
            continue
        model = model_dir.relative_to(results).as_posix()
        task_rows = []
        score_tasks = TASKS if (model_dir / f"mmlupro.{split}.jsonl").exists() else tuple(
            "arc" if task == "mmlupro" else task for task in TASKS)
        for task in score_tasks:
            rows = read_rows(model_dir / f"{task}.{split}.jsonl")
            if rows:
                task_rows.append(dict(model=model, task=task, split=split, **metrics(rows)))
        if not task_rows:
            continue
        summary.extend(task_rows)
        headline = dict(model=model, task="MEAN", split=split)
        for field in task_rows[0]:
            if field in headline:
                continue
            values = [r[field] for r in task_rows]
            headline[field] = statistics.mean(values) if all(v is not None for v in values) else None
        # Macro CIs average task interval endpoints; they are not a headline 95% CI.
        headline["accuracy_ci_low"] = headline["accuracy_ci_high"] = None
        headline["tasks_present"] = len(task_rows)
        headline["n_errors"] = sum(r["n_errors"] for r in task_rows)
        summary.append(headline)
    results.mkdir(parents=True, exist_ok=True)
    if summary:
        fields = list(dict.fromkeys(k for r in summary for k in r))
        with (results / "summary.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(summary)
    if not quiet:
        print("Accuracy includes failures; Brier/ECE and latency are valid-only (n_valid).")
        print("DS = 50*(1 + operational accuracy - valid-only Brier); MEAN = equal task means.")
        print("model | task | n/valid | accuracy [Wilson 95%] | valid accuracy | Brier | ECE | DS/valid DS | p50/p95 ms | errors (rate) | $/1k")
        def fmt(x, digits=3):
            return "NA" if x is None else f"{x:.{digits}f}"
        for r in summary:
            print(f'{r["model"]} | {r["task"]} | {r["n"]:g}/{r["n_valid"]:g} | '
                  f'{fmt(r["accuracy"])} [{fmt(r["accuracy_ci_low"])}, {fmt(r["accuracy_ci_high"])}] | '
                  f'{fmt(r["valid_accuracy"])} | {fmt(r["top_brier"])} | {fmt(r["ece"])} | '
                  f'{fmt(r["decision_score"], 1)}/{fmt(r["valid_decision_score"], 1)} | '
                  f'{fmt(r["p50_latency_ms"], 1)}/{fmt(r["p95_latency_ms"], 1)} | '
                  f'{r["n_errors"]:g} ({fmt(r["error_rate"])}) | {fmt(r["cost_per_1k"], 5)}')
            print("  selective threshold: accuracy / coverage = " + "; ".join(
                f'{t}: {fmt(r[f"select_{t}_accuracy"])} / {fmt(r[f"select_{t}_coverage"])}'
                for t in (.7, .8, .9, .95)))
        print(f"Wrote {results / 'summary.csv'} ({len(summary)} rows)")
    return summary


def consistency(results, data_dir=ROOT / "data", quiet=False):
    summary = []
    for model_dir in sorted(results.glob("*/*")):
        if not model_dir.is_dir() or not any(model_dir.glob("*.shuffle.jsonl")):
            continue
        pairs, n_errors, n_missing = [], 0, 0
        for task in TASKS:
            shuffled = read_rows(model_dir / f"{task}.shuffle.jsonl")
            if not shuffled:
                continue
            fixtures = {split: {r["id"]: r for r in read_rows(data_dir / f"{task}.{split}.jsonl")}
                        for split in ("test", "shuffle")}
            by_split = {}
            for split, rows in (("test", read_rows(model_dir / f"{task}.test.jsonl")),
                                ("shuffle", shuffled)):
                chosen = {}
                for row in rows:
                    # Match score's resume policy: the first successful invocation wins.
                    if row["id"] not in chosen or chosen[row["id"]].get("error"):
                        chosen[row["id"]] = row
                by_split[split] = chosen
            for item_id in fixtures["shuffle"]:
                original = by_split["test"].get(item_id)
                variant = by_split["shuffle"].get(item_id)
                if original is None or variant is None:
                    n_missing += 1
                    continue
                if original.get("error") or variant.get("error"):
                    n_errors += 1
                    continue
                texts, vectors = [], []
                for split, row in (("test", original), ("shuffle", variant)):
                    options = {o["id"]: o["text"] for o in fixtures[split][item_id]["options"]}
                    texts.append(options[row["choice"]])
                    vector = {}
                    # MMLU-Pro can contain repeated option text; sum its probability mass.
                    for option_id, probability in row["probs"].items():
                        text = options[option_id]
                        vector[text] = vector.get(text, 0) + probability
                    vectors.append(vector)
                tv = .5 * sum(abs(vectors[0].get(t, 0) - vectors[1].get(t, 0))
                              for t in vectors[0].keys() | vectors[1].keys())
                top_diff = abs(original["probs"][original["choice"]] -
                               variant["probs"][variant["choice"]])
                pairs.append((texts[0] == texts[1], original["correct"], variant["correct"], tv, top_diff))
        n = len(pairs)
        same = sum(p[0] for p in pairs)
        low, high = wilson(same, n)
        means = [statistics.mean(p[i] for p in pairs) if n else None for i in range(5)]
        summary.append(dict(model=model_dir.relative_to(results).as_posix(), n_pairs=n,
                            n_errors=n_errors, n_missing=n_missing, same_choice_rate=means[0],
                            same_choice_ci_low=low, same_choice_ci_high=high,
                            accuracy_original=means[1], accuracy_shuffle=means[2],
                            mean_tv=means[3], mean_top_p_diff=means[4]))
    fields = ("model", "n_pairs", "n_errors", "n_missing", "same_choice_rate",
              "same_choice_ci_low", "same_choice_ci_high", "accuracy_original",
              "accuracy_shuffle", "mean_tv", "mean_top_p_diff")
    results.mkdir(parents=True, exist_ok=True)
    with (results / "consistency.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(summary)
    if not quiet:
        print("Option-order consistency: pooled same-ID pairs across tasks; errors excluded; missing counted separately.")
        print("model | pairs | same choice [Wilson 95%] | accuracy original/shuffle | mean TV | mean |p(top) diff| | errors/missing")
        def fmt(x):
            return "NA" if x is None else f"{x:.3f}"
        for r in summary:
            print(f'{r["model"]} | {r["n_pairs"]} | {fmt(r["same_choice_rate"])} '
                  f'[{fmt(r["same_choice_ci_low"])}, {fmt(r["same_choice_ci_high"])}] | '
                  f'{fmt(r["accuracy_original"])}/{fmt(r["accuracy_shuffle"])} | '
                  f'{fmt(r["mean_tv"])} | {fmt(r["mean_top_p_diff"])} | {r["n_errors"]}/{r["n_missing"]}')
        print(f"Wrote {results / 'consistency.csv'} ({len(summary)} rows)")
    return summary


def selftest():
    from contextlib import redirect_stdout
    from io import StringIO
    from unittest.mock import patch

    assert validate({"A": .5, "B": .49}, ["A", "B"])[1]
    for vector in ({"A": -.1, "B": 1.1}, {"A": float("nan"), "B": 1},
                   {"A": float("inf"), "B": 0}, {"A": .3, "B": .3},
                   {"A": 1}, {"A": True, "B": 0}):
        try:
            validate(vector, ["A", "B"])
        except ValueError:
            pass
        else:
            raise AssertionError(vector)
    def row(i, p, correct):
        return dict(id=i, probs={"A": p, "B": 1-p}, choice="A", correct=correct,
                    error=None, latency_ms=10+i*10, first_attempt_ms=8+i*10, cost_usd=.001)
    m = metrics([row(0, .8, True), row(1, .6, False)])
    assert m["accuracy"] == .5 and math.isclose(m["top_brier"], .2)
    assert math.isclose(m["ece"], .4) and m["decision_score"] == 65
    assert m["select_0.7_accuracy"] == 1 and m["select_0.7_coverage"] == .5
    assert m["select_0.9_accuracy"] is None and m["select_0.9_coverage"] == 0
    assert m["p50_latency_ms"] == 15 and m["p95_latency_ms"] == 19.5
    assert math.isclose(wilson(0, 1)[1], .7934506856227626)
    failed = dict(row(2, .5, False), error="timeout", cost_usd=None)
    m = metrics([row(0, 1, True), failed])
    assert m["accuracy"] == .5 and m["n_valid"] == 1 and m["cost_per_1k"] is None
    assert m["valid_accuracy"] == 1 and m["n_errors"] == 1
    assert m["valid_decision_score"] == 100
    assert metrics([row(0, 1, True)])["bin_9_n"] == 1
    assert metrics([row(0, 1, False)])["decision_score"] == 0
    assert metrics([row(0, 1, True)])["decision_score"] == 100
    assert metrics([failed])["top_brier"] is None
    models = {"fake/decision": "decisions", "fake/chat": "chat"}
    info = {"supported_parameters": ["structured_outputs", "temperature", "max_tokens"],
            "pricing": {"prompt": "0.001", "completion": "0.002"}}
    catalog = {model: info for model in models}
    direct_models = {m: b for m, b in MODELS.items() if isinstance(b, dict) and backend_kind(b) == "decisions"}
    assert set(direct_models) <= set(select("decision", MODELS, MODELS))
    assert not set(direct_models) & set(select("chat", MODELS, MODELS))
    models.update(direct_models)
    keys = {m: "test-secret-" + m for m in models}
    for model, backend in direct_models.items():
        catalog[base_slug(model)] = {"pricing": {"prompt": backend["input_price"] / 1_000_000,
                                     "completion": 0},
                          "price_source": "list_price", "usage_source": "vendor_usage"}
    anthropic_models = {m: b for m, b in MODELS.items() if isinstance(b, dict) and b.get("backend") == "anthropic"}
    assert set(anthropic_models) <= set(select("chat", MODELS, MODELS))
    assert not set(anthropic_models) & set(select("decision", MODELS, MODELS))
    assert set(anthropic_models) <= set(select("all", MODELS, MODELS))
    assert prefer_direct(["anthropic/claude-haiku-5.5", *anthropic_models]) == list(anthropic_models)
    item = dict(id="anthropic-test", task="banking10", question="Choose A", answer="A",
                options=[{"id": "A", "text": "yes"}, {"id": "B", "text": "no"}])
    variants = {m for m in MODELS if "~" in m}
    for group in ("all", "chat", "decision"):
        assert not variants.intersection(select(group, MODELS, MODELS))
    assert set(select(",".join(sorted(variants)), MODELS, MODELS)) == variants
    for model in sorted(variants):
        fast = model.endswith("~fast")
        provider = "google-ai-studio" if model.startswith("google/") else "openai"
        tag = "/priority" if provider == "google-ai-studio" else "/fast"
        expected = {"model": base_slug(model), "stream": False,
                    "messages": [{"role": "system", "content": SYSTEM},
                                 {"role": "user", "content": json.dumps({
                                     "question": item["question"], "options": item["options"]}, ensure_ascii=False)}],
                    "provider": {"order": [provider + tag if fast else provider],
                                 "allow_fallbacks": False, "require_parameters": True},
                    "service_tier": "priority" if fast else "default"}
        def tier_response(request):
            assert json.loads(request.content) == expected
            data = {"model": base_slug(model), "provider": provider + tag if fast else provider,
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": .001},
                    "choices": [{"message": {"content": '{"A": 0.8, "B": 0.2}'}}]}
            if fast:
                data["service_tier"] = "priority"
            else:
                data["usage"]["service_tier"] = "default"
            return httpx.Response(200, json=data)
        with httpx.Client(base_url=BASE, transport=httpx.MockTransport(tier_response)) as client:
            saved = decide(client, model, "chat", item, {})
        assert saved["error"] is None and saved["provider"] == expected["provider"]["order"][0]
        assert saved["service_tier"] == expected["service_tier"] and saved["cost_usd"] == .001
        assert saved["attempts"][0]["service_tier"] == saved["service_tier"]
        def no_bill(request):
            data = tier_response(request).json()
            del data["usage"]["cost"]
            return httpx.Response(200, json=data)
        with httpx.Client(base_url=BASE, transport=httpx.MockTransport(no_bill)) as client:
            unknown = decide(client, model, "chat", item, {"pricing": info["pricing"]})
        assert unknown["cost_usd"] is None and unknown["cost_source"] == ["unknown"]
    print("PASS: opt-in tier variants, exact request bodies, served provider/tier, billed cost")
    schema = {"type": "object", "properties": {"A": {"type": "number"}, "B": {"type": "number"}},
              "required": ["A", "B"], "additionalProperties": False}
    # Also exercise the disabled entries' settings without enabling real requests.
    test_models = dict(anthropic_models)
    for name, price_in, price_out in (("opus-5.5", 4, 20), ("fable-5.2", 8, 40)):
        test_models["anthropic-direct/claude-" + name] = dict(
            backend="anthropic", base_url="https://api.anthropic.com", endpoint="/v1/messages",
            model="claude-" + name.replace(".", "-"), keychain="anthropic-api-key",
            input_price=price_in, output_price=price_out, max_tokens=4096, effort="low")
    for model, backend in test_models.items():
        secret = "anthropic-test-secret"
        info_direct = direct_info(backend)
        expected = {"model": backend["model"], "system": SYSTEM,
                    "messages": [{"role": "user", "content": json.dumps({
                        "question": item["question"], "options": item["options"]}, ensure_ascii=False)}],
                    "max_tokens": 1024, "output_config": {"format": {"type": "json_schema", "schema": schema}}}
        if "haiku" in model:
            expected["thinking"] = {"type": "disabled"}
        elif "sonnet" in model:
            expected["thinking"] = {"type": "between_tools"}
        else:
            expected["max_tokens"] = 4096
            expected["output_config"]["effort"] = "low"
        def anthropic(request):
            assert str(request.url) == "https://api.anthropic.com/v1/messages"
            assert request.headers["x-api-key"] == secret
            assert request.headers["anthropic-version"] == "2026-10-21"
            assert request.headers["content-type"] == "application/json"
            assert "authorization" not in request.headers
            assert json.loads(request.content) == expected
            return httpx.Response(200, json={"model": backend["model"], "stop_reason": "end_turn",
                "content": [{"type": "thinking", "thinking": "ignored"},
                            {"type": "text", "text": '{"A": 0.8, "B": 0.2}'}],
                "usage": {"input_tokens": 10, "output_tokens": 5}, "echo": secret})
        with httpx.Client(base_url=backend["base_url"], headers=request_headers(backend, secret),
                          transport=httpx.MockTransport(anthropic)) as client:
            output = StringIO()
            with redirect_stdout(output):
                saved = decide(client, model, backend, item, info_direct, secret=secret)
            assert saved["error"] is None and saved["choice"] == "A"
            assert saved["input_tokens"] == 10 and saved["output_tokens"] == 5
            assert math.isclose(saved["cost_usd"], (10*backend["input_price"] + 5*backend["output_price"])/1_000_000)
            assert saved["cost_source"] == ["list_price"]
            assert secret not in json.dumps(saved) + output.getvalue()
            assert "[REDACTED]" in json.dumps(saved)
        for stop in ("refusal", "max_tokens"):
            def stopped(request):
                data = anthropic(request).json()
                data["stop_reason"] = stop
                return httpx.Response(200, json=data)
            with httpx.Client(base_url=backend["base_url"], headers=request_headers(backend, secret),
                              transport=httpx.MockTransport(stopped)) as client:
                rejected = decide(client, model, backend, item, info_direct, secret=secret)
            assert rejected["error"] == stop and rejected["choice"] is None
            assert len(rejected["attempts"]) == 1 and rejected["cost_usd"] > 0
        for status in (429, 529, 503):
            calls_direct = []
            def overloaded(request):
                calls_direct.append(1)
                if len(calls_direct) == 1:
                    return httpx.Response(status, headers={"retry-after": "3"}, json={"error": secret})
                return anthropic(request)
            with patch.object(time, "sleep") as sleeping:
                with httpx.Client(base_url=backend["base_url"], headers=request_headers(backend, secret),
                                  transport=httpx.MockTransport(overloaded)) as client:
                    retried = decide(client, model, backend, item, info_direct, secret=secret)
                sleeping.assert_called_once_with(3)
            assert retried["error"] is None and retried["backoff_retries"] == 1
            assert retried["cost_source"] == ["unbilled_error", "list_price"]
            assert math.isclose(retried["cost_usd"], saved["cost_usd"])
            assert secret not in json.dumps(retried)
    print("PASS: Anthropic request bodies, headers, thinking blocks, refusal/token limit, list prices, retries and redaction")
    rng = random.Random(42)
    calls = []
    def fake(request):
        body = json.loads(request.content)
        calls.append(body)
        ids = (list(body["questions"]["decision"]["criteria"]) if "questions" in body else
               [o["id"] for o in json.loads(body["messages"][1]["content"])["options"]])
        weights = [rng.random() for _ in ids]
        vector = {k: v / sum(weights) for k, v in zip(ids, weights)}
        data = {"model": body["model"] + "-version", "usage": {
            "input_tokens": 10, "output_tokens": 5, "cost": .0001}}
        if request.url.host != "openrouter.ai":
            model = next(m for m, b in direct_models.items() if b["model"] == body["model"])
            backend = direct_models[model]
            assert str(request.url) == backend["base_url"] + backend["endpoint"]
            assert request.headers["Authorization"] == "Bearer " + keys[model]
            assert set(body) == {"model", "state", "questions"}
            data["echo"] = keys[model]
            if request.url.host == "api.subq.ai":
                del data["usage"]["cost"]
        if "questions" in body:
            data["answers"] = {"decision": {"type": "choice", "choice": ids[-1],
                                           "probabilities": vector, "confidence": 1}}
        else:
            data["choices"] = [{"message": {"content": json.dumps(vector)}}]
        return httpx.Response(200, json=data)
    transport = httpx.MockTransport(fake)
    with tempfile.TemporaryDirectory(prefix="decision-bench-selftest-") as directory:
        results = Path(directory)
        run(models, TASKS, "dev", 5, ROOT / "data", results, catalog, keys, transport)
        assert len(calls) == len(models) * 23
        summary = score(results, "dev", quiet=True)
        assert len(summary) == len(models) * 5 and (results / "summary.csv").exists()
        assert all(r["n"] == 5 and r["n_valid"] == 5 for r in summary)
        run(models, TASKS, "dev", 5, ROOT / "data", results, catalog, keys, transport)
        assert len(calls) == len(models) * 23
        for model, backend in direct_models.items():
            rows = read_rows(result_path(results, model, "mmlupro", "dev"))
            for saved in rows:
                assert saved["model"] == model and saved["returned_model"] == backend["model"] + "-version"
                assert saved["vendor_choice"] in saved["probs"]
                assert saved["choice"] == max(saved["probs"], key=saved["probs"].get)
                assert keys[model] not in json.dumps(saved) and "[REDACTED]" in json.dumps(saved)
                expected = 10 * backend["input_price"] / 1_000_000 if model.startswith("subq/") else .0001
                assert math.isclose(saved["cost_usd"], expected)
                assert saved["cost_source"] == (["list_price"] if model.startswith("subq/") else ["vendor_usage"])
        assert len(read_rows(results / "fake/chat/warmup.jsonl")) == 3
        assert all(r["settings"]["temperature"] == 0 for r in
                   read_rows(results / "fake/chat/mmlupro.dev.jsonl"))
        assert all("vendor_choice_differs" in r for r in
                   read_rows(results / "fake/decision/mmlupro.dev.jsonl"))
        item = read_rows(ROOT / "data/mmlupro.dev.jsonl")[0]
        attempts = []
        def malformed(request):
            attempts.append(1)
            data = fake(request).json()
            if len(attempts) == 1:
                data["choices"][0]["message"]["content"] = "not JSON"
            return httpx.Response(200, json=data)
        with httpx.Client(base_url=BASE, transport=httpx.MockTransport(malformed)) as client:
            repaired = decide(client, "fake/chat", "chat", item, info)
        assert repaired["retries"] == 1 and repaired["error"] is None
        assert repaired["input_tokens"] == 20 and math.isclose(repaired["cost_usd"], .0002)
        assert repaired["latency_ms"] >= repaired["first_attempt_ms"]
        with httpx.Client(base_url=BASE, transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json={"usage": {"cost": .1}, "choices": []}))) as client:
            bad = decide(client, "fake/chat", "chat", item, info)
        assert bad["error"] and bad["retries"] == 1 and bad["cost_usd"] == .2
        with httpx.Client(base_url=BASE, transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json={"usage": {"cost": .01},
                    "choices": [{"message": {"content": '{"A": NaN}'}}]}))) as client:
            invalid = decide(client, "fake/chat", "chat", item, info)
        append(results / "invalid.jsonl", invalid)
        assert invalid["error"] and len(read_rows(results / "invalid.jsonl")) == 1
        retry_item = read_rows(results / "fake/chat/mmlupro.dev.jsonl")[0]
        failure = dict(retry_item, error="timeout", correct=False)
        combined = metrics([failure, retry_item])
        assert combined["n"] == 1 and combined["accuracy"] == retry_item["correct"]
        assert math.isclose(combined["cost_per_valid"], .0002)
        # Fake time makes long backoffs instant and verifies latency excludes sleep.
        clock = [0.0]
        sleeps = []
        def sleep(delay):
            sleeps.append(delay)
            clock[0] += delay
        responses = []
        def limited(request):
            clock[0] += .01
            responses.append(1)
            if len(responses) == 1:
                return httpx.Response(429, headers={"Retry-After": "7"}, json={"error": "limited"})
            return fake(request)
        with patch.object(time, "sleep", sleep), patch.object(time, "perf_counter", lambda: clock[0]):
            with httpx.Client(base_url=BASE, transport=httpx.MockTransport(limited)) as client:
                limited_row = decide(client, "fake/chat", "chat", item, info)
            assert limited_row["error"] is None and sleeps == [7]
            assert limited_row["rate_limit_retries"] == limited_row["backoff_retries"] == 1
            assert limited_row["wait_ms"] == 7000
            assert math.isclose(limited_row["latency_ms"], 20)
            assert math.isclose(limited_row["first_attempt_ms"], 10)
            assert limited_row["cost_source"] == ["unbilled_error", "openrouter_usage"]
            assert limited_row["cost_usd"] == .0001
            sleeps.clear()
            with httpx.Client(base_url=BASE, transport=httpx.MockTransport(
                    lambda req: httpx.Response(503, text="unavailable"))) as client:
                unavailable = decide(client, "fake/chat", "chat", item, info)
            assert unavailable["error"] and unavailable["cost_usd"] == 0
            assert unavailable["cost_source"] == ["unbilled_error"] * 6
            assert len(unavailable["attempts"]) == 6 and len(sleeps) == 5
            assert all(2 ** i <= delay <= 2 ** i * 1.25 for i, delay in enumerate(sleeps))
            assert unavailable["rate_limit_retries"] == 0
            def timeout(request):
                raise httpx.ReadTimeout("secret", request=request)
            with httpx.Client(base_url=BASE, transport=httpx.MockTransport(timeout)) as client:
                timed_out = decide(client, "fake/chat", "chat", item, info)
            assert len(timed_out["attempts"]) == 6 and timed_out["cost_usd"] == 0
            assert timed_out["error"] == "ReadTimeout"
            for status in (400, 401):
                with httpx.Client(base_url=BASE, transport=httpx.MockTransport(
                        lambda req: httpx.Response(status, json={"error": "bad request"}))) as client:
                    rejected = decide(client, "fake/chat", "chat", item, info)
                assert len(rejected["attempts"]) == 1 and rejected["cost_usd"] == 0
        # Resume retries an errored ID while retaining its prior billing record.
        resume_results = results / "resume"
        append(result_path(resume_results, "fake/chat", "mmlupro", "dev"), failure)
        before = len(calls)
        run_model("fake/chat", "chat", ["mmlupro"], "dev", 1, ROOT / "data",
                  resume_results, catalog, transport=transport)
        assert len(calls) == before + 4  # Three warmups and the errored ID.
        resumed = read_rows(result_path(resume_results, "fake/chat", "mmlupro", "dev"))
        assert len(resumed) == 2 and not resumed[-1]["error"]
        append(result_path(resume_results, "fake/chat", "mmlupro", "dev"),
               dict(unavailable, id="failed-only"))
        output = StringIO()
        with redirect_stdout(output):
            scored = score(resume_results, "dev")
        assert scored[0]["n_errors"] == 1 and scored[-1]["n_errors"] == 1
        assert "valid accuracy" in output.getvalue() and "DS/valid DS" in output.getvalue()
        assert "errors (rate)" in output.getvalue() and "1 (0.500)" in output.getvalue()
        # Two hand-computable pairs, errors on either side, and two missing counterparts.
        pair_data, pair_results = results / "data", results / "pairs"
        pair_data.mkdir()
        originals, variants = [], []
        for i in range(6):
            base = dict(id=f"pair-{i}", task="banking10", question=f"pair-{i}",
                        options=[{"id": "A", "text": "red"}, {"id": "B", "text": "blue"}],
                        answer="A", meta={})
            originals.append(base)
            variants.append(dict(base, options=[{"id": "A", "text": "blue"},
                                                {"id": "B", "text": "red"}], answer="B",
                                 meta={"orig_option_by_new_id": {"A": "B", "B": "A"}}))
        for split, items in (("test", originals), ("shuffle", variants[:4] + variants[5:] + variants[4:5]),
                             ("dev", originals[:3])):
            for item in items:
                append(pair_data / f"banking10.{split}.jsonl", item)
        def paired_fake(request):
            item = json.loads(json.loads(request.content)["messages"][1]["content"])
            shuffled = item["options"][0]["text"] == "blue"
            if (item["question"] == "pair-2" and not shuffled or
                    item["question"] == "pair-3" and shuffled):
                return httpx.Response(400, json={"error": "fixture failure"})
            p_red = ((.7 if shuffled else .8) if item["question"] == "pair-0" else
                     (.1 if shuffled else .6))
            vector = {o["id"]: p_red if o["text"] == "red" else 1 - p_red for o in item["options"]}
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(vector)}}]})
        for split in ("test", "shuffle"):
            run_model("fake/chat", "chat", ["banking10"], split, 5, pair_data,
                      pair_results, catalog, transport=httpx.MockTransport(paired_fake))
        # An earlier failure and a later failure must not replace a saved success.
        path = result_path(pair_results, "fake/chat", "banking10", "test")
        saved = read_rows(path)
        path.write_text("")
        append(path, dict(saved[0], error="earlier failure"))
        for r in reversed(saved):
            append(path, r)
        append(path, dict(saved[0], error="later failure"))
        with redirect_stdout(StringIO()) as output:
            paired = consistency(pair_results, pair_data)
        c = paired[0]
        assert c["n_pairs"] == 2 and c["n_errors"] == c["n_missing"] == 2
        assert c["same_choice_rate"] == .5 and c["accuracy_original"] == 1 and c["accuracy_shuffle"] == .5
        assert math.isclose(c["mean_tv"], .3) and math.isclose(c["mean_top_p_diff"], .2)
        assert (c["same_choice_ci_low"], c["same_choice_ci_high"]) == wilson(1, 2)
        assert "fake/chat | 2 | 0.500" in output.getvalue()
        with (pair_results / "consistency.csv").open() as f:
            assert len(list(csv.DictReader(f))) == 1
        assert usage_cost({"usage": {"input_tokens": 2, "output_tokens": 3}}, info)[2] == .008
    print("PASS: option-order join, mapped choices/probabilities, Wilson CI, paired accuracy, TV, top-p difference, errors/missing and resume")
    print("PASS: metrics, validation, retries, cost accounting, persistent failure, warmups and resume")
    print("PASS: Retry-After, exponential backoff, wait/latency separation, unbilled HTTP errors and valid-only scoring")
    print("PASS: direct endpoints, model ids, credentials, list prices, vendor cost and key redaction")
    print("PASS: offline run -> score; 4 fake models x 4 tasks x 5 dev items; 20 summary rows")


def select(value, available, groups=None):
    if value == "all":
        return [m for m in available if "~" not in m]
    if groups and value in ("decision", "chat"):
        return [m for m in available if "~" not in m and backend_kind(groups[m])
                == ("decisions" if value == "decision" else "chat")]
    selected = list(dict.fromkeys(value.split(",")))
    unknown = set(selected) - set(available)
    if unknown:
        raise ValueError("Unknown selection: " + ", ".join(sorted(unknown)))
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("selftest")
    scorer = commands.add_parser("score")
    scorer.add_argument("--split", choices=("dev", "test", "shuffle"), default="test")
    scorer.add_argument("--consistency", action="store_true", help="Compare same-ID test and shuffle decisions")
    for name in ("smoke", "run"):
        command = commands.add_parser(name)
        command.add_argument("--models", default="all")
        if name == "run":
            command.add_argument("--tasks", default="all")
            command.add_argument("--split", choices=("dev", "test", "shuffle"), default="test")
            command.add_argument("--limit", type=int)
    args = parser.parse_args()
    results = ROOT / "results"
    if args.command == "selftest":
        selftest()
    elif args.command == "score":
        if args.consistency:
            consistency(results)
        else:
            score(results, args.split)
            if args.split == "shuffle":
                consistency(results)
    else:
        models = {m: MODELS[m] for m in select(args.models, MODELS, MODELS)}
        tasks = select(args.tasks, TASKS) if args.command == "run" else ["banking10"]
        if args.command == "run" and args.limit is not None and args.limit < 1:
            raise ValueError("--limit must be positive")
        services = {m: b["keychain"] if isinstance(b, dict) else "openrouter-key"
                    for m, b in models.items()}
        keys = {service: api_key(service) for service in set(services.values())}
        keys = {m: keys[service] for m, service in services.items()}
        catalog = prices(results) if any(b == "decisions" or b == "chat"
                                         for b in models.values()) else {}
        for model, backend in models.items():
            if isinstance(backend, dict):
                catalog[base_slug(model)] = direct_info(backend)
        missing = {base_slug(m) for m in models} - catalog.keys()
        if missing:
            raise ValueError("Selected models absent from cached catalog: " + ", ".join(sorted(missing)))
        if args.command == "run":
            run(models, tasks, args.split, args.limit, ROOT / "data", results, catalog, keys)
        else:
            item = read_rows(ROOT / "data/banking10.dev.jsonl")[0]
            print("model | ok | returned model/version | latency ms | input/output tokens | cost USD")
            for model, backend in models.items():
                key = keys[model]
                base = backend["base_url"] if isinstance(backend, dict) else BASE
                with httpx.Client(base_url=base, timeout=TIMEOUT,
                                  headers=request_headers(backend, key)) as client:
                    row = decide(client, model, backend, item, catalog[base_slug(model)], attempts=1, secret=key)
                append(results / model / "smoke.jsonl", row)
                print(f'{model} | {not bool(row["error"])} | {row["returned_model"]} | '
                      f'{row["latency_ms"]:.1f} | {row["input_tokens"]}/{row["output_tokens"]} | '
                      f'{row["cost_usd"]}' + (f' | {row["error"]}' if row["error"] else ""), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, httpx.HTTPError) as exc:
        raise SystemExit(str(exc)) from None
