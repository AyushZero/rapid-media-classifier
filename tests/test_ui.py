import time
from PIL import Image
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from rapid_classifier.app import ClassifierWindow,STYLE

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
        assert len(w.catalog.assigned(first))==2
        assert w.catalog.item(first).reviewed and w.item.id!=first
        wait(app,lambda:w.canvas.image is not None)
        assert paths[0].exists()
    finally: w.close()
