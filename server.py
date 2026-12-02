"""NivasConnect multi-resident academic application, with database-backed accounts."""
from fastapi import FastAPI, HTTPException, UploadFile, File, Header, Form, Request
from fastapi.responses import FileResponse
from pathlib import Path
import sqlite3, json, secrets, datetime, io, os, re, threading, base64
from PIL import Image
import numpy as np
import pytesseract
import auth, restoration
from download_models import PACKAGE, sha
PARCEL_MODEL=None
VISION_LOCK=threading.RLock()
from collections import defaultdict
import time
ROOT=Path(__file__).parent; DB=Path(os.getenv('NIVAS_DB_PATH',str(ROOT/'nivas.db'))); DB.parent.mkdir(parents=True,exist_ok=True); lock=threading.RLock(); app=FastAPI(title='NivasConnect',version='2.1'); auth.init(DB)
LOGIN_ATTEMPTS=defaultdict(list)
with auth.connect(DB) as c:
 c.execute('CREATE TABLE IF NOT EXISTS messages_v21(id TEXT PRIMARY KEY, owner TEXT NOT NULL, sender TEXT NOT NULL, sender_role TEXT NOT NULL, body TEXT NOT NULL, arrival_id TEXT NOT NULL, created TEXT NOT NULL, read_at TEXT)')
 c.execute('CREATE TABLE IF NOT EXISTS alerts_v21(id TEXT PRIMARY KEY, recipient TEXT NOT NULL, title TEXT NOT NULL, detail TEXT NOT NULL, created TEXT NOT NULL, read_at TEXT, target TEXT NOT NULL)')

Image.MAX_IMAGE_PIXELS=16_000_000
if os.getenv('TESSERACT_CMD'):pytesseract.pytesseract.tesseract_cmd=os.environ['TESSERACT_CMD']
elif os.name=='nt' and Path(r'C:\Program Files\Tesseract-OCR\tesseract.exe').exists():pytesseract.pytesseract.tesseract_cmd=r'C:\Program Files\Tesseract-OCR\tesseract.exe'
def role(authorization):return auth.role(DB,authorization)
def blank():return {k:[] for k in ('arrivals','orders','services','doorbells','events','notices')}
def state(c,owner):
 row=c.execute('SELECT data FROM households_v2 WHERE owner=?',(owner,)).fetchone()
 return json.loads(row[0]) if row else blank()
def save(c,owner,s):
 c.execute('INSERT INTO households_v2(owner,data) VALUES(?,?) ON CONFLICT(owner) DO UPDATE SET data=excluded.data',(owner,json.dumps(s)))
def users(c,active=False):
 return [auth.view(x) for x in c.execute("SELECT * FROM users_v2 WHERE role='resident'"+(" AND status='active'" if active else "")+" ORDER BY flat,name")]
def public(c,u):
 out=blank();r=u['role'];residents=users(c)
 owners=[u] if r=='resident' else residents
 for person in owners:
  s=state(c,person['id'])
  for k in ('arrivals','orders','services','doorbells','events'):
   for x in s[k]:
    item=dict(x,owner=person['id'],flat=person['flat'])
    if r=='security' and k=='orders':continue
    if r=='security' and k=='arrivals':
     order=next((o for o in s['orders'] if o.get('arrivalId')==x['id']),None)
     if order:item['orderDetails']={key:order.get(key,'') for key in ('platform','orderId','date','time','preference')}
    if k=='arrivals':item['residentName']=person['name']
    if k=='arrivals' and (r=='admin' or (r=='security' and x['status']!='Approved')):item.pop('token',None)
    if r=='security' and k=='services':item.pop('description',None)
    if r=='admin' and k in ('orders','doorbells'):continue
    out[k].append(item)
 for k in ('events','doorbells'):out[k].sort(key=lambda x:x.get('time',''),reverse=True)
 out['notices']=[json.loads(x[0]) for x in c.execute('SELECT data FROM notices_v2 ORDER BY rowid DESC')]
 out['me']=u
 if r in ('security','admin'):out['residents']=[{k:x[k] for k in ('id','name','flat')} for x in residents if x['status']=='active']
 if r=='admin':out['accounts']=[auth.view(x) for x in c.execute('SELECT * FROM users_v2 ORDER BY role,flat,name')]
 out['alerts']=[dict(x) for x in c.execute('SELECT * FROM alerts_v21 WHERE recipient=? ORDER BY rowid DESC LIMIT 150',(u['id'],))]
 out['unreadAlerts']=sum(not x['read_at'] for x in out['alerts'])
 if r=='resident':out['unreadMessages']=c.execute("SELECT count(*) FROM messages_v21 WHERE owner=? AND sender_role='security' AND read_at IS NULL",(u['id'],)).fetchone()[0]
 elif r=='security':out['unreadMessages']=c.execute("SELECT count(*) FROM messages_v21 WHERE sender_role='resident' AND read_at IS NULL").fetchone()[0]
 else:out['unreadMessages']=0
 return out
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')
def local_today():return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5,minutes=30))).date().isoformat()
def new_id():return secrets.token_hex(12).upper()
def require(condition,msg):
 if not condition:raise HTTPException(400,msg)
