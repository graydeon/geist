"""A month-by-month spend ledger with a hard cap, so a runaway loop cannot empty the account."""
import json
from datetime import datetime
from pathlib import Path


class SpendCapReached(Exception):
    pass


class SpendLog:
    def __init__(self, path: Path, cap_usd: float):
        self.path, self.cap = Path(path), cap_usd

    def total_this_month(self, model: str | None = None) -> float:
        if not self.path.exists():
            return 0.0
        month = datetime.now().strftime("%Y-%m")
        rows = [json.loads(line) for line in self.path.read_text().splitlines() if line.strip()]
        return sum(r["cost"] for r in rows
                   if r["ts"].startswith(month) and (model is None or r["model"] == model))

    def add(self, model: str, cost: float) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a") as f:
            f.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "model": model,
                                "cost": cost}) + "\n")

    def check(self) -> None:
        total = self.total_this_month()
        if total >= self.cap:
            raise SpendCapReached(f"${total:.4f} spent this month, cap ${self.cap:.2f}")
