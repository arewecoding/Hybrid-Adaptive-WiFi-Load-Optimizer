"""
Main simulation runner.
Sets up the campus network, starts all SimPy processes, optionally runs chaos
scenarios, then generates metrics and visualizations.
"""

import simpy
import config
from graph_env import build_campus_network
from router_node import RouterNode
from traffic import TrafficGenerator
from cms import CentralManagementServer
from metrics import MetricsLogger
from chaos import ChaosEngine
from viz import generate_all_plots


def create_router_nodes(env, G):
    """Instantiate a RouterNode for every node in the graph and attach it."""
    router_nodes = {}
    for node_id, data in G.nodes(data=True):
        node = RouterNode(
            env=env,
            node_id=node_id,
            graph=G,
            mu=data["mu"],
            radius=data["radius"],
        )
        G.nodes[node_id]["router"] = node
        router_nodes[node_id] = node
    return router_nodes


def run_simulation(chaos_scenario=None):
    """
    Run the full simulation with all components.

    Args:
        chaos_scenario: Name of the chaos scenario to run. Options:
            None           — clean run, no failures
            "node_failure" — single node goes down and recovers
            "cluster"      — multiple adjacent nodes fail
            "cms_failure"  — CMS goes offline mid-simulation
            "ddos"         — traffic spike on one node
            "flapping"     — rapid kill/revive cycling
    """
    env = simpy.Environment()

    # Build network
    G = build_campus_network()
    router_nodes = create_router_nodes(env, G)
    print(f"Network: {len(G.nodes())} nodes, {len(G.edges())} edges")

    # Start node processes
    for node in router_nodes.values():
        node.start()

    # Start CMS
    cms = CentralManagementServer(env, router_nodes, G)
    env.process(cms.run())
    for node in router_nodes.values():
        node.cms = cms

    # Start traffic generator
    peak_nodes = ["library", "hostel_a", "hostel_b", "cafeteria"]
    traffic_gen = TrafficGenerator(env, router_nodes, peak_nodes=peak_nodes)
    env.process(traffic_gen.run())

    # Start metrics logger
    logger = MetricsLogger(env, router_nodes)
    env.process(logger.run())

    # Chaos scenarios
    if chaos_scenario:
        chaos = ChaosEngine(env, router_nodes, cms)
        _schedule_chaos(env, chaos, chaos_scenario)

    # Run
    print(f"Running simulation for {config.SIM_DURATION}s...")
    print("-" * 60)
    env.run(until=config.SIM_DURATION)
    print("-" * 60)

    # Results
    df = logger.save_csv()
    generate_all_plots(df, G, router_nodes)
    _print_summary(df, cms, traffic_gen)

    return df


def _schedule_chaos(env, chaos, scenario):
    """Start the appropriate chaos scenario process."""
    scenarios = {
        "node_failure": chaos.kill_node("garden", at_time=10.0, duration=15.0),
        "cluster": chaos.kill_cluster(
            ["hostel_a", "hostel_b"], at_time=10.0, duration=15.0
        ),
        "cms_failure": chaos.kill_cms(at_time=15.0, duration=20.0),
        "ddos": chaos.traffic_spike("library", at_time=12.0, duration=10.0),
        "flapping": chaos.rapid_flap("cafeteria", at_time=10.0, interval=5.0, count=4),
    }
    if scenario in scenarios:
        env.process(scenarios[scenario]())
        print(f"Chaos scenario: {scenario}")
    else:
        print(f"Unknown scenario: {scenario}. Running clean.")


def _print_summary(df, cms, traffic_gen):
    """Print key performance metrics after simulation."""
    print("\n" + "=" * 60)
    print("SIMULATION SUMMARY")
    print("=" * 60)

    total_delivered = df.groupby("node_id")["packets_delivered"].last().sum()
    print(f"Total packets generated: {traffic_gen.packets_generated}")
    print(f"Total packets delivered: {total_delivered}")

    avg_rho = df.groupby("node_id")["rho"].mean()
    print("\nAverage utilization per node:")
    for node_id, rho in avg_rho.items():
        print(f"  {node_id:15s}: {rho:.3f}")

    temp_records = df[df["mode"] == "temporary"]
    if not temp_records.empty:
        temp_durations = temp_records.groupby("node_id")["time"].agg(["count"])
        print("\nNodes that entered temporary mode:")
        for node_id, row in temp_durations.iterrows():
            print(f"  {node_id}: {row['count']} ticks")

    print(f"\nCMS commands issued: {len(cms.commands_issued)}")
    print(f"CMS commands rejected (stale): {cms.commands_rejected}")
    print("=" * 60)


if __name__ == "__main__":
    # ── Choose a scenario ──────────────────────────────────────────
    # Change this to test different chaos scenarios:
    #   None           - clean run (no failures)
    #   "node_failure" - single node dies and recovers
    #   "cluster"      - two adjacent nodes fail together
    #   "cms_failure"  - CMS goes offline for 20 seconds
    #   "ddos"         - 10x traffic spike at the library
    #   "flapping"     - cafeteria flaps every 5 seconds
    SCENARIO = "node_failure"

    run_simulation(chaos_scenario=SCENARIO)
