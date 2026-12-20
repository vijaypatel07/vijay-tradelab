"""Offline tests for institution providers, parsers and missing-data statuses."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import pytest

from context.institutions import (
    InstitutionsService,
    parse_deal_records,
    parse_delivery_points,
    parse_fii_dii_flows,
    parse_fno_snapshot,
    parse_shareholding_quarters,
)
from context.models import DealRecord, DeliveryPoint, FnoSnapshot, FlowSnapshot, ShareholdingQuarter
from signals.config import load_config

AS_OF = date(2026, 12, 18)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


class _Shareholding:
    def __init__(self, data=None, error=None):
        self.data = data or []
        self.error = error
        self.calls = []

    def fetch(self, symbol, exchange):
        self.calls.append((symbol, exchange))
        if self.error:
            raise self.error
        return list(self.data)


class _Delivery:
    def __init__(self, data=None, error=None):
        self.data = data or []
        self.error = error
        self.calls = []

    def fetch(self, symbol, exchange, avg_days):
        self.calls.append((symbol, exchange, avg_days))
        if self.error:
            raise self.error
        return list(self.data)


class _Deals:
    def __init__(self, data=None, error=None):
        self.data = data or []
        self.error = error
        self.calls = []

    def fetch(self, symbol, exchange, lookback_days):
        self.calls.append((symbol, exchange, lookback_days))
        if self.error:
            raise self.error
        return list(self.data)


class _Fno:
    def __init__(self, data=None, error=None):
        self.data = data
        self.error = error
        self.calls = 0

    def fetch(self, symbol, exchange):
        self.calls += 1
        if self.error:
            raise self.error
        return self.data


class _Flows:
    def __init__(self, data=None, error=None):
        self.data = data
        self.error = error
        self.calls = 0

    def fetch(self):
        self.calls += 1
        if self.error:
            raise self.error
        return self.data


def _quarters():
    return [
        ShareholdingQuarter(
            quarter_end=date(2026, 3, 31),
            as_of=date(2026, 4, 20),
            fii_pct=18.0,
            dii_pct=15.0,
            mf_pct=10.0,
            promoter_pct=45.0,
            promoter_pledged_pct=1.2,
            source="NSE_SHAREHOLDING",
        ),
        ShareholdingQuarter(
            quarter_end=date(2026, 6, 30),
            as_of=date(2026, 7, 22),
            fii_pct=17.5,
            dii_pct=14.5,
            mf_pct=10.5,
            promoter_pct=45.0,
            source="NSE_SHAREHOLDING",
        ),
        ShareholdingQuarter(
            quarter_end=date(2026, 9, 30),
            as_of=date(2026, 10, 21),
            fii_pct=17.0,
            dii_pct=14.0,
            mf_pct=10.0,
            promoter_pct=45.0,
            source="NSE_SHAREHOLDING",
        ),
    ]


def test_parse_shareholding_quarters_handles_missing_and_dedupes() -> None:
    payload = {
        "data": [
            {
                "quarterEnd": "2026-09-30",
                "filedDate": "2026-10-21",
                "fiiHolding": "17.0",
                "diiHolding": 14.0,
                "mutualFunds": "10.0",
                "promoterHolding": 45.0,
                "promoterPledge": 0.5,
            },
            {
                "quarter": "2026-06-30",
                "fii": 18.0,
                "dii": 15.0,
                # mf missing -> institutional_total None
                "promoter": 45.0,
            },
            # duplicate quarter: latest record wins
            {"quarter": "2026-06-30", "fii": 18.5, "dii": 15.5, "mf": 10.5},
            {"quarter": "bad-date", "fii": 1.0},
        ]
    }
    parsed = parse_shareholding_quarters(payload)
    assert [q.quarter_end for q in parsed] == [date(2026, 6, 30), date(2026, 9, 30)]
    assert parsed[0].fii_pct == 18.5
    assert parsed[0].mf_pct == 10.5
    assert parsed[0].institutional_total() == 44.5
    assert parsed[1].as_of == date(2026, 10, 21)
    assert parsed[1].promoter_pledged_pct == 0.5
    partial = parse_shareholding_quarters(
        {"data": [{"quarterEnd": "2026-09-30", "fii": 10.0, "dii": 10.0}]}
    )
    assert partial[0].institutional_total() is None


def test_parse_delivery_deals_fno_and_flows() -> None:
    delivery = parse_delivery_points(
        {
            "data": [
                {"date": "2026-12-18", "deliveryPct": "55.5"},
                {"trade_date": "2026-12-17", "DELIV_PER": 40.0},
                {"date": "2026-12-18", "deliveryPct": 56.0},  # latest wins
                {"date": "bad"},
            ]
        }
    )
    assert [d.date for d in delivery] == [date(2026, 12, 17), date(2026, 12, 18)]
    assert delivery[-1].pct == 56.0

    deals = parse_deal_records(
        {
            "data": [
                {"symbol": "TEST", "date": "2026-12-17", "dealType": "BLOCK", "buySell": "BUY", "qty": 1000, "price": 10.5, "client": "Fund"},
                {"symbol": "OTHER", "date": "2026-12-17", "dealType": "BULK"},
                {"symbol": "TEST", "date": "2026-12-18", "dealType": "BULK", "buySell": "SELL"},
            ]
        },
        symbol="TEST",
    )
    assert len(deals) == 2
    assert deals[0].date == date(2026, 12, 18)
    assert deals[0].deal_type == "BULK"
    assert deals[1].deal_type == "BLOCK"
    assert deals[1].side == "BUY"

    fno = parse_fno_snapshot(
        {
            "records": {
                "expiryDates": ["2026-12-24"],
                "underlyingValue": 110.0,
                "underlyingPrevClose": 100.0,
                "data": [
                    {"CE": {"openInterest": 4000}, "PE": {"openInterest": 6000}},
                    {"CE": {"oi": 1000}, "PE": {"oi": 2000}},
                ],
            }
        }
    )
    assert fno is not None
    assert fno.as_of == date(2026, 12, 24)
    assert fno.pcr == 1.6
    assert fno.price_change_pct == 10.0
    assert parse_fno_snapshot({"records": {"data": []}}) is None

    flows = parse_fii_dii_flows(
        {
            "data": [
                {"date": "2026-12-17", "category": "FII", "buy": 100, "sell": 60},
                {"date": "2026-12-17", "category": "DII", "net": 30},
                {"date": "2026-12-18", "category": "FPI", "net": -25.5},
                {"date": "2026-12-18", "category": "DOMESTIC", "net": 12.5},
            ]
        }
    )
    assert flows is not None
    assert flows.as_of == date(2026, 12, 18)
    assert flows.fii_net == -25.5
    assert flows.dii_net == 12.5
    assert parse_fii_dii_flows({"data": []}) is None


def test_institutions_service_partial_quarters_and_2q_decline_data(cfg) -> None:
    quarters = _quarters() + [
        ShareholdingQuarter(
            quarter_end=date(2026, 12, 31),
            as_of=date(2026, 12, 1),
            fii_pct=16.0,
            dii_pct=13.0,
            mf_pct=9.0,
            promoter_pct=45.0,
        )
    ]
    avg_days = cfg.context.institutions.delivery_avg_days
    base = date(2026, 1, 1)
    delivery = [
        DeliveryPoint(date=base + timedelta(days=i), pct=40.0 + i)
        for i in range(avg_days + 10)
    ]
    deals = [
        DealRecord(date=AS_OF - timedelta(days=2), side="BUY"),
        DealRecord(date=AS_OF - timedelta(days=30), side="SELL"),
    ]
    service = InstitutionsService(
        cfg,
        shareholding_provider=_Shareholding(quarters),
        delivery_provider=_Delivery(delivery),
        deals_provider=_Deals(deals),
        fno_provider=_Fno(FnoSnapshot(as_of=AS_OF, pcr=1.2)),
        flows_provider=_Flows(FlowSnapshot(as_of=AS_OF, fii_net=10.0, dii_net=20.0)),
    )
    data = service.fetch("TEST", "NSE", as_of=AS_OF)
    assert len(data.shareholding) == cfg.context.institutions.shareholding_quarters
    assert data.shareholding[-1].quarter_end == date(2026, 12, 31)
    assert data.shareholding_lag_days == 17
    assert len(data.delivery) == avg_days + 5
    assert len(data.deals) == 1 and data.deals[0].date == AS_OF - timedelta(days=2)
    assert data.fno is not None and data.fno.pcr == 1.2
    assert data.flows is not None
    assert all(s.status == "OK" for s in data.source_statuses)


def test_institutions_service_provider_failure_is_no_data(cfg) -> None:
    service = InstitutionsService(
        cfg,
        shareholding_provider=_Shareholding(error=RuntimeError("boom")),
        delivery_provider=_Delivery(error=RuntimeError("timeout")),
        deals_provider=_Deals(error=RuntimeError("403")),
        fno_provider=_Fno(error=RuntimeError("down")),
        flows_provider=_Flows(error=RuntimeError("down")),
    )
    data = service.fetch("TEST", "NSE", as_of=AS_OF)
    assert data.shareholding == ()
    assert data.delivery == ()
    assert data.deals == ()
    assert data.fno is None and data.flows is None
    assert len(data.source_statuses) == 5
    for status in data.source_statuses:
        assert status.status == "NO_DATA"
        assert status.detail.startswith("No data")


def test_institutions_service_default_missing_returns_no_data(cfg) -> None:
    service = InstitutionsService(
        cfg,
        shareholding_provider=_Shareholding([]),
        delivery_provider=_Delivery([]),
        deals_provider=_Deals([]),
        fno_provider=_Fno(None),
        flows_provider=_Flows(None),
    )
    data = service.fetch("TEST", "NSE", as_of=AS_OF)
    assert [s.status for s in data.source_statuses] == ["NO_DATA"] * 5
    assert data.shareholding_lag_days is None


def test_institutions_service_disabled_sources_not_called(cfg) -> None:
    disabled_ins = replace(
        cfg.context.institutions,
        shareholding_enabled=False,
        delivery_enabled=False,
        bulk_block_deals_enabled=False,
        fno_enabled=False,
        flows_enabled=False,
    )
    disabled_cfg = replace(
        cfg, context=replace(cfg.context, institutions=disabled_ins)
    )
    sh = _Shareholding(_quarters())
    dl = _Delivery([DeliveryPoint(date=AS_OF, pct=50.0)])
    service = InstitutionsService(
        disabled_cfg,
        shareholding_provider=sh,
        delivery_provider=dl,
        deals_provider=_Deals([]),
        fno_provider=_Fno(None),
        flows_provider=_Flows(None),
    )
    data = service.fetch("TEST", "NSE", as_of=AS_OF)
    assert all(s.status == "DISABLED" for s in data.source_statuses)
    assert sh.calls == [] and dl.calls == []
    assert data.shareholding == () and data.delivery == ()


def test_institutions_service_global_disabled(cfg) -> None:
    disabled_cfg = replace(
        cfg, context=replace(cfg.context, institutions=replace(cfg.context.institutions, enabled=False))
    )
    service = InstitutionsService(disabled_cfg)
    data = service.fetch("TEST", "NSE", as_of=AS_OF)
    assert all(s.status == "DISABLED" for s in data.source_statuses)
    assert len(data.source_statuses) == 5
