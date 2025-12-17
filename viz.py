"""
Visualization module — generates plots from simulation metrics.
Uses Matplotlib and Seaborn for clean, presentation-ready charts.
"""

import os
import matplotlib.pyplot as plt
import seaborn as sns
import pandas as pd
import networkx as nx
import config


sns.set_theme(style="whitegrid", palette="muted")
OUTPUT_DIR = "output"


def ensure_output_dir():
    os.makedirs(OUTPUT_DIR, exist_ok=True)


def plot_network_topology(G, router_nodes, save=True):
    """
    Draw the campus network graph with nodes colored by utilization.
    Dead nodes are shown in black, temporary nodes have a red border.
    """
    ensure_output_dir()
    fig, ax = plt.subplots(1, 1, figsize=(10, 8))

    pos = {nid: data["pos"] for nid, data in G.nodes(data=True)}

    node_colors = []
    edge_colors_list = []
    for nid in G.nodes():
        node = router_nodes.get(nid)
        if node is None or not node._alive:
            node_colors.append(0.0)
        else:
            node_colors.append(node.state.rho)

    nx.draw_networkx_edges(G, pos, ax=ax, alpha=0.3, edge_color="gray")

    nodes_drawn = nx.draw_networkx_nodes(
        G,
        pos,
        ax=ax,
        node_color=node_colors,
        cmap=plt.cm.RdYlGn_r,
        vmin=0,
        vmax=1,
        node_size=600,
    )

    for nid in G.nodes():
        node = router_nodes.get(nid)
        if node and node.state.mode == "temporary":
            x, y = pos[nid]
            circle = plt.Circle((x, y), 12, fill=False, color="red", linewidth=2.5)
            ax.add_patch(circle)

    nx.draw_networkx_labels(G, pos, ax=ax, font_size=7, font_weight="bold")
    plt.colorbar(nodes_drawn, ax=ax, label="Utilization (ρ)")

    ax.set_title("Campus Network — Node Utilization", fontsize=14)
    ax.set_xlabel("X Position (m)")
    ax.set_ylabel("Y Position (m)")

    if save:
        fig.savefig(f"{OUTPUT_DIR}/network_topology.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_utilization_over_time(df, save=True):
    """Line chart showing per-node utilization (rho) over simulation time."""
    ensure_output_dir()
    fig, ax = plt.subplots(figsize=(12, 6))

    for node_id in df["node_id"].unique():
        node_df = df[df["node_id"] == node_id]
        ax.plot(node_df["time"], node_df["rho"], label=node_id, alpha=0.8)

    ax.axhline(
        y=config.RHO_HIGH,
        color="red",
        linestyle="--",
        alpha=0.5,
        label="High threshold",
    )
    ax.axhline(
        y=config.RHO_LOW,
        color="green",
        linestyle="--",
        alpha=0.5,
        label="Low threshold",
    )
    ax.axvspan(
        config.PEAK_START,
        config.PEAK_END,
        alpha=0.1,
        color="orange",
        label="Peak hours",
    )

    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Utilization (ρ)")
    ax.set_title("Node Utilization Over Time")
    ax.legend(bbox_to_anchor=(1.05, 1), loc="upper left", fontsize=8)

    if save:
        fig.savefig(
            f"{OUTPUT_DIR}/utilization_over_time.png", dpi=150, bbox_inches="tight"
        )
    plt.close(fig)


def plot_recovery_timeline(df, save=True):
    """
    Shows health transitions for each node — highlights periods of
    failure, temporary mode, and recovery.
    """
    ensure_output_dir()
    health_map = {
        "online": 3,
        "recovering": 2,
        "suspected_dead": 1,
        "confirmed_dead": 0,
    }
    mode_map = {"normal": 1, "temporary": 0}

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8), sharex=True)

    for node_id in df["node_id"].unique():
        node_df = df[df["node_id"] == node_id]
        ax1.plot(
            node_df["time"],
            node_df["health"].map(health_map),
            label=node_id,
            alpha=0.7,
            linewidth=1.5,
        )
        ax2.plot(
            node_df["time"],
            node_df["mode"].map(mode_map),
            label=node_id,
            alpha=0.7,
            linewidth=1.5,
        )

    ax1.set_ylabel("Health Status")
    ax1.set_yticks([0, 1, 2, 3])
    ax1.set_yticklabels(["dead", "suspected", "recovering", "online"])
    ax1.set_title("Node Health Over Time")
    ax1.legend(bbox_to_anchor=(1.05, 1), loc="upper left", fontsize=8)

    ax2.set_ylabel("Mode")
    ax2.set_yticks([0, 1])
    ax2.set_yticklabels(["temporary", "normal"])
    ax2.set_xlabel("Time (s)")
    ax2.set_title("Node Mode Over Time")

    if save:
        fig.savefig(f"{OUTPUT_DIR}/recovery_timeline.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_queue_lengths(df, save=True):
    """Heatmap of queue lengths across nodes over time."""
    ensure_output_dir()
    pivot = df.pivot_table(
        index="node_id", columns="time", values="queue_length", aggfunc="mean"
    )

    fig, ax = plt.subplots(figsize=(14, 6))
    sns.heatmap(pivot, ax=ax, cmap="YlOrRd", xticklabels=50)
    ax.set_title("Queue Lengths Over Time (Heatmap)")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Node")

    if save:
        fig.savefig(f"{OUTPUT_DIR}/queue_heatmap.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_summary_metrics(df, save=True):
    """Bar charts summarizing key per-node performance metrics."""
    ensure_output_dir()
    fig, axes = plt.subplots(2, 2, figsize=(12, 10))

    last_tick = df.groupby("node_id").last().reset_index()

    # Average utilization
    avg_rho = df.groupby("node_id")["rho"].mean().reset_index()
    sns.barplot(data=avg_rho, x="node_id", y="rho", ax=axes[0, 0], palette="RdYlGn_r")
    axes[0, 0].set_title("Average Utilization")
    axes[0, 0].tick_params(axis="x", rotation=45)

    # Packets delivered
    sns.barplot(
        data=last_tick,
        x="node_id",
        y="packets_delivered",
        ax=axes[0, 1],
        palette="Blues_d",
    )
    axes[0, 1].set_title("Total Packets Delivered")
    axes[0, 1].tick_params(axis="x", rotation=45)

    # Max queue length
    max_q = df.groupby("node_id")["queue_length"].max().reset_index()
    sns.barplot(
        data=max_q, x="node_id", y="queue_length", ax=axes[1, 0], palette="Oranges_d"
    )
    axes[1, 0].set_title("Peak Queue Length")
    axes[1, 0].tick_params(axis="x", rotation=45)

    # Time in temporary mode
    temp_time = (
        df[df["mode"] == "temporary"].groupby("node_id")["time"].count().reset_index()
    )
    temp_time.columns = ["node_id", "ticks_in_temp"]
    if not temp_time.empty:
        sns.barplot(
            data=temp_time,
            x="node_id",
            y="ticks_in_temp",
            ax=axes[1, 1],
            palette="Reds_d",
        )
    axes[1, 1].set_title("Time in Temporary Mode (ticks)")
    axes[1, 1].tick_params(axis="x", rotation=45)

    plt.tight_layout()
    if save:
        fig.savefig(f"{OUTPUT_DIR}/summary_metrics.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def generate_all_plots(df, G, router_nodes):
    """Generate all visualization plots at once."""
    print("Generating plots...")
    plot_network_topology(G, router_nodes)
    plot_utilization_over_time(df)
    plot_recovery_timeline(df)
    plot_queue_lengths(df)
    plot_summary_metrics(df)
    print(f"All plots saved to {OUTPUT_DIR}/")
