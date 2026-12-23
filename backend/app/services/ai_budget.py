"""One row per inference reservation. No customer data or conversation keys."""
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import sqlalchemy as sa

# Separate operational metadata from the nine shipment-domain tables.
ledger = sa.MetaData()
usage = sa.Table(
    "ai_usage", ledger,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("day", sa.Date, nullable=False),
    sa.Column("model", sa.String(64), nullable=False),
    sa.Column("reason", sa.String(24), nullable=False),
    sa.Column("status", sa.String(24), nullable=False),
    sa.Column("input_tokens", sa.Integer),
    sa.Column("output_tokens", sa.Integer),
    sa.Column("latency_ms", sa.Integer),
    sa.Column("usd", sa.Numeric(16, 12), nullable=False),
    sa.Column("inr", sa.Numeric(20, 12), nullable=False),
)

# The adapter bounds instructions, schema and input together to 4096 UTF-8
# bytes. Reserve twice that many tokens to also cover protocol framing.
INPUT_LIMIT = 8192


class Budget:
    def __init__(self, sessions, settings):
        self.sessions = sessions
        self.settings = settings
        self.ceiling = self.price(INPUT_LIMIT, settings.openai_max_output_tokens)

    def price(self, inputs, outputs):
        return (inputs * self.settings.openai_input_usd_per_million +
                outputs * self.settings.openai_output_usd_per_million) / Decimal(1_000_000)

    def reserve(self, reason):
        with self.sessions.begin() as db:
            if db.get_bind().dialect.name == "postgresql":
                # Serialize the short budget check across every worker and tenant.
                db.execute(sa.text("SELECT pg_advisory_xact_lock(61820417)"))
            else:
                # Acquire SQLite's writer lock before reading totals in offline tests.
                db.execute(usage.update().where(sa.false()).values(usd=0))
            day = datetime.now(UTC).date()
            total, daily = db.execute(sa.select(
                sa.func.sum(usage.c.usd),
                sa.func.sum(usage.c.usd).filter(usage.c.day == day))).one()
            blocked = ((total or 0) + self.ceiling > self.settings.openai_max_total_cost_usd
                       or (daily or 0) + self.ceiling > self.settings.openai_max_daily_cost_usd)
            amount = Decimal(0) if blocked else self.ceiling
            key = uuid4()
            db.execute(usage.insert().values(
                id=key, day=day, model=self.settings.openai_model, reason=reason,
                status="budget_denied" if blocked else "reserved",
                usd=amount, inr=amount * self.settings.openai_inr_per_usd))
            return None if blocked else key

    def finish(self, key, status, latency, counts):
        values = dict(status=status, latency_ms=latency)
        # Missing usage, timeouts and crashes retain the full reservation.
        if counts is not None:
            inputs, outputs = counts
            amount = self.price(inputs, outputs)
            values.update(input_tokens=inputs, output_tokens=outputs,
                          usd=amount, inr=amount * self.settings.openai_inr_per_usd)
        with self.sessions.begin() as db:
            db.execute(usage.update().where(usage.c.id == key, usage.c.status == "reserved")
                       .values(**values))
