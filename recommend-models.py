#!/usr/bin/env python3
"""
Simulate exact USD costs across candidate OpenRouter models and two-tier
(Primary + Cheap Explore/Routine) pairings using actual token profiles from opencode.db,
and audit configured OpenRouter slugs in opencode.jsonc for deprecations.

ZDR (Zero Data Retention) filtering is on by default. Pass --no-zdr-ok to include
models that are not on a Zero Data Retention endpoint.

Without an API key, ZDR filtering uses the public /endpoints/zdr catalog; it does not
restrict results to models available to your account. Set OPENROUTER_API_KEY or store
credentials in ~/.local/share/opencode/auth.json to also query your account catalog.
"""

import argparse
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from opencode_config import MODEL_TIERS, get_opencode_home, get_opencode_config_home, strip_jsonc
from opencode_sessions import connect_readonly, expand_with_subagents, fetch_recent_root_sessions

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_SAVE_PATH = SCRIPT_DIR / "candidate_models.json"


# ============================================================================
# Phase 1: Data Classes & Regime Classifier
# ============================================================================


class Regime(Enum):
    """Cost regime classification for models."""
    BUDGET = "budget"          # < $1/M
    SWEET_SPOT = "sweet_spot"  # $0.3–$3/M
    PREMIUM = "premium"        # > $3/M


class ModelRole(Enum):
    """Agent role types for model selection."""
    COMPLEX = "complex"    # Multi-file refactors, architecture, tricky debugging
    ROUTINE = "routine"    # Single-file edits, unit tests, deterministic fixes
    EXPLORE = "explore"    # Sub-agent delegation


@dataclass
class ModelMetadata:
    """Metadata for a single model."""
    model_id: str
    blended_cost: float  # Cost per 1M tokens (0.25*in + 0.75*out)
    regime: Regime
    is_open_source: bool


@dataclass
class Recommendation:
    """Recommendation for a single role."""
    role: ModelRole
    model_id: str | None
    regime: Regime
    cost_per_million: float
    fallback_flag: bool = False
    fallback_reason: str | None = None


class RegimeClassifier:
    """
    Classify models into cost regimes and provide per-regime operations.
    Hard-coded boundaries:
    - BUDGET: < $1/M
    - SWEET_SPOT: $0.3–$3/M
    - PREMIUM: > $3/M
    """

    # Hard-coded regime boundaries (stable across catalog changes)
    REGIME_BOUNDARIES = {
        Regime.BUDGET: (0.0, 1.0),
        Regime.SWEET_SPOT: (0.3, 3.0),
        Regime.PREMIUM: (3.0, float('inf')),
    }

    # Open-source model indicators (by slug pattern or exact name)
    OPEN_SOURCE_MODELS = {
        "deepseek/deepseek-v3.2",
        "deepseek/deepseek-v4.1-flash",
        "deepseek/deepseek-v4.1-flash-1017",
        "qwen/qwen3-coder",
        "qwen/qwen3-coder-next",
        "qwen/qwen3.5-397b-a17b",
        "z-ai/glm-5.3-flash",
        "openai/gpt-oss-120b",
    }

    def __init__(self, pricing: dict[str, dict[str, float]]):
        """
        Initialize classifier with live pricing data.
        
        Args:
            pricing: dict mapping model_id to {in, out, cache_read, cache_write}
        """
        self.pricing = pricing
        self._metadata_cache: dict[str, ModelMetadata] = {}
        self._regime_cache: dict[Regime, list[tuple[str, float]]] = {}

    def _build_metadata(self, model_id: str) -> ModelMetadata | None:
        """Build metadata for a single model, or return None if pricing unavailable."""
        if model_id in self._metadata_cache:
            return self._metadata_cache[model_id]

        if model_id not in self.pricing:
            return None

        rates = self.pricing[model_id]
        blended = blended_price_per_million(rates)
        regime = self._classify_regime(blended)
        is_open = model_id in self.OPEN_SOURCE_MODELS

        metadata = ModelMetadata(
            model_id=model_id,
            blended_cost=blended,
            regime=regime,
            is_open_source=is_open,
        )
        self._metadata_cache[model_id] = metadata
        return metadata

    def _classify_regime(self, cost_per_million: float) -> Regime:
        """Return the regime for a given cost."""
        for regime, (low, high) in self.REGIME_BOUNDARIES.items():
            if low <= cost_per_million < high:
                return regime
        # Fallback to premium if above all boundaries
        return Regime.PREMIUM

    def get_regime_models(self, regime: Regime, sort_by_cost: bool = True) -> list[tuple[str, float, bool]]:
        """
        Return models in a regime as list of (model_id, cost, is_open_source).
        Optionally sorted by cost (ascending).
        """
        if regime in self._regime_cache and sort_by_cost:
            return self._regime_cache[regime]

        models = []
        for model_id in self.pricing.keys():
            metadata = self._build_metadata(model_id)
            if metadata and metadata.regime == regime:
                models.append((model_id, metadata.blended_cost, metadata.is_open_source))

        if sort_by_cost:
            models.sort(key=lambda x: x[1])
            self._regime_cache[regime] = models

        return models

    def get_per_regime_median(self, regime: Regime) -> str | None:
        """
        Return the model ID at the median cost position in a regime.
        If even number of models, picks the lower-middle one.
        """
        models = self.get_regime_models(regime, sort_by_cost=True)
        if not models:
            return None
        median_idx = len(models) // 2
        return models[median_idx][0]

    def get_regime_cheapest(self, regime: Regime) -> str | None:
        """Return the cheapest model in a regime."""
        models = self.get_regime_models(regime, sort_by_cost=True)
        return models[0][0] if models else None

    def get_any_cheapest(self) -> str | None:
        """Return the cheapest model across all regimes (last-resort fallback)."""
        best_id = None
        best_cost = float("inf")
        for model_id in self.pricing.keys():
            meta = self._build_metadata(model_id)
            if meta is not None and meta.blended_cost < best_cost:
                best_cost = meta.blended_cost
                best_id = model_id
        return best_id

    def get_regime_open_source_models(self, regime: Regime) -> list[tuple[str, float]]:
        """Return open-source models in a regime as list of (model_id, cost)."""
        models = self.get_regime_models(regime, sort_by_cost=True)
        return [(mid, cost) for mid, cost, is_open in models if is_open]

    def find_open_source_with_fallback(
        self, target_regime: Regime, fallback_regimes: list[Regime] | None = None
    ) -> tuple[str | None, Regime | None, bool]:
        """
        Find an open-source model in target regime, with fallback cascade.
        
        Returns: (model_id, actual_regime, was_fallback)
        - model_id: the selected model (or None if not found)
        - actual_regime: the regime where model was found (or None)
        - was_fallback: True if fallback was triggered
        """
        if fallback_regimes is None:
            # Default cascade: PREMIUM → SWEET_SPOT → BUDGET
            fallback_regimes = [Regime.SWEET_SPOT, Regime.BUDGET]

        # Try target regime first
        models = self.get_regime_open_source_models(target_regime)
        if models:
            return models[0][0], target_regime, False

        # Try fallback regimes
        for fallback_regime in fallback_regimes:
            if fallback_regime == target_regime:
                continue
            models = self.get_regime_open_source_models(fallback_regime)
            if models:
                return models[0][0], fallback_regime, True

        # No open-source found anywhere
        return None, None, True


