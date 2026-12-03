"""Private requests reserve money before transport, using independent transactions."""
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.api.error_catalog import build_error_object
from app.config import get_settings
from app.db import SessionLocal
from app.models.app_setting import AppSetting
from app.models.private_model import PrivateModelCall
from app.services.llm_presets import find_preset_price, normalize_base_url
from app.services.recovery_control import RecoveryBlocked, require_normal

NANO_CNY = 1_000_000_000
CHINA = timezone(timedelta(hours=8))
BILLING_SETTING_KEY = "llm_billing"


class BudgetPolicyError(HTTPException):
    """A local policy refusal must never trigger provider fallback or repair."""

    def __init__(
        self,
        code: str,
        *,
        retry_after: int = 60,
        status: int = 429,
        phase: Literal["admission", "settlement"] = "admission",
        call_id: str | None = None,
        context: Mapping[str, Any] | None = None,
    ):
        self.code = self.category = code
        self.phase, self.billing_call_id = phase, call_id
        self.safe_for_user = True
        self.retry_after = retry_after
        ctx: dict[str, Any] = dict(context or {})
        ctx["phase"] = phase
        if call_id:
            ctx["billing_call_id"] = call_id
        self.error_context = ctx
        rendered = build_error_object(
            code,
            lang="zh-CN",
            context=ctx,
            retry_after=retry_after if status == 429 else None,
            status=status,
        )
        self._user_message = rendered["message"]
        super().__init__(
            status,
            {"code": code, "phase": phase, "message": self._user_message},
            headers={"Retry-After": str(retry_after)},
        )

    def __str__(self):
        return f"{self._user_message}（{self.code}）"


@dataclass(frozen=True)
class BillingScope:
    """Construct only from authenticated workspace or a persisted owned job/trace."""
    workspace_id: int
    operation: str
    account_id: int | None = None


@dataclass(frozen=True)
class BillingOverride:
    """Draft billing settings supplied only by authenticated owner connectivity probes."""
    billing_mode: Literal["metered", "token_only"] | None = None
    input_cny_per_million: str | None = None
    output_cny_per_million: str | None = None
    daily_budget_cny: str | None = None


@dataclass(frozen=True)
class ResolvedModelBilling:
    billing_mode: Literal["metered", "token_only"]
    price_source: Literal["draft", "ui", "env", "preset", "auto_token_only", "missing"]
    input_cny_per_million: str | None
    output_cny_per_million: str | None
    daily_budget_cny: str


@dataclass(frozen=True)
class Charge:
    call_id: str
    state: str
    actual_nano_cny: int | None
    charged_nano_cny: int
    billing_mode: str = "metered"
    cache_savings_nano_cny: int = 0


def now() -> datetime:
    return datetime.now(CHINA)


def money(value) -> int:
    # Decimal strings are operator declarations, never inferred provider prices.
    try:
        if isinstance(value, (bool, float)) or value is None:
            raise ValueError
        amount = Decimal(value) * NANO_CNY
        if not amount.is_finite() or amount < 0 or amount > 10**15 or amount != amount.to_integral_value():
            raise ValueError
        return int(amount)
    except (InvalidOperation, TypeError, ValueError):
        raise BudgetPolicyError("BILLING_CONFIGURATION", status=503) from None


def cost(prompt: int, completion: int, input_price: int, output_price: int) -> int:
    return (prompt * input_price + completion * output_price + 999_999) // 1_000_000


def cost_with_cache(
    prompt: int,
    completion: int,
    input_price: int,
    output_price: int,
    *,
    cached_tokens: int = 0,
    cache_creation_tokens: int = 0,
    provider: str | None = None,
    model: str | None = None,
) -> tuple[int, int]:
    """Compute `(actual_nano_cny, cache_savings_nano_cny)` factoring provider prefix cache discounts."""
    baseline = cost(prompt, completion, input_price, output_price)
    if cached_tokens <= 0 and cache_creation_tokens <= 0:
        return baseline, 0
    from app.services.llm_dialect import resolve_dialect

    dialect = resolve_dialect(provider, model)
    cached_tokens = max(0, min(cached_tokens, prompt))
    cache_creation_tokens = max(0, min(cache_creation_tokens, max(0, prompt - cached_tokens)))
    uncached_input = max(0, prompt - cached_tokens - cache_creation_tokens)
    cached_price = round(input_price * dialect.cached_input_price_ratio)
    creation_price = round(input_price * dialect.cache_creation_price_ratio)
    actual = (
        uncached_input * input_price
        + cached_tokens * cached_price
        + cache_creation_tokens * creation_price
        + completion * output_price
        + 999_999
    ) // 1_000_000
    savings = max(0, baseline - actual)
    return actual, savings


