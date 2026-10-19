from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Sequence, Tuple

from candidate_strategy import CandidateStrategy
from interfaces import (
    CarrierSnapshot,
    DeliveryAttemptResult,
    DispatchContext,
    DispatchReceipt,
    Shipment,
)

from test_candidate_strategy_smoke import (
    FakeCarrierService,
    carrier_snapshot,
    failure_policy,
    rcp_policy,
    scenario_calendar,
)


LIMA = timezone(timedelta(hours=-5))


def make_shipment(
    now: datetime,
    shipment_id: str,
    required_capabilities: Tuple[str, ...] = (),
    retry_eligible_at: datetime | None = None,
) -> Shipment:
    return Shipment(
        shipment_id=shipment_id,
        available_at=now,
        ready_at=now,
        sla_deadline=now + timedelta(hours=24),
        product="STANDARD",
        zone="URBANA",
        delivery_cluster_id="TEST-CLUSTER",
        is_metal=False,
        state="READY",
        attempt_number=(
            2 if retry_eligible_at is not None else 1
        ),
        required_capabilities=required_capabilities,
        retry_eligible_at=retry_eligible_at,
    )


def make_context(
    now: datetime,
    carriers: Tuple[CarrierSnapshot, ...],
) -> DispatchContext:
    return DispatchContext(
        now=now,
        reference_budget_cents=100_000,
        spent_cents=0,
        contingency_threshold_cents=110_000,
        carriers=carriers,
        calendar=scenario_calendar(),
        failure_policy=failure_policy(),
        rcp_policy=rcp_policy(),
    )


class RejectingCarrierService(FakeCarrierService):
    """Simula un rechazo de despacho sin aceptar el lote."""

    def dispatch_batch(
        self,
        carrier_id: str,
        shipment_ids: Sequence[str],
    ) -> DispatchReceipt:
        ids = tuple(shipment_ids)
        self.dispatched.append((carrier_id, ids))

        return DispatchReceipt(
            accepted=False,
            carrier_id=carrier_id,
            shipment_ids=ids,
            dispatched_at=self.now,
            charged_cost_cents=0,
            rejection_reason="TEST_REJECTION",
        )


class CandidateStrategyContractTest(unittest.TestCase):

    def test_incompatible_shipment_remains_pending(self) -> None:
        now = datetime(2026, 1, 5, 8, 0, tzinfo=LIMA)
        service = FakeCarrierService(now)
        strategy = CandidateStrategy(service)

        shipment = make_shipment(
            now,
            "SHIP-HARD",
            required_capabilities=("HARD_ACCESS",),
        )

        strategy.on_shipments_available(now, (shipment,))
        strategy.on_dispatch_tick(
            make_context(now, service.snapshot())
        )

        self.assertEqual(service.dispatched, [])
        self.assertEqual(
            [s.shipment_id for s in strategy.pending],
            ["SHIP-HARD"],
        )

    def test_mixed_capabilities_use_compatible_carriers(self) -> None:
        now = datetime(2026, 1, 5, 8, 0, tzinfo=LIMA)
        service = FakeCarrierService(now)

        regular = carrier_snapshot(now)
        hard_access = replace(
            regular,
            carrier_id="HARD_ACCESS_CARRIER",
            capabilities=("HARD_ACCESS",),
            base_fee_cents=2000,
        )
        service.carriers = (regular, hard_access)

        strategy = CandidateStrategy(service)

        normal = make_shipment(now, "SHIP-NORMAL")
        restricted = make_shipment(
            now,
            "SHIP-ACCESS",
            required_capabilities=("HARD_ACCESS",),
        )

        strategy.on_shipments_available(
            now, (normal, restricted)
        )
        strategy.on_dispatch_tick(
            make_context(now, service.snapshot())
        )

        dispatched_by_carrier = dict(service.dispatched)

        self.assertEqual(
            dispatched_by_carrier["PUBLIC_TEST_CARRIER"],
            ("SHIP-NORMAL",),
        )
        self.assertEqual(
            dispatched_by_carrier["HARD_ACCESS_CARRIER"],
            ("SHIP-ACCESS",),
        )
        self.assertFalse(strategy.pending)

    def test_retry_is_not_dispatched_before_eligible_time(self) -> None:
        now = datetime(2026, 1, 5, 8, 0, tzinfo=LIMA)
        retry_at = now + timedelta(hours=24)

        service = FakeCarrierService(now)
        strategy = CandidateStrategy(service)
        shipment = make_shipment(
            now,
            "SHIP-RETRY",
            retry_eligible_at=retry_at,
        )

        strategy.on_shipments_available(now, (shipment,))
        strategy.on_dispatch_tick(
            make_context(now, service.snapshot())
        )

        self.assertEqual(service.dispatched, [])
        self.assertEqual(
            [s.shipment_id for s in strategy.pending],
            ["SHIP-RETRY"],
        )

        service.now = retry_at
        strategy.on_dispatch_tick(
            make_context(retry_at, service.snapshot())
        )

        self.assertEqual(len(service.dispatched), 1)
        self.assertEqual(
            service.dispatched[0][1],
            ("SHIP-RETRY",),
        )
        self.assertFalse(strategy.pending)

    def test_rejected_dispatch_keeps_shipment_pending(self) -> None:
        now = datetime(2026, 1, 5, 8, 0, tzinfo=LIMA)
        service = RejectingCarrierService(now)
        strategy = CandidateStrategy(service)
        shipment = make_shipment(now, "SHIP-REJECTED")

        strategy.on_shipments_available(now, (shipment,))
        strategy.on_dispatch_tick(
            make_context(now, service.snapshot())
        )

        self.assertEqual(len(service.dispatched), 1)
        self.assertEqual(
            [s.shipment_id for s in strategy.pending],
            ["SHIP-REJECTED"],
        )

    def test_only_nonterminal_failure_is_requeued(self) -> None:
        now = datetime(2026, 1, 5, 8, 0, tzinfo=LIMA)
        service = FakeCarrierService(now)
        strategy = CandidateStrategy(service)

        retryable = make_shipment(now, "SHIP-RETRYABLE")

        strategy.on_delivery_failed(
            DeliveryAttemptResult(
                shipment=retryable,
                carrier_id="PUBLIC_TEST_CARRIER",
                batch_id="BATCH-1",
                attempt_number=1,
                occurred_at=now,
                terminal=False,
                failure_reason="CUSTOMER_ABSENT",
            )
        )

        self.assertEqual(
            [s.shipment_id for s in strategy.pending],
            ["SHIP-RETRYABLE"],
        )

        strategy.pending.clear()
        terminal = make_shipment(now, "SHIP-TERMINAL")

        strategy.on_delivery_failed(
            DeliveryAttemptResult(
                shipment=terminal,
                carrier_id="PUBLIC_TEST_CARRIER",
                batch_id="BATCH-2",
                attempt_number=3,
                occurred_at=now,
                terminal=True,
                failure_reason="CUSTOMER_ABSENT",
            )
        )

        self.assertFalse(strategy.pending)


if __name__ == "__main__":
    unittest.main()