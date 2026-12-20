from typing import Dict, List


class PackagingHierarchy:
    def __init__(self):
        # parent_sscc -> list of child serials
        self.tree: Dict[str, List[str]] = {}
        # serial -> {"reason": ..., "note": ...}
        self.decommissioned: Dict[str, Dict[str, str]] = {}
        # list of outbound shipment events
        self.shipments: List[Dict[str, object]] = []

    def pack(self, parent_sscc: str, child_serials: List[str]) -> dict:
        parent = parent_sscc.strip()
        cleaned = [s.strip() for s in child_serials if s.strip()]

        # Skip any serials that have already been decommissioned
        blocked = [s for s in cleaned if s in self.decommissioned]
        allowed = [s for s in cleaned if s not in self.decommissioned]

        if parent not in self.tree:
            self.tree[parent] = []

        self.tree[parent].extend(allowed)

        return {
            "parent_sscc": parent,
            "children_added": len(allowed),
            "blocked": blocked,
            "total_in_parent": len(self.tree[parent]),
            "children": self.tree[parent],
        }

    def decommission(self, serial: str, reason: str, note: str = "") -> dict:
        sn = serial.strip()
        rsn = reason.strip().upper()
        self.decommissioned[sn] = {"reason": rsn, "note": note.strip()}

        # Auto-unpack from any parent case so damaged units aren't shipped
        removed_from = []
        for sscc, children in self.tree.items():
            if sn in children:
                children.remove(sn)
                removed_from.append(sscc)

        return {
            "serial": sn,
            "status": "DECOMMISSIONED",
            "reason": rsn,
            "note": note.strip(),
            "removed_from": removed_from,
        }

    def ship(self, sscc: str, destination: str, delivery_no: str) -> dict:
        case_sscc = sscc.strip()
        dest = destination.strip()
        deliv = delivery_no.strip()
        units = self.tree.get(case_sscc, [])

        event = {
            "sscc": case_sscc,
            "destination": dest,
            "delivery_no": deliv,
            "unit_count": len(units),
            "status": "SHIPPED",
        }
        self.shipments.append(event)
        return event

    def get_all(self) -> Dict[str, List[str]]:
        return self.tree

    def get_decommissioned(self) -> Dict[str, Dict[str, str]]:
        return self.decommissioned

    def get_shipments(self) -> List[Dict[str, object]]:
        return self.shipments