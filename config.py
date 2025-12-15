"""
All tunable simulation constants in one place.
Change values here to experiment with different behaviors.
"""

# --- Simulation ---
SIM_DURATION = 60.0            # Total simulation time (seconds)
SIM_TICK = 0.1                 # Metrics logging interval

# --- Node Defaults ---
DEFAULT_MU = 100.0             # Default service rate (packets/sec)
DEFAULT_RADIUS = 50.0          # Default coverage radius (meters)
MAX_RADIUS = 100.0             # Hardware maximum radius
MIN_RADIUS = 20.0              # Hardware minimum radius
MAX_QUEUE = 200                # Max queue size before dropping packets

# --- Load Thresholds ---
RHO_HIGH = 0.80                # Utilization above this triggers load balancing
RHO_LOW = 0.60                 # Neighbors below this are candidates for offloading

# --- Gossip Protocol ---
GOSSIP_INTERVAL = 0.5          # Heartbeat broadcast interval (seconds)
GOSSIP_FANOUT = 3              # Number of random neighbors to gossip with
GOSSIP_DROP_RATE = 0.05        # 5% chance a heartbeat is "lost"

# --- Failure Detection ---
T_TIMEOUT = 2.0                # Seconds without heartbeat -> suspected_dead
T_DEAD = 4.0                   # Seconds without heartbeat -> confirmed_dead

# --- Coverage Expansion ---
EXPANSION_FACTOR = 0.20        # Expand radius by 20% when covering for dead neighbor
MAX_TEMPORARY_NEIGHBORS = 1    # Max other neighbors in temporary mode before holding off

# --- CMS ---
CMS_POLL_INTERVAL = 3.0        # CMS polling cycle (seconds)
OVERLAP_THRESHOLD = 0.30       # Flag interference if radii overlap by >30%
ZONE_OVERLOAD_RHO = 0.85       # CMS redistributes bandwidth if zone rho exceeds this

# --- Traffic ---
BASE_ARRIVAL_RATE = 50.0       # Base lambda (packets/sec per node)
PEAK_MULTIPLIER = 3.0          # Multiplier during peak hours
PEAK_START = 15.0              # Peak hour start time (sim seconds)
PEAK_END = 35.0                # Peak hour end time (sim seconds)

# --- Load Balancing ---
LOAD_BALANCE_INTERVAL = 1.0    # How often nodes check for load balancing (seconds)

# --- Campus Layout (node_id -> (x, y) position in meters) ---
CAMPUS_LAYOUT = {
    "library":     (100, 200),
    "hostel_a":    (300, 350),
    "hostel_b":    (350, 150),
    "cafeteria":   (200, 100),
    "lab_block":   (150, 300),
    "admin":       (250, 250),
    "sports":      (400, 300),
    "auditorium":  (50, 150),
    "gate":        (450, 200),
    "garden":      (200, 200),
}

# Node-specific bandwidth overrides (node_id -> mu)
NODE_MU_OVERRIDES = {
    "library":   150.0,
    "hostel_a":  120.0,
    "hostel_b":  120.0,
    "lab_block":  130.0,
}

# Node-specific traffic overrides (node_id -> base_lambda)
NODE_LAMBDA_OVERRIDES = {
    "library":   70.0,
    "hostel_a":  65.0,
    "hostel_b":  60.0,
}

# Connection range — nodes within this distance are linked
CONNECTION_RANGE = 180.0
