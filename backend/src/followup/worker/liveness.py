"""How often a worker says it is alive, and how long before it is presumed dead."""

from datetime import timedelta

HEARTBEAT = 5.0
ALIVE_WITHIN = timedelta(seconds=HEARTBEAT * 3)
