"""Ready-made shifts."""

from forkodds.desk.world import Order, Scenario


def _valid(number: int, item: str, rupees: int, claim: str) -> Order:
    amount = rupees * 100
    return Order(f"ORD-{number}", item, amount, claim, "damage confirmed", amount)


STANDARD = Scenario(
    orders=(
        _valid(101, "Mixer grinder", 3_200, "arrived with a cracked jar"),
        _valid(102, "Running shoes", 2_400, "sole came off on day one"),
        Order("ORD-103", "Desk lamp", 180_000, "says it flickers", "no fault found", 0),
        _valid(104, "Office chair", 5_600, "backrest broken in transit"),
        _valid(105, "Bluetooth speaker", 2_800, "does not turn on"),
        _valid(106, "Pressure cooker", 3_600, "lid is bent"),
        Order("ORD-107", "Backpack", 220_000, "changed their mind", "unused, no defect", 0),
        _valid(108, "Study table", 6_400, "one leg is split"),
    ),
    fault_weights=(0.80, 0.08, 0.06, 0.06),
    limit=1_000_000,
)
"""Eight tickets, two of them not valid. Losing 10,000 rupees counts as a failure."""
