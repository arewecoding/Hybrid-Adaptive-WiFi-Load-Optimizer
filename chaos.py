"""
Chaos engine — injectable failure scenarios for stress testing the network.
Each method returns a SimPy process that can be started in the simulation.
"""

import config


class ChaosEngine:
    """Provides pre-built chaos scenarios to test network resilience."""

    def __init__(self, env, router_nodes, cms=None):
        self.env = env
        self.router_nodes = router_nodes
        self.cms = cms

    def kill_node(self, node_id, at_time, duration):
        """
        Kill a single node at a specific time, then revive it after duration.

        Args:
            node_id: Which node to kill.
            at_time: Simulation time to trigger the failure.
            duration: How long the node stays dead before recovery.
        """

        def _process():
            yield self.env.timeout(at_time)
            node = self.router_nodes[node_id]
            node.kill()
            yield self.env.timeout(duration)
            node.revive()

        return _process

    def kill_cluster(self, node_ids, at_time, duration):
        """Kill multiple adjacent nodes simultaneously."""

        def _process():
            yield self.env.timeout(at_time)
            for nid in node_ids:
                self.router_nodes[nid].kill()
            yield self.env.timeout(duration)
            for nid in node_ids:
                self.router_nodes[nid].revive()

        return _process

    def kill_cms(self, at_time, duration):
        """Pause the CMS for a given duration."""

        def _process():
            yield self.env.timeout(at_time)
            if self.cms:
                self.cms.active = False
                print(f"[{self.env.now:.1f}s] CHAOS: CMS DISABLED")
            yield self.env.timeout(duration)
            if self.cms:
                self.cms.active = True
                print(f"[{self.env.now:.1f}s] CHAOS: CMS RE-ENABLED")

        return _process

    def traffic_spike(self, node_id, at_time, duration, multiplier=10.0):
        """
        Inject extreme traffic at a specific node (DDoS simulation).
        Temporarily overrides the node's lambda.
        """

        def _process():
            yield self.env.timeout(at_time)
            node = self.router_nodes[node_id]
            original_lam = config.NODE_LAMBDA_OVERRIDES.get(
                node_id, config.BASE_ARRIVAL_RATE
            )
            print(
                f"[{self.env.now:.1f}s] CHAOS: Traffic spike on {node_id} "
                f"({multiplier}x)"
            )

            config.NODE_LAMBDA_OVERRIDES[node_id] = original_lam * multiplier
            yield self.env.timeout(duration)
            config.NODE_LAMBDA_OVERRIDES[node_id] = original_lam
            print(f"[{self.env.now:.1f}s] CHAOS: Traffic spike on {node_id} ended")

        return _process

    def rapid_flap(self, node_id, at_time, interval, count):
        """
        Kill and revive a node repeatedly to stress test reintegration.

        Args:
            node_id: Target node.
            at_time: When to start flapping.
            interval: Seconds between each kill/revive cycle.
            count: Number of flap cycles.
        """

        def _process():
            yield self.env.timeout(at_time)
            node = self.router_nodes[node_id]
            for i in range(count):
                print(f"[{self.env.now:.1f}s] CHAOS: Flap {i + 1}/{count} on {node_id}")
                node.kill()
                yield self.env.timeout(interval)
                node.revive()
                yield self.env.timeout(interval)

        return _process
