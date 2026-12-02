"""Local first-run launcher. Prompts for admin secrets without storing plaintext."""
import os, getpass, sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
db=Path(os.environ.get('NIVAS_DB_PATH',str(ROOT/'data'/'nivas.db')));db.parent.mkdir(parents=True,exist_ok=True);os.environ['NIVAS_DB_PATH']=str(db)
exists=False
if db.exists():
 try:
  with sqlite3.connect(db) as c:exists=bool(c.execute("SELECT 1 FROM users_v2 WHERE role='admin'").fetchone())
 except sqlite3.Error:pass
if not exists and not (os.getenv('NIVAS_ADMIN_EMAIL') and os.getenv('NIVAS_ADMIN_PASSWORD')):
 print('First launch — create your own administrator account.')
 os.environ['NIVAS_ADMIN_EMAIL']=input('Administrator email: ').strip()
 while True:
  p=getpass.getpass('Administrator password (10+ characters): ')
  if len(p)>=10 and p==getpass.getpass('Confirm password: '):break
  print('Passwords must match and be at least 10 characters.')
 os.environ['NIVAS_ADMIN_PASSWORD']=p
import uvicorn
print('Open http://127.0.0.1:8003. Register residents and approve them from User Management.')
uvicorn.run('server:app',host='127.0.0.1',port=int(os.getenv('PORT','8003')),workers=1)