def check_photo(photo):
 if not photo:return
 require(photo.startswith('data:image/jpeg;base64,') and len(photo)<900000,'Invalid JPEG photo.')
 try:
  raw=base64.b64decode(photo.split(',',1)[1],validate=True)
  with Image.open(io.BytesIO(raw)) as im:
   require(im.format=='JPEG' and im.width*im.height<=16_000_000,'Invalid JPEG photo.');im.verify()
 except HTTPException:raise
 except Exception:raise HTTPException(400,'Invalid JPEG photo.')
def alert(c,recipient,title,detail,target='Activity'):
 c.execute('INSERT INTO alerts_v21 VALUES(?,?,?,?,?,NULL,?)',(new_id(),recipient,title,detail,now(),target))
def notify_roles(c,roles,title,detail,target='Activity'):
 for u in c.execute("SELECT id,role FROM users_v2 WHERE status='active'").fetchall():
  if u['role'] in roles:alert(c,u['id'],title,detail,target)
def sync_links(s):
 for x in s['arrivals']:
  for o in s['orders']:
   if o.get('arrivalId')==x['id']:o['status']=x['status']
  for o in s['services']:
   if o.get('arrivalId')==x['id'] and o['status'] not in ('Completed','Cancelled'):
    o['status']={'Scheduled':'Scheduled','Pending approval':'At gate','Waiting':'At gate','Approved':'Approved','Checked in':'In progress','Checked out':'Awaiting completion','Denied':'Denied','Cancelled':'Cancelled'}.get(x['status'],o['status'])