def usage_tokens(usage, *, has_output: bool = True) -> tuple[int, int] | None:
    if not isinstance(usage, dict):
        return None
    values = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if any(type(v) is not int or not 0 <= v <= 100_000_000 for v in values):
        return None
    if values[0] == 0 or (has_output and values[1] == 0):
        return None
    total = usage.get("total_tokens")
    if total is not None and (type(total) is not int or total != sum(values)):
        return None
    return values


def messages_input_ceiling(
    messages: Sequence[Mapping[str, Any]],
    *,
    tools: Sequence[Mapping[str, Any]] | None = None,
    provider: str | None = None,
    model: str | None = None,
) -> int:
    """Compute a conservative token ceiling across a native messages list (C1 + ADR 0008)."""
    if not isinstance(messages, Sequence) or isinstance(messages, (str, bytes)) or not 1 <= len(messages) <= 256:
        raise BudgetPolicyError("BILLING_CONFIGURATION", status=503)
    if tools is not None and (not isinstance(tools, Sequence) or isinstance(tools, (str, bytes))):
        raise BudgetPolicyError("BILLING_CONFIGURATION", status=503)
    for item in messages:
        if not isinstance(item, Mapping) or not isinstance(item.get("role"), str):
            raise BudgetPolicyError("BILLING_CONFIGURATION", status=503)
        content = item.get("content")
        if content is not None and not isinstance(content, str):
            raise BudgetPolicyError("BILLING_CONFIGURATION", status=503)
    from app.services.token_counter import DEFAULT_TOKEN_COUNTER

    try:
        return DEFAULT_TOKEN_COUNTER.billing_ceiling(messages, tools=tools, provider=provider, model=model)
    except (TypeError, ValueError):
        raise BudgetPolicyError("BILLING_CONFIGURATION", status=503) from None


def _match_price_entries(entries: Any, provider: str, endpoint: str, model: str) -> list[dict]:
    if not isinstance(entries, list):
        return []
    return [
        p
        for p in entries
        if isinstance(p, dict)
        and (
            str(p.get("provider") or "").strip(),
            normalize_base_url(p.get("base_url")),
            str(p.get("model") or "").strip(),
        )
        == (provider, endpoint, model)
    ]


def resolve_model_billing(
    cfg: Mapping[str, Any],
    settings,
    *,
    ui_billing: Mapping[str, Any] | None = None,
    override: BillingOverride | None = None,
) -> ResolvedModelBilling:
    """Resolve effective billing mode, prices, and daily budget using 5-layer precedence:
    1. Owner probe draft override (settings/llm/test only)
    2. UI explicit override (AppSetting 'llm_billing')
    3. Operator .env declaration (PRIVATE_LLM_PRICES / PRIVATE_LLM_DAILY_BUDGET_CNY)
    4. Built-in official preset reference catalog (llm_presets.py)
    5. Smooth fallback to token_only (tracks real token usage without blocking unpriced/relay models)
    """
    provider = str(cfg.get("provider") or "").strip()
    endpoint = normalize_base_url(cfg.get("base_url"))
    model = str(cfg.get("model") or "").strip()

    ui_daily = ui_billing.get("daily_budget_cny") if isinstance(ui_billing, Mapping) else None
    daily_budget_cny = str(getattr(settings, "private_llm_daily_budget_cny", "10"))
    if isinstance(ui_daily, str) and ui_daily.strip():
        daily_budget_cny = ui_daily.strip()
    if override and isinstance(override.daily_budget_cny, str) and override.daily_budget_cny.strip():
        daily_budget_cny = override.daily_budget_cny.strip()

    # Layer 1: authenticated owner probe draft
    if override is not None:
        if override.billing_mode == "token_only":
            return ResolvedModelBilling("token_only", "draft", None, None, daily_budget_cny)
        if override.input_cny_per_million is not None or override.output_cny_per_million is not None:
            return ResolvedModelBilling(
                "metered",
                "draft",
                override.input_cny_per_million,
                override.output_cny_per_million,
                daily_budget_cny,
            )

    # Layer 2: UI AppSetting('llm_billing')
    ui_models = ui_billing.get("models") if isinstance(ui_billing, Mapping) else None
    ui_matches = _match_price_entries(ui_models, provider, endpoint, model)
    if len(ui_matches) == 1:
        entry = ui_matches[0]
        if entry.get("billing_mode") == "token_only":
            return ResolvedModelBilling("token_only", "ui", None, None, daily_budget_cny)
        return ResolvedModelBilling(
            "metered",
            "ui",
            entry.get("input_cny_per_million"),
            entry.get("output_cny_per_million"),
            daily_budget_cny,
        )

    # Layer 3: .env PRIVATE_LLM_PRICES
    env_matches = _match_price_entries(getattr(settings, "private_llm_prices", []), provider, endpoint, model)
    if len(env_matches) == 1:
        entry = env_matches[0]
        return ResolvedModelBilling(
            "metered",
            "env",
            entry.get("input_cny_per_million"),
            entry.get("output_cny_per_million"),
            daily_budget_cny,
        )
    if len(env_matches) > 1:
        return ResolvedModelBilling("metered", "missing", None, None, daily_budget_cny)

    # Layer 4: Built-in official provider preset catalog
    preset_price = find_preset_price(provider, endpoint, model)
    if preset_price is not None:
        return ResolvedModelBilling(
            "metered",
            "preset",
            preset_price["input_cny_per_million"],
            preset_price["output_cny_per_million"],
            daily_budget_cny,
        )

    # Layer 5: Smooth token-only fallback so new models / custom relays are never blocked by missing pricing
    return ResolvedModelBilling("token_only", "auto_token_only", None, None, daily_budget_cny)


