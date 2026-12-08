import json
import threading
from pathlib import Path
from rapid_classifier.catalog import Catalog
from rapid_classifier.copy_export import selection,copy_selection


def test_copy_preserves_sources_duplicates_unicode_and_reports_missing(tmp_path):
    catalog=Catalog(tmp_path/'catalog.sqlite'); sources=[]
    for n in range(2):
        folder=tmp_path/str(n); folder.mkdir(); path=folder/'यादें.jpg'; path.write_bytes(bytes([n])*1000); sources.append(path)
    catalog.import_paths(sources)
    tag=catalog.create_tag('Friends'); catalog.assign(catalog.all_media()[0]['id'],[tag])
    records=selection(catalog,catalog.all_media()); records.append(dict(id='missing',original_path=str(tmp_path/'missing.jpg'),tags=[]))
    output=tmp_path/'export'; output.mkdir(); existing=output/sources[0].name; existing.write_bytes(b'existing')
    results,manifest=copy_selection(records,output,threading.Event())
    assert existing.read_bytes()==b'existing'
    assert len({r['exported_path'] for r in results if r['exported_path']})==2
    for n in range(2):
        assert Path(results[n]['exported_path']).read_bytes()==sources[n].read_bytes()==bytes([n])*1000
    assert results[2]['error'] and json.loads(Path(manifest).read_text(encoding='utf-8'))['files'][0]['tags']==['Friends']
    assert (output/'manifest.csv').exists()


def test_cancel_leaves_no_partial_file_and_writes_manifest(tmp_path):
    source=tmp_path/'a.jpg'; source.write_bytes(b'a'*100)
    cancel=threading.Event(); cancel.set()
    records=[dict(id='a',original_path=str(source),tags=[])]
    results,manifest=copy_selection(records,tmp_path/'out',cancel)
    assert results==[] and not (tmp_path/'out/a.jpg').exists()
    assert json.loads(Path(manifest).read_text())['cancelled']