def action(s,r,a,d,flat):
 def allow(*roles):
  if r not in roles:raise HTTPException(403,'Action not permitted for this role.')
 def lookup(col):
  x=next((x for x in s[col] if x['id']==d.get('id')),None);require(x is not None,'Record not found.');return x
 def event(title,detail):s['events'].insert(0,{'id':new_id(),'title':title,'detail':detail,'time':now()});s['events']=s['events'][:1000]
 def arrival(name,kind,date,time,preference,ref=None):
  x={'id':new_id(),'name':name,'kind':kind,'date':date,'time':time,'flat':flat,'preference':preference,'status':'Scheduled','ref':ref,'token':'','checkin':'','checkout':''};s['arrivals'].insert(0,x);return x
 if a in ('reschedule','cancel'):
  allow('resident','admin');x=lookup('arrivals');require(x['status']=='Scheduled','Only scheduled arrivals may be changed.')
  if a=='cancel':x['status']='Cancelled'
  else:
   require(d.get('date'),'Arrival date required.');x.update(date=d['date'],time=d.get('time',''))
  for k in ('orders','services'):
   for o in s[k]:
    if o.get('arrivalId')==x['id']:
     if a=='reschedule':o.update(date=x['date'],time=x['time'])
     elif k=='services':o['status']='Cancelled'
  event('Arrival '+('cancelled' if a=='cancel' else 'rescheduled'),x['name'])
 elif a=='invite':
  allow('resident');require(d.get('name','').strip() and d.get('date'),'Name and date required.');x=arrival(d['name'][:80],'Guest',d['date'],d.get('time',''),d.get('preference','Ask'));event('Guest scheduled',x['name'])
 elif a=='order':
  allow('resident');require(d.get('platform') and d.get('date'),'Platform and arrival date required.');o={k:str(d.get(k,''))[:300] for k in ('platform','product','orderId','date','time','partner','contact','preference')};o['id']=new_id();x=arrival(o['platform']+' delivery','Delivery',o['date'],o['time'],o['preference'],o['id']);o['arrivalId']=x['id'];s['orders'].insert(0,o);event('Order registered',o['platform'])
 elif a=='service':
  allow('resident');require(d.get('name','').strip(),'Service name required.');o={'id':new_id(),'name':d['name'][:100],'description':str(d.get('description',''))[:500],'date':d.get('date',''),'time':d.get('time',''),'technician':'','status':'Requested','arrivalId':''};s['services'].insert(0,o)
  if o['date']:
   x=arrival(o['name'],'Service',o['date'],o['time'],d.get('preference','Ask'),o['id']);o['arrivalId']=x['id'];o['status']='Scheduled'
  event('Service request created',o['name'])
 elif a=='assign':
  allow('admin');o=lookup('services');require(o['status'] not in ('Completed','Cancelled'),'Service is closed.');require(d.get('date'),'Date required.');o.update(technician=str(d.get('technician',''))[:100],date=d['date'],time=d.get('time',''),status='Scheduled');x=next((x for x in s['arrivals'] if x['id']==o['arrivalId']),None)
  if x:require(x['status']=='Scheduled','Cannot reschedule an active visit.');x.update(date=o['date'],time=o['time'])
  else:x=arrival(o['name'],'Service',o['date'],o['time'],'Ask',o['id']);o['arrivalId']=x['id']
  event('Technician assigned',o['name'])
 elif a=='complete':
  allow('resident','admin');o=lookup('services');require(o['status'] not in ('Completed','Cancelled'),'Service is closed.');o['status']='Completed';o['completedAt']=now();linked=next((x for x in s['arrivals'] if x['id']==o.get('arrivalId')),None)
  if linked and linked['status']=='Scheduled':linked['status']='Cancelled'
  event('Service completed',o['name'])
 elif a=='register':
  allow('security');require(d.get('name','').strip(),'Visitor name required.');kind=d.get('kind','Guest');require(kind in ('Guest','Delivery','Service'),'Invalid arrival type.');x=None
  if d.get('arrivalId'):
   x=next((v for v in s['arrivals'] if v['id']==d['arrivalId'] and v['status']=='Scheduled' and v['kind']==kind and v['date']==local_today()),None);require(x is not None,'Selected schedule is not eligible today.')
  if not x:x=arrival(d['name'][:100],kind,local_today(),'','Ask')
  x['status']='Pending approval';x['arrivedAt']=now();x['declaredName']=d['name'][:100];photo=str(d.get('photo',''));check_photo(photo);x['photo']=photo;x['contact']=str(d.get('contact',''))[:80];event('Visitor at gate',x['name'])
 elif a=='transition':
  x=lookup('arrivals');op=d.get('op');old=x['status']
  if op=='arrive':
   allow('security');require(old=='Scheduled' and x['date']==local_today(),'Only today’s scheduled arrivals can check in.');x['status']='Pending approval';x['arrivedAt']=now();photo=str(d.get('photo',''));check_photo(photo);x['photo']=photo;x['declaredName']=str(d.get('name',x['name']))[:100];event('Arrival at gate',x['name'])
  elif op in ('approve','deny','wait','gate'):
   allow('resident');require(old in ('Pending approval','Waiting'),'No pending request.');require(op!='gate' or x['kind']=='Delivery','Only deliveries can be held at gate.');x['status']={'approve':'Approved','deny':'Denied','wait':'Waiting','gate':'Gate authorised'}[op];
   if op=='approve':x['token']=secrets.token_hex(8).upper();x['tokenExpires']=(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(hours=4)).isoformat()
   event('Resident: '+x['status'],x['name'])
  elif op=='preapprove':
   allow('security');require(old=='Pending approval' and x['date']==local_today() and x['preference'] in ('Pre-approved','Doorstep','Leave at gate'),'Resident pre-authorisation required.');x['status']='Gate authorised' if x['preference']=='Leave at gate' else 'Approved';x['token']=secrets.token_hex(8).upper() if x['status']=='Approved' else '';x['tokenExpires']=(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(hours=4)).isoformat();event('Pre-authorised arrival',x['name'])
  elif op=='checkin':
   allow('security');require(old=='Approved' and bool(x['token']) and secrets.compare_digest(str(d.get('token','')).upper(),x['token']) and (not x.get('tokenExpires') or datetime.datetime.fromisoformat(x['tokenExpires'])>datetime.datetime.now(datetime.timezone.utc)),'Valid, unexpired entry pass required.');x.update(status='Checked in',checkin=now());event('Checked in',x['name'])
  elif op=='receive':
   allow('security');require(old=='Gate authorised','Resident must authorise gate receipt.');x['status']='At security';event('Parcel received at security',x['name'])
  elif op=='collect':
   allow('resident');require(x['kind']=='Delivery' and old in ('At security','At doorstep','Checked in','Awaiting receipt'),'No parcel to confirm.');x['status']='Collected';x['receivedAt']=now();event('Order received and closed',x['name'])
  elif op=='drop':
   allow('resident','security');require(old in ('Checked in','Awaiting receipt') and x['kind']=='Delivery','Delivery must be checked in.');x['status']='At doorstep';event('Doorstep handover confirmed',x['name'])
  elif op=='checkout':
   allow('security');require(old in ('Checked in','At doorstep','Collected') and x['checkin'] and not x['checkout'],'No open check-in.');x['checkout']=now();
   if old=='Checked in':x['status']='Awaiting receipt' if x['kind']=='Delivery' else 'Checked out'
   event('Checked out',x['name'])
  else:raise HTTPException(400,'Unknown transition.')
 elif a=='ring':
  allow('security');linked=next((x for x in s['arrivals'] if x['id']==d.get('arrivalId') and x['status'] in ('Checked in','At doorstep') and not x['checkout']),None);image=str(d.get('image',''));enh=str(d.get('enhanced',''));require(len(image)+len(enh)<1800000,'Image too large.');require(bool(image),'Doorstep photo required.');check_photo(image);check_photo(enh);s['doorbells'].insert(0,{'id':new_id(),'arrivalId':linked['id'] if linked else '', 'name':linked['name'] if linked else 'Unlinked visitor','time':now(),'image':image,'enhanced':enh,'quality':str(d.get('quality','Not assessed'))[:500],'response':'','comparison':str(d.get('comparison',''))[:500],'flat':flat,'arrivalKind':linked['kind'] if linked else '', 'declaredName':linked.get('declaredName','') if linked else '', 'package':str(d.get('package','Not assessed'))[:500]});s['doorbells']=s['doorbells'][:100];event('Doorbell rang',linked['name'] if linked else 'Unlinked visitor')
 elif a=='respond':
  allow('resident');x=lookup('doorbells');require(d.get('response','').strip(),'Response required.');x['response']=d['response'][:200];event('Doorbell response',x['response'])
 elif a=='notice':
  allow('admin');require(d.get('title','').strip() and d.get('body','').strip(),'Title and notice required.');s['notices'].insert(0,{'id':new_id(),'title':d['title'][:100],'body':d['body'][:500],'category':d.get('category','General'),'time':now()});event('Community notice posted',d['title'][:100])
 else:raise HTTPException(400,'Unknown action.')
 sync_links(s)
 return s