async def _load_ui_billing(db) -> dict[str, Any] | None:
    row = await db.get(AppSetting, BILLING_SETTING_KEY)
    return row.value if row and isinstance(row.value, dict) else None


async def billing_today_spent_cny(db) -> float:
    day = now().astimezone(CHINA).date()
    spent = await db.scalar(
        select(func.coalesce(func.sum(PrivateModelCall.charged_nano_cny), 0)).where(PrivateModelCall.day == day)
    )
    if not isinstance(spent, (int, float)) or isinstance(spent, bool):
        return 0.0
    return round(int(spent) / NANO_CNY, 6)


async def _lock(db):
    await db.execute(text("SELECT pg_advisory_xact_lock(2026112802)"))


async def reserve(
    scope: BillingScope | None,
    cfg: dict,
    messages: Sequence[Mapping[str, Any]],
    max_tokens: int,
    *,
    tools: Sequence[Mapping[str, Any]] | None = None,
    billing_override: BillingOverride | None = None,
) -> str:
    # Check before config errors too; recheck under the admission lock for workers.
    try:
        await require_normal()
    except RecoveryBlocked:
        raise BudgetPolicyError("RECOVERY_QUARANTINED", status=503) from None
    endpoint = normalize_base_url(cfg.get("base_url"))
    model_ctx = {
        "provider": str(cfg.get("provider") or "").strip() or None,
        "base_url": endpoint or None,
        "model": str(cfg.get("model") or "").strip() or None,
    }
    if (
        not isinstance(scope, BillingScope)
        or type(scope.workspace_id) is not int
        or not 0 < scope.workspace_id < 2**31
        or not isinstance(scope.operation, str)
        or not 0 < len(scope.operation) <= 160
    ):
        raise BudgetPolicyError("BILLING_SCOPE_REQUIRED", status=503, context=model_ctx)
    if type(max_tokens) is not int or not 0 < max_tokens <= 32000:
        raise BudgetPolicyError("OUTPUT_LIMIT_REQUIRED", status=503, context=model_ctx)
    input_ceiling = messages_input_ceiling(
        messages,
        tools=tools,
        provider=cfg.get("provider"),
        model=cfg.get("model"),
    )
    settings = get_settings()
    clock = now()
    day = clock.astimezone(CHINA).date()
    call_id = str(uuid4())
    try:
        async with SessionLocal.begin() as db:
            await _lock(db)
            try:
                await require_normal(db)
            except RecoveryBlocked:
                raise BudgetPolicyError("RECOVERY_QUARANTINED", status=503, context=model_ctx) from None

            ui_billing = await _load_ui_billing(db)
            resolved = resolve_model_billing(cfg, settings, ui_billing=ui_billing, override=billing_override)
            if resolved.price_source == "missing":
                raise BudgetPolicyError("MODEL_PRICE_REQUIRED", status=503, context=model_ctx)

            eff_account_id: int | None = (
                scope.account_id
                if type(scope.account_id) is int
                else (cfg.get("account_id") if type(cfg.get("account_id")) is int else None)
            )
            if eff_account_id is None:
                from app.models.auth import AuthAccount
                from app.models.workspace import Workspace

                eff_account_id = await db.scalar(
                    select(Workspace.owner_account_id).where(Workspace.id == scope.workspace_id)
                )
                if eff_account_id is None:
                    eff_account_id = await db.scalar(
                        select(AuthAccount.id).where(AuthAccount.workspace_id == scope.workspace_id)
                    )

            if resolved.billing_mode == "token_only":
                db.add(
                    PrivateModelCall(
                        id=call_id,
                        workspace_id=scope.workspace_id,
                        account_id=eff_account_id,
                        operation=scope.operation,
                        day=day,
                        provider=cfg["provider"],
                        endpoint=endpoint,
                        model=cfg["model"],
                        input_price_nano_per_million=0,
                        output_price_nano_per_million=0,
                        daily_limit_nano_cny=0,
                        input_ceiling=input_ceiling,
                        max_tokens=max_tokens,
                        reserved_nano_cny=0,
                        charged_nano_cny=0,
                        state="RESERVED",
                        billing_mode="token_only",
                    )
                )
                return call_id

            input_price = money(resolved.input_cny_per_million)
            output_price = money(resolved.output_cny_per_million)
            daily_limit = money(resolved.daily_budget_cny)
            if daily_limit <= 0:
                raise BudgetPolicyError("DAILY_BUDGET_REQUIRED", status=503, context=model_ctx)
            reserved = cost(input_ceiling, max_tokens, input_price, output_price)

            reset = datetime.combine(day + timedelta(days=1), datetime.min.time(), CHINA)
            retry_after = max(1, int((reset - clock).total_seconds()) + 1)
            spent = await db.scalar(
                select(func.coalesce(func.sum(PrivateModelCall.charged_nano_cny), 0)).where(
                    PrivateModelCall.day == day
                )
            )
            if spent + reserved > daily_limit:
                raise BudgetPolicyError(
                    "DAILY_BUDGET_EXHAUSTED",
                    retry_after=retry_after,
                    context={**model_ctx, "daily_budget_cny": resolved.daily_budget_cny},
                )
            if cfg.get("source") == "shared" and cfg.get("daily_limit_cny"):
                ws_daily_limit = money(str(cfg["daily_limit_cny"]))
                if ws_daily_limit <= 0:
                    raise BudgetPolicyError("DAILY_BUDGET_REQUIRED", status=503, context=model_ctx)
                tenant_scope_clause = (
                    PrivateModelCall.account_id == eff_account_id
                    if eff_account_id is not None
                    else PrivateModelCall.workspace_id == scope.workspace_id
                )
                ws_spent = await db.scalar(
                    select(func.coalesce(func.sum(PrivateModelCall.charged_nano_cny), 0)).where(
                        PrivateModelCall.day == day,
                        tenant_scope_clause,
                    )
                )
                if ws_spent + reserved > ws_daily_limit:
                    raise BudgetPolicyError(
                        "DAILY_BUDGET_EXHAUSTED",
                        retry_after=retry_after,
                        context={**model_ctx, "daily_budget_cny": str(cfg["daily_limit_cny"])},
                    )
            db.add(
                PrivateModelCall(
                    id=call_id,
                    workspace_id=scope.workspace_id,
                    account_id=eff_account_id,
                    operation=scope.operation,
                    day=day,
                    provider=cfg["provider"],
                    endpoint=endpoint,
                    model=cfg["model"],
                    input_price_nano_per_million=input_price,
                    output_price_nano_per_million=output_price,
                    daily_limit_nano_cny=daily_limit,
                    input_ceiling=input_ceiling,
                    max_tokens=max_tokens,
                    reserved_nano_cny=reserved,
                    charged_nano_cny=reserved,
                    state="RESERVED",
                    billing_mode="metered",
                )
            )
    except SQLAlchemyError:
        raise BudgetPolicyError("BILLING_UNAVAILABLE", status=503, context=model_ctx) from None
    return call_id


