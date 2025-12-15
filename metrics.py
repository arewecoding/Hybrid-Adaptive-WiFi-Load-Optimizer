"""
Metrics logger — records per-node stats every tick into a Pandas DataFrame.
Exports to CSV for analysis and visualization.
"""

import os
import pandas as pd
import config


class MetricsLogger:
    """
    SimPy process that snapshots every node's state at regular intervals.
    Stores everything in a DataFrame and writes to CSV on demand.
    """

    def __init__(self, env, router_nodes):
        self.env = env
        self.router_nodes = router_nodes
        self.records = []

    def run(self):
        """Main SimPy process — logs a snapshot every SIM_TICK."""
        while True:
            for node_id, node in self.router_nodes.items():
                self.records.append(
                    {
                        "time": round(self.env.now, 2),
                        "node_id": node_id,
                        "rho": round(node.state.rho, 4),
                        "queue_length": node.state.queue_length,
                        "mu": node.state.mu,
                        "lam": round(node.state.lam, 2),
                        "radius": round(node.state.radius, 2),
                        "mode": node.state.mode,
                        "health": node.state.health,
                        "seq_no": node.state.seq_no,
                        "packets_delivered": node.packets_delivered,
                        "packets_dropped": node.packets_dropped,
                        "active_connections": node.state.active_connections,
                    }
                )
            yield self.env.timeout(config.SIM_TICK)

    def to_dataframe(self):
        """Return collected metrics as a DataFrame."""
        return pd.DataFrame(self.records)

    def save_csv(self, filename="output/metrics.csv"):
        """Write metrics to a CSV file."""
        os.makedirs(os.path.dirname(filename), exist_ok=True)
        df = self.to_dataframe()
        df.to_csv(filename, index=False)
        print(f"Metrics saved to {filename} ({len(df)} rows)")
        return df