@app.get('/')
def home():return FileResponse(ROOT/'index.html')
@app.get('/healthz')
def health():return {'status':'ok','version':'2.1'}
@app.get('/api/capabilities')
def capabilities(authorization:str=Header(default='')):
 role(authorization)
 try:ocr_ok='eng' in pytesseract.get_languages(config='')
 except Exception:ocr_ok=False
 return {'ocr':ocr_ok,'enhancement':True,'yunet':(ROOT/'models'/'face_detection_yunet_2023mar.onnx').is_file(),'sface':(ROOT/'models'/'face_recognition_sface_2021dec.onnx').is_file(),'parcel':(ROOT/'models'/'parcel.pt').is_file() and __import__('importlib').util.find_spec('ultralytics') is not None}
@app.post('/api/login')
def login(d:dict,request:Request):
 key=request.client.host if request.client else 'unknown'; t=time.monotonic()
 with lock:
  if len(LOGIN_ATTEMPTS)>2000:LOGIN_ATTEMPTS.clear()
  LOGIN_ATTEMPTS[key]=[a for a in LOGIN_ATTEMPTS[key] if t-a<60]
  if len(LOGIN_ATTEMPTS[key])>=12:raise HTTPException(429,'Too many sign-in attempts. Try again in one minute.')
  LOGIN_ATTEMPTS[key].append(t)
 result=auth.login(DB,d.get('email',d.get('username')),d.get('password'))
 with lock:LOGIN_ATTEMPTS.pop(key,None)
 return result
@app.post('/api/logout')
def logout(authorization:str=Header(default='')):
 auth.logout(DB,authorization);return {'ok':True}
