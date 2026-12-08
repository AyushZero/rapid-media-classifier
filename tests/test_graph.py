from rapid_classifier.catalog import Catalog
from rapid_classifier.graph import graph_data,calculate_layout

def test_graph_edges_cached_positions_and_thousand_items(tmp_path):
    db=Catalog(tmp_path/'db.sqlite')
    paths=[]
    for n in range(1000):
        p=tmp_path/f'{n}.jpg'; p.touch(); paths.append(p)
    assert db.import_paths(paths)==1000
    friends=db.create_tag('Friends'); aditi=db.create_tag('Aditi',friends)
    rows=db.all_media()
    with db.connect() as connection: connection.executemany('INSERT INTO media_tags VALUES(?,?)',[(r['id'],aditi) for r in rows])
    nodes,edges,cached=graph_data(db,friends)
    assert len(nodes)==1002 and len(edges)==1001
    positions=calculate_layout(nodes,edges,cached)
    assert len(positions)==1002
    assert calculate_layout(nodes,edges,positions)==positions
    filtered,_,_=graph_data(db,search='999.jpg')
    assert sum(n['kind']=='media' for n in filtered.values())==1
