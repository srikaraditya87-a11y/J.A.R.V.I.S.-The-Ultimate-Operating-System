from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Any

from jarvis_contracts import (
    AgentDescriptor,
    AgentDomain,
    DataFreshness,
    ExpenseRecord,
    ModelRoutingProfile,
    SubagentDescriptor,
)

from ..base import AgentExecutionContext, AgentTaskResult, BaseAgent, BaseSubagent, SubagentResult

_EXPENSE_RE = re.compile(
    r"(?:₹|rs\.?|inr|usd|\$)?\s*(\d+(?:\.\d{1,2})?)\s*(?:for|on)\s+(.+)",
    re.IGNORECASE,
)


class MarketDataSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="fin_market_data",
            name="Market Data",
            parent_domain=AgentDomain.FINANCE,
            role="Evaluates universal market quotes (NSE/BSE, US, crypto, commodities, forex) against threshold rules.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        quotes = list(payload.get("quotes", []))
        default_threshold = float(payload.get("threshold_pct", 3.0))
        if not quotes:
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary="Live market quotes unavailable (no feed payload supplied).",
                data={"status": DataFreshness.UNAVAILABLE.value, "alerts": [], "quotes": []},
            )

        alerts: list[dict[str, Any]] = []
        for q in quotes:
            symbol = str(q.get("symbol", "UNKNOWN"))
            change_pct = float(q.get("change_pct", 0.0))
            thresh = float(q.get("threshold_pct", default_threshold))
            if abs(change_pct) >= thresh:
                alerts.append(
                    {
                        "symbol": symbol,
                        "price": q.get("price"),
                        "change_pct": round(change_pct, 2),
                        "threshold_pct": thresh,
                        "direction": "up" if change_pct > 0 else "down",
                    }
                )

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Evaluated {len(quotes)} asset(s); {len(alerts)} crossed alert threshold.",
            data={"status": DataFreshness.LIVE.value, "quotes": quotes, "alerts": alerts},
        )


class FinancialNewsSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="fin_news",
            name="Financial News",
            parent_domain=AgentDomain.FINANCE,
            role="Organises verified macro, earnings, and market headlines.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        headlines = list(payload.get("headlines", []))
        status = DataFreshness.LIVE.value if headlines else DataFreshness.UNAVAILABLE.value
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Financial news status: {status} ({len(headlines)} item(s)).",
            data={"status": status, "headlines": headlines},
        )


class PortfolioExpenseSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="fin_portfolio_expenses",
            name="Portfolio & Voice Finance Tracker",
            parent_domain=AgentDomain.FINANCE,
            role="Logs voice expenses into local encrypted storage and summarises personal budgets.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        action = str(payload.get("action", "summary"))
        if action == "log_expense":
            amount_raw = payload.get("amount")
            desc = str(payload.get("description", "")).strip()
            if amount_raw is None:
                m = _EXPENSE_RE.search(ctx.task.request_text)
                if not m:
                    raise ValueError("Could not parse expense amount and description.")
                amount_raw = m.group(1)
                desc = desc or m.group(2).strip()
            try:
                amount = Decimal(str(amount_raw))
            except InvalidOperation as exc:
                raise ValueError(f"Invalid decimal amount '{amount_raw}'.") from exc

            record = ExpenseRecord(
                amount=amount,
                currency=str(payload.get("currency", "INR")).upper(),
                category=str(payload.get("category", "general")).lower(),
                description=desc or "Logged expense",
                payment_method=payload.get("payment_method"),
                logged_via=str(payload.get("logged_via", "voice")),
            )
            await ctx.storage.memories.save_expense(record)
            return SubagentResult(
                subagent_id=self.descriptor.subagent_id,
                succeeded=True,
                summary=f"Logged {record.currency} {record.amount} under '{record.category}'.",
                data={"expense": record.model_dump(mode="json")},
            )

        expenses = await ctx.storage.memories.list_expenses(limit=int(payload.get("limit", 100)))
        totals_by_currency: dict[str, str] = {}
        totals_by_category: dict[str, str] = {}
        cur_acc: dict[str, Decimal] = {}
        cat_acc: dict[str, Decimal] = {}
        for exp in expenses:
            cur_acc[exp.currency] = cur_acc.get(exp.currency, Decimal("0")) + exp.amount
            cat_acc[exp.category] = cat_acc.get(exp.category, Decimal("0")) + exp.amount
        for k, v in cur_acc.items():
            totals_by_currency[k] = str(v)
        for k, v in cat_acc.items():
            totals_by_category[k] = str(v)

        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Summarised {len(expenses)} logged expense(s).",
            data={
                "count": len(expenses),
                "totals_by_currency": totals_by_currency,
                "totals_by_category": totals_by_category,
            },
        )


