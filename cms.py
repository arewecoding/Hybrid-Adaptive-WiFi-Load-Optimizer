"""
Central Management Server (CMS).
Runs as a SimPy process that polls the network state and issues
finalization, reintegration, and bandwidth adjustment commands.
"""

import math
from models import CMSCommand
import config


class CentralManagementServer:
    """
    The CMS has a read-only global view of the network via heartbeat streams.
    It issues configuration commands but never routes traffic directly.
    """

    def __init__(self, env, router_nodes, graph):
        self.env = env
        self.router_nodes = router_nodes
        self.graph = graph
        self.active = True
        self.commands_issued = []
        self.commands_rejected = 0

    def run(self):
        """SimPy process: poll the network every CMS_POLL_INTERVAL."""
        while True:
            if self.active:
                self._poll_cycle()
            yield self.env.timeout(config.CMS_POLL_INTERVAL)

    def _poll_cycle(self):
        """One complete CMS polling cycle: diagnose and issue commands."""
        self._handle_temporary_nodes()
        self._handle_recovering_nodes()
        self._handle_bandwidth_rebalance()

    # ── Temporary Node Finalization ───────────────────────────────────

    def _handle_temporary_nodes(self):
        """
        Find nodes in temporary mode, calculate optimal final configuration,
        and issue finalization commands.
        """
        temp_nodes = [
            n
            for n in self.router_nodes.values()
            if n.state.mode == "temporary" and n._alive
        ]
        if not temp_nodes:
            return

        dead_node_ids = set()
        for node in self.router_nodes.values():
            if node.state.health == "confirmed_dead" and not node._alive:
                dead_node_ids.add(node.node_id)

        for node in temp_nodes:
            optimal_radius = self._calculate_optimal_radius(node, dead_node_ids)

            cmd = CMSCommand(
                target_node_id=node.node_id,
                ref_seq_no=node.state.seq_no,
                new_radius=optimal_radius,
                new_mu=node.state.mu,
                new_mode="normal",
                command_type="finalize",
            )
            success = node.apply_cms_command(cmd)
            self.commands_issued.append(
                {
                    "time": self.env.now,
                    "command": cmd,
                    "accepted": success,
                }
            )
            if not success:
                self.commands_rejected += 1

    def _calculate_optimal_radius(self, node, dead_node_ids):
        """
        Determine the ideal radius for a node that expanded temporarily.
        Checks for interference (>30% overlap) with other expanded neighbors.
        """
        base_radius = node.state.cms_snapshot.get("radius", config.DEFAULT_RADIUS)
        node_pos = self.graph.nodes[node.node_id]["pos"]

        needs_expansion = False
        for dead_id in dead_node_ids:
            if dead_id in [
                e.neighbor_id
                for e in node.gossip_table.values()
                if e.health == "confirmed_dead"
            ]:
                needs_expansion = True
                break

        if not needs_expansion:
            return base_radius

        desired = base_radius * (1 + config.EXPANSION_FACTOR)

        for neighbor_id in self.graph.neighbors(node.node_id):
            neighbor = self.router_nodes.get(neighbor_id)
            if not neighbor or not neighbor._alive:
                continue
            neighbor_pos = self.graph.nodes[neighbor_id]["pos"]
            dist = math.sqrt(
                (node_pos[0] - neighbor_pos[0]) ** 2
                + (node_pos[1] - neighbor_pos[1]) ** 2
            )
            overlap = (desired + neighbor.state.radius) - dist
            if overlap > 0:
                overlap_ratio = overlap / min(desired, neighbor.state.radius)
                if overlap_ratio > config.OVERLAP_THRESHOLD:
                    desired = dist - neighbor.state.radius * (
                        1 - config.OVERLAP_THRESHOLD
                    )
                    desired = max(desired, base_radius)

        return min(desired, config.MAX_RADIUS)

    # ── Node Recovery & Reintegration ─────────────────────────────────

    def _handle_recovering_nodes(self):
        """
        Detect nodes that have come back online and issue reintegration
        commands to the recovering node and its neighbors.
        """
        for node in self.router_nodes.values():
            if node.state.health != "recovering" or not node._alive:
                continue

            snapshot = node.state.cms_snapshot
            reint_cmd = CMSCommand(
                target_node_id=node.node_id,
                ref_seq_no=node.state.seq_no,
                new_radius=snapshot.get("radius", config.DEFAULT_RADIUS),
                new_mu=snapshot.get("mu", config.DEFAULT_MU),
                new_mode="normal",
                command_type="reintegrate",
            )
            success = node.apply_cms_command(reint_cmd)
            self.commands_issued.append(
                {
                    "time": self.env.now,
                    "command": reint_cmd,
                    "accepted": success,
                }
            )
            if success:
                node.state.health = "online"

            for neighbor_id in self.graph.neighbors(node.node_id):
                neighbor = self.router_nodes.get(neighbor_id)
                if not neighbor or not neighbor._alive:
                    continue
                if neighbor.state.mode != "temporary":
                    continue

                n_snapshot = neighbor.state.cms_snapshot
                revert_cmd = CMSCommand(
                    target_node_id=neighbor_id,
                    ref_seq_no=neighbor.state.seq_no,
                    new_radius=n_snapshot.get("radius", config.DEFAULT_RADIUS),
                    new_mu=n_snapshot.get("mu", config.DEFAULT_MU),
                    new_mode="normal",
                    command_type="reintegrate",
                )
                s = neighbor.apply_cms_command(revert_cmd)
                self.commands_issued.append(
                    {
                        "time": self.env.now,
                        "command": revert_cmd,
                        "accepted": s,
                    }
                )
                if not s:
                    self.commands_rejected += 1

    # ── Bandwidth Rebalancing ─────────────────────────────────────────

    def _handle_bandwidth_rebalance(self):
        """
        If multiple adjacent nodes are heavily overloaded, redistribute
        bandwidth from underutilized neighbors. Capped to original hardware
        limits stored in cms_snapshot to prevent drift.
        """
        overloaded = [
            n
            for n in self.router_nodes.values()
            if n.state.rho > config.ZONE_OVERLOAD_RHO and n._alive
        ]
        if len(overloaded) < 2:
            return

        underloaded = [
            n
            for n in self.router_nodes.values()
            if n.state.rho < config.RHO_LOW and n._alive
        ]
        if not underloaded:
            return

        already_adjusted = set()
        for over_node in overloaded:
            if over_node.node_id in already_adjusted:
                continue
            for under_node in underloaded:
                if under_node.node_id in already_adjusted:
                    continue
                if not self.graph.has_edge(over_node.node_id, under_node.node_id):
                    continue

                under_base = under_node.state.cms_snapshot.get("mu", config.DEFAULT_MU)
                over_base = over_node.state.cms_snapshot.get("mu", config.DEFAULT_MU)

                transfer = min(under_node.state.mu * 0.1, 20.0)
                new_over_mu = min(over_node.state.mu + transfer, over_base * 1.5)
                new_under_mu = max(under_node.state.mu - transfer, under_base * 0.5)

                cmd_over = CMSCommand(
                    target_node_id=over_node.node_id,
                    ref_seq_no=over_node.state.seq_no,
                    new_radius=over_node.state.radius,
                    new_mu=round(new_over_mu, 1),
                    new_mode=over_node.state.mode,
                    command_type="bandwidth_adjust",
                )
                cmd_under = CMSCommand(
                    target_node_id=under_node.node_id,
                    ref_seq_no=under_node.state.seq_no,
                    new_radius=under_node.state.radius,
                    new_mu=round(new_under_mu, 1),
                    new_mode=under_node.state.mode,
                    command_type="bandwidth_adjust",
                )

                over_node.apply_cms_command(cmd_over)
                under_node.apply_cms_command(cmd_under)
                self.commands_issued.extend(
                    [
                        {"time": self.env.now, "command": cmd_over, "accepted": True},
                        {"time": self.env.now, "command": cmd_under, "accepted": True},
                    ]
                )
                already_adjusted.add(over_node.node_id)
                already_adjusted.add(under_node.node_id)
                break