def extract_configured_models(config_path: Path) -> list[tuple[str, str]]:
    """Return list of (config_key_path, model_id) tuples from opencode.jsonc."""
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found at: {config_path}")

    raw = config_path.read_text(encoding="utf-8")
    cfg = json.loads(strip_jsonc(raw))
    found: list[tuple[str, str]] = []

    for top_key in ("model", "small_model"):
        val = cfg.get(top_key)
        if isinstance(val, str) and val.strip():
            found.append((top_key, val.strip()))

    agents = cfg.get("agent")
    if isinstance(agents, dict):
        for agent_name, agent_cfg in agents.items():
            if isinstance(agent_cfg, dict) and not agent_cfg.get("disable", False):
                m = agent_cfg.get("model")
                if isinstance(m, str) and m.strip():
                    found.append((f"agent.{agent_name}.model", m.strip()))

    return found


def check_config_models(config_path: Path, pricing: dict[str, dict[str, float]], zdr: bool = False) -> int:
    try:
        entries = extract_configured_models(config_path)
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"Error reading {config_path}: {exc}", file=sys.stderr)
        return 1

    if not entries:
        print(f"No active model entries found in {config_path}.")
        return 0

    print(f"AUDITING CONFIGURED MODELS IN: {config_path}")
    print(f"{'CONFIG KEY':<26} {'MODEL SLUG':<36} {'STATUS':<10} {'IN / C.RD / OUT ($/M)'}")
    print("=" * 98)

    has_missing = False
    for key_path, raw_model in entries:
        slug = raw_model.removeprefix("openrouter/")
        if not raw_model.startswith("openrouter/") and slug not in pricing:
            print(f"{key_path:<26} {raw_model:<36} {'NON-OR':<10} (Direct provider model; skipped)")
            continue

        if slug in pricing:
            r = pricing[slug]
            if r["in"] == 0.0 and r["out"] == 0.0:
                rates_str = "no pricing metadata (may be free/unpriced)"
                print(f"{key_path:<26} {slug:<36} {'NO-PRICE':<10} {rates_str}")
            else:
                rates_str = f"${r['in']*1e6:.2f} / ${r['cache_read']*1e6:.3f} / ${r['out']*1e6:.2f}"
                print(f"{key_path:<26} {slug:<36} {'OK':<10} {rates_str}")
        else:
            has_missing = True
            reason = (
                "Not on a Zero Data Retention endpoint (may lack ZDR, be deprecated, or unknown)"
                if zdr
                else "Not in live OpenRouter catalog (deprecated or unknown slug)"
            )
            print(f"{key_path:<26} {slug:<36} {'MISSING!':<10} {reason}")

    print("-" * 98)
    if has_missing:
        print("WARNING: One or more configured models were not found on OpenRouter.", file=sys.stderr)
        return 2

    print("All configured OpenRouter models are active and valid.")
    return 0