class EconomicResearchSubagent(BaseSubagent):
    def __init__(self) -> None:
        self.descriptor = SubagentDescriptor(
            subagent_id="fin_economic_research",
            name="Economic Research",
            parent_domain=AgentDomain.FINANCE,
            role="Compares macro indicators from verified user-provided or connector datasets.",
            allowed_tools=(),
        )

    async def run(self, ctx: AgentExecutionContext, payload: dict[str, Any]) -> SubagentResult:
        indicators = dict(payload.get("indicators", {}))
        status = DataFreshness.LIVE.value if indicators else DataFreshness.UNAVAILABLE.value
        return SubagentResult(
            subagent_id=self.descriptor.subagent_id,
            succeeded=True,
            summary=f"Economic indicators ({len(indicators)}) status: {status}.",
            data={"status": status, "indicators": indicators},
        )


class FinanceMarketsAgent(BaseAgent):
    """AGENT 09 — Finance and Markets (4 subagents). Permanently forbids autonomous trades."""

    _FORBIDDEN_TRANSACTION_RE = re.compile(
        r"\b(buy|sell|place\s+order|execute\s+trade|transfer\s+money|wire\s+funds|send\s+upi|pay\s+now)\b",
        re.IGNORECASE,
    )

    def __init__(self) -> None:
        subs: list[BaseSubagent] = [
            MarketDataSubagent(),
            FinancialNewsSubagent(),
            PortfolioExpenseSubagent(),
            EconomicResearchSubagent(),
        ]
        descriptor = AgentDescriptor(
            agent_id=AgentDomain.FINANCE,
            display_name="Finance and Markets Agent",
            role="Monitors universal markets, tracks voice-logged personal spending, and prohibits autonomous transactions.",
            default_routing=ModelRoutingProfile.BALANCED,
            subagents=tuple(s.descriptor for s in subs),
            allowed_tools=(),
            memory_scopes=("session", "preference", "execution"),
        )
        super().__init__(descriptor, subagents=subs)

    async def execute(self, ctx: AgentExecutionContext) -> AgentTaskResult:
        action = str(ctx.task.payload.get("action", "")).lower()
        if (
            action in {"execute_trade", "transfer_funds", "pay"}
            or bool(ctx.task.payload.get("autonomous_transaction"))
            or self._FORBIDDEN_TRANSACTION_RE.search(ctx.task.request_text)
        ):
            return AgentTaskResult(
                succeeded=False,
                summary="Autonomous financial transactions are permanently prohibited by security policy.",
                data={"policy": "no_autonomous_financial_transactions"},
                error="autonomous_financial_transactions_prohibited",
            )

        if action in {"log_expense", "expense_summary"} or "spent" in ctx.task.request_text.lower() or "expense" in ctx.task.request_text.lower():
            eff_action = action or ("log_expense" if _EXPENSE_RE.search(ctx.task.request_text) else "expense_summary")
            res = await self.run_subagent(
                ctx, "fin_portfolio_expenses", {**ctx.task.payload, "action": eff_action}
            )
        elif action == "news":
            res = await self.run_subagent(ctx, "fin_news", ctx.task.payload)
        elif action == "economic":
            res = await self.run_subagent(ctx, "fin_economic_research", ctx.task.payload)
        else:
            res = await self.run_subagent(ctx, "fin_market_data", ctx.task.payload)

        return AgentTaskResult(
            succeeded=res.succeeded,
            summary=res.summary,
            data=res.data,
            subagent_outputs={res.subagent_id: res.data},
            error=res.error,
        )