@app.post('/api/enhance')
def enhance(file:UploadFile=File(...),condition:str=Form(...),authorization:str=Header(default='')):
 role(authorization);b=file.file.read(8_000_001);require(len(b)<=8_000_000,'Maximum image size 8 MB.')
 try:
  with Image.open(io.BytesIO(b)) as im:
   require(im.width*im.height<=16_000_000,'Image dimensions too large.');return restoration.enhance(im,condition)
 except HTTPException:raise
 except Exception as e:raise HTTPException(422,'Enhancement failed: '+str(e)[:150])
@app.post('/api/register',status_code=201)
def register(d:dict,request:Request):
 key='register:'+(request.client.host if request.client else 'unknown');t=time.monotonic()
 with lock,auth.connect(DB) as c:
  if len(LOGIN_ATTEMPTS)>2000:LOGIN_ATTEMPTS.clear()
  LOGIN_ATTEMPTS[key]=[a for a in LOGIN_ATTEMPTS[key] if t-a<60]
  if len(LOGIN_ATTEMPTS[key])>=8:raise HTTPException(429,'Too many registration requests. Try again in one minute.')
  LOGIN_ATTEMPTS[key].append(t);auth.create(c,d);notify_roles(c,('admin',),'Resident registration pending',str(d.get('name',''))[:80]+' · '+str(d.get('flat',''))[:40],'User Management')
 return {'status':'pending','message':'Registration submitted. Administrator approval is required.'}
@app.get('/api/state')
def get_state(authorization:str=Header(default='')):
 u=auth.user(DB,authorization)
 with lock,auth.connect(DB) as c:return public(c,u)
@app.post('/api/profile')
def profile(d:dict,authorization:str=Header(default='')):
 u=auth.user(DB,authorization);name=str(d.get('name','')).strip();require(0<len(name)<=80,'Name required.');pref=d.get('preference',u['preference']);require(pref in ('Ask','Leave at gate','Doorstep'),'Invalid preference.')
 with lock,auth.connect(DB) as c:c.execute('UPDATE users_v2 SET name=?,preference=? WHERE id=?',(name,pref,u['id']))
 return {'ok':True}
@app.post('/api/password')
def password(d:dict,authorization:str=Header(default='')):
 u=auth.user(DB,authorization);p=d.get('password');auth.check_password(p)
 with lock,auth.connect(DB) as c:
  row=c.execute('SELECT * FROM users_v2 WHERE id=?',(u['id'],)).fetchone();old=d.get('current','');require(isinstance(old,str) and len(old)<=256 and secrets.compare_digest(auth.digest(old,row['salt']),row['password_hash']),'Current password incorrect.');salt=secrets.token_hex(16);c.execute('UPDATE users_v2 SET salt=?,password_hash=? WHERE id=?',(salt,auth.digest(p,salt),u['id']));c.execute('DELETE FROM sessions_v2 WHERE user_id=?',(u['id'],))
 return {'ok':True}
@app.post('/api/users')
def manage_users(d:dict,authorization:str=Header(default='')):
 u=auth.user(DB,authorization)
 if u['role']!='admin':raise HTTPException(403,'Administrator only.')
 with lock,auth.connect(DB) as c:
  op=d.get('op')
  if op=='create_security':auth.create(c,d,'security','active')
  else:
   row=c.execute('SELECT * FROM users_v2 WHERE id=?',(d.get('id'),)).fetchone();require(row is not None and row['role']!='admin','Account cannot be modified.')
   if op in ('approve','disable'):
    c.execute('UPDATE users_v2 SET status=? WHERE id=?',('active' if op=='approve' else 'disabled',row['id']));c.execute('DELETE FROM sessions_v2 WHERE user_id=?',(row['id'],));alert(c,row['id'],'Account approved' if op=='approve' else 'Account disabled','Account status updated by administrator.')
   elif op=='reset_password':
    p=d.get('password');auth.check_password(p);salt=secrets.token_hex(16);c.execute('UPDATE users_v2 SET salt=?,password_hash=? WHERE id=?',(salt,auth.digest(p,salt),row['id']));c.execute('DELETE FROM sessions_v2 WHERE user_id=?',(row['id'],))
   else:raise HTTPException(400,'Invalid account operation.')
  return public(c,u)