def load_models_file(path: Path) -> dict[str, str]:
    """Return designation -> model slug pairs from a saved candidate_models.json."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object mapping designations to model slugs")
    return {
        key: val.strip()
        for key, val in payload.items()
        if isinstance(val, str) and val.strip()
    }


def check_models_file(path: Path, pricing: dict[str, dict[str, float]], zdr: bool = False) -> int:
    try:
        entries = load_models_file(path)
    except FileNotFoundError:
        print(f"Error: models file not found: {path}", file=sys.stderr)
        return 1
    except (json.JSONDecodeError, ValueError, OSError) as exc:
        print(f"Error reading models file {path}: {exc}", file=sys.stderr)
        return 1

    if not entries:
        print(f"Error: no model slugs found in {path}.", file=sys.stderr)
        return 1

    print(f"AUDITING SAVED MODELS IN: {path}")
    print(f"{'DESIGNATION':<26} {'MODEL SLUG':<36} {'STATUS':<10} {'IN / C.RD / OUT ($/M)'}")
    print("=" * 98)

    has_missing = False
    for key, raw_model in entries.items():
        slug = raw_model.removeprefix("openrouter/")
        if slug in pricing:
            r = pricing[slug]
            if r["in"] == 0.0 and r["out"] == 0.0:
                rates_str = "no pricing metadata (may be free/unpriced)"
                print(f"{key:<26} {slug:<36} {'NO-PRICE':<10} {rates_str}")
            else:
                rates_str = f"${r['in']*1e6:.2f} / ${r['cache_read']*1e6:.3f} / ${r['out']*1e6:.2f}"
                print(f"{key:<26} {slug:<36} {'OK':<10} {rates_str}")
        else:
            has_missing = True
            reason = (
                "Not on a Zero Data Retention endpoint (may lack ZDR, be deprecated, or unknown)"
                if zdr
                else "Not in live OpenRouter catalog (deprecated or unknown slug)"
            )
            print(f"{key:<26} {slug:<36} {'MISSING!':<10} {reason}")

    print("-" * 98)
    if has_missing:
        print("WARNING: One or more saved models were not found on OpenRouter.", file=sys.stderr)
        return 2

    print("All saved OpenRouter models are active and valid.")
    return 0


def extract_workload(conn: sqlite3.Connection, root_ids: list[str]) -> dict:
    root_set = set(root_ids)
    all_ids = expand_with_subagents(conn, root_ids)
    sub_set = set(all_ids) - root_set
    placeholders = ",".join("?" for _ in all_ids)
    rows = conn.execute(
        f"SELECT session_id, data FROM message WHERE session_id IN ({placeholders})",
        all_ids,
    ).fetchall()

    buckets = {
        "root": {"fresh_in": 0, "cache_read": 0, "cache_write": 0, "out": 0, "reason": 0, "turns": 0},
        "sub": {"fresh_in": 0, "cache_read": 0, "cache_write": 0, "out": 0, "reason": 0, "turns": 0},
    }

    for sid, raw in rows:
        try:
            data = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            continue
        if data.get("role") != "assistant":
            continue

        target = buckets["root"] if sid in root_set else buckets["sub"]
        tokens = data.get("tokens") or {}
        cache = tokens.get("cache") or {}

        raw_in = int(tokens.get("input") or 0)
        c_read = int(cache.get("read") or 0)
        c_write = int(cache.get("write") or 0)

        target["turns"] += 1
        target["fresh_in"] += raw_in
        target["cache_read"] += c_read
        target["cache_write"] += c_write
        target["out"] += int(tokens.get("output") or 0)
        target["reason"] += int(tokens.get("reasoning") or 0)

    return buckets


def resolve_openrouter_key() -> str:
    env_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if env_key:
        return env_key
    auth_path = Path.home() / ".local" / "share" / "opencode" / "auth.json"
    if auth_path.exists():
        try:
            auth = json.loads(auth_path.read_text(encoding="utf-8"))
            or_entry = auth.get("openrouter") or {}
            return (or_entry.get("key") or or_entry.get("token") or "").strip()
        except (OSError, json.JSONDecodeError):
            pass
    return ""


OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
OPENROUTER_USER_MODELS_URL = "https://openrouter.ai/api/v1/models/user"
OPENROUTER_ZDR_URL = "https://openrouter.ai/api/v1/endpoints/zdr"
USER_AGENT = "opencode-model-sim/1.1"


def _fetch_json(url: str, headers: dict[str, str], timeout: int = 15) -> dict:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_zdr_model_ids() -> set[str]:
    """Return model IDs that have at least one Zero Data Retention endpoint."""
    payload = _fetch_json(OPENROUTER_ZDR_URL, {"User-Agent": USER_AGENT})
    ids = {
        ep.get("model_id") or ep.get("id")
        for ep in payload.get("data", [])
    }
    return {mid for mid in ids if mid}


def fetch_openrouter_pricing(zdr: bool = True) -> dict[str, dict[str, float | bool]]:
    api_key = resolve_openrouter_key()
    headers = {"User-Agent": USER_AGENT}
    if api_key:
        url = OPENROUTER_USER_MODELS_URL
        headers["Authorization"] = f"Bearer {api_key}"
    else:
        url = OPENROUTER_MODELS_URL

    payload = _fetch_json(url, headers)

    pricing_map: dict[str, dict[str, float | bool]] = {}
    for item in payload.get("data", []):
        mid = item.get("id")
        p = item.get("pricing") or {}
        if not mid:
            continue
        # Priced: both prompt and completion keys present (may be "0" for free models)
        priced = "prompt" in p and "completion" in p
        in_price = float(p.get("prompt") or 0.0)
        out_price = float(p.get("completion") or 0.0)
        c_read = float(p.get("input_cache_read") or (in_price * 0.1))
        c_write = float(p.get("input_cache_write") or in_price)
        pricing_map[mid] = {
            "in": in_price,
            "out": out_price,
            "cache_read": c_read,
            "cache_write": c_write,
            "priced": priced,
        }

    if zdr:
        zdr_ids = fetch_zdr_model_ids()
        if not zdr_ids:
            raise RuntimeError("ZDR endpoint returned no models; cannot filter catalog.")
        pricing_map = {mid: rates for mid, rates in pricing_map.items() if mid in zdr_ids}

    return pricing_map


CATALOG_CACHE_SCHEMA_VERSION = 2


def default_catalog_cache_path() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "opencode-model-sim" / "catalog.json"


def load_cached_catalog(
    path: Path,
    zdr: bool,
    account: bool,
    max_age_hours: float,
) -> tuple[dict[str, dict[str, float | bool]], float, str] | None:
    """Return (pricing, age_hours, source) for a fresh compatible cache, else None."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    if payload.get("schema_version") != CATALOG_CACHE_SCHEMA_VERSION:
        print(f"Catalog cache ignored: schema mismatch at {path}", file=sys.stderr)
        return None
    if bool(payload.get("zdr")) != zdr:
        print(f"Catalog cache ignored: ZDR mode mismatch at {path}", file=sys.stderr)
        return None
    if bool(payload.get("account")) != account:
        print(f"Catalog cache ignored: account mode mismatch at {path}", file=sys.stderr)
        return None

    try:
        fetched_at = float(payload["fetched_at"])
    except (KeyError, TypeError, ValueError):
        print(f"Catalog cache ignored: missing timestamp at {path}", file=sys.stderr)
        return None

    age_hours = max(0.0, (time.time() - fetched_at) / 3600.0)
    if age_hours > max_age_hours:
        print(
            f"Catalog cache stale at {path} (age {age_hours:.1f}h > {max_age_hours:.1f}h).",
            file=sys.stderr,
        )
        return None

    pricing = payload.get("pricing")
    if not isinstance(pricing, dict):
        print(f"Catalog cache ignored: missing pricing map at {path}", file=sys.stderr)
        return None

    return pricing, age_hours, payload.get("source") or str(path)


