"""Persistent account and session management. Never seed demo credentials."""
import hashlib,hmac,os,secrets,sqlite3,time,re
from fastapi import HTTPException
from contextlib import contextmanager
ITERATIONS=310000; TTL=12*3600

@contextmanager
def connect(db):
 c=sqlite3.connect(db,timeout=15);c.row_factory=sqlite3.Row
 try:
  with c:yield c
 finally:c.close()

def digest(password,salt):return hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),ITERATIONS).hex()
def check_password(p):
 if not isinstance(p,str) or not 10<=len(p)<=256:raise HTTPException(400,'Use a password of 10–256 characters.')
def clean(d):
 name=str(d.get('name','')).strip();email=str(d.get('email','')).strip().lower();flat=str(d.get('flat','')).strip().upper()
 if not name or len(name)>80 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or len(email)>120:raise HTTPException(400,'Enter a valid name and email.')
 return name,email,flat

def init(db):
 with connect(db) as c:
  c.execute('PRAGMA journal_mode=WAL')
  c.execute('CREATE TABLE IF NOT EXISTS users_v2(id TEXT PRIMARY KEY,email TEXT UNIQUE NOT NULL,name TEXT NOT NULL,flat TEXT NOT NULL,role TEXT NOT NULL,status TEXT NOT NULL,salt TEXT NOT NULL,password_hash TEXT NOT NULL,preference TEXT NOT NULL DEFAULT \'Ask\')')
  c.execute('CREATE TABLE IF NOT EXISTS sessions_v2(token_hash TEXT PRIMARY KEY,user_id TEXT NOT NULL,expires INTEGER NOT NULL)')
  c.execute('CREATE TABLE IF NOT EXISTS households_v2(owner TEXT PRIMARY KEY,data TEXT NOT NULL)')
  c.execute('CREATE TABLE IF NOT EXISTS notices_v2(id TEXT PRIMARY KEY,data TEXT NOT NULL)')
  if not c.execute("SELECT 1 FROM users_v2 WHERE role='admin'").fetchone():
   email=os.getenv('NIVAS_ADMIN_EMAIL');p=os.getenv('NIVAS_ADMIN_PASSWORD')
   if email and p:create(c,dict(name='Community Administrator',email=email,password=p,flat=''),'admin','active')
   else:raise RuntimeError('First start requires NIVAS_ADMIN_EMAIL and NIVAS_ADMIN_PASSWORD (10+ characters).')
  c.execute('DELETE FROM sessions_v2 WHERE expires<=?',(int(time.time()),))

def create(c,d,role='resident',status='pending'):
 name,email,flat=clean(d);p=d.get('password');check_password(p)
 if role=='resident' and not re.fullmatch(r'[A-Z0-9][A-Z0-9 -]{0,19}',flat):raise HTTPException(400,'Enter a valid flat number, e.g. A-304.')
 if role not in ('resident','security','admin'):raise HTTPException(400,'Invalid role.')
 if role!='resident':flat=''
 salt=secrets.token_hex(16);uid=secrets.token_hex(12)
 try:c.execute('INSERT INTO users_v2 VALUES(?,?,?,?,?,?,?,?,?)',(uid,email,name,flat,role,status,salt,digest(p,salt),'Ask'))
 except sqlite3.IntegrityError:raise HTTPException(409,'This email is already registered.')
 return uid

def view(row):return {k:row[k] for k in ('id','email','name','flat','role','status','preference')}
def login(db,email,password):
 if not isinstance(email,str) or not isinstance(password,str) or len(password)>256 or len(email)>120:raise HTTPException(401,'Invalid email or password.')
 with connect(db) as c:
  row=c.execute('SELECT * FROM users_v2 WHERE email=?',(email.strip().lower(),)).fetchone();actual=digest(password,row['salt'] if row else '00'*16)
  if not row or not hmac.compare_digest(actual,row['password_hash']):raise HTTPException(401,'Invalid email or password.')
  if row['status']!='active':raise HTTPException(403,'Account is pending approval or disabled. Contact your administrator.')
  t=secrets.token_urlsafe(32);c.execute('DELETE FROM sessions_v2 WHERE expires<=?',(int(time.time()),));c.execute('INSERT INTO sessions_v2 VALUES(?,?,?)',(token_hash('Bearer '+t),row['id'],int(time.time())+TTL))
  return {'token':t,'role':row['role'],'username':row['email'],'user':view(row)}

def token_hash(header):return hashlib.sha256((header or '').removeprefix('Bearer ').encode()).hexdigest()
def user(db,header):
 with connect(db) as c:row=c.execute("SELECT u.* FROM sessions_v2 s JOIN users_v2 u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>? AND u.status='active'",(token_hash(header),int(time.time()))).fetchone()
 if not row:raise HTTPException(401,'Please sign in again.')
 return view(row)
def role(db,header):return user(db,header)['role']
def logout(db,header):
 with connect(db) as c:c.execute('DELETE FROM sessions_v2 WHERE token_hash=?',(token_hash(header),))
