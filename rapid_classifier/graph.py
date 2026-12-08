"""Native graph with background layout and visible-only thumbnail decoding."""
import math
import hashlib
from collections import OrderedDict,defaultdict
from PySide6.QtCore import Qt,QRectF,Signal,QTimer,QThreadPool
from PySide6.QtGui import QColor,QPen,QPainter,QPixmap
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLineEdit,QCheckBox,QLabel,QGraphicsView,QGraphicsScene,QGraphicsObject
from .ui_common import button
from .workers import Task,qimage
from .media import read_photo,video_frame

def graph_data(catalog,focus=None,search=''):
    rows=catalog.query([focus] if focus else [])
    tags=catalog.tags(); paths=catalog.tag_paths()
    with catalog.connect() as db:
        relations=[tuple(r) for r in db.execute('SELECT media_id,tag_id FROM media_tags')]
        cached={r['id']:(r['x'],r['y']) for r in db.execute('SELECT * FROM graph_positions')}
    if search:
        word=search.casefold(); matching_tags={k for k,v in paths.items() if word in v.casefold()}
        matching_media={m for m,t in relations if t in matching_tags}
        rows=[r for r in rows if word in r['path'].casefold() or r['id'] in matching_media]
    media_ids={r['id'] for r in rows}
    relations=[(m,t) for m,t in relations if m in media_ids]
    visible_tags={t for _,t in relations}
    by_id={t['id']:t for t in tags}
    if not focus and not search: visible_tags.update(by_id)
    if focus: visible_tags.add(focus)
    for tag in list(visible_tags):
        parent=by_id.get(tag,{}).get('parent_id')
        while parent:
            visible_tags.add(parent); parent=by_id.get(parent,{}).get('parent_id')
    nodes={}
    for t in tags:
        if t['id'] in visible_tags: nodes['tag:'+t['id']]={'kind':'tag','id':t['id'],'label':paths[t['id']]}
    for row in rows: nodes['media:'+row['id']]={'kind':'media','id':row['id'],'label':row['path'],'media_kind':row['kind']}
    edges=[('media:'+m,'tag:'+t) for m,t in relations]
    edges += [('tag:'+t['parent_id'],'tag:'+t['id']) for t in tags if t['id'] in visible_tags and t['parent_id'] in visible_tags]
    return nodes,edges,cached

