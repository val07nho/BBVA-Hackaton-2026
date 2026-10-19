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
                carrier = self._select_carrier_for_batch(
                    shipments, remaining_units
                )

                if carrier is None:
                    not_ready.extend(shipments)
                    break

                batch_size = min(
                    len(shipments),
                    carrier.batch_capacity,
                )

                if batch_size <= 0:
                    not_ready.extend(shipments)
                    break

                batch = shipments[:batch_size]
                shipment_ids = tuple(
                    shipment.shipment_id for shipment in batch
                )

                receipt = self.carrier_service.dispatch_batch(
                    carrier.carrier_id, shipment_ids
                )

                if not receipt.accepted:
                    # No asumir que un rechazo consumió una unidad.
                    not_ready.extend(shipments)
                    break

                remaining_units[carrier.carrier_id] -= 1

                for shipment in batch:
                    self.last_carrier_by_shipment[
                        shipment.shipment_id
                    ] = carrier.carrier_id
                    self.defer_until.pop(shipment.shipment_id, None)

                del shipments[:batch_size]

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
    ) -> Optional[CarrierSnapshot]:
        if not shipments:
            return None

        # El transportista debe cumplir los requisitos de todos
        # los envíos que se pretende agrupar.
        required_capabilities = {
            capability
            for shipment in shipments
            for capability in shipment.required_capabilities
        }

        eligible = [
            carrier
            for carrier in self.carriers
            if remaining_units.get(carrier.carrier_id, 0) > 0
            and carrier.available_units > 0
            and carrier.operates_now
            and shipments[0].zone in carrier.allowed_zones
            and carrier.batch_capacity > 0
            and required_capabilities.issubset(
                set(carrier.capabilities)
            )
        ]

        if not eligible:
            return None

        # Round-robin entre transportistas compatibles.
        carrier_count = len(self.carriers)

        for _ in range(carrier_count):
            carrier = self.carriers[
                self.round_robin_index % carrier_count
            ]
            self.round_robin_index += 1

            if carrier in eligible:
                return carrier

        return eligible[0]

