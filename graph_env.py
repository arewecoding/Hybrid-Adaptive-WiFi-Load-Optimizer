"""
Builds the campus network graph using NetworkX.
Nodes represent router positions; edges connect nodes within range.
"""

import math
import networkx as nx
import config


def distance(pos1, pos2):
    """Euclidean distance between two (x, y) positions."""
    return math.sqrt((pos1[0] - pos2[0]) ** 2 + (pos1[1] - pos2[1]) ** 2)


def build_campus_network():
    """
    Create a NetworkX graph representing the campus Wi-Fi topology.

    Each node has attributes: pos, mu, radius, and the node_id as its key.
    Edges are created between any two nodes within CONNECTION_RANGE of each other,
    with the edge weight set to the Euclidean distance.

    Returns:
        nx.Graph: The campus network graph.
    """
    G = nx.Graph()

    for node_id, pos in config.CAMPUS_LAYOUT.items():
        mu = config.NODE_MU_OVERRIDES.get(node_id, config.DEFAULT_MU)
        G.add_node(node_id, pos=pos, mu=mu, radius=config.DEFAULT_RADIUS)

    nodes = list(G.nodes(data=True))
    for i, (id_a, data_a) in enumerate(nodes):
        for id_b, data_b in nodes[i + 1 :]:
            dist = distance(data_a["pos"], data_b["pos"])
            if dist <= config.CONNECTION_RANGE:
                G.add_edge(id_a, id_b, weight=dist)

    return G


def get_neighbors(G, node_id):
    """Return a list of neighbor node IDs for the given node."""
    return list(G.neighbors(node_id))