def calculate_layout(nodes,edges,cached):
    positions={key:cached[key] for key in nodes if key in cached}
    tag_keys=[key for key,node in nodes.items() if node['kind']=='tag']
    radius=max(150,len(tag_keys)*35)
    for n,key in enumerate(tag_keys):
        positions.setdefault(key,(math.cos(n/max(1,len(tag_keys))*math.tau)*radius,math.sin(n/max(1,len(tag_keys))*math.tau)*radius))
    links=defaultdict(list)
    for a,b in edges:
        if a.startswith('media:'): links[a].append(b)
    for key,node in nodes.items():
        if key in positions: continue
        neighbors=[positions[t] for t in links[key] if t in positions]
        x=sum(p[0] for p in neighbors)/len(neighbors) if neighbors else 0
        y=sum(p[1] for p in neighbors)/len(neighbors) if neighbors else radius+300
        seed=int(hashlib.sha256(key.encode()).hexdigest()[:12],16)
        angle=(seed%10000)/10000*math.tau
        spread=max(80,min(800,round(math.sqrt(len(nodes))*20)))
        distance=100+(seed%spread)
        positions[key]=(x+math.cos(angle)*distance,y+math.sin(angle)*distance)
    # Spatially bucketed collision separation avoids an N-squared force simulation.
    movable=[k for k in nodes if k not in cached]
    for _ in range(24):
        buckets=defaultdict(list)
        for key,(x,y) in positions.items(): buckets[(int(x//150),int(y//150))].append(key)
        next_positions=dict(positions)
        for key in movable:
            x,y=positions[key]; dx=dy=0
            bx,by=int(x//150),int(y//150)
            for xx in (bx-1,bx,bx+1):
                for yy in (by-1,by,by+1):
                    for other in buckets[(xx,yy)]:
                        if key==other: continue
                        ox,oy=positions[other]; vx,vy=x-ox,y-oy; length=max(1,math.hypot(vx,vy))
                        if length<130: dx+=vx/length*(130-length)*.25; dy+=vy/length*(130-length)*.25
            next_positions[key]=(x+dx,y+dy)
        positions=next_positions
    return positions

class GraphNode(QGraphicsObject):
    clicked=Signal(str,str)
    def __init__(self,data):
        super().__init__(); self.data=data; self.image=None; self.setToolTip(data['label']); self.setCursor(Qt.CursorShape.PointingHandCursor)
    def boundingRect(self): return QRectF(-55,-42,110,84)
    def paint(self,painter,option,widget):
        tag=self.data['kind']=='tag'
        painter.setPen(QPen(QColor('#7abfff' if tag else '#63768f'),1.5)); painter.setBrush(QColor('#284363' if tag else '#202c3c'))
        painter.drawRoundedRect(self.boundingRect(),16 if tag else 5,16 if tag else 5)
        if self.image is not None: painter.drawPixmap(-48,-36,96,58,self.image)
        painter.setPen(QColor('#e5edf8'))
        text=self.data['label'].split(' / ')[-1] if tag else self.data['label'].replace('\\','/').split('/')[-1]
        rect=QRectF(-50,-35,100,70) if tag else QRectF(-50,24,100,16)
        painter.drawText(rect,Qt.AlignmentFlag.AlignCenter,text[:18])
    def mousePressEvent(self,event):
        self.clicked.emit(self.data['kind'],self.data['id']); event.accept()

class GraphView(QGraphicsView):
    def __init__(self,scene):
        super().__init__(scene); self.setRenderHint(QPainter.RenderHint.Antialiasing); self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
    def wheelEvent(self,event):
        factor=1.15 if event.angleDelta().y()>0 else 1/1.15
        if .04<self.transform().m11()*factor<8: self.scale(factor,factor)

class TagGraph(QWidget):
    media_selected=Signal(str)
    tag_selected=Signal(str)
    def __init__(self,catalog):
        super().__init__(); self.catalog=catalog; self.focus=None; self.generation=0; self.jobs=set(); self.nodes={}; self.cache=OrderedDict(); self.pending=set()
        self.pool=QThreadPool(self); self.pool.setMaxThreadCount(2)
        layout=QVBoxLayout(self); top=QHBoxLayout()
        self.search=QLineEdit(); self.search.setPlaceholderText('Search graph tags or filenames'); top.addWidget(self.search,1)
        self.all_media=QCheckBox('All media'); self.all_media.setChecked(True); top.addWidget(self.all_media)
        top.addWidget(button('Refresh graph',self.reload)); top.addWidget(button('Fit view',self.fit)); layout.addLayout(top)
        self.scene=QGraphicsScene(self); self.scene.setBackgroundBrush(QColor('#101722')); self.view=GraphView(self.scene); layout.addWidget(self.view,1)
        self.label=QLabel('Click a tag to expand its neighborhood; click an image to review it.'); layout.addWidget(self.label)
        self.all_media.toggled.connect(self.reload)
        self.search.returnPressed.connect(self.reload)
        self.timer=QTimer(self); self.timer.setInterval(200); self.timer.timeout.connect(self.load_visible); self.timer.start()
    def background(self,fn,done):
        task=Task(fn); self.jobs.add(task); task.signals.result.connect(done); task.signals.error.connect(lambda e:self.label.setText(e))
        task.signals.done.connect(lambda:self.jobs.discard(task)); self.pool.start(task)
    def reload(self,*args):
        self.generation+=1; gen=self.generation; catalog=self.catalog; focus=None if self.all_media.isChecked() else self.focus; search=self.search.text()
        self.label.setText('Calculating graph layout…')
        def build():
            nodes,edges,cached=graph_data(catalog,focus,search); positions=calculate_layout(nodes,edges,cached)
            with catalog.connect() as db: db.executemany('INSERT OR REPLACE INTO graph_positions VALUES(?,?,?)',[(k,*v) for k,v in positions.items()])
            return nodes,edges,positions
        self.background(build,lambda result:self.built(gen,result))
    def built(self,gen,result):
        if gen!=self.generation: return
        nodes,edges,positions=result; self.scene.clear(); self.nodes={}; self.pending.clear()
        for a,b in edges:
            if a in positions and b in positions:
                x,y=positions[a]; xx,yy=positions[b]; self.scene.addLine(x,y,xx,yy,QPen(QColor('#3f536d'),1))
        for key,data in nodes.items():
            node=GraphNode(data); node.setPos(*positions[key]); node.clicked.connect(self.clicked); self.scene.addItem(node); self.nodes[key]=node
        self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-80,-80,80,80)); self.fit()
        self.label.setText(f'{len(nodes)} nodes • {len(edges)} links • thumbnails load only in view')
    def fit(self):
        if self.nodes:
            self.view.fitInView(self.scene.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)
            if len(self.nodes)<50 and self.view.transform().m11()<.5:
                self.view.scale(.5/self.view.transform().m11(),.5/self.view.transform().m11())
    def clicked(self,kind,identity):
        if kind=='media': self.media_selected.emit(identity)
        else:
            self.focus=identity; self.all_media.blockSignals(True); self.all_media.setChecked(False); self.all_media.blockSignals(False)
            self.tag_selected.emit(identity); self.reload()
    def load_visible(self):
        if not self.isVisible(): return
        if self.view.transform().m11()<.3:
            for node in self.nodes.values():
                if node.image is not None: node.image=None; node.update()
            return
        viewport=self.view.mapToScene(self.view.viewport().rect()).boundingRect()
        visible={key for key,node in self.nodes.items() if node.data['kind']=='media' and viewport.intersects(node.sceneBoundingRect())}
        for key,node in self.nodes.items():
            if key not in visible and node.image is not None: node.image=None; node.update()
        for key in visible:
            node=self.nodes[key]
            if node.image is not None: continue
            if key in self.cache:
                node.image=self.cache[key]; node.update(); self.cache.move_to_end(key); continue
            if key in self.pending or len(self.pending)>=2: continue
            self.pending.add(key); gen=self.generation; data=dict(node.data)
            def load(data=data):
                try: return qimage(read_photo(data['label'],160)[0] if data['media_kind']=='photo' else video_frame(data['label'],0,160))
                except Exception: return None
            self.background(load,lambda image,k=key,g=gen:self.thumbnail(k,g,image))
    def thumbnail(self,key,gen,image):
        if gen!=self.generation: return
        self.pending.discard(key); self.cache[key]=QPixmap.fromImage(image) if image is not None else None
        while len(self.cache)>128: self.cache.popitem(last=False)
        if key in self.nodes: self.nodes[key].image=self.cache[key]; self.nodes[key].update()
    def stop(self):
        self.timer.stop(); self.generation+=1; self.pool.clear(); self.pool.waitForDone()
