# Hybrid Adaptive WiFi Load Optimizer

## What is this?

Ever noticed how your hostel/campus WiFi crawls during peak hours while some routers nearby are barely being used? That's because most networks don't dynamically balance load — they just route traffic along fixed paths and hope for the best.

This project simulates a smarter campus WiFi network where routers can think for themselves. Each router monitors its own load, talks to its neighbors through a gossip protocol, and makes quick decisions like offloading traffic or expanding its coverage when a nearby router goes down — all without waiting for a central server.

There **is** a Central Management Server (CMS), but it's an optimizer, not a dependency. It looks at the big picture every few seconds and fine-tunes the local decisions. If the CMS itself crashes, the network keeps running on local logic alone.

## How it works

The core idea is a **two-phase response**:

1. **Local reaction (instant):** A router detects a neighbor went down via gossip timeouts → it expands its own coverage radius to fill the gap.
2. **Global optimization (few seconds later):** The CMS sees the full picture and sends finalized configuration commands, correcting any suboptimal local decisions.

Key things simulated:
- **Gossip protocol** — routers broadcast heartbeats to random neighbors every 0.5s
- **Load balancing** — overloaded routers offload traffic to underutilized neighbors
- **Coverage expansion** — when a router dies, neighbors temporarily expand their range
- **CMS finalization** — the central server calculates optimal configs and overrides temporary ones
- **Failure recovery** — dead routers come back and get gracefully reintegrated

## Tech stack

- **Python** with **SimPy** for discrete-event simulation
- **NetworkX** for the network graph
- **Pandas** for metrics logging
- **Matplotlib / Seaborn** for visualization

## Running it

```bash
pip install -r requirements.txt
python main.py
```

Change the `SCENARIO` variable in `main.py` to test different failure modes:
- `"node_failure"` — single router dies and recovers
- `"cluster"` — multiple adjacent routers fail
- `"cms_failure"` — central server goes offline
- `"ddos"` — 10x traffic spike at one router
- `"flapping"` — rapid kill/revive cycling
- `None` — clean run with no failures

Outputs go to the `output/` folder — CSV metrics and PNG plots.

## Project structure

```
config.py          — all tunable constants
models.py          — data classes (NodeState, GossipEntry, CMSCommand)
graph_env.py       — campus network graph builder
traffic.py         — Poisson traffic generator
router_node.py     — autonomous router agent
cms.py             — Central Management Server
chaos.py           — chaos testing scenarios
metrics.py         — metrics logger
viz.py             — visualization plots
main.py            — simulation entry point
```

For a detailed explanation of the architecture and algorithms, see [TECHNICAL_DEEP_DIVE.md](TECHNICAL_DEEP_DIVE.md).