async def settle(
    call_id: str,
    usage,
    *,
    has_output: bool = True,
    rejected_before_execution: bool = False,
) -> Charge:
    """The first settlement wins. Ambiguous missing/invalid usage retains the reserve;
    explicit pre-execution schema parameter rejection settles at zero actual tokens."""
    overrun_event: dict[str, Any] | None = None
    try:
        async with SessionLocal.begin() as db:
            call = await db.get(PrivateModelCall, call_id)
            if call is not None:
                await _lock(db)
                call = await db.get(PrivateModelCall, call_id, with_for_update=True, populate_existing=True)
            if call is None:
                raise BudgetPolicyError("BILLING_CALL_MISSING", status=503, phase="settlement", call_id=call_id)
            mode = getattr(call, "billing_mode", "metered") or "metered"
            savings_nano = 0
            if call.state == "RESERVED":
                tokens = usage_tokens(usage, has_output=has_output)
                if mode == "token_only":
                    if tokens is not None:
                        call.prompt_tokens, call.completion_tokens = tokens
                        call.state = "SETTLED"
                    elif rejected_before_execution and not has_output and usage is None:
                        call.prompt_tokens, call.completion_tokens = 0, 0
                        call.state = "SETTLED"
                    else:
                        call.state = "UNKNOWN"
                    call.actual_nano_cny = None
                    call.charged_nano_cny = 0
                elif tokens is not None:
                    call.prompt_tokens, call.completion_tokens = tokens
                    cached_tok = usage.get("cached_tokens", 0) if isinstance(usage, dict) else 0
                    created_tok = usage.get("cache_creation_tokens", 0) if isinstance(usage, dict) else 0
                    if type(cached_tok) is not int or cached_tok < 0:
                        cached_tok = 0
                    if type(created_tok) is not int or created_tok < 0:
                        created_tok = 0
                    actual_cost, savings_nano = cost_with_cache(
                        *tokens,
                        call.input_price_nano_per_million,
                        call.output_price_nano_per_million,
                        cached_tokens=cached_tok,
                        cache_creation_tokens=created_tok,
                        provider=call.provider,
                        model=call.model,
                    )
                    call.actual_nano_cny = actual_cost
                    call.charged_nano_cny = actual_cost
                    call.state = "SETTLED"
                    if call.actual_nano_cny > call.reserved_nano_cny:
                        ratio = (
                            round(call.actual_nano_cny / call.reserved_nano_cny, 3)
                            if call.reserved_nano_cny > 0
                            else None
                        )
                        overrun_event = {
                            "workspace_id": call.workspace_id,
                            "call_id": call.id,
                            "operation": call.operation,
                            "provider": call.provider,
                            "base_url": call.endpoint,
                            "model": call.model,
                            "input_ceiling": call.input_ceiling,
                            "max_tokens": call.max_tokens,
                            "prompt_tokens": tokens[0],
                            "completion_tokens": tokens[1],
                            "reserved_nano_cny": call.reserved_nano_cny,
                            "actual_nano_cny": call.actual_nano_cny,
                            "overrun_ratio": ratio,
                        }
                elif rejected_before_execution and not has_output and usage is None:
                    call.prompt_tokens, call.completion_tokens = 0, 0
                    call.actual_nano_cny = 0
                    call.charged_nano_cny = 0
                    call.state = "SETTLED"
                else:
                    call.state = "UNKNOWN"
                call.settled_at = now()
            result_charge = Charge(
                call.id,
                call.state,
                call.actual_nano_cny,
                call.charged_nano_cny,
                billing_mode=mode,
                cache_savings_nano_cny=savings_nano,
            )
    except SQLAlchemyError:
        # The committed reservation survives even if settlement is unavailable.
        raise BudgetPolicyError("BILLING_UNAVAILABLE", status=503, phase="settlement", call_id=call_id) from None

    if overrun_event is not None:
        try:
            from app.observability import current_correlation_id
            from app.services.diagnostics import record_diagnostic

            await record_diagnostic(
                category="billing_overrun",
                outcome="overrun",
                severity="warning",
                correlation_id=current_correlation_id(),
                workspace_id=overrun_event["workspace_id"],
                source_task_id=overrun_event["call_id"],
                error_code="BILLING_OVERRUN",
                provider=overrun_event["provider"],
                model=overrun_event["model"],
                base_url=overrun_event["base_url"],
                summary={
                    "operation": overrun_event["operation"],
                    "reserved_nano_cny": overrun_event["reserved_nano_cny"],
                    "actual_nano_cny": overrun_event["actual_nano_cny"],
                    "overrun_ratio": overrun_event["overrun_ratio"],
                    "prompt_tokens": overrun_event["prompt_tokens"],
                    "completion_tokens": overrun_event["completion_tokens"],
                    "input_ceiling": overrun_event["input_ceiling"],
                    "max_tokens": overrun_event["max_tokens"],
                },
                repro_payload={"billing_overrun": overrun_event},
            )
        except Exception:
            pass
    return result_charge
