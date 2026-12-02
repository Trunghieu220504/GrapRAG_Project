def citation_evidence(citation, supports):
    source_nodes = {n['id']: n for n in citation.get('graph', {}).get('nodes', [])}
    source_edges = {e['id']: e for e in citation.get('graph', {}).get('edges', [])}
    selected_nodes, selected_edges, quotes = {}, {}, []
    for support in supports:
        if support.get('citation_id') != citation.get('number'):
            continue
        quote = support.get('quote', '').strip()
        if quote and quote not in citation.get('text', ''):
            raise ValueError('Citation quote is not present in source text')
        if quote:
            quotes.append(quote)
        for identifier in support.get('entity_ids', []):
            if identifier not in source_nodes:
                raise ValueError('Citation references an unknown entity')
            selected_nodes[identifier] = source_nodes[identifier]
        for identifier in support.get('relationship_ids', []):
            if identifier not in source_edges:
                raise ValueError('Citation references an unknown relationship')
            edge = source_edges[identifier]
            selected_edges[identifier] = edge
            for identifier in (edge['source'], edge['target']):
                if identifier not in source_nodes:
                    raise ValueError('Citation relationship has an unknown endpoint')
                selected_nodes[identifier] = source_nodes[identifier]
    return {'support_quote': ' '.join(dict.fromkeys(quotes)),
            'graph': {'nodes': list(selected_nodes.values()), 'edges': list(selected_edges.values())}}
