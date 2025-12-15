"""
Poisson-based traffic generator for the simulation.
Injects packets into router nodes at configurable rates with peak-hour support.
"""

import random
import config


class TrafficGenerator:
    """
    SimPy process that continuously injects packets into router nodes.

    Each node receives traffic at its configured arrival rate (lambda).
    During peak hours, rates are multiplied by PEAK_MULTIPLIER for
    nodes in the peak zone.
    """

    def __init__(self, env, router_nodes, peak_nodes=None):
        """
        Args:
            env: SimPy environment.
            router_nodes: Dict of node_id -> RouterNode instances.
            peak_nodes: List of node_ids that experience peak-hour spikes.
                        Defaults to all nodes if None.
        """
        self.env = env
        self.router_nodes = router_nodes
        self.peak_nodes = peak_nodes or list(router_nodes.keys())
        self.packets_generated = 0

    def run(self):
        """Main SimPy process — generates packets indefinitely."""
        while True:
            for node_id, node in self.router_nodes.items():
                if node.state.health in ("confirmed_dead", "suspected_dead"):
                    continue

                base_lambda = config.NODE_LAMBDA_OVERRIDES.get(
                    node_id, config.BASE_ARRIVAL_RATE
                )

                is_peak = (
                    config.PEAK_START <= self.env.now <= config.PEAK_END
                    and node_id in self.peak_nodes
                )
                lam = base_lambda * config.PEAK_MULTIPLIER if is_peak else base_lambda

                # Poisson: number of arrivals in this tick
                arrivals = self._poisson_arrivals(lam, config.SIM_TICK)
                for _ in range(arrivals):
                    node.receive_packet()
                    self.packets_generated += 1

                node.state.lam = lam

            yield self.env.timeout(config.SIM_TICK)

    def _poisson_arrivals(self, lam, dt):
        """
        Sample from a Poisson distribution.

        Args:
            lam: Arrival rate (packets/sec).
            dt: Time interval (seconds).

        Returns:
            Number of packet arrivals in the interval.
        """
        expected = lam * dt
        count = 0
        p = random.random()
        # Simple Poisson sampling using inverse transform
        cumulative = prob = pow(2.718281828, -expected)
        while p > cumulative:
            count += 1
            prob *= expected / count
            cumulative += prob
        return count