@app.post('/api/action')
def do_action(d:dict,authorization:str=Header(default='')):
 u=auth.user(DB,authorization);r=u['role'];a=d.get('action');data=d.get('data',{});require(isinstance(data,dict),'Invalid action data.')
 if any(not isinstance(v,str) for k,v in data.items() if k not in ('auto',)):raise HTTPException(400,'Action fields must be text.')
 if 'preference' in data:require(data['preference'] in ('Ask','Pre-approved','Doorstep','Leave at gate'),'Invalid arrival preference.')
 if 'date' in data and data['date']:
  try:datetime.date.fromisoformat(data['date'])
  except (ValueError,TypeError):raise HTTPException(400,'Invalid arrival date.')
 with lock,auth.connect(DB) as c:
  if a=='ring' and r!='security':raise HTTPException(403,'Only the external security doorbell station can ring.')
  if a=='notice':
   if r!='admin':raise HTTPException(403,'Administrator only.')
   temp=action(blank(),r,a,data,'');notice=temp['notices'][0];c.execute('INSERT INTO notices_v2 VALUES(?,?)',(notice['id'],json.dumps(notice)));notify_roles(c,('resident','security'),'Community update',notice['title'],'Community Updates');return public(c,u)
  if r=='resident':owner=u
  else:
   owner=None
   if a in ('register','ring'):
    owner=next((x for x in users(c,True) if x['id']==data.get('owner')),None)
   else:
    col='services' if a in ('assign','complete') else 'doorbells' if a=='respond' else 'arrivals'
    for person in users(c):
     if any(x['id']==data.get('id') for x in state(c,person['id'])[col]):owner=person;break
   require(owner is not None,'Select the resident or a valid record.')
  s=state(c,owner['id'])
  if a=='ring':
   if data.get('arrivalId'):
    require(any(x['id']==data['arrivalId'] and x['status'] in ('Checked in','At doorstep') and not x['checkout'] for x in s['arrivals']),'Active visit not found for this resident.')
   # Run inference on the server, never trust client-supplied predictions.
   raw=data.get('image','');require(bool(raw),'Doorstep photo required.');check_photo(raw)
   try:
    image_bytes=base64.b64decode(raw.split(',',1)[1]);im=Image.open(io.BytesIO(image_bytes));result=restoration.enhance(im,data.get('condition','Low light'))
    data['enhanced']=result['enhanced'];data['quality']=f"CNN brightness {result['input_brightness']}% → {result['output_brightness']}%; {result['quality']}"
   except Exception:raise HTTPException(422,'Image enhancement failed; retake the photo.')
   data['package']='Parcel model unavailable; manual confirmation required.';data['comparison']='No identity comparison performed.'
   try:
    out=detect(UploadFile(file=io.BytesIO(base64.b64decode(data['enhanced'].split(',',1)[1]))),authorization)
    data['quality']+=f"; faces: {out['faceCount']} ({out['faceEngine']})"
    if out['parcelCapable']:data['package']=out['objectEngine']+': '+(', '.join(o['label']+' '+str(round(o['score']*100))+'%' for o in out['objects']) or 'No packages detected')
   except Exception:data['package']='Detector inference unavailable; manual confirmation required.'
   if data.get('reference') and data.get('consent')=='yes':
    check_photo(data['reference'])
    try:
     result=compare(UploadFile(file=io.BytesIO(base64.b64decode(data['reference'].split(',',1)[1]))),UploadFile(file=io.BytesIO(base64.b64decode(data['enhanced'].split(',',1)[1]))),True,authorization)
     data['comparison']=f"Consented reference similarity {result['similarity']}; manual confirmation required."
    except Exception:data['comparison']='Reference comparison unavailable or unsuitable; manual confirmation required.'
   data.pop('reference',None)

  s=action(s,r,a,data,owner['flat']);save(c,owner['id'],s)
  event=s['events'][0];title=event['title'];detail=event['detail'];target='AI Doorbell' if a=='ring' else 'Visitors' if a in ('register','transition') else 'Activity'
  if r!='resident':alert(c,owner['id'],title,detail,target)
  if r=='resident':notify_roles(c,('security',),title,owner['flat']+' · '+detail,'Doorbell Station' if a=='respond' else 'Gate Operations')
  if a in ('service','complete','register','transition','ring','respond'):notify_roles(c,('admin',),title,owner['flat']+' · '+detail,'Activity')
  return public(c,u)
