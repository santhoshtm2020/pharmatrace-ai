import random
from typing import Dict, List, Set

# GS1-friendly alphabet (skips confusing characters: I, O, 0, 1)
SAFE_CHARS = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


class SerialNumberRange:
    def __init__(self, range_id: str, gtin: str, capacity: int = 5000):
        self.range_id = range_id
        self.gtin = gtin
        self.capacity = capacity
        self.counter = 0
        self.used_serials: Set[str] = set()
        self.pool: Dict[str, str] = {}  # serial -> status

    def _next_sequential(self) -> str:
        self.counter += 1
        return f"SEQ{self.counter:09d}"

    def _next_randomized(self, length: int = 12) -> str:
        while True:
            sn = "".join(random.choices(SAFE_CHARS, k=length))
            if sn not in self.used_serials:
                return sn

    def generate(self, quantity: int = 5, mode: str = "randomized") -> dict:
        generated: List[str] = []
        mode_clean = mode.strip().lower()

        for _ in range(quantity):
            if mode_clean == "sequential":
                sn = self._next_sequential()
            else:
                sn = self._next_randomized()

            self.used_serials.add(sn)
            self.pool[sn] = "PROVISIONED"
            generated.append(sn)

        fill_pct = round((len(self.used_serials) / self.capacity) * 100, 1)

        return {
            "range_id": self.range_id,
            "gtin": self.gtin,
            "mode": mode_clean,
            "count": len(generated),
            "serials": generated,
            "fill_pct": fill_pct,
        }