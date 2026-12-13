"""Phase 1 editorial contract. Execution and account fields are intentionally absent."""
from datetime import timedelta
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1)]
Price = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Fibonacci(Contract):
    tf: Literal["M15", "H1", "H4", "D1"]
    start: Price
    end: Price
    ratios: list[Annotated[float, Field(gt=0, lt=1)]] = Field(min_length=1)

    def price(self, ratio: float) -> float:
        return self.end + ratio * (self.start - self.end)

    @model_validator(mode="after")
    def validate_leg(self) -> Self:
        if self.start == self.end or len(set(self.ratios)) != len(self.ratios):
            raise ValueError("invalid Fibonacci leg or duplicate ratios")
        return self


class Zone(Contract):
    id: Text
    display_id: Text | None = None
    low: Price
    high: Price
    reason: Text
    fib_ratio: float | None = None
    evidence_ids: list[Text] = Field(min_length=1)

    @model_validator(mode="after")
    def check_bounds(self) -> Self:
        if self.low > self.high:
            raise ValueError("inverted zone")
        return self


class Condition(Contract):
    op: Literal["touch_zone", "close_above", "close_below"]
    tf: Literal["M15", "H1", "H4", "D1"]
    ref: Text


class Scenario(Contract):
    id: Text
    display_id: Text | None = None
    scenario_version: int = Field(default=1, ge=1)
    parent_scenario_id: Text | None = None
    horizon_m15: int | None = Field(default=None, ge=1, le=96)
    zone_id: Text
    thesis: Text
    counterargument: Text
    supporting_evidence: list[Text] = Field(min_length=1)
    counter_evidence: list[Text] = Field(min_length=1)
    activate: Condition
    confirm: Condition
    invalidate: Condition
    objective_ids: list[Text] = Field(min_length=1)
    expires_at_utc: AwareDatetime


class Briefing(Contract):
    replay: bool = False
    schema_version: Literal[1, 2]
    symbol: Literal["XAUUSD"]
    as_of_utc: AwareDatetime
    generated_at_utc: AwareDatetime
    data_status: Literal["ready", "degraded", "blocked"]
    missing: list[Text]
    summary: Text
    change: Text
    wait_for: Text
    reconsider_if: Text
    evidence: dict[Text, Text]
    levels: dict[Text, Price]
    priority_zone_ids: list[Text] = Field(max_length=3)
    fibonacci: Fibonacci | None = None
    zones: list[Zone] = Field(max_length=8)
    scenarios: list[Scenario] = Field(max_length=3)

    @model_validator(mode="after")
    def validate_report(self) -> Self:
        dates = [self.as_of_utc, self.generated_at_utc, *(s.expires_at_utc for s in self.scenarios)]
        if any(t.utcoffset() != timedelta(0) for t in dates) or self.generated_at_utc < self.as_of_utc:
            raise ValueError("invalid UTC timeline")
        if (self.data_status == "ready") == bool(self.missing):
            raise ValueError("missing inputs must agree with status")
        if self.data_status == "blocked" and (self.zones or self.scenarios or self.levels or self.fibonacci):
            raise ValueError("blocked reports cannot suggest prices")
        zones = {z.id for z in self.zones}
        if len(zones) != len(self.zones) or len({s.id for s in self.scenarios}) != len(self.scenarios):
            raise ValueError("duplicate ID")
        if self.schema_version == 2:
            for items in (self.zones, self.scenarios):
                aliases = {item.display_id for item in items}
                if None in aliases or len(aliases) != len(items):
                    raise ValueError("missing or duplicate display ID")
        if len(set(self.priority_zone_ids)) != len(self.priority_zone_ids) or not set(self.priority_zone_ids) <= zones:
            raise ValueError("invalid priority zones")
        for zone in self.zones:
            if zone.fib_ratio is not None:
                fib = self.fibonacci
                if fib is None or zone.fib_ratio not in fib.ratios:
                    raise ValueError("missing Fibonacci anchor or ratio")
                if not zone.low <= fib.price(zone.fib_ratio) <= zone.high:
                    raise ValueError("Fibonacci level outside zone")
            if not set(zone.evidence_ids) <= self.evidence.keys():
                raise ValueError("unknown zone evidence")
        for s in self.scenarios:
            deadline = self.as_of_utc if self.replay else self.generated_at_utc
            if s.zone_id not in zones or s.expires_at_utc <= deadline:
                raise ValueError("invalid scenario zone or expiry")
            if not set(s.supporting_evidence + s.counter_evidence) <= self.evidence.keys():
                raise ValueError("unknown scenario evidence")
            if not set(s.objective_ids) <= self.levels.keys():
                raise ValueError("unknown objective")
            for condition in (s.activate, s.confirm, s.invalidate):
                refs = zones if condition.op == "touch_zone" else self.levels.keys()
                if condition.ref not in refs:
                    raise ValueError("unknown condition reference")
            if s.confirm == s.invalidate:
                raise ValueError("confirmation and invalidation must differ")
        return self
