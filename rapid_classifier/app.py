import sys
import threading
from pathlib import Path
from PySide6.QtCore import Qt,QUrl,QTimer,QThreadPool,QEvent,QSize,QStringListModel
from PySide6.QtGui import QPixmap,QIcon,QShortcut,QKeySequence
from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput,QVideoSink
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QLabel,
    QFileDialog,QMessageBox,QLineEdit,QComboBox,QCheckBox,QListWidget,QListWidgetItem,QScrollArea,
    QCompleter,QSizePolicy,QAbstractSpinBox,QSlider,QDialog,QFormLayout,QDialogButtonBox,QStackedWidget,QProgressBar)
from .copy_export import selection,copy_selection
from .catalog import Catalog
from .model import PHOTOS,VIDEOS,discover
from .media import read_photo,video_frame
from .workers import Task,PreviewLoader,qimage
from .widgets import Canvas,Filmstrip
from .ui_common import STYLE,button
from .graph import TagGraph

class ClassifierWindow(QMainWindow):
    def __init__(self,path=None):
        super().__init__()
        self.setWindowTitle('Rapid Media Classifier'); self.resize(1380,820)
        self.catalog=Catalog(path or Path(__file__).resolve().parent.parent/'.state/catalog.sqlite')
        self.item=None; self.rows=[]; self.syncing=False; self.jobs=set(); self.icons={}; self.thumb_pending=set(); self.epoch=0
        self.export_cancel=None; self.closing=False
        self.pool=QThreadPool(self); self.pool.setMaxThreadCount(2)
        self.loader=PreviewLoader(self); self.loader.ready.connect(self.preview_ready)
        self.player=QMediaPlayer(self); self.audio=QAudioOutput(self); self.player.setAudioOutput(self.audio)
        self.sink=QVideoSink(self); self.player.setVideoSink(self.sink); self.sink.videoFrameChanged.connect(self.video_ready)
        self.player.positionChanged.connect(self.position_changed)
        self.player.errorOccurred.connect(lambda _,text:self.statusBar().showMessage(text,15000))
        self.build_ui(); self.refresh_tags(); self.refresh_media()
        self.thumb_timer=QTimer(self); self.thumb_timer.setInterval(150); self.thumb_timer.timeout.connect(self.thumbnails); self.thumb_timer.start()
        QApplication.instance().installEventFilter(self)

    def build_ui(self):
        center=QWidget(); self.setCentralWidget(center); root=QVBoxLayout(center)
        top=QHBoxLayout(); title=QLabel('MEDIA CLASSIFIER'); title.setObjectName('title'); top.addWidget(title)
        self.new_catalog_shortcut=QShortcut(QKeySequence('Ctrl+N'),self); self.new_catalog_shortcut.activated.connect(self.new_catalog)
        for text,fn in [('New catalog',self.new_catalog),('Add folder',self.import_folder),('Add files',self.add_files),('Open catalog',self.open_catalog)]: top.addWidget(button(text,fn))
        top.addStretch(); root.addLayout(top)
        self.topbar=top
        top.addWidget(button('Export current selection',self.export_selection))
        self.body=QStackedWidget(); root.addWidget(self.body,1)
        review=QWidget(); middle=QHBoxLayout(review)
        self.canvas=Canvas(); self.canvas.message='Import media to start tagging'
        middle.addWidget(self.canvas,1)
        sidebar=QWidget(); side=QVBoxLayout(sidebar)
        side.addWidget(QLabel('TAGS FOR CURRENT MEDIA'))
        self.input=QLineEdit(); self.input.setPlaceholderText('Type one or more tags, separated by commas')
        self.tag_completion_model=QStringListModel(self)
        self.tag_completer=QCompleter(self.tag_completion_model,self.input)
        self.tag_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.input.setCompleter(self.tag_completer)
        self.review_queued=False
        self.input.returnPressed.connect(self.queue_review_next); side.addWidget(self.input)
        self.parent_tag=QComboBox(); side.addWidget(QLabel('Optional parent for new tags')); side.addWidget(self.parent_tag)
        side.addWidget(button('Add typed tags',self.commit_tags))
        self.tag_list=QListWidget(); self.tag_list.setMinimumHeight(160); self.tag_list.itemChanged.connect(self.tag_checked); side.addWidget(self.tag_list,1)
        self.reviewed=QCheckBox('Reviewed'); self.reviewed.toggled.connect(self.review_checked); side.addWidget(self.reviewed)
        self.side_layout=side
        side.addWidget(button('Edit tag hierarchy…',self.edit_hierarchy))
        side.addWidget(QLabel('FILTER BY ONE OR MORE TAGS'))
        self.filter_tags=QListWidget(); self.filter_tags.setMinimumHeight(130); self.filter_tags.itemChanged.connect(self.filter_changed)
        side.addWidget(self.filter_tags)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(sidebar); scroll.setFixedWidth(320)
        middle.addWidget(scroll); self.body.addWidget(review)
        self.video_panel=QWidget(); vr=QHBoxLayout(self.video_panel)
        vr.addWidget(button('Play / pause · Space',self.play_pause))
        self.seekbar=QSlider(Qt.Orientation.Horizontal); self.seekbar.setRange(0,1000); self.seekbar.sliderMoved.connect(self.seek)
        vr.addWidget(self.seekbar,1); self.timestamp=QLabel(); vr.addWidget(self.timestamp)
        root.addWidget(self.video_panel); self.video_panel.hide()
        nav=QHBoxLayout()
        nav.addWidget(button('← Previous',lambda:self.navigate(-1))); nav.addWidget(button('Review & next ↵',self.review_next,True)); nav.addWidget(button('Next →',lambda:self.navigate(1)))
        self.filename=QLabel(); self.filename.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred); nav.addWidget(self.filename,1)
        self.counter=QLabel(); nav.addWidget(self.counter); root.addLayout(nav)
        self.strip=Filmstrip(); self.strip.setDragEnabled(False); self.strip.setAcceptDrops(False); self.strip.setIconSize(QSize(96,68))
        self.strip.currentRowChanged.connect(self.row_selected); root.addWidget(self.strip)
        self.footer=QLabel('Tags save automatically. Originals are never renamed or moved.'); root.addWidget(self.footer)
        self.root_layout=root
        self.export_progress=QProgressBar(); root.addWidget(self.export_progress); self.export_progress.hide()
        self.cancel_export=button('Cancel copy',lambda:self.export_cancel.set() if self.export_cancel else None)
        root.addWidget(self.cancel_export); self.cancel_export.hide()
        self.graph=TagGraph(self.catalog); self.body.addWidget(self.graph)
        self.graph.media_selected.connect(self.graph_media); self.graph.tag_selected.connect(self.graph_tag)
        self.topbar.addWidget(button('Tag graph',self.show_graph)); self.topbar.addWidget(button('Review',lambda:self.body.setCurrentIndex(0)))
        filters=QHBoxLayout()
        self.search=QLineEdit(); self.search.setPlaceholderText('Search filenames')
        self.search_timer=QTimer(self); self.search_timer.setSingleShot(True); self.search_timer.setInterval(250); self.search_timer.timeout.connect(self.filter_changed)
        self.search.textChanged.connect(lambda:self.search_timer.start())
        filters.addWidget(self.search,1)
        self.filter_mode=QComboBox(); self.filter_mode.addItems(['Any','All']); filters.addWidget(QLabel('Match')); filters.addWidget(self.filter_mode)
        self.filter_kind=QComboBox(); self.filter_kind.addItems(['All media','Photos','Videos']); filters.addWidget(self.filter_kind)
        self.filter_review=QComboBox(); self.filter_review.addItems(['All','Reviewed','Unreviewed']); filters.addWidget(self.filter_review)
        self.untagged=QCheckBox('Untagged'); filters.addWidget(self.untagged)
        filters.addWidget(button('Clear filters',self.clear_filters))
        for combo in (self.filter_mode,self.filter_kind,self.filter_review): combo.currentIndexChanged.connect(self.filter_changed)
        self.untagged.toggled.connect(self.filter_changed)
        root.insertLayout(1,filters)

    def error(self,text): QMessageBox.warning(self,'Media Classifier',str(text))
    def background(self,fn,done,error=None):
        task=Task(fn); self.jobs.add(task); task.signals.result.connect(done); task.signals.error.connect(error or self.error)
        task.signals.done.connect(lambda:self.jobs.discard(task)); self.pool.start(task)

    def refresh_tags(self):
        self.syncing=True
        paths=self.catalog.tag_paths(); selected=set(self.catalog.assigned(self.item.id)) if self.item else set()
        parent=self.parent_tag.currentData(); self.parent_tag.clear(); self.parent_tag.addItem('(No parent)',None)
        self.tag_list.clear()
        filtered={self.filter_tags.item(n).data(Qt.ItemDataRole.UserRole) for n in range(self.filter_tags.count()) if self.filter_tags.item(n).checkState()==Qt.CheckState.Checked}
        self.filter_tags.blockSignals(True); self.filter_tags.clear()
        for identity,path in sorted(paths.items(),key=lambda v:v[1].casefold()):
            self.parent_tag.addItem(path,identity)
            entry=QListWidgetItem(path); entry.setData(Qt.ItemDataRole.UserRole,identity)
            entry.setFlags(entry.flags()|Qt.ItemFlag.ItemIsUserCheckable)
            entry.setCheckState(Qt.CheckState.Checked if identity in selected else Qt.CheckState.Unchecked)
            self.tag_list.addItem(entry)
            filtered_entry=QListWidgetItem(path); filtered_entry.setData(Qt.ItemDataRole.UserRole,identity)
            filtered_entry.setFlags(filtered_entry.flags()|Qt.ItemFlag.ItemIsUserCheckable)
            filtered_entry.setCheckState(Qt.CheckState.Checked if identity in filtered else Qt.CheckState.Unchecked)
            self.filter_tags.addItem(filtered_entry)
        self.filter_tags.blockSignals(False)
        self.parent_tag.setCurrentIndex(max(0,self.parent_tag.findData(parent)))
        self.tag_completion_model.setStringList(list(paths.values()))
        self.syncing=False

    def selected_tags(self):
        return [self.tag_list.item(n).data(Qt.ItemDataRole.UserRole) for n in range(self.tag_list.count()) if self.tag_list.item(n).checkState()==Qt.CheckState.Checked]

    def commit_tags(self,reviewed=None):
        if not self.item: return True
        chosen=set(self.selected_tags()); text=self.input.text().strip()
        try:
            paths={v.casefold():k for k,v in self.catalog.tag_paths().items()}
            for name in [part.strip() for part in text.split(',') if part.strip()]:
                identity=paths.get(name.casefold())
                if identity is None: identity=self.catalog.create_tag(name,self.parent_tag.currentData())
                chosen.add(identity)
            self.catalog.assign(self.item.id,chosen,reviewed)
            if reviewed is not None: self.item.reviewed=reviewed
            self.input.clear(); self.refresh_tags(); self.update_labels()
            return True
        except Exception as exc: self.error(exc); return False

    def tag_checked(self,entry):
        if not self.syncing and self.item: self.catalog.assign(self.item.id,self.selected_tags())
    def review_checked(self,value):
        if not self.syncing and self.item: self.commit_tags(value)

    def query_rows(self):
        selected=[self.filter_tags.item(n).data(Qt.ItemDataRole.UserRole) for n in range(self.filter_tags.count()) if self.filter_tags.item(n).checkState()==Qt.CheckState.Checked]
        return self.catalog.query(selected,self.filter_mode.currentText(),['All','photo','video'][self.filter_kind.currentIndex()],
                                  self.filter_review.currentText(),self.untagged.isChecked(),self.search.text())
    def filter_changed(self,*args):
        if self.syncing: return
        if self.commit_tags(): self.refresh_media()
    def clear_filters(self):
        self.syncing=True
        for n in range(self.filter_tags.count()): self.filter_tags.item(n).setCheckState(Qt.CheckState.Unchecked)
        self.filter_mode.setCurrentIndex(0); self.filter_kind.setCurrentIndex(0); self.filter_review.setCurrentIndex(0); self.untagged.setChecked(False); self.search.clear()
        self.syncing=False; self.refresh_media()
    def edit_hierarchy(self):
        tags=self.catalog.tags(); paths=self.catalog.tag_paths()
        if not tags: self.statusBar().showMessage('Create a tag first.',10000); return
        dialog=QDialog(self); dialog.setWindowTitle('Edit tag name and parent'); form=QFormLayout(dialog)
        choice=QComboBox(); parent=QComboBox(); parent.addItem('(No parent)',None); name=QLineEdit()
        for tag in tags: choice.addItem(paths[tag['id']],tag['id']); parent.addItem(paths[tag['id']],tag['id'])
        def selected():
            tag=next(t for t in tags if t['id']==choice.currentData()); name.setText(tag['name']); parent.setCurrentIndex(max(0,parent.findData(tag['parent_id'])))
        choice.currentIndexChanged.connect(selected); selected()
        form.addRow('Tag',choice); form.addRow('Name',name); form.addRow('Parent',parent)
        actions=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel); actions.accepted.connect(dialog.accept); actions.rejected.connect(dialog.reject); form.addRow(actions)
        if dialog.exec():
            try: self.catalog.edit_tag(choice.currentData(),name.text(),parent.currentData()); self.refresh_tags(); self.refresh_media()
            except Exception as exc: self.error(exc)
    def show_graph(self):
        self.commit_tags(); self.player.pause(); self.graph.catalog=self.catalog; self.body.setCurrentWidget(self.graph); self.graph.reload()
    def graph_tag(self,identity):
        self.syncing=True
        for n in range(self.filter_tags.count()):
            entry=self.filter_tags.item(n); entry.setCheckState(Qt.CheckState.Checked if entry.data(Qt.ItemDataRole.UserRole)==identity else Qt.CheckState.Unchecked)
        self.syncing=False; self.refresh_media()
    def graph_media(self,identity):
        self.clear_filters(); self.refresh_media(identity); self.body.setCurrentIndex(0)
    def refresh_media(self,preferred=None):
        self.rows=self.query_rows()
        self.strip.blockSignals(True); self.strip.clear()
        for n,row in enumerate(self.rows):
            entry=QListWidgetItem(f'{n+1:03d}  {Path(row["path"]).name[:15]}')
            entry.setData(Qt.ItemDataRole.UserRole,row['id']); entry.setToolTip(row['path']); entry.setSizeHint(QSize(115,98))
            if row['id'] in self.icons: entry.setIcon(self.icons[row['id']])
            self.strip.addItem(entry)
        self.strip.blockSignals(False)
        preferred=preferred or (self.item.id if self.item else self.catalog.preference('current'))
        index=next((n for n,row in enumerate(self.rows) if row['id']==preferred),0)
        if self.rows: self.select(index)
        else:
            self.player.stop(); self.player.setSource(QUrl()); self.item=None; self.canvas.item=None; self.canvas.image=None
            self.canvas.message='No media matches this view'; self.canvas.update(); self.video_panel.hide(); self.refresh_tags(); self.update_labels()

    def select(self,index):
        if not 0<=index<len(self.rows): return
        self.player.stop(); self.player.setSource(QUrl())
        self.item=self.catalog.item(self.rows[index]['id']); self.canvas.item=self.item; self.canvas.image=None; self.canvas.message='Loading…'; self.canvas.update()
        self.catalog.set_preference('current',self.item.id)
        self.strip.blockSignals(True); self.strip.setCurrentRow(index); self.strip.scrollToItem(self.strip.item(index)); self.strip.blockSignals(False)
        self.syncing=True; self.reviewed.setChecked(self.item.reviewed); self.syncing=False
        self.refresh_tags(); self.update_labels(); self.video_panel.setVisible(self.item.kind=='video')
        neighbors=[self.item]+[self.catalog.item(self.rows[n]['id']) for n in (index+1,index-1) if 0<=n<len(self.rows)]
        self.loader.navigate(neighbors)
        if self.item.kind=='video' and Path(self.item.path).exists(): self.player.setSource(QUrl.fromLocalFile(self.item.path))

    def row_selected(self,index):
        if not self.syncing and index>=0:
            if self.commit_tags(): self.select(index)
    def navigate(self,delta):
        if not self.rows: return
        if self.commit_tags(): self.select(max(0,min(len(self.rows)-1,self.strip.currentRow()+delta)))
    def review_next(self):
        if not self.item: return
        index=self.strip.currentRow()
        if not self.commit_tags(True): return
        next_id=self.rows[index+1]['id'] if index+1<len(self.rows) else self.item.id
        self.refresh_media(next_id)
    def queue_review_next(self):
        # Let Qt finish delivering the completion/Return event before rebuilding lists.
        if self.review_queued: return
        self.review_queued=True; identity=self.item.id if self.item else None
        def advance():
            self.review_queued=False
            if self.closing or not self.item or self.item.id!=identity: return
            self.tag_completer.popup().hide(); self.review_next(); self.input.setFocus()
        QTimer.singleShot(0,advance)
    def update_labels(self):
        self.filename.setText(Path(self.item.path).name if self.item else 'No media')
        self.counter.setText(f'{self.strip.currentRow()+1 if self.item else 0} / {len(self.rows)}')
        self.footer.setText(f'{len(self.rows)} visible • {len(self.catalog.tags())} tags • {Path(self.catalog.path).name} • saved automatically')

    def preview_ready(self,key,image,info,error):
        if info: self.catalog.metadata(key,*info,error)
        if self.item and self.item.id==key:
            if info: self.item.width,self.item.height,self.item.duration=info
            if self.canvas.image is None or self.item.kind=='photo': self.canvas.image=image
            self.canvas.message=error or ''; self.canvas.update()
    def video_ready(self,frame):
        if self.item and self.item.kind=='video' and frame.isValid(): self.canvas.image=frame.toImage(); self.canvas.update()
    def play_pause(self):
        if self.item and self.item.kind=='video':
            self.player.pause() if self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState else self.player.play()
    def position_changed(self,position):
        self.timestamp.setText(f'{position/1000:.2f} / {self.player.duration()/1000:.2f}s')
        if not self.seekbar.isSliderDown(): self.seekbar.setValue(round(position/max(1,self.player.duration())*1000))
    def seek(self,value): self.player.setPosition(round(value/1000*self.player.duration()))

    def thumbnails(self):
        if len(self.thumb_pending)>=2: return
        rect=self.strip.viewport().rect().adjusted(-150,0,150,0)
        for n,row in enumerate(self.rows):
            key=row['id']
            if key in self.icons or key in self.thumb_pending or not self.strip.visualItemRect(self.strip.item(n)).intersects(rect): continue
            self.thumb_pending.add(key); epoch=self.epoch
            def load(row=row):
                return qimage(read_photo(row['path'],160)[0] if row['kind']=='photo' else video_frame(row['path'],0,160))
            self.background(load,lambda image,k=key,e=epoch:self.thumbnail_ready(k,e,image),lambda error,k=key,e=epoch:self.thumbnail_ready(k,e,None))
            if len(self.thumb_pending)>=2: break
    def thumbnail_ready(self,key,epoch,image):
        if epoch!=self.epoch: return
        self.thumb_pending.discard(key); icon=QIcon(QPixmap.fromImage(image)) if image is not None else QIcon(); self.icons[key]=icon
        for n in range(self.strip.count()):
            if self.strip.item(n).data(Qt.ItemDataRole.UserRole)==key: self.strip.item(n).setIcon(icon)

    def add_paths(self,paths):
        catalog=self.catalog; epoch=self.epoch
        def done(count):
            if epoch!=self.epoch: return
            self.refresh_media(); self.statusBar().showMessage(f'Added {count} files',10000)
        self.background(lambda:catalog.import_paths(paths),done)
    def add_files(self):
        patterns=' '.join('*'+ext for ext in sorted(PHOTOS|VIDEOS))
        paths,_=QFileDialog.getOpenFileNames(self,'Add photos and videos','',f'Media ({patterns});;All files (*)')
        if paths: self.add_paths(paths)
    def import_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'Import media folder')
        if folder:
            catalog=self.catalog; epoch=self.epoch
            self.background(lambda:catalog.import_paths(i.path for i in discover(folder)),lambda count:self.refresh_media() if epoch==self.epoch else None)
    def switch_catalog(self,path):
        if not self.commit_tags(): return
        self.player.stop(); self.player.setSource(QUrl()); self.epoch+=1; self.catalog=Catalog(path); self.item=None
        self.icons.clear(); self.thumb_pending.clear(); self.loader.cache.clear(); self.loader.bytes=0; self.refresh_tags(); self.clear_filters()
        self.body.setCurrentIndex(0); self.setWindowTitle('Rapid Media Classifier • '+Path(path).name)
        self.graph.generation+=1; self.graph.catalog=self.catalog; self.graph.cache.clear()
        self.graph.focus=None; self.graph.search.clear(); self.graph.nodes={}; self.graph.scene.clear()
    def open_catalog(self):
        path,_=QFileDialog.getOpenFileName(self,'Open catalog','','SQLite catalog (*.sqlite *.db)')
        if path:
            try: self.switch_catalog(path)
            except Exception as exc: self.error(exc)
    def new_catalog(self):
        path,_=QFileDialog.getSaveFileName(self,'New catalog','media.sqlite','SQLite catalog (*.sqlite)')
        if path:
            if not Path(path).suffix: path+='.sqlite'
            if Path(path).exists(): self.error('Choose a new catalog filename.'); return
            self.switch_catalog(path)

    def export_selection(self):
        if self.export_cancel or not self.commit_tags(): return
        records=selection(self.catalog,self.query_rows())
        if not records: self.error('No files match the current filters.'); return
        destination=QFileDialog.getExistingDirectory(self,'Copy unchanged originals to folder')
        if not destination: return
        dialog=QDialog(self); dialog.setWindowTitle('Review exact copy selection'); dialog.resize(800,520)
        layout=QVBoxLayout(dialog); label=QLabel(f'Copy {len(records)} originals to {destination}\nExisting files are kept; duplicate names receive a suffix.'); label.setWordWrap(True); layout.addWidget(label)
        listing=QListWidget(); listing.addItems([r['original_path']+'  |  '+', '.join(r['tags']) for r in records]); layout.addWidget(listing)
        actions=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        actions.button(QDialogButtonBox.StandardButton.Ok).setText('Copy these files')
        actions.accepted.connect(dialog.accept); actions.rejected.connect(dialog.reject); layout.addWidget(actions)
        if dialog.exec(): self.start_copy(records,destination)

    def start_copy(self,records,destination):
        self.export_cancel=threading.Event(); cancel=self.export_cancel
        self.export_progress.setRange(0,len(records)); self.export_progress.setValue(0); self.export_progress.show(); self.cancel_export.show()
        task=Task(lambda:None)
        task.fn=lambda:copy_selection(records,destination,cancel,task.signals.progress.emit)
        def finished(result):
            self.export_cancel=None
            if self.closing: return
            self.export_progress.hide(); self.cancel_export.hide()
            rows,manifest=result; failures=sum(bool(r['error']) for r in rows)
            self.statusBar().showMessage(f'Copied {sum(bool(r["exported_path"]) for r in rows)} files; {failures} failures. Manifest: {manifest}',30000)
        def failed(error):
            self.export_cancel=None; self.export_progress.hide(); self.cancel_export.hide()
            if not self.closing: self.error(error)
        self.jobs.add(task); task.signals.result.connect(finished); task.signals.error.connect(failed)
        task.signals.progress.connect(lambda n,total,name,eta:self.export_progress.setValue(n))
        task.signals.done.connect(lambda:self.jobs.discard(task)); self.pool.start(task)

    def eventFilter(self,watched,event):
        if event.type()==QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and watched is self.tag_completer.popup():
            index=self.tag_completer.popup().currentIndex()
            if index.isValid(): self.input.setText(str(index.data()))
            self.tag_completer.popup().hide(); self.queue_review_next(); return True
        if event.type()!=QEvent.Type.KeyPress or QApplication.activeModalWidget() or not self.isActiveWindow(): return super().eventFilter(watched,event)
        if isinstance(QApplication.focusWidget(),(QLineEdit,QComboBox,QAbstractSpinBox,QSlider)): return super().eventFilter(watched,event)
        actions={Qt.Key.Key_Right:lambda:self.navigate(1),Qt.Key.Key_Left:lambda:self.navigate(-1),Qt.Key.Key_Return:self.review_next,
                 Qt.Key.Key_Enter:self.review_next,Qt.Key.Key_Space:self.play_pause}
        if event.key() in actions: actions[event.key()](); return True
        return super().eventFilter(watched,event)
    def closeEvent(self,event):
        self.closing=True
        if self.export_cancel: self.export_cancel.set()
        self.graph.stop()
        self.commit_tags(); self.thumb_timer.stop(); self.player.stop(); self.player.setSource(QUrl()); self.loader.stop(); self.pool.clear(); self.pool.waitForDone()
        QApplication.instance().removeEventFilter(self); event.accept()

def main():
    app=QApplication(sys.argv); app.setApplicationName('RapidMediaClassifier'); app.setStyle('Fusion'); app.setStyleSheet(STYLE)
    window=ClassifierWindow(sys.argv[1] if len(sys.argv)>1 else None); window.show(); sys.exit(app.exec())