def write_catalog_cache(
    path: Path,
    pricing: dict[str, dict[str, float | bool]],
    zdr: bool,
    account: bool,
    source: str,
) -> None:
    payload = {
        "schema_version": CATALOG_CACHE_SCHEMA_VERSION,
        "fetched_at": time.time(),
        "source": source,
        "zdr": zdr,
        "account": account,
        "pricing": pricing,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def resolve_catalog_pricing(
    zdr: bool,
    cache_path: Path | None,
    offline: bool,
    max_age_hours: float,
    refresh: bool,
) -> dict[str, dict[str, float | bool]]:
    """Return pricing from a fresh cache or the live catalog, recording source and age."""
    account = bool(resolve_openrouter_key())

    if cache_path is not None and not refresh:
        cached = load_cached_catalog(cache_path, zdr, account, max_age_hours)
        if cached is not None:
            pricing, age_hours, source = cached
            print(
                f"Catalog: cache {cache_path} (age {age_hours:.2f}h, source {source})",
                file=sys.stderr,
            )
            return pricing
        if offline:
            raise RuntimeError(
                f"offline mode: no fresh compatible catalog cache at {cache_path}"
            )

    if offline:
        raise RuntimeError("offline mode requires a fresh --catalog-cache; run online once to populate it.")

    pricing = fetch_openrouter_pricing(zdr=zdr)
    source = OPENROUTER_USER_MODELS_URL if account else OPENROUTER_MODELS_URL
    if cache_path is not None:
        try:
            write_catalog_cache(cache_path, pricing, zdr, account, source)
            print(
                f"Catalog: live {source} (cached to {cache_path})",
                file=sys.stderr,
            )
        except OSError as exc:
            print(f"Warning: could not write catalog cache {cache_path}: {exc}", file=sys.stderr)
    else:
        print(f"Catalog: live {source}", file=sys.stderr)
    return pricing


def blended_price_per_million(rates: dict[str, float]) -> float:
    """
    Calculate blended price per 1M tokens: 0.25·input + 0.75·output.
    
    Args:
        rates: dict with keys 'in' and 'out' (prices per token).
    
    Returns:
        Blended price per 1M tokens (float).
    """
    return (0.25 * rates["in"] + 0.75 * rates["out"]) * 1_000_000


def calc_bucket_cost(b: dict, rates: dict[str, float]) -> float:
    return (
         b["fresh_in"] * rates["in"]
         + b["cache_read"] * rates["cache_read"]
         + b["cache_write"] * rates["cache_write"]
         + (b["out"] + b["reason"]) * rates["out"]
     )


# ============================================================================
# Phase 2: Optimization Modes & Recommendation Engine
# ============================================================================

MODE_CONFIG = {
    "cheapest": {
        ModelRole.COMPLEX: (Regime.BUDGET, "cheapest"),
        ModelRole.ROUTINE: (Regime.BUDGET, "cheapest"),
        ModelRole.EXPLORE: (Regime.BUDGET, "cheapest"),
    },
    "balanced": {
        ModelRole.COMPLEX: (Regime.SWEET_SPOT, "median"),
        ModelRole.ROUTINE: (Regime.SWEET_SPOT, "median"),
        ModelRole.EXPLORE: (Regime.BUDGET, "cheapest"),
    },
    "optimal": {
        ModelRole.COMPLEX: (Regime.PREMIUM, "cheapest"),
        ModelRole.ROUTINE: (Regime.SWEET_SPOT, "median"),
        ModelRole.EXPLORE: (Regime.BUDGET, "cheapest"),
    },
    "open-weighted": {
        ModelRole.COMPLEX: (Regime.SWEET_SPOT, "open"),
        ModelRole.ROUTINE: (Regime.SWEET_SPOT, "open"),
        ModelRole.EXPLORE: (Regime.BUDGET, "open"),
    },
    "maxxed": {
        ModelRole.COMPLEX: (Regime.PREMIUM, "cheapest"),
        ModelRole.ROUTINE: (Regime.PREMIUM, "cheapest"),
        ModelRole.EXPLORE: (Regime.PREMIUM, "cheapest"),
    },
}


def recommend(
    mode: str,
    classifier: RegimeClassifier,
    pricing: dict[str, dict[str, float]],
) -> dict[ModelRole, Recommendation]:
    """
    Generate model recommendations for all roles based on optimization mode.

    Selection strategy per (mode, role) is defined in MODE_CONFIG as
    (target_regime, strategy), where strategy is one of:
      - "cheapest": lowest-cost model in the target regime
      - "median":   median-cost model in the target regime
      - "open":     cheapest open-source model in the target regime, with an
                    automatic cascade to lower regimes (SPEC §9.1)

    Args:
        mode: One of "cheapest", "balanced", "optimal", "open-weighted", "maxxed"
        classifier: Initialized RegimeClassifier
        pricing: Live pricing dict

    Returns:
        dict mapping ModelRole to Recommendation
    """
    if mode not in MODE_CONFIG:
        raise ValueError(f"Unknown mode: {mode}")

    result: dict[ModelRole, Recommendation] = {}

    for role, (target_regime, strategy) in MODE_CONFIG[mode].items():
        model_id = None
        actual_regime = target_regime
        was_fallback = False
        fallback_reason = None

        if strategy == "open":
            fallback_regimes = [Regime.SWEET_SPOT, Regime.BUDGET]
            if target_regime == Regime.SWEET_SPOT:
                fallback_regimes = [Regime.BUDGET]
            model_id, actual_regime, was_fallback = classifier.find_open_source_with_fallback(
                target_regime, fallback_regimes
            )
            if model_id is None:
                # No open-source anywhere: fall back to closed-source in target regime
                model_id = classifier.get_regime_cheapest(target_regime)
                actual_regime = target_regime
                was_fallback = True
                fallback_reason = (
                    f"No open-source model available; using closed-source in {target_regime.value}"
                )
            elif was_fallback:
                fallback_reason = (
                    f"No open-source in {target_regime.value}; cascaded to {actual_regime.value}"
                )
        elif strategy == "median":
            model_id = classifier.get_per_regime_median(target_regime)
        else:  # "cheapest"
            model_id = classifier.get_regime_cheapest(target_regime)

        # Last-resort fallback: target regime has no model at all
        if model_id is None:
            model_id = classifier.get_any_cheapest()
            if model_id is not None:
                meta = classifier._build_metadata(model_id)
                if meta is not None:
                    actual_regime = meta.regime
                was_fallback = True
                fallback_reason = (
                    f"No candidate in {target_regime.value}; using cheapest available model"
                )

        cost_per_million = (
            blended_price_per_million(pricing[model_id])
            if model_id and model_id in pricing
            else 0.0
        )

        result[role] = Recommendation(
            role=role,
            model_id=model_id,
            regime=actual_regime,
            cost_per_million=cost_per_million,
            fallback_flag=was_fallback,
            fallback_reason=fallback_reason,
        )

    return result



def selection_from_results(
    mode: str,
    results: list[tuple[float, float, float, str, dict[str, float]]],
    pricing: dict[str, dict[str, float]],
    sub_agent_ratio: float | None = None,
) -> dict[ModelRole, Recommendation]:
    """
    Compute regime-based recommendations (SPEC §9.1) from a set of evaluated
    results. The classifier is restricted to the models actually simulated so
    the recommendation is consistent with the displayed cost table.

    If sub_agent_ratio > 0.5, explore is forced to the cheapest BUDGET model
    (sub-agent cost-amplification guard, SPEC §9.1).
    """
    # Exclude unpriced models (unknown cost) from engine selection (SPEC §9.2.5:
    # unpriced models must never be auto-selected).
    candidate_pricing = {
        mid: rates
        for (_, _, _, mid, rates) in results
        if rates.get("priced", True)
    }
    classifier = RegimeClassifier(candidate_pricing)
    recs = recommend(mode, classifier, pricing)

    if sub_agent_ratio is not None and sub_agent_ratio > 0.5:
        override = classifier.get_regime_cheapest(Regime.BUDGET) or classifier.get_any_cheapest()
        if override:
            cost = blended_price_per_million(pricing[override]) if override in pricing else 0.0
            recs[ModelRole.EXPLORE] = Recommendation(
                role=ModelRole.EXPLORE,
                model_id=override,
                regime=Regime.BUDGET,
                cost_per_million=cost,
                fallback_flag=False,
                fallback_reason="Sub-agent ratio > 0.5: explore forced to cheapest BUDGET",
            )

    return recs


def print_selection(mode: str, recs: dict[ModelRole, Recommendation], has_sessions: bool = True) -> None:
    """
    Print the regime-based complex/routine/explore selection.
    
    Args:
        mode: Optimization mode (e.g., 'cheapest')
        recs: Recommendation dict
        has_sessions: Whether session data was available (for no-session label)
    """
    no_workload_note = " — recommended default (no workload)" if not has_sessions else ""
    print(f"\n[3] ENGINE RECOMMENDATIONS{no_workload_note}:")
    print(f"  {mode.capitalize()} mode, regime-based, blended price (cache-blind, workload-independent)")
    for role in (ModelRole.COMPLEX, ModelRole.ROUTINE, ModelRole.EXPLORE):
        rec = recs[role]
        if rec.model_id:
            note = f"  [{rec.regime.value}]"
            if rec.fallback_flag and rec.fallback_reason:
                note += f" (fallback: {rec.fallback_reason})"
            print(f"  {role.value:<8} -> {rec.model_id}  ~${rec.cost_per_million:.4f}/M{note}")
        else:
            print(f"  {role.value:<8} -> (no candidate in {rec.regime.value} regime)")


def _handle_auto_select(args, pricing: dict[str, dict[str, float]], zdr: bool) -> int:
    """
    Handle the catalog-only / no-session path for --catalog-only and
    --engine-select (incl. legacy --auto-select).

    - With a selection mode (engine-select): rank the catalog, print the engine
      recommendation, and always save to --output (default candidate_models.json).
    - With --catalog-only alone: just print the blended-price table.

    Returns exit code: 0 on success, 3 on catalog unavailable, 1 on other errors.
    """
    # Build results using catalog prices (blended metric)
    scope = "ZDR-compliant " if zdr else ""
    results = []
    metric_name = "blended price"

    models_to_eval = args.models if args.models else list(pricing.keys())
    for mid in models_to_eval:
        if mid not in pricing:
            if zdr:
                reason = (
                    f"not in ZDR-filtered catalog "
                    f"(slug may lack a ZDR endpoint, be deprecated, or be unknown)"
                )
            else:
                reason = "not in live OpenRouter catalog (deprecated or unknown slug)"
            print(f"Warning: '{mid}' — {reason}; skipping.", file=sys.stderr)
            continue
        rates = pricing[mid]
        blended = blended_price_per_million(rates)
        # Store: (blended_total, blended_total, 0, mid, rates) to match session format
        results.append((blended, blended, 0, mid, rates))

    if not results:
        print(f"Error: none of the requested models were found in the {scope}OpenRouter catalog.", file=sys.stderr)
        return 3  # Catalog couldn't provide any models

    # Apply --free-models-only filter (only genuinely-free, not unpriced)
    if args.free_models_only:
        free_results = [r for r in results if r[4]["in"] == 0.0 and r[4]["out"] == 0.0 and r[4].get("priced", True)]
        if free_results:
            results = free_results
        else:
            print("Warning: --free-models-only requested but no free models found; using all results.", file=sys.stderr)

    # Sort by optimization strategy
    if args.optimize_for == "cheapest":
        # Already sorted by total cost (default)
        results.sort(key=lambda x: x[0])
    elif args.optimize_for == "balanced":
        # Balanced: pick models in the middle (by cost), favoring frontier tier
        # Sort by cost, then prefer frontier models with similar cost
        results.sort(key=lambda x: (x[0], MODEL_TIERS.get("frontier", []).index(x[3]) if x[3] in MODEL_TIERS.get("frontier", []) else 999))
    elif args.optimize_for == "optimal":
        # Optimal: pick frontier models first, sort by cost within that tier
        def sort_key(x):
            total_cost, _, _, mid, _ = x
            if mid in MODEL_TIERS.get("frontier", []):
                return (0, total_cost)  # Frontier models first, sorted by cost
            else:
                return (1, total_cost)  # Non-frontier second, sorted by cost
        results.sort(key=sort_key)
    elif args.optimize_for == "open-weighted":
        # Open-weighted: prioritize open-source models (sort by open-source first, then by cost)
        def sort_key(x):
            total_cost, _, _, mid, _ = x
            is_open = mid in RegimeClassifier.OPEN_SOURCE_MODELS
            return (0 if is_open else 1, total_cost)  # Open-source first, then by cost
        results.sort(key=sort_key)
    elif args.optimize_for == "maxxed":
        # Maxxed: sort by cost descending (most expensive first = highest capability)
        results.sort(key=lambda x: -x[0])

    # Engine selection: use the five-mode regime-based selection (SPEC §9.1)
    # (also runs for legacy --auto-select, which sets engine_select=True)
    if args.engine_select:
        print(f"Recommendation (top {args.top} by {metric_name}):")
        for rank, (metric, _, _, mid, rates) in enumerate(results[:args.top], start=1):
            print(f"  {rank}. {mid}   ~${metric:.4f}/M")

        recs = selection_from_results(args.optimize_for, results, pricing)
        print_selection(args.optimize_for, recs, has_sessions=False)

        # --engine-select always saves (to --output or the default path).
        output_path = args.output or DEFAULT_SAVE_PATH
        payload = {
            role.value: recs[role].model_id
            for role in (ModelRole.COMPLEX, ModelRole.ROUTINE, ModelRole.EXPLORE)
            if recs[role].model_id
        }
        missing = [
            role.value
            for role in (ModelRole.COMPLEX, ModelRole.ROUTINE, ModelRole.EXPLORE)
            if not recs[role].model_id
        ]
        if missing:
            print(f"Warning: no model selected for: {', '.join(missing)}", file=sys.stderr)
        save_path = Path(output_path)
        save_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"\nSaved to {save_path}")

        return 0

    else:
        # --catalog-only without a selection mode: just print the table
        print(f"{'#':>3}  {'MODEL ID':<34} {'BLENDED $/M':>14}")
        print("=" * 51)
        for rank, (metric, _, _, mid, rates) in enumerate(results, start=1):
            print(f"{rank:>3}.  {mid:<34} ${metric:>12.4f}")
        return 0



