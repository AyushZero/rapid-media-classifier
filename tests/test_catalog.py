from pathlib import Path
import pytest
from rapid_classifier.catalog import Catalog

def test_catalog_persists_multitags_without_touching_sources(tmp_path):
    source=tmp_path/'日本.png'; source.write_bytes(b'original')
    db=Catalog(tmp_path/'catalog.sqlite')
    assert db.import_paths([source,source])==1
    person=db.create_tag('Friends')
    a=db.create_tag('Aditi',person)
    b=db.create_tag('College')
    assert db.create_tag('aditi',person)==a
    item=db.all_media()[0]
    db.assign(item['id'],[a,b],reviewed=True)
    reopened=Catalog(tmp_path/'catalog.sqlite')
    assert set(reopened.assigned(item['id']))=={a,b}
    assert reopened.item(item['id']).reviewed
    assert reopened.tag_paths()[a]=='Friends / Aditi'
    assert source.read_bytes()==b'original'

def test_transaction_rolls_back_invalid_assignment(tmp_path):
    source=tmp_path/'a.jpg'; source.touch()
    db=Catalog(tmp_path/'db.sqlite'); db.import_paths([source])
    identity=db.all_media()[0]['id']; tag=db.create_tag('A')
    db.assign(identity,[tag])
    with pytest.raises(Exception): db.assign(identity,['missing'])
    assert db.assigned(identity)==[tag]

def test_hierarchy_queries_and_cycle_protection(tmp_path):
    db=Catalog(tmp_path/'db.sqlite')
    paths=[]
    for n in range(4):
        p=tmp_path/f'{n}.jpg'; p.touch(); paths.append(p)
    db.import_paths(paths); rows=db.all_media()
    friends=db.create_tag('Friends'); aditi=db.create_tag('Aditi',friends); sidd=db.create_tag('Sidd',friends); college=db.create_tag('College')
    db.assign(rows[0]['id'],[aditi,college],True); db.assign(rows[1]['id'],[sidd]); db.assign(rows[2]['id'],[college])
    assert len(db.query([friends]))==2
    assert len(db.query([aditi]))==1
    assert len(db.query([friends,college],mode='Any'))==3
    assert len(db.query([friends,college],mode='All'))==1
    assert len(db.query(untagged=True))==1
    assert len(db.query(review='Reviewed'))==1
    with pytest.raises(ValueError): db.edit_tag(friends,'Friends',aditi)
    db.edit_tag(aditi,'Aditi S',None)
    assert len(db.query([friends]))==1 and db.assigned(rows[0]['id'])