@app.post('/api/suggest')
def suggest(d:dict,authorization:str=Header(default='')):
 u=auth.user(DB,authorization)
 with lock,auth.connect(DB) as c:
  owner=u if u['role']=='resident' else next((x for x in users(c,True) if x['id']==d.get('owner')),None);require(owner is not None,'Choose resident.')
  s=state(c,owner['id']);mode=d.get('mode','door');kind=d.get('kind');name=str(d.get('name','')).lower().strip();candidates=[]
  for x in s['arrivals']:
   ok=(x['status']=='Scheduled' and x['date']==local_today() and (not kind or x['kind']==kind)) if mode=='gate' else (x['status'] in ('Checked in','At doorstep') and not x['checkout'])
   if ok:candidates.append({'id':x['id'],'name':x['name'],'kind':x['kind'],'time':x['time'],'score':int(bool(name and (name in x['name'].lower() or x['name'].lower() in name)))})
  candidates.sort(key=lambda x:x['score'],reverse=True)
  return {'candidates':candidates,'suggested':candidates[0]['id'] if len(candidates)==1 or (len(candidates)>1 and candidates[0]['score']>candidates[1]['score']) else None,'note':'Schedule context only; verify purpose and identity manually.'}
@app.post('/api/ocr')
def ocr(file:UploadFile=File(...),authorization:str=Header(default='')):
 if role(authorization)!='resident':raise HTTPException(403,'Resident only.')
 b=file.file.read(8_000_001);require(len(b)<=8_000_000,'Maximum file size 8 MB.')
 try:
  im=Image.open(io.BytesIO(b));require(im.width*im.height<=16_000_000,'Image dimensions too large.');im.thumbnail((1200,1600));raw=pytesseract.image_to_string(im.convert('L'),lang='eng',config='--oem 1 --psm 6',timeout=60)
 except HTTPException:raise
 except pytesseract.TesseractNotFoundError:raise HTTPException(503,'Install Tesseract OCR and restart the server.')
 except Exception as e:raise HTTPException(422,'OCR failed: '+str(e)[:160])
 return {'text':raw,'engine':'Tesseract 5 LSTM OCR'}
@app.post('/api/detect')
def detect(file:UploadFile=File(...),authorization:str=Header(default='')):
 role(authorization); b=file.file.read(8_000_001);require(len(b)<=8_000_000,'Maximum file size 8 MB.')
 try:
  import cv2
  im=cv2.imdecode(np.frombuffer(b,np.uint8),cv2.IMREAD_COLOR);require(im is not None,'Invalid image.');out={'faceCount':None,'objects':[],'faceEngine':'Not installed','objectEngine':'Not installed','parcelCapable':False,'parcelStatus':'Model unavailable'}
  yunet=ROOT/'models'/'face_detection_yunet_2023mar.onnx'
  if yunet.exists():
   h,w=im.shape[:2]; scale=min(1,960/max(h,w)); im=cv2.resize(im,(max(1,int(w*scale)),max(1,int(h*scale)))) if scale<1 else im; h,w=im.shape[:2]; detector=cv2.FaceDetectorYN.create(str(yunet),'',(w,h));_,faces=detector.detect(im);out.update(faceCount=0 if faces is None else len(faces),faceEngine='YuNet ONNX')
  else:
   gray=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY); cascade=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_default.xml');faces=cascade.detectMultiScale(gray,1.1,4);out.update(faceCount=len(faces),faceEngine='OpenCV Haar (non-DL fallback)')
  weights=ROOT/'models'/'parcel.pt'
  if weights.exists():
   global PARCEL_MODEL
   with VISION_LOCK:
    if PARCEL_MODEL is None:
     require(sha(weights)==PACKAGE[2],'Parcel checkpoint hash differs from the trusted academic artifact.');from ultralytics import YOLO
     PARCEL_MODEL=YOLO(str(weights))
    pred=PARCEL_MODEL.predict(im,verbose=False,device='cpu',imgsz=640,conf=0.30,max_det=20)[0]
   out['objects']=[{'label':str(pred.names[int(box.cls.item())]),'score':round(float(box.conf.item()),3),'bbox':[round(float(v),1) for v in box.xyxy[0].tolist()]} for box in pred.boxes];out['objectEngine']='PackDet YOLO (academic checkpoint)';out['parcelCapable']=True;out['parcelStatus']='Objects detected' if out['objects'] else 'No packages detected at model threshold'
  return out
 except HTTPException:raise
 except Exception as e:raise HTTPException(422,'Detection failed: '+str(e)[:150])

