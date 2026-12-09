import time
from PIL import Image
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from rapid_classifier.app import ClassifierWindow,STYLE

def test_new_catalog_keeps_old_catalog_and_resets_filters(tmp_path,monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from rapid_classifier.catalog import Catalog
    app=QApplication.instance(); path=tmp_path/'old.jpg'; Image.new('RGB',(100,100),'red').save(path)
    old=tmp_path/'old.sqlite'; new=tmp_path/'new.sqlite'; w=ClassifierWindow(old); w.catalog.import_paths([path]); w.refresh_media(); w.show()
    try:
        identity=w.item.id; w.input.setText('Friends'); w.search.setText('old'); w.filter_kind.setCurrentIndex(1)
        monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *args,**kwargs:(str(new),''))
        w.new_catalog(); assert not w.catalog.all_media() and w.search.text()=='' and w.filter_kind.currentIndex()==0
        assert Catalog(old).assigned(identity) and w.item is None and w.strip.count()==0
        w.catalog.import_paths([path]); w.refresh_media(); assert len(w.rows)==1 and len(Catalog(old).all_media())==1
    finally: w.close()

def wait(app,condition):
    end=time.monotonic()+8
    while time.monotonic()<end:
        app.processEvents()
        if condition(): return
        time.sleep(.02)
    assert condition()

def test_keyboard_tags_commit_before_next(tmp_path):
    app=QApplication.instance() or QApplication([]); app.setStyleSheet(STYLE)
    paths=[]
    for n in range(2):
        p=tmp_path/f'{n}.png'; Image.new('RGB',(100,200),'red').save(p); paths.append(p)
    w=ClassifierWindow(tmp_path/'db.sqlite'); w.catalog.import_paths(paths); w.refresh_media(); w.show()
    try:
        first=w.item.id
        w.input.setText('Friends, College'); QTest.keyClick(w.input,Qt.Key.Key_Return)
        wait(app,lambda:w.item.id!=first)
        assert len(w.catalog.assigned(first))==2
        assert w.catalog.item(first).reviewed and w.item.id!=first
        wait(app,lambda:w.canvas.image is not None)
        assert paths[0].exists()
    finally: w.close()


def test_typing_existing_tag_with_autocomplete_then_enter(tmp_path):
    app=QApplication.instance(); paths=[]
    for n in range(4):
        path=tmp_path/f'{n}.png'; Image.new('RGB',(60,90),'orange').save(path); paths.append(path)
    w=ClassifierWindow(tmp_path/'catalog.sqlite'); w.catalog.import_paths(paths); w.refresh_media(); w.show(); w.activateWindow()
    try:
        first=w.item.id; w.input.setFocus(); QTest.keyClicks(w.input,'food, friends'); QTest.keyClick(w.input,Qt.Key.Key_Return)
        wait(app,lambda:w.item.id!=first)
        tags={t['name']:t['id'] for t in w.catalog.tags()}; second=w.item.id
        QTest.keyClicks(w.input,'food'); app.processEvents()
        assert w.input.completer().popup().isVisible()
        QTest.keyClick(w.input,Qt.Key.Key_Return)
        wait(app,lambda:w.item.id!=second)
        assert w.strip.currentRow()==2  # A completion must advance exactly once.
        assert set(w.catalog.assigned(second))=={tags['food']}
        assert w.catalog.item(second).reviewed and len(w.catalog.tags())==2
        third=w.item.id; QTest.keyClicks(w.input,'friends'); app.processEvents()
        popup=w.input.completer().popup(); assert popup.isVisible()
        QTest.keyClick(popup,Qt.Key.Key_Down); QTest.keyClick(popup,Qt.Key.Key_Return)
        wait(app,lambda:w.item.id!=third)
        assert set(w.catalog.assigned(third))=={tags['friends']}
    finally: w.close()


def test_graph_navigation_and_background_copy(tmp_path):
    from rapid_classifier.copy_export import selection
    app=QApplication.instance() or QApplication([])
    source=tmp_path/'original.png'; Image.new('RGB',(100,100),'green').save(source)
    w=ClassifierWindow(tmp_path/'catalog.sqlite'); w.catalog.import_paths([source]); w.refresh_media(); w.show()
    try:
        tag=w.catalog.create_tag('Friends'); w.catalog.assign(w.item.id,[tag]); w.refresh_tags()
        identity=w.item.id; w.show_graph(); wait(app,lambda:len(w.graph.nodes)==2)
        w.graph.clicked('tag',tag); wait(app,lambda:len(w.rows)==1)
        w.graph.clicked('media',identity); assert w.body.currentIndex()==0 and w.item.id==identity
        w.start_copy(selection(w.catalog,w.query_rows()),tmp_path/'export')
        wait(app,lambda:w.export_cancel is None)
        assert (tmp_path/'export/original.png').read_bytes()==source.read_bytes()
        w.input.setText('invalid/name'); errors=[]; w.error=errors.append
        w.review_next(); assert errors and w.input.text()=='invalid/name'
    finally: w.input.clear(); w.close()


def test_native_video_review(tmp_path):
    from rapid_classifier.media import binary,run
    app=QApplication.instance() or QApplication([])
    video=tmp_path/'motion.mp4'
    run([binary('ffmpeg'),'-v','error','-f','lavfi','-i','testsrc2=size=96x64:rate=30:duration=2','-c:v','libx264',str(video)])
    w=ClassifierWindow(tmp_path/'catalog.sqlite'); w.catalog.import_paths([video]); w.refresh_media(); w.show()
    try:
        wait(app,lambda:w.player.duration()>0); w.play_pause()
        wait(app,lambda:w.player.position()>100 and w.canvas.image is not None)
        w.player.pause(); w.seek(500); wait(app,lambda:w.player.position()>=900)
    finally: w.close()
