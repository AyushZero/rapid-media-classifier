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
