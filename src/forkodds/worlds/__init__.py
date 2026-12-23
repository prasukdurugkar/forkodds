"""Ready-made worlds, by the name used on the command line."""

from forkodds.world import World
from forkodds.worlds.cloud import CloudCleanup
from forkodds.worlds.refunds import RefundDesk, RefundDeskWithoutReferences

READY_MADE: dict[str, type[World]] = {
    "refunds": RefundDesk,
    "refunds-no-reference": RefundDeskWithoutReferences,
    "cloud-cleanup": CloudCleanup,
}
