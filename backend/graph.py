from collections import deque
import networkx as nx


def expand_bfs(nodes, edges, seeds, depth=2, max_nodes=80, max_edges=150):
    index = {node['id']: node for node in nodes}
    graph = nx.Graph()
    graph.add_nodes_from(index)
    graph.add_edges_from((e['source'], e['target']) for e in edges if e['source'] in index and e['target'] in index)
    distances, queue, truncated = {}, deque(), False
    for seed in dict.fromkeys(seeds):
        if seed in index:
            if len(distances) >= max_nodes:
                truncated = True
                continue
            distances[seed] = 0
            queue.append(seed)
    while queue:
        current = queue.popleft()
        if distances[current] >= depth:
            continue
        for neighbor in sorted(graph.neighbors(current)):
            if neighbor in distances:
                continue
            if len(distances) >= max_nodes:
                truncated = True
                continue
            distances[neighbor] = distances[current] + 1
            queue.append(neighbor)
    candidates = [e for e in edges if e['source'] in distances and e['target'] in distances]
    return {'nodes': [index[x] for x in distances], 'edges': candidates[:max_edges],
            'distances': distances, 'truncated': truncated or len(candidates) > max_edges}
