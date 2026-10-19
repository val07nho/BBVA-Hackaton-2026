"""Estrategia inicial funcional de LOG-8092.

Este es el único fichero que el evaluador sustituye por la entrega del candidato.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
from typing import Deque, Dict, Optional, Tuple

from interfaces import (
    BaseDispatcherStrategy,
    CarrierService,
    CarrierSnapshot,
    DeliveryAttemptResult,
    DispatchContext,
    FleetUpgradeDecision,
    MonthlyPlanningContext,
    Shipment,
)


class CandidateStrategy(BaseDispatcherStrategy):
    """Despacho round-robin de una tarjeta por lote."""

    def __init__(self, carrier_service: CarrierService) -> None:
        super().__init__(carrier_service)
        self.pending: Deque[Shipment] = deque()
        # Nota de mantenimiento: el cierre utiliza este histórico para el informe.
        self.all_historical_records = []
        self.last_carrier_by_shipment: Dict[str, str] = {}
        self.defer_until: Dict[str, datetime] = {}
        self.carriers: Tuple[CarrierSnapshot, ...] = ()
        self.round_robin_index = 0

    def on_shipments_available(
        self, now: datetime, shipments: Tuple[Shipment, ...]
    ) -> None:
        del now
        for shipment in shipments:
            self.pending.append(shipment)
            self.all_historical_records.append(shipment)

    
    def on_dispatch_tick(self, context: DispatchContext) -> None:
        self.carriers = context.carriers

        # Cada unidad disponible puede atender un lote durante este tick.
        remaining_units = {
            carrier.carrier_id: carrier.available_units
            for carrier in self.carriers
        }

        # Agrupar solo envíos elegibles, conservando el orden de llegada.
        groups = {}
        not_ready = []

        while self.pending:
            shipment = self.pending.popleft()

            if shipment.ready_at > context.now:
                not_ready.append(shipment)
                continue

            if (
                shipment.retry_eligible_at is not None
                and shipment.retry_eligible_at > context.now
            ):
                not_ready.append(shipment)
                continue

            key = (
                shipment.delivery_cluster_id,
                shipment.zone,
                shipment.attempt_number,
            )
            groups.setdefault(key, []).append(shipment)

        # Procesar cada grupo sin mezclar destinos, zonas ni intentos.
        for shipments in groups.values():
            while shipments:
                selection = self._select_carrier_for_batch(
                    shipments, remaining_units, context
                )

                if selection is None:
                    not_ready.extend(shipments)
                    break

                carrier, batch = selection

                shipment_ids = tuple(
                    shipment.shipment_id for shipment in batch
                )

                receipt = self.carrier_service.dispatch_batch(
                    carrier.carrier_id, shipment_ids
                )

                if not receipt.accepted:
                    # Conservar todos los envíos si el despacho es rechazado.
                    not_ready.extend(shipments)
                    break

                remaining_units[carrier.carrier_id] -= 1

                for shipment in batch:
                    self.last_carrier_by_shipment[
                        shipment.shipment_id
                    ] = carrier.carrier_id
                    self.defer_until.pop(shipment.shipment_id, None)

                dispatched_ids = {s.shipment_id for s in batch}
                shipments[:] = [
                    s for s in shipments
                    if s.shipment_id not in dispatched_ids
                ]


        self.pending.extend(not_ready)


    def on_delivery_succeeded(self, result: DeliveryAttemptResult) -> None:
        self.last_carrier_by_shipment.pop(result.shipment.shipment_id, None)
        self.defer_until.pop(result.shipment.shipment_id, None)

    def on_delivery_failed(self, result: DeliveryAttemptResult) -> None:
        shipment_id = result.shipment.shipment_id

        self.last_carrier_by_shipment.pop(shipment_id, None)
        self.defer_until.pop(shipment_id, None)

        if result.terminal:
            return

        self.pending.append(result.shipment)

    def on_monthly_planning(
        self, context: MonthlyPlanningContext
    ) -> Tuple[FleetUpgradeDecision, ...]:
        self.carriers = context.carriers
        return ()

    
    def _select_carrier_for_batch(
        self,
        shipments: list[Shipment],
        remaining_units: Dict[str, int],
        context: DispatchContext,
    ) -> Optional[Tuple[CarrierSnapshot, list[Shipment]]]:
        if not shipments:
            return None

        candidates = []

        for carrier in self.carriers:
            if remaining_units.get(carrier.carrier_id, 0) <= 0:
                continue
            if not carrier.operates_now:
                continue
            if shipments[0].zone not in carrier.allowed_zones:
                continue
            if carrier.batch_capacity <= 0:
                continue

            compatible = [
                shipment
                for shipment in shipments
                if set(shipment.required_capabilities).issubset(
                    set(carrier.capabilities)
                )
            ]

            if not compatible:
                continue

            batch = compatible[:carrier.batch_capacity]

            # Priorizar primero los envíos con SLA más próximo.
            compatible.sort(
                key=lambda shipment: (
                    shipment.sla_deadline,
                    shipment.available_at,
                    shipment.shipment_id,
                )
            )

            batch = compatible[:carrier.batch_capacity]

            estimated_cost = self._estimated_batch_cost_cents(
                carrier, batch, context
            )
            cost_per_shipment = estimated_cost / len(batch)

            failure_bps = min(
                10000, max(0, carrier.operational_failure_bps)
            )
            success_probability = max(
                0.05, (10000 - failure_bps) / 10000
            )

            estimated_trip = self._estimated_trip_minutes(
                carrier, batch[0].zone, context
            )

            contains_vip = any(
                shipment.product == "VIP_BLACK"
                for shipment in batch
            )

            if contains_vip:
                # Para lotes con VIP_BLACK, priorizar fiabilidad,
                # luego tiempo estimado y finalmente coste.
                rank = (
                    0,
                    failure_bps,
                    estimated_trip,
                    cost_per_shipment,
                    carrier.carrier_id,
                )
            else:
                # Para los demás lotes, conservar la orientación al coste.
                rank = (
                    1,
                    cost_per_shipment / success_probability,
                    estimated_trip,
                    cost_per_shipment,
                    carrier.carrier_id,
                )

            candidates.append((rank, carrier, batch))

        if not candidates:
            return None

        best = min(candidates, key=lambda item: item[0])
        return best[1], best[2]
    def _estimated_trip_minutes(
        self,
        carrier: CarrierSnapshot,
        zone: str,
        context: DispatchContext,
    ) -> int:
        distance_km = 150

        if context.decision_policy is not None:
            for distance in context.decision_policy.distances:
                if distance.zone == zone:
                    distance_km = distance.distance_km
                    break

        denominator = max(
            1, carrier.speed_kmh * carrier.speed_multiplier_bps
        )

        travel_minutes = (
            distance_km * 60 * 10000 + denominator - 1
        ) // denominator

        return max(0, carrier.pickup_minutes) + travel_minutes

    def _estimated_batch_cost_cents(
        self,
        carrier: CarrierSnapshot,
        batch: list[Shipment],
        context: DispatchContext,
    ) -> int:
        if not batch:
            return 0

        zone = batch[0].zone
        surcharge = next(
            (
                price.surcharge_cents
                for price in carrier.zone_prices
                if price.zone == zone
            ),
            0,
        )

        linehaul = carrier.base_fee_cents + surcharge

        policy = (
            context.decision_policy.pricing
            if context.decision_policy is not None
            else None
        )

        attempt_bps = 10000
        additional_card_cents = 120
        metal_security_cents = 450

        if policy is not None:
            additional_card_cents = policy.additional_card_cents
            metal_security_cents = policy.metal_security_cents

            multipliers = policy.attempt_multipliers_bps
            if multipliers:
                attempt_index = min(
                    max(0, batch[0].attempt_number - 1),
                    len(multipliers) - 1,
                )
                attempt_bps = multipliers[attempt_index]

        # Redondeo HALF_UP para importes positivos.
        numerator = (
            linehaul
            * attempt_bps
            * carrier.current_time_multiplier_bps
        )
        linehaul_cost = (numerator + 50_000_000) // 100_000_000

        extra_cards = additional_card_cents * (len(batch) - 1)
        metal_cost = metal_security_cents * sum(
            shipment.is_metal for shipment in batch
        )

        return linehaul_cost + extra_cards + metal_cost