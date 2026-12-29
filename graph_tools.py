"""Small, deterministic graph filtering and connected-component grouping."""

def graph_view(notes,edges,kind='all',center=None,limit=300):
    if kind not in ('all','link','suggestion') or limit<1: raise ValueError('Invalid graph filter.')
    notes=list(notes); by_id={n['id']:n for n in notes}
    selected=[edge for edge in edges if edge[0] in by_id and edge[1] in by_id and (kind=='all' or edge[2]==kind)]
    if center is not None:
        ids={center}
        for a,b,_,_ in selected:
            if a==center: ids.add(b)
            if b==center: ids.add(a)
        nodes=([by_id[center]] if center in by_id else [])+[n for n in notes if n['id'] in ids and n['id']!=center]
    else: nodes=notes
    nodes=nodes[:limit]; ids={n['id'] for n in nodes}
    selected=[edge for edge in selected if edge[0] in ids and edge[1] in ids]
    parents={nid:nid for nid in ids}
    def root(nid):
        while parents[nid]!=nid:
            parents[nid]=parents[parents[nid]]; nid=parents[nid]
        return nid
    for a,b,_,_ in selected:
        x,y=root(a),root(b)
        if x!=y: parents[y]=x
    groups={}; membership={}
    for node in nodes:
        r=root(node['id'])
        if r not in groups: groups[r]=len(groups)
        membership[node['id']]=groups[r]
    return nodes,selected,membership