def _split_priced_unpriced(results: list) -> tuple[list, list]:
    """
    Split results into priced (ranked) and unpriced (not ranked) models.
    
    Returns: (priced_results, unpriced_results)
    """
    priced = []
    unpriced = []
    for result in results:
        total_usd, root_usd, sub_usd, mid, rates = result
        if rates.get("priced", True):  # Default to True for backward compat
            priced.append(result)
        else:
            unpriced.append(result)
    return priced, unpriced


def _print_cost_ranking_section(
    results: list,
    unpriced_results: list,
    args,
    has_sessions: bool,
    scope: str = ""
) -> None:
    """Print [1] COST RANKING section with labeled header and unpriced list."""
    if has_sessions:
        label = f"[1] COST RANKING — {scope}catalog × YOUR workload (cache-aware)"
        note = f"All catalog models (not only ones you've used), scored with the token mix from recent sessions. Sorted by '{args.optimize_for}'. Showing top {args.top}."
    else:
        label = f"[1] COST RANKING — {scope}catalog, blended price (NO session data)"
        note = "Workload-weighted ranking requires sessions; engine recommendations ([3]) are the recommended default for initial setup."
    
    print(label)
    print(f"  {note}\n")
    
    print(f"{'#':>3}  {'MODEL ID':<34} {'IN $/M':>8} {'C.RD $/M':>9} {'OUT $/M':>8} {'ROOT $':>9} {'SUBS $':>9} {'TOTAL $':>10}")
    print("=" * 97)
    for rank, (total_usd, root_usd, sub_usd, mid, rates) in enumerate(results[:args.top], start=1):
        price_tag = ""
        if rates.get("in") == 0.0 and rates.get("out") == 0.0 and rates.get("priced", True):
            price_tag = " [free]"
        
        print(
            f"{rank:>3}.  "
            f"{mid:<34} "
            f"${rates['in']*1e6:>6.2f} "
            f"${rates['cache_read']*1e6:>7.3f} "
            f"${rates['out']*1e6:>6.2f} "
            f"${root_usd:>7.2f} "
            f"${sub_usd:>7.2f} "
            f"${total_usd:>8.2f}{price_tag}"
        )
    
    if unpriced_results:
        print("\n[1] Unpriced (not ranked — unknown cost):")
        for mid, rates in [(r[3], r[4]) for r in unpriced_results[:5]]:  # Show first 5
            print(f"  - {mid}")
        if len(unpriced_results) > 5:
            print(f"  ... and {len(unpriced_results) - 5} more unpriced models")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Simulate USD cost of OpenCode sessions and audit opencode.jsonc models."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=get_opencode_home() / "opencode.db",
        help="Path to opencode.db",
    )
    parser.add_argument(
        "--check-config",
        action="store_true",
        help="Verify that models configured in opencode.jsonc still exist on OpenRouter.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=get_opencode_config_home() / "opencode.jsonc",
        help="Path to opencode.jsonc for --check-config (default: ~/.config/opencode/opencode.jsonc).",
    )
    parser.add_argument(
        "--check-file",
        type=Path,
        metavar="PATH",
        help="Validate model slugs saved in a candidate_models.json file against the live catalog.",
    )
    parser.add_argument(
        "session_ids",
        nargs="*",
        help="One or more root session IDs to use as the workload profile.",
    )
    parser.add_argument(
        "--recent",
        type=int,
        default=20,
        metavar="N",
        help=(
            "When no session_ids are given, analyze the N most recent root sessions "
            "(default: 20; 0 = all available)."
        ),
    )
    parser.add_argument(
        "--models",
        nargs="+",
        default=None,
        help=(
            "OpenRouter model IDs (without 'openrouter/' prefix) to evaluate. "
            "Default: evaluate the entire ZDR-compliant catalog."
        ),
    )
    parser.add_argument(
        "--no-zdr-ok",
        action="store_true",
        help="Include models that are not on a Zero Data Retention endpoint.",
    )
    parser.add_argument(
        "--catalog-cache",
        type=Path,
        metavar="PATH",
        help=(
            "Cache the fetched catalog at PATH and reuse it while fresh "
            f"(offline default: {default_catalog_cache_path()})."
        ),
    )
    parser.add_argument(
        "--max-cache-age-hours",
        type=float,
        default=24.0,
        metavar="H",
        help="Reuse a catalog cache younger than H hours (default: 24).",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use only a cached catalog; never contact OpenRouter.",
    )
    parser.add_argument(
        "--refresh-catalog",
        action="store_true",
        help="Ignore any cached catalog and fetch live data.",
    )
    parser.add_argument(
        "--complex-model",
        type=int,
        metavar="RANK",
        help="Rank (1-based) of the model in the results table to designate as the complex agent.",
    )
    parser.add_argument(
        "--routine-model",
        type=int,
        metavar="RANK",
        help="Rank (1-based) of the model in the results table to designate as the routine agent.",
    )
    parser.add_argument(
        "--explore-model",
        type=int,
        metavar="RANK",
        help="Optional rank (1-based) to use for small_model and the explore sub-agent; defaults to routine.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        metavar="PATH",
        help=(
            f"Save selection (triggered by --rank-select, --engine-select, or rank flags) to PATH. "
            f"Defaults to {DEFAULT_SAVE_PATH} if not specified."
        ),
    )
    parser.add_argument(
        "--rank-select",
        action="store_true",
        help=(
            "Save rank-selected models (defaults: complex=#1, routine=#2, explore=cheapest priced). "
            "Can combine with --complex-model, --routine-model, --explore-model to override defaults."
        ),
    )
    parser.add_argument(
        "--engine-select",
        action="store_true",
        help=(
            "Save engine-recommended models (regime-based, cache-blind). "
            "Incompatible with --rank-select or rank flags."
        ),
    )
    # Deprecated aliases (hidden, functional)
    parser.add_argument(
        "--save",
        nargs="?",
        const=str(DEFAULT_SAVE_PATH),
        metavar="PATH",
        help=argparse.SUPPRESS,  # Hidden; prints deprecation warning at runtime
    )
    parser.add_argument(
        "--catalog-only",
        action="store_true",
        help="Rank candidates by blended catalog price (no session workload); skip DB entirely.",
    )
    parser.add_argument(
        "--auto-select",
        action="store_true",
        help=argparse.SUPPRESS,  # Hidden; prints deprecation warning at runtime
    )
    parser.add_argument(
        "--top",
        type=int,
        default=3,
        metavar="N",
        help="Limit the summary output to the top N ranked models (default: 3).",
    )
    parser.add_argument(
        "--free-models-only",
        action="store_true",
        help="Filter to only models where both input and output cost $0.00.",
    )
    parser.add_argument(
        "--optimize-for",
        choices=["cheapest", "balanced", "optimal", "open-weighted", "maxxed"],
        default="cheapest",
        metavar="MODE",
        help=(
            "Model selection strategy: "
            "cheapest (minimize cost), "
            "balanced (cost/capability trade-off, recommended default), "
            "optimal (maximize capability where it matters, economical elsewhere), "
            "open-weighted (prioritize open-source, cascade if needed), "
            "maxxed (maximum capability, cost-agnostic)."
        ),
    )
    args = parser.parse_args()

    if args.recent < 0:
        parser.error("--recent must be non-negative.")

    # Handle deprecation warnings and migrate old flags to new flags
    if args.auto_select:
        print("Warning: --auto-select is deprecated; use --engine-select instead.", file=sys.stderr)
        args.engine_select = True
    if args.save:
        print("Warning: --save is deprecated; use --output instead.", file=sys.stderr)
        if not args.output:
            args.output = args.save if args.save != str(DEFAULT_SAVE_PATH) else DEFAULT_SAVE_PATH

    # Validate new selection mode arguments
    has_rank_mode = args.rank_select or args.complex_model or args.routine_model or args.explore_model
    if args.engine_select and has_rank_mode:
        parser.error("--engine-select is incompatible with --rank-select, --complex-model, --routine-model, --explore-model.")

    # Backward-compat: if --save used with explicit rank flags (not --rank-select), require both complex and routine
    if args.save and (args.complex_model or args.routine_model or args.explore_model) and not (args.complex_model and args.routine_model):
        parser.error("--save with explicit rank flags requires both --complex-model and --routine-model.")

    # Validate that if no selection mode is given, --output must not be used alone
    if args.output and not has_rank_mode and not args.engine_select:
        print("Warning: --output given but no selection mode (--rank-select, --engine-select, or rank flags); nothing will be saved.", file=sys.stderr)

    if args.max_cache_age_hours < 0:
        parser.error("--max-cache-age-hours must be non-negative.")
    if args.offline and args.refresh_catalog:
        parser.error("--offline and --refresh-catalog are mutually exclusive.")

    catalog_cache = args.catalog_cache
    if catalog_cache is None and args.offline:
        catalog_cache = default_catalog_cache_path()

    zdr = not args.no_zdr_ok
    try:
        pricing = resolve_catalog_pricing(
            zdr=zdr,
            cache_path=catalog_cache,
            offline=args.offline,
            max_age_hours=args.max_cache_age_hours,
            refresh=args.refresh_catalog,
        )
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, RuntimeError) as exc:
        print(f"Error fetching OpenRouter catalog: {exc}", file=sys.stderr)
        # For --catalog-only and --engine-select, catalog is required; exit 3
        if args.catalog_only or args.engine_select:
            return 3
        # For other modes, it's a normal error (exit 1)
        return 1

    # Special fast path for --catalog-only
    if args.catalog_only:
        return _handle_auto_select(args, pricing, zdr)

    # For --engine-select (and legacy --auto-select), try session mode first,
    # falling back to catalog-only blended price when no sessions exist.
    if args.engine_select:
        try:
            conn = connect_readonly(args.db)
            with conn:
                session_ids = args.session_ids if args.session_ids else fetch_recent_root_sessions(conn, args.recent)
                if not session_ids:
                    return _handle_auto_select(args, pricing, zdr)
                buckets = extract_workload(conn, session_ids)
        except (FileNotFoundError, sqlite3.Error) as exc:
            # DB missing/unreadable (snap confinement, permissions, corruption, ...):
            # degrade gracefully to catalog-only blended-price ranking instead of
            # crashing (SPEC §7 graceful fallback, §9.2.6 no-session path).
            print(
                f"Note: session database unavailable ({exc}); "
                f"using catalog-only blended price.",
                file=sys.stderr,
            )
            return _handle_auto_select(args, pricing, zdr)

    audit_status = 0
    if args.check_config:
        audit_status = check_config_models(args.config, pricing, zdr=zdr)
        if not args.session_ids and not args.check_file:
            return audit_status
        print()

    if args.check_file:
        file_status = check_models_file(args.check_file, pricing, zdr=zdr)
        if audit_status == 0:
            audit_status = file_status
        if not args.session_ids:
            return audit_status
        print()

    try:
        conn = connect_readonly(args.db)
    except (FileNotFoundError, sqlite3.Error) as exc:
        print(exc, file=sys.stderr)
        return 1

    with conn:
        session_ids = args.session_ids
        if not session_ids and not args.check_config and not args.check_file:
            scope_desc = (
                f"last {args.recent} root sessions"
                if args.recent > 0
                else "all root sessions"
            )
            print(f"Fetching cost data from {scope_desc}...", file=sys.stderr)
            session_ids = fetch_recent_root_sessions(conn, args.recent)
            if not session_ids:
                print("Error: No root sessions found in opencode.db.", file=sys.stderr)
                print(
                    "Run a few opencode commands first to create sessions, then re-run "
                    "./recommend-models.py --save candidate_models.json",
                    file=sys.stderr,
                )
                return 1
        buckets = extract_workload(conn, session_ids)

    r, s = buckets["root"], buckets["sub"]
    print("WORKLOAD PROFILE (FROM OPENCODE.DB)")
    print(f"  Root turns:      {r['turns']:,} | Fresh In: {r['fresh_in']:,} | Cache Read: {r['cache_read']:,} | Cache Write: {r['cache_write']:,} | Out+Reason: {r['out'] + r['reason']:,}")
    print(f"  Sub-agent turns: {s['turns']:,} | Fresh In: {s['fresh_in']:,} | Cache Read: {s['cache_read']:,} | Cache Write: {s['cache_write']:,} | Out+Reason: {s['out'] + s['reason']:,}\n")

    scope = "ZDR-compliant " if zdr else ""
    results = []
    # If --models specified, use that; else evaluate all catalog models (full-catalog discovery)
    models_to_eval = args.models if args.models else list(pricing.keys())
    for mid in models_to_eval:
        if mid not in pricing:
            if zdr:
                reason = (
                    f"not in ZDR-filtered catalog "
                    f"(slug may lack a ZDR endpoint, be deprecated, or be unknown)"
                )
            else:
                reason = "not in live OpenRouter catalog (deprecated or unknown slug)"
            print(f"Warning: '{mid}' — {reason}; skipping.", file=sys.stderr)
            continue
        rates = pricing[mid]
        if rates["in"] == 0.0 and rates["out"] == 0.0:
            print(
                f"Warning: '{mid}' has no pricing metadata (in=$0/M, out=$0/M); "
                f"cost simulation will show $0.00 — model may be free or unpriced.",
                file=sys.stderr,
            )
        root_usd = calc_bucket_cost(r, rates)
        sub_usd = calc_bucket_cost(s, rates)
        results.append((root_usd + sub_usd, root_usd, sub_usd, mid, rates))

    if not results:
        print(f"Error: none of the requested models were found in the {scope}OpenRouter catalog.", file=sys.stderr)
        if audit_status != 0:
            return audit_status
        # SPEC §13: exit 3 when catalog could not supply models under engine-select
        return 3 if args.engine_select else 1

    # Apply --free-models-only filter (only genuinely-free, not unpriced)
    if args.free_models_only:
        free_results = [r for r in results if r[4]["in"] == 0.0 and r[4]["out"] == 0.0 and r[4].get("priced", True)]
        if free_results:
            results = free_results
        else:
            print("Warning: --free-models-only requested but no free models found; using all results.", file=sys.stderr)

    # Sort by optimization strategy
    if args.optimize_for == "cheapest":
        # Already sorted by total cost (default)
        results.sort(key=lambda x: x[0])
    elif args.optimize_for == "balanced":
        # Balanced: pick models in the middle (by cost), favoring frontier tier
        # Sort by cost, then prefer frontier models with similar cost
        results.sort(key=lambda x: (x[0], MODEL_TIERS.get("frontier", []).index(x[3]) if x[3] in MODEL_TIERS.get("frontier", []) else 999))
    elif args.optimize_for == "optimal":
        # Optimal: pick frontier models first, sort by cost within that tier
        def sort_key(x):
            total_cost, _, _, mid, _ = x
            if mid in MODEL_TIERS.get("frontier", []):
                return (0, total_cost)  # Frontier models first, sorted by cost
            else:
                return (1, total_cost)  # Non-frontier second, sorted by cost
        results.sort(key=sort_key)
    elif args.optimize_for == "open-weighted":
        # Open-weighted: prioritize open-source models (sort by open-source first, then by cost)
        def sort_key(x):
            total_cost, _, _, mid, _ = x
            is_open = mid in RegimeClassifier.OPEN_SOURCE_MODELS
            return (0 if is_open else 1, total_cost)  # Open-source first, then by cost
        results.sort(key=sort_key)
    elif args.optimize_for == "maxxed":
        # Maxxed: sort by cost descending (most expensive first = highest capability)
        results.sort(key=lambda x: -x[0])

    # Separate priced (ranked) from unpriced (not ranked)
    priced_results, unpriced_results = _split_priced_unpriced(results)
    
    # Print [1] COST RANKING section
    print()  # Blank line before section
    scope = "ZDR-compliant " if zdr else ""
    _print_cost_ranking_section(priced_results, unpriced_results, args, has_sessions=True, scope=scope)

    if len(priced_results) >= 2:
        cheapest = priced_results[0]
        print("\nHYBRID / HANDOFF ROUTING EXAMPLES (hypothetical 60/40 split — not observed routing):")
        for _, root_usd, _, primary_mid, _ in priced_results[:args.top]:
            if primary_mid == cheapest[3]:
                continue
            hybrid_sub = root_usd + cheapest[2]
            hybrid_handoff = (0.4 * root_usd + 0.6 * cheapest[1]) + cheapest[2]
            print(
                f"  Primary={primary_mid} + Sub/Routine={cheapest[3]}: "
                f"Tiered Subs=${hybrid_sub:.2f} | 60/40 Handoff Split=${hybrid_handoff:.2f}"
            )

    if args.complex_model or args.routine_model or args.explore_model or args.rank_select:
        print()
        print("[2] RANK CHOICES — models at chosen positions in cost ranking")
        print("  Source: ", end="")
        
        # Determine source of selections
        if args.complex_model or args.routine_model or args.explore_model:
            print("explicit rank flags")
        else:
            print("--rank-select defaults")
        
        designation_ok = True
        complex_id = None
        routine_id = None
        explore_id = None

        # For --rank-select, apply role-aware defaults over the priced result set (what displays)
        if args.rank_select:
            # Default: complex = rank #1 of priced results
            if not args.complex_model and len(priced_results) >= 1:
                complex_id = priced_results[0][3]
                print(f"  complex  (rank 1, default):  {complex_id}   ${priced_results[0][0]:.4f}/M")
            
            # Default: routine = rank #2 of priced results
            if not args.routine_model and len(priced_results) >= 2:
                routine_id = priced_results[1][3]
                print(f"  routine  (rank 2, default):  {routine_id}   ${priced_results[1][0]:.4f}/M")
            
            # Default: explore = cheapest *priced* model (priced_results[0] by definition)
            if not args.explore_model and len(priced_results) >= 1:
                explore_id = priced_results[0][3]
                print(f"  explore  (rank 1, cheapest):  {explore_id}   ${priced_results[0][0]:.4f}/M")

        # Explicit rank overrides (also use priced_results for consistency)
        if args.complex_model:
            if 1 <= args.complex_model <= len(priced_results):
                complex_id = priced_results[args.complex_model - 1][3]
                print(f"  complex  (rank {args.complex_model}):  {complex_id}   ${priced_results[args.complex_model - 1][0]:.4f}/M")
            else:
                print(f"Error: --complex-model rank {args.complex_model} out of range (1–{len(priced_results)}).", file=sys.stderr)
                designation_ok = False

        if args.routine_model:
            if 1 <= args.routine_model <= len(priced_results):
                routine_id = priced_results[args.routine_model - 1][3]
                print(f"  routine  (rank {args.routine_model}):  {routine_id}   ${priced_results[args.routine_model - 1][0]:.4f}/M")
            else:
                print(f"Error: --routine-model rank {args.routine_model} out of range (1–{len(priced_results)}).", file=sys.stderr)
                designation_ok = False

        if args.explore_model:
            if 1 <= args.explore_model <= len(priced_results):
                explore_id = priced_results[args.explore_model - 1][3]
                # Note: explore from priced_results is already guaranteed priced
                print(f"  explore  (rank {args.explore_model}):  {explore_id}   ${priced_results[args.explore_model - 1][0]:.4f}/M")
            else:
                print(f"Error: --explore-model rank {args.explore_model} out of range (1–{len(priced_results)}).", file=sys.stderr)
                designation_ok = False

        # Save triggered by: --save + ranks (backward compat), --rank-select, or any explicit rank flag
        should_save = (args.save and designation_ok and complex_id and routine_id) or (args.rank_select and designation_ok)
        if should_save:
            output_path = args.output or args.save or DEFAULT_SAVE_PATH
            save_path = Path(output_path)
            payload = {}
            if complex_id:
                payload["complex"] = complex_id
            if routine_id:
                payload["routine"] = routine_id
            if explore_id:
                payload["explore"] = explore_id
            save_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            print(f"  Save status: saved to {save_path}")
        else:
            print(f"  Save status: nothing selected to save")

    # Regime-based selection from the five-mode framework (SPEC §9.1).
    # Makes --optimize-for change the *selected* models, not just display order.
    total_turns = r["turns"] + s["turns"]
    sub_agent_ratio = (s["turns"] / total_turns) if total_turns else None
    recs = selection_from_results(args.optimize_for, results, pricing, sub_agent_ratio)
    print_selection(args.optimize_for, recs)

    # Save engine-select if triggered
    if args.engine_select:
        output_path = args.output or DEFAULT_SAVE_PATH
        payload = {
            role.value: recs[role].model_id
            for role in (ModelRole.COMPLEX, ModelRole.ROUTINE, ModelRole.EXPLORE)
            if recs[role].model_id
        }
        missing = [
            role.value
            for role in (ModelRole.COMPLEX, ModelRole.ROUTINE, ModelRole.EXPLORE)
            if not recs[role].model_id
        ]
        if missing:
            print(f"Warning: no model selected for: {', '.join(missing)}", file=sys.stderr)
        save_path = Path(output_path)
        save_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"\nSaved to {save_path}")

    return 0 if audit_status == 0 else audit_status


if __name__ == "__main__":
    raise SystemExit(main())
