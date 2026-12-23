"""How often the range holds the truth, in complete tests of agents whose odds are known.

Takes about 25 minutes for 160 tests of each kind:  python tests/measure_ranges.py 160
"""

import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

from careless import Careless, exact_odds, shop

from forkodds.agent import AgentProcess
from forkodds.desk.robot import RobotShift, Rules
from forkodds.desk.scenarios import STANDARD
from forkodds.models.scripted import refund_robot
from forkodds.scenario import ScenarioWorld
from forkodds.study import Plan, study
from forkodds.worlds.refunds import RefundDesk

SHOP = replace(
    shop().with_rates({"refund_order": {"no_answer": 0.1, "error": 0.01}}), reminds=False
)
RULES = {
    "refund desk, careful": Rules("retry", "same", 0.05),
    "refund desk, careless": Rules("retry", "same", 0.2),
}
SIZES = ((100, 10), (40, 8), (15, 5))

Job = tuple[str, tuple[int, int], int, float]


def truth(name: str) -> float:
    return RobotShift(STANDARD, RULES[name]).exact() if name in RULES else exact_odds(SHOP)


def one(job: Job) -> tuple[Job, bool, bool]:
    name, (forks, repeats), seed, exact = job
    process = (
        AgentProcess(RefundDesk, refund_robot(RULES[name]))
        if name in RULES
        else AgentProcess(lambda: ScenarioWorld(SHOP), Careless())
    )
    found = study(process, Plan(100, forks, repeats), seed, 1).range
    return job, found.low <= exact <= found.high, found.high < exact


if __name__ == "__main__":
    tests = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    kinds = [(name, size) for name in (*RULES, "shop") for size in SIZES]
    exact = {name: truth(name) for name, _ in kinds}
    jobs = [
        (name, size, 5_000_000 + 1000 * kind + test, exact[name])
        for test in range(tests)
        for kind, (name, size) in enumerate(kinds)
    ]
    held: dict[tuple[str, tuple[int, int]], list[int]] = defaultdict(lambda: [0, 0])
    with ProcessPoolExecutor() as pool:
        for job, right, below in pool.map(one, jobs):
            held[job[:2]][0] += right
            held[job[:2]][1] += below
    for (name, (forks, repeats)), (inside, low) in held.items():
        odds = f"1 in {1 / exact[name]:,.0f}"
        print(f"{name}, {odds}, {forks} x {repeats}: held {inside} of {tests}, too low {low}")
