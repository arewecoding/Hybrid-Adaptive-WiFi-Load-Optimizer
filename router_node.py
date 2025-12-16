"""
Autonomous router node agent.
Each instance runs as a set of SimPy processes: queue processing, gossip broadcasting,
and the Observe-Reason-Act decision loop.
"""

import random
from models import NodeState, GossipEntry
import config


class RouterNode:
    """
    A single router node in the campus network.

    Runs three concurrent SimPy processes:
      - process_queue: serves packets from the queue at rate mu
      - gossip_loop: broadcasts heartbeats to random neighbors
      - observe_reason_act: monitors load and neighbor health, makes decisions
    """

    def __init__(self, env, node_id, graph, mu=None, radius=None):
        self.env = env
        self.graph = graph
        self.node_id = node_id

        self.state = NodeState(
            node_id=node_id,
            mu=mu or config.DEFAULT_MU,
            radius=radius or config.DEFAULT_RADIUS,
            last_heartbeat=env.now,
            cms_snapshot={
                "mu": mu or config.DEFAULT_MU,
                "radius": radius or config.DEFAULT_RADIUS,
            },
        )

        self.gossip_table: dict[str, GossipEntry] = {}
        self.queue: list = []
        self.packets_delivered = 0
        self.packets_dropped = 0
        self.routing_offloads: dict[str, float] = {}  # neighbor_id -> offload rate
        self._expanded_for: set[str] = (
            set()
        )  # dead neighbor IDs we've already expanded for

        self._alive = True
        self.cms = None  # set externally after CMS is created

    def start(self):
        """Start all SimPy processes for this node."""
        self.env.process(self.process_queue())
        self.env.process(self.gossip_loop())
        self.env.process(self.observe_reason_act())

    # ── Queue Processing ──────────────────────────────────────────────

    def receive_packet(self):
        """Add a packet to this node's queue, or drop it if full."""
        if not self._alive:
            return

        if len(self.queue) >= config.MAX_QUEUE:
            self.packets_dropped += 1
            return

        self.queue.append(self.env.now)
        self.state.queue_length = len(self.queue)
        self._update_rho()

    def process_queue(self):
        """SimPy process: serve packets from the queue at rate mu."""
        while True:
            if not self._alive:
                yield self.env.timeout(config.SIM_TICK)
                continue

            if self.queue:
                service_time = 1.0 / self.state.mu
                yield self.env.timeout(service_time)
                if self.queue:
                    self.queue.pop(0)
                    self.packets_delivered += 1
                    self.state.queue_length = len(self.queue)
                    self._update_rho()
            else:
                yield self.env.timeout(config.SIM_TICK)

    def _update_rho(self):
        """Recalculate utilization factor rho = lambda / mu."""
        if self.state.mu > 0:
            self.state.rho = min(self.state.lam / self.state.mu, 0.99)
        else:
            self.state.rho = 0.99

    # ── Gossip Protocol ───────────────────────────────────────────────

    def gossip_loop(self):
        """SimPy process: broadcast heartbeat to random neighbors periodically."""
        while True:
            if self._alive:
                self._broadcast_heartbeat()
            yield self.env.timeout(config.GOSSIP_INTERVAL)

    def _broadcast_heartbeat(self):
        """Send current state to a random subset of neighbors."""
        neighbors = list(self.graph.neighbors(self.node_id))
        if not neighbors:
            return

        targets = random.sample(neighbors, min(config.GOSSIP_FANOUT, len(neighbors)))
        heartbeat = GossipEntry(
            neighbor_id=self.node_id,
            seq_no=self.state.seq_no,
            rho=self.state.rho,
            radius=self.state.radius,
            mode=self.state.mode,
            health=self.state.health,
            last_seen=self.env.now,
        )

        for target_id in targets:
            if random.random() < config.GOSSIP_DROP_RATE:
                continue
            target_node = self._get_node(target_id)
            if target_node:
                target_node.receive_heartbeat(heartbeat)

        self.state.last_heartbeat = self.env.now

    def receive_heartbeat(self, entry: GossipEntry):
        """Process an incoming heartbeat from a neighbor."""
        existing = self.gossip_table.get(entry.neighbor_id)
        if existing and existing.seq_no > entry.seq_no:
            return  # stale — discard

        self.gossip_table[entry.neighbor_id] = GossipEntry(
            neighbor_id=entry.neighbor_id,
            seq_no=entry.seq_no,
            rho=entry.rho,
            radius=entry.radius,
            mode=entry.mode,
            health=entry.health,
            last_seen=self.env.now,
        )

    def _get_node(self, node_id):
        """Retrieve a RouterNode instance from the graph."""
        return self.graph.nodes[node_id].get("router")

    # ── Observe-Reason-Act Loop ───────────────────────────────────────

    def observe_reason_act(self):
        """SimPy process: the autonomous agent decision loop."""
        while True:
            if self._alive:
                self._check_neighbor_health()
                self._try_load_balance()
                self._try_coverage_expansion()
            yield self.env.timeout(config.LOAD_BALANCE_INTERVAL)

    def _check_neighbor_health(self):
        """Update health status of neighbors based on gossip timeouts."""
        for neighbor_id in list(self.graph.neighbors(self.node_id)):
            entry = self.gossip_table.get(neighbor_id)
            if entry is None:
                continue

            silence = self.env.now - entry.last_seen

            if silence > config.T_DEAD:
                entry.health = "confirmed_dead"
            elif silence > config.T_TIMEOUT:
                entry.health = "suspected_dead"

    def _try_load_balance(self):
        """
        If this node is overloaded (rho > RHO_HIGH), offload traffic to
        a stable neighbor with low utilization using the delta formula.
        """
        if self.state.rho <= config.RHO_HIGH:
            self.routing_offloads.clear()
            return

        best = None
        for entry in self.gossip_table.values():
            if (
                entry.health == "online"
                and entry.mode == "normal"
                and entry.rho < config.RHO_LOW
            ):
                if best is None or entry.rho < best.rho:
                    best = entry

        if best is None:
            return

        delta = (self.state.rho - best.rho) / 2.0 * self.state.lam
        self.routing_offloads[best.neighbor_id] = delta
        self._increment_seq_no()

        target = self._get_node(best.neighbor_id)
        if target and target._alive:
            packets_to_move = int(delta * config.LOAD_BALANCE_INTERVAL)
            for _ in range(min(packets_to_move, len(self.queue))):
                if self.queue:
                    self.queue.pop(0)
                    target.receive_packet()
            self.state.queue_length = len(self.queue)
            self._update_rho()

    def _try_coverage_expansion(self):
        """
        If a neighbor is confirmed dead and not too many other neighbors
        are already in temporary mode, expand coverage radius.
        """
        if self.state.mode == "temporary":
            return

        dead_neighbors = [
            entry
            for entry in self.gossip_table.values()
            if entry.health == "confirmed_dead"
            and entry.neighbor_id not in self._expanded_for
        ]
        if not dead_neighbors:
            return

        temp_neighbors = sum(
            1 for entry in self.gossip_table.values() if entry.mode == "temporary"
        )
        if temp_neighbors > config.MAX_TEMPORARY_NEIGHBORS:
            return

        expansion = self.state.radius * config.EXPANSION_FACTOR
        new_radius = min(self.state.radius + expansion, config.MAX_RADIUS)

        self.state.radius = new_radius
        self.state.mode = "temporary"
        for dn in dead_neighbors:
            self._expanded_for.add(dn.neighbor_id)
        self._increment_seq_no()
        self._broadcast_heartbeat()

        print(
            f"[{self.env.now:.1f}s] {self.node_id}: EXPANDED radius to "
            f"{new_radius:.1f}m (covering for {dead_neighbors[0].neighbor_id})"
        )

    # ── CMS Command Handling ──────────────────────────────────────────

    def apply_cms_command(self, cmd):
        """
        Apply a CMS command if its ref_seq_no matches.
        Returns True if applied, False if rejected as stale.
        """
        if cmd.ref_seq_no < self.state.seq_no:
            print(
                f"[{self.env.now:.1f}s] {self.node_id}: REJECTED stale CMS command "
                f"(cmd seq={cmd.ref_seq_no}, my seq={self.state.seq_no})"
            )
            return False

        self.state.radius = cmd.new_radius
        self.state.mu = cmd.new_mu
        self.state.mode = cmd.new_mode
        self.state.cms_snapshot = {"mu": cmd.new_mu, "radius": cmd.new_radius}
        if cmd.command_type == "reintegrate":
            self._expanded_for.clear()
        self._increment_seq_no()

        print(
            f"[{self.env.now:.1f}s] {self.node_id}: APPLIED CMS {cmd.command_type} "
            f"(radius={cmd.new_radius:.1f}, mu={cmd.new_mu:.1f})"
        )
        return True

    # ── Kill / Revive (for chaos testing) ─────────────────────────────

    def kill(self):
        """Simulate node failure — stop processing and gossiping."""
        self._alive = False
        self.state.health = "confirmed_dead"
        self.queue.clear()
        self.state.queue_length = 0
        print(f"[{self.env.now:.1f}s] {self.node_id}: NODE KILLED")

    def revive(self):
        """Simulate node recovery — come back online with a recovery broadcast."""
        self._alive = True
        self.state.health = "recovering"
        self.state.mode = "normal"
        self._increment_seq_no()
        self._broadcast_heartbeat()
        print(f"[{self.env.now:.1f}s] {self.node_id}: NODE RECOVERING")

    # ── Helpers ───────────────────────────────────────────────────────

    def _increment_seq_no(self):
        """Increment the sequence number on any state change."""
        self.state.seq_no += 1
