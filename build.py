from pathlib import Path
import json,base64
p=Path(__file__).parent
assets={}
for key,name in [('order','order.png'),('dark','visitor-dark.jpg'),('visitor','visitor.jpg')]:
 f=p/'assets'/name;assets[key]='data:image/'+('png' if name.endswith('.png') else 'jpeg')+';base64,'+base64.b64encode(f.read_bytes()).decode()
data='const MODEL='+ (p/'models'/'restore.json').read_text()+';\nconst ASSETS='+json.dumps(assets)+';'
s=(p/'template.html').read_text().replace('/* CSS */',(p/'style.css').read_text()).replace('/* DATA */',data).replace('/* JS */',(p/'app.js').read_text());(p/'index.html').write_text(s)
