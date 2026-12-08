"""Generate harmless photos, a video, and a hierarchical example catalog."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image,ImageDraw
from rapid_classifier.catalog import Catalog
from rapid_classifier.media import binary,run

root=Path(sys.argv[1] if len(sys.argv)>1 else 'sample-media').resolve(); root.mkdir(parents=True,exist_ok=True)
paths=[]
for n,color in enumerate(['#df8560','#509c95','#7688bd','#b87eab','#c5ab65','#4a8dba']):
    image=Image.new('RGB',(720,480) if n%2 else (480,720),color); draw=ImageDraw.Draw(image)
    draw.text((35,40),f'MEMORY {n+1}',fill='white',font_size=40)
    path=root/f'memory-{n+1}.jpg'; image.save(path); paths.append(path)
path=root/'video.mp4'
run([binary('ffmpeg'),'-y','-v','error','-f','lavfi','-i','testsrc2=size=320x240:rate=30:duration=3','-c:v','libx264',str(path)])
paths.append(path)
catalog=Catalog(root/'demo.sqlite'); catalog.import_paths(paths)
friends=catalog.create_tag('Friends'); aditi=catalog.create_tag('Aditi',friends); sidd=catalog.create_tag('Sidd',friends)
college=catalog.create_tag('College')
for n,row in enumerate(catalog.all_media()): catalog.assign(row['id'],[aditi if n%2 else sidd,college],reviewed=n<3)
print(root/'demo.sqlite')
