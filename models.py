"""
Data classes for the simulation. Pure data containers — no logic.
"""

from dataclasses import dataclass, field


@dataclass
class NodeState:
    """The complete state of a single router node."""
    node_id: str
    seq_no: int = 0
    rho: float = 0.0
    radius: float = 50.0
    mu: float = 100.0
    lam: float = 0.0             # current arrival rate (lambda)
    queue_length: int = 0
    active_connections: int = 0
    signal_quality_avg: float = 1.0
    mode: str = "normal"         # "normal" or "temporary"
    health: str = "online"       # "online", "suspected_dead", "confirmed_dead", "recovering"
    cms_snapshot: dict = field(default_factory=dict)
    last_heartbeat: float = 0.0


@dataclass
class GossipEntry:
    """What a node knows about one of its neighbors (from gossip)."""
    neighbor_id: str
    seq_no: int = 0
    rho: float = 0.0
    radius: float = 50.0
    mode: str = "normal"
    health: str = "online"
    last_seen: float = 0.0


@dataclass
class CMSCommand:
    """A directive from the CMS to a specific node."""
    target_node_id: str
    ref_seq_no: int              # seq_no the command is based on
    new_radius: float
    new_mu: float
    new_mode: str = "normal"
    command_type: str = "finalize"  # "finalize", "reintegrate", "bandwidth_adjust"
