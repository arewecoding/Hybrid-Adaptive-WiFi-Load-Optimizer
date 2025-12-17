# Hybrid Adaptive Network Simulator — Technical Deep Dive

This document explains every part of the system in detail: what each file does, how the algorithms work, how data flows through the simulation, and how to read and modify the code.

---

## Table of Contents

1. [Architecture Overview](#1-architecture-overview)
2. [File Map](#2-file-map)
3. [How a Simulation Tick Works](#3-how-a-simulation-tick-works)
4. [Data Structures](#4-data-structures)
5. [The Gossip Protocol](#5-the-gossip-protocol)
6. [The Agent Decision Loop (Observe-Reason-Act)](#6-the-agent-decision-loop)
7. [The Central Management Server](#7-the-central-management-server)
8. [Failure & Recovery Walkthrough](#8-failure--recovery-walkthrough)
9. [Race Conditions & seq_no](#9-race-conditions--seq_no)
10. [Chaos Engineering](#10-chaos-engineering)
11. [Metrics & Visualization](#11-metrics--visualization)
12. [Configuration Guide](#12-configuration-guide)

---

## 1. Architecture Overview

The simulator models a campus Wi-Fi network with three layers:

```
┌─────────────────────────────────────────────────────┐
│              Central Management Server              │
│   Polls every 3s · Diagnoses · Issues commands      │
└────────────────────────┬────────────────────────────┘
                         │ CMSCommand (radius, mu, mode)
                         │
           ┌─────────────┼─────────────┐
           ▼             ▼             ▼
       [Node A]  ◄──►[Node B]  ◄──►[Node C]
           ▲                            ▲
           └─────── Gossip Protocol ────┘
               (heartbeats every 0.5s)
```

**Key design principle:** Two-phase response.

- **Phase 1 (Local):** Nodes react immediately using local gossip information. They detect neighbor failures via heartbeat timeouts, expand their coverage radius, and offload traffic — all without waiting for the CMS.
- **Phase 2 (CMS):** A few seconds later, the CMS has the full picture and issues finalized commands that override the temporary local decisions with globally optimal ones.

If the CMS goes down, nodes continue operating autonomously. The CMS is an optimizer, not a dependency.

---

## 2. File Map

| File | Purpose | Key Class/Function |
|---|---|---|
| `config.py` | All tunable constants | (module-level constants) |
| `models.py` | Data containers | `NodeState`, `GossipEntry`, `CMSCommand` |
| `graph_env.py` | Build the network topology | `build_campus_network()` |
| `traffic.py` | Generate packets | `TrafficGenerator` |
| `router_node.py` | Autonomous router agent | `RouterNode` |
| `cms.py` | Central Management Server | `CentralManagementServer` |
| `chaos.py` | Failure injection | `ChaosEngine` |
| `metrics.py` | Data logging | `MetricsLogger` |
| `viz.py` | Plotting | `generate_all_plots()` |
| `main.py` | Entry point | `run_simulation()` |

**Dependency flow:**

```
main.py
 ├── config.py          (read by everything)
 ├── models.py          (imported by router_node, cms)
 ├── graph_env.py       (builds NetworkX graph)
 ├── router_node.py     (one instance per node)
 ├── traffic.py         (feeds packets into nodes)
 ├── cms.py             (reads node states, issues commands)
 ├── chaos.py           (kills/revives nodes)
 ├── metrics.py         (snapshots node states)
 └── viz.py             (reads metrics DataFrame)
```

---

## 3. How a Simulation Tick Works

The simulation uses **SimPy** — a discrete-event simulation library. Each component runs as a "process" (a Python generator that yields `env.timeout()` to advance time). Multiple processes run concurrently within the same SimPy environment.

Here's what happens conceptually every simulation tick:

```
Time advances by SIM_TICK (0.1s)
│
├── TrafficGenerator: Injects Poisson-distributed packets into each node's queue
│
├── Per Node (runs 3 concurrent processes):
│   ├── process_queue:       Serves one packet from queue (yield 1/mu seconds)
│   ├── gossip_loop:         Every 0.5s, broadcasts heartbeat to random neighbors
│   └── observe_reason_act:  Every 1.0s, checks load & neighbor health, acts
│
├── CMS: Every 3.0s, polls all node states and issues commands
│
└── MetricsLogger: Records every node's state to a DataFrame
```

**Important:** These don't all execute at the exact same time. SimPy schedules them based on their individual `yield` intervals. A node's queue processor runs at `1/mu` intervals, gossip runs every 0.5s, and the agent loop runs every 1.0s.

---

## 4. Data Structures

### NodeState

Every node carries a `NodeState` dataclass that represents its complete current state:

```python
@dataclass
class NodeState:
    node_id: str               # Unique identifier (e.g., "library")
    seq_no: int                # Increments on every state change
    rho: float                 # Utilization factor: lambda / mu (0.0 - 1.0)
    radius: float              # Coverage radius in meters
    mu: float                  # Service rate (packets/sec, aka bandwidth)
    lam: float                 # Current arrival rate (packets/sec)
    queue_length: int          # How many packets are waiting
    active_connections: int    # Simulated user count
    signal_quality_avg: float  # Signal quality proxy (0.0 - 1.0)
    mode: str                  # "normal" or "temporary"
    health: str                # "online", "suspected_dead", "confirmed_dead", "recovering"
    cms_snapshot: dict         # Last CMS-approved config {mu, radius}
    last_heartbeat: float      # Timestamp of last outgoing heartbeat
```

**`rho`** is the core metric. It's the ratio of incoming traffic (`lam`) to the node's processing capacity (`mu`). As `rho → 1`, the queue grows without bound and delay approaches infinity. The formula is:

```
ρ = λ / μ
```

**`mode`** tracks whether a node is operating in its CMS-approved configuration (`normal`) or has made temporary self-adjustments (`temporary`). A node in `temporary` mode will not make further adjustments — it waits for CMS finalization.

**`cms_snapshot`** stores the last configuration the CMS approved. When the CMS tells a node to revert, this is what it reverts to. This prevents reverting to factory defaults — instead, it goes back to the last known-good CMS state.

### GossipEntry

What a node knows about one neighbor:

```python
@dataclass
class GossipEntry:
    neighbor_id: str      # Who this entry is about
    seq_no: int           # Their latest known seq_no
    rho: float            # Their utilization
    radius: float         # Their coverage radius
    mode: str             # Their mode (normal/temporary)
    health: str           # Their health status
    last_seen: float      # When we last heard from them
```

Each node maintains a `gossip_table: dict[str, GossipEntry]` — a map from neighbor_id to the latest known state of that neighbor.

### CMSCommand

A directive from the CMS to a specific node:

```python
@dataclass
class CMSCommand:
    target_node_id: str     # Who this command is for
    ref_seq_no: int         # The seq_no this command was based on
    new_radius: float       # Set radius to this
    new_mu: float           # Set bandwidth to this
    new_mode: str           # Set mode to this (usually "normal")
    command_type: str       # "finalize", "reintegrate", or "bandwidth_adjust"
```

The **`ref_seq_no`** field is critical for race condition handling. See [Section 9](#9-race-conditions--seq_no).

---

## 5. The Gossip Protocol

The gossip protocol is how nodes learn about their neighbors. It's intentionally unreliable — just like real network protocols.

### How It Works

Every **0.5 seconds** (sim-time), each alive node:

1. Selects a **random subset** of its direct graph neighbors (up to `GOSSIP_FANOUT = 3`).
2. Creates a `GossipEntry` from its current state.
3. Sends that entry to each target. Each send has a **5% drop rate** (`GOSSIP_DROP_RATE`) — the heartbeat might not arrive, simulating real packet loss.
4. The receiving node checks the `seq_no` in the incoming entry. If it's **older** than what they already have, it's discarded as stale. Otherwise, the gossip table is updated.

### Failure Detection

Each node continuously checks its gossip table for neighbor silence:

| Condition | Result |
|---|---|
| No heartbeat for > `T_TIMEOUT` (2s) | Mark as `suspected_dead` |
| No heartbeat for > `T_DEAD` (4s) | Mark as `confirmed_dead` |
| Heartbeat received | Mark as `online` (via gossip update) |

This is done in `_check_neighbor_health()` inside the Observe-Reason-Act loop.

### Why Random Subset?

In a real gossip protocol, broadcasting to everyone would be expensive. By selecting a random subset each tick, gossip eventually propagates to all neighbors (with high probability) while keeping per-tick message count low. The 5% drop rate further tests whether the timeout logic handles missed heartbeats without false positives.

---

## 6. The Agent Decision Loop

Every **1.0 second** (sim-time), each alive node runs `observe_reason_act()`, which calls three methods in order:

### Step 1: `_check_neighbor_health()`

Updates the health field of each gossip table entry based on how long it's been since the last heartbeat (see failure detection above).

### Step 2: `_try_load_balance()`

Triggered when `rho > RHO_HIGH (0.80)`:

1. Scan the gossip table for the neighbor with the **lowest rho** that is:
   - Online (health = "online")
   - In normal mode (not already dealing with a failure)
   - Below `RHO_LOW (0.60)`

2. Calculate how much traffic to offload using the **delta formula**:
   ```
   δ = (ρ_self - ρ_neighbor) / 2 × λ_self
   ```
   This splits the difference, moving both nodes toward equilibrium without overshooting.

3. Move `δ × LOAD_BALANCE_INTERVAL` packets from self's queue to the neighbor's queue.

4. Increment `seq_no` (this is a state change).

### Step 3: `_try_coverage_expansion()`

Triggered when a neighbor is `confirmed_dead`:

1. **If already in temporary mode** → do nothing. A node in temporary mode does not self-escalate.
2. **If already expanded for this dead neighbor** → do nothing. Tracked via `_expanded_for` set.
3. **Count how many other neighbors are in temporary mode.** If more than `MAX_TEMPORARY_NEIGHBORS (1)`, hold off — the gap is probably already covered.
4. If expansion is safe: increase radius by `EXPANSION_FACTOR (20%)` of current radius, capped at `MAX_RADIUS`.
5. Set `mode = "temporary"` and broadcast an immediate heartbeat.

---

## 7. The Central Management Server

The CMS runs as a separate SimPy process that polls **every 3 seconds**. It has a read-only view of all node states (accessed directly in the simulation — in a real system, this would be a heartbeat subscription channel).

### Poll Cycle

Each poll cycle runs three handlers in order:

#### 1. `_handle_temporary_nodes()`

For each node in `mode = "temporary"`:
- Identify the dead node(s) that caused the expansion
- Calculate the **optimal final radius** using `_calculate_optimal_radius()`:
  - Start from `base_radius * (1 + EXPANSION_FACTOR)`
  - Check for **interference** with every live neighbor: if two nodes' radii would overlap by more than `OVERLAP_THRESHOLD (30%)` of either radius, reduce the desired radius to eliminate the overlap
  - Never go below the base radius, never exceed `MAX_RADIUS`
- Issue a `CMSCommand` with `command_type = "finalize"`, setting the node back to `mode = "normal"`

#### 2. `_handle_recovering_nodes()`

For each node with `health = "recovering"`:
- Issue a `CMSCommand` with `command_type = "reintegrate"` restoring the node to its `cms_snapshot` config
- Set `health = "online"` after successful application
- For each neighbor still in `mode = "temporary"`, issue a reintegrate command reverting them to their `cms_snapshot` as well
- Clear their `_expanded_for` tracking so they can respond to future failures

#### 3. `_handle_bandwidth_rebalance()`

Only triggers when **2+ adjacent nodes** have `rho > ZONE_OVERLOAD_RHO (0.85)`:
- Find underloaded neighbors (`rho < RHO_LOW`)
- Transfer up to 10% of the underloaded node's bandwidth (capped at 20 packets/sec)
- **Bandwidth is capped** at 150% of the node's original `cms_snapshot.mu` (for overloaded) and 50% (for underloaded) to prevent drift over multiple cycles

---

## 8. Failure & Recovery Walkthrough

Here's the exact sequence for a single node failure, as seen in the simulation:

```
t=0s    TrafficGenerator is running. All nodes in normal mode.

t=10s   ChaosEngine kills "garden" → _alive=False, health="confirmed_dead"
        garden stops sending heartbeats and processing packets.

t=12s   Neighbors haven't received a heartbeat from garden for >T_DEAD (4s).
        _check_neighbor_health() marks garden as confirmed_dead.
        _try_coverage_expansion() fires:
          → cafeteria expands radius 50→60m, sets mode=temporary
          → admin expands similarly

t=13s   More neighbors detect garden is dead:
          → library, lab_block expand
          → hostel_b sees 2+ neighbors already in temporary mode → holds off

t=15s   CMS poll cycle fires.
        _handle_temporary_nodes() finds cafeteria, admin, library, lab_block.
        Calculates optimal radii (checks for interference).
        Issues finalize commands → all set back to mode=normal.

t=25s   ChaosEngine revives garden → _alive=True, health="recovering"
        garden broadcasts a recovery heartbeat.

t=27s   CMS poll cycle fires.
        _handle_recovering_nodes() finds garden.
        Issues reintegrate command to garden (restore cms_snapshot).
        Issues reintegrate commands to neighbors still in temporary mode.
        All nodes back to mode=normal, health=online.

t=27s+  Network fully reintegrated.
```

**Why neighbors don't revert immediately on recovery:** If they reverted the instant garden came back, users who connected to the expanded nodes during the failure window would get dropped. The CMS handles the graceful handoff.

---

## 9. Race Conditions & seq_no

The `seq_no` field is a monotonically incrementing counter on every node. It increments by 1 every time the node's state changes (load balancing, coverage expansion, CMS command applied).

### How CMS Command Validation Works

When a node receives a `CMSCommand`, it checks:

```python
if cmd.ref_seq_no < self.state.seq_no:
    # REJECT — this command is based on an outdated state
    return False
```

This handles two race conditions:

**Race 1 — CMS command arrives after node already self-corrected:**
The dead node comes back, the network self-heals, and then an old CMS command (computed before the recovery) arrives. The node's `seq_no` has already incremented past what the command references → rejected.

**Race 2 — Multiple nodes expand simultaneously:**
If nodes A, C, and D all detect dead neighbor B at the same time, the expansion cap (≤1 other neighbor in temporary mode) limits how many expand. In the worst case, two expand before seeing each other's gossip updates. The CMS finalization command corrects this — it tells one to revert.

---

## 10. Chaos Engineering

The `ChaosEngine` class provides five injectable scenarios, each returning a SimPy process:

| Scenario | What It Does | What to Observe |
|---|---|---|
| `kill_node` | One node dies, then recovers | Local expansion → CMS finalization → recovery handshake |
| `kill_cluster` | 2-3 adjacent nodes die | Tests expansion cap — with multiple dead neighbors, not all nodes should expand |
| `kill_cms` | CMS stops polling | Nodes continue on local logic. No finalization happens. Temporary mode persists |
| `traffic_spike` | 10x traffic at one node | Load balancing kicks in. If sustained, CMS redistributes bandwidth |
| `rapid_flap` | Kill/revive every 5s | Stress tests reintegration. Tests seq_no handling under rapid state changes |

To run a scenario, change `SCENARIO` in `main.py`:

```python
SCENARIO = "node_failure"   # or "cluster", "cms_failure", "ddos", "flapping", None
```

---

## 11. Metrics & Visualization

### Metrics Collection

`MetricsLogger` snapshots every node's state every `SIM_TICK` (0.1s) into a Pandas DataFrame. Each row contains:

| Column | Description |
|---|---|
| `time` | Simulation timestamp |
| `node_id` | Which node |
| `rho` | Utilization factor |
| `queue_length` | Packets waiting |
| `mu` | Current service rate |
| `lam` | Current arrival rate |
| `radius` | Current coverage radius |
| `mode` | normal / temporary |
| `health` | online / suspected_dead / confirmed_dead / recovering |
| `seq_no` | Current sequence number |
| `packets_delivered` | Cumulative successful deliveries |
| `packets_dropped` | Cumulative drops (queue overflow) |

Saved to `output/metrics.csv`. For a 60s simulation with 10 nodes, this produces **~6000 rows**.

### Visualizations

Five plots are generated:

1. **Network Topology** (`network_topology.png`) — Campus map with nodes colored by utilization. Red = overloaded. Temporary-mode nodes get a red border ring. Shows edge connections.

2. **Utilization Over Time** (`utilization_over_time.png`) — Line chart per node. Red dashed line at `RHO_HIGH`, green at `RHO_LOW`. Orange band marks peak hours.

3. **Recovery Timeline** (`recovery_timeline.png`) — Two-panel chart. Top panel: health status (online/suspected/dead/recovering) over time. Bottom panel: mode (normal/temporary) over time.

4. **Queue Heatmap** (`queue_heatmap.png`) — Nodes × time heatmap. Hot spots show where queues built up.

5. **Summary Metrics** (`summary_metrics.png`) — Four bar charts: average utilization, total packets delivered, peak queue length, time in temporary mode.

---

## 12. Configuration Guide

All constants live in `config.py`. Here are the most impactful ones to experiment with:

| Constant | Default | Effect of Increasing |
|---|---|---|
| `RHO_HIGH` | 0.80 | Less aggressive load balancing (nodes tolerate higher load before acting) |
| `RHO_LOW` | 0.60 | Fewer neighbors qualify as offload targets |
| `T_TIMEOUT` | 2.0s | Slower failure detection (more tolerant of gossip drops) |
| `T_DEAD` | 4.0s | Longer confirmation window before coverage expansion |
| `GOSSIP_INTERVAL` | 0.5s | Less frequent heartbeats (saves bandwidth, but slower detection) |
| `GOSSIP_DROP_RATE` | 0.05 | More unreliable gossip (may cause false positives) |
| `CMS_POLL_INTERVAL` | 3.0s | CMS reacts slower (more time in temporary mode) |
| `EXPANSION_FACTOR` | 0.20 | Larger range expansion per step |
| `BASE_ARRIVAL_RATE` | 50.0 | More traffic everywhere |
| `PEAK_MULTIPLIER` | 3.0 | Bigger peak-hour spike |
| `OVERLAP_THRESHOLD` | 0.30 | CMS allows more signal interference before reducing radius |

### Custom Campus Layout

Modify `CAMPUS_LAYOUT` in `config.py` to add/remove/reposition nodes:

```python
CAMPUS_LAYOUT = {
    "library":     (100, 200),
    "hostel_a":    (300, 350),
    # Add more nodes here...
}
```

Nodes within `CONNECTION_RANGE` (180m) of each other are automatically linked.

### Node-Specific Overrides

Use `NODE_MU_OVERRIDES` to give specific nodes more bandwidth, and `NODE_LAMBDA_OVERRIDES` to make specific nodes busier:

```python
NODE_MU_OVERRIDES = {"library": 150.0}     # Library has 50% more bandwidth
NODE_LAMBDA_OVERRIDES = {"library": 70.0}   # Library gets 40% more traffic
```

---

## How to Run

```bash
# Install dependencies
pip install -r requirements.txt

# Run the simulation (edit SCENARIO in main.py to change chaos test)
python main.py

# Output:
#   output/metrics.csv              — Raw data
#   output/network_topology.png     — Network map
#   output/utilization_over_time.png — Utilization chart
#   output/recovery_timeline.png    — Health/mode transitions
#   output/queue_heatmap.png        — Queue buildup
#   output/summary_metrics.png      — Performance bar charts
```