@app.post('/api/compare')
def compare(reference:UploadFile=File(...),capture:UploadFile=File(...),consent:bool=Form(False),authorization:str=Header(default='')):
 role(authorization);require(consent,'Consent for both images is required.')
 import cv2
 det=ROOT/'models'/'face_detection_yunet_2023mar.onnx'; rec=ROOT/'models'/'face_recognition_sface_2021dec.onnx'
 require(det.exists() and rec.exists(),'Optional YuNet and SFace model weights are not installed. See README.')
 try:
  recognizer=cv2.FaceRecognizerSF.create(str(rec),''); features=[]
  for f in (reference,capture):
   b=f.file.read(8_000_001);require(len(b)<=8_000_000,'Maximum image size 8 MB.'); im=cv2.imdecode(np.frombuffer(b,np.uint8),cv2.IMREAD_COLOR);require(im is not None,'Invalid image.'); h,w=im.shape[:2]; scale=min(1,960/max(h,w)); im=cv2.resize(im,(max(1,int(w*scale)),max(1,int(h*scale)))) if scale<1 else im; h,w=im.shape[:2]; detector=cv2.FaceDetectorYN.create(str(det),'',(w,h));_,faces=detector.detect(im);require(faces is not None and len(faces)==1,'Exactly one detectable face required in each photo.');features.append(recognizer.feature(recognizer.alignCrop(im,faces[0])))
  return {'similarity':round(float(recognizer.match(features[0],features[1],cv2.FaceRecognizerSF_FR_COSINE)),4),'status':'Manual confirmation required; not a calibrated identity decision','engine':'YuNet + SFace (one-to-one comparison)' }
 except HTTPException:raise
 except Exception as e:raise HTTPException(422,'Reference comparison failed: '+str(e)[:150])

@app.get('/api/messages')
def messages(owner:str='',authorization:str=Header(default='')):
 u=auth.user(DB,authorization);r=u['role']
 if r not in ('resident','security'):raise HTTPException(403,'Chat is limited to residents and security.')
 if r=='resident':owner=u['id']
 with lock,auth.connect(DB) as c:
  if not owner:
   return {'threads':[dict(x) for x in c.execute("SELECT u.id,u.name,u.flat,(SELECT count(*) FROM messages_v21 m WHERE m.owner=u.id AND m.sender_role='resident' AND m.read_at IS NULL) unread FROM users_v2 u WHERE u.role='resident' AND u.status='active' ORDER BY u.flat,u.name")]}
  require(any(x['id']==owner for x in users(c,True)),'Resident not found.')
  c.execute('UPDATE messages_v21 SET read_at=? WHERE owner=? AND sender_role!=? AND read_at IS NULL',(now(),owner,r))
  return {'messages':[dict(x) for x in c.execute('SELECT * FROM (SELECT *,rowid AS seq FROM messages_v21 WHERE owner=? ORDER BY rowid DESC LIMIT 200) ORDER BY seq',(owner,))]}
@app.post('/api/messages')
def send_message(d:dict,authorization:str=Header(default='')):
 u=auth.user(DB,authorization);r=u['role']
 if r not in ('resident','security'):raise HTTPException(403,'Chat is limited to residents and security.')
 owner=u['id'] if r=='resident' else d.get('owner');body=str(d.get('body','')).strip();ref=str(d.get('arrivalId',''));require(0<len(body)<=1000,'Message must contain 1–1000 characters.')
 with lock,auth.connect(DB) as c:
  person=next((x for x in users(c,True) if x['id']==owner),None);require(person is not None,'Resident not found.')
  if ref:require(any(x['id']==ref for x in state(c,owner)['arrivals']),'Arrival does not belong to this conversation.')
  c.execute('INSERT INTO messages_v21 VALUES(?,?,?,?,?,?,?,NULL)',(new_id(),owner,u['name'],r,body,ref,now()))
  if r=='security':alert(c,owner,'Message from security',body,'Messages')
  else:notify_roles(c,('security',),'Message from '+person['flat'],body,'Messages')
 return {'ok':True}
@app.post('/api/alerts/read')
def read_alerts(authorization:str=Header(default='')):
 u=auth.user(DB,authorization)
 with lock,auth.connect(DB) as c:c.execute('UPDATE alerts_v21 SET read_at=? WHERE recipient=? AND read_at IS NULL',(now(),u['id']))
 return {'ok':True}
