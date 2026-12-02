"""Functional integration tests against a fresh temporary DB; no seeded accounts."""
import os,tempfile,unittest,sqlite3,importlib,base64
from pathlib import Path
from fastapi.testclient import TestClient
TMP=tempfile.TemporaryDirectory();os.environ['NIVAS_DB_PATH']=str(Path(TMP.name)/'test.db');os.environ['NIVAS_ADMIN_EMAIL']='admin@example.test';os.environ['NIVAS_ADMIN_PASSWORD']='Test-admin-2026!'
import server,auth
class Workflows(unittest.TestCase):
 def test_complete(self):
  with TestClient(server.app) as c:
   def post(url,data=None,h=None,code=200,**kw):
    r=c.post('/api/'+url,json=data,headers=h or {},**kw);self.assertEqual(r.status_code,code,r.text[:500]);return r.json()
   def login(email,pw,code=200):
    r=post('login',{'email':email,'password':pw},code=code);return {'Authorization':'Bearer '+r['token']} if code==200 else r
   def st(h):
    r=c.get('/api/state',headers=h);self.assertEqual(r.status_code,200,r.text);return r.json()
   def act(h,a,code=200,**d):return post('action',{'action':a,'data':d},h,code)
   A=login('admin@example.test','Test-admin-2026!'); self.assertEqual(st(A)['arrivals'],[]);print('PASS 1 bootstrap admin, empty database')
   def reg(n,e,f):post('register',{'name':n,'email':e,'flat':f,'password':'Resident-2026!'},code=201)
   reg('Resident One','one@example.test','A-101');reg('Resident Two','two@example.test','B-202');post('register',{'name':'Duplicate','email':'one@example.test','flat':'A-101','password':'Resident-2026!'},code=409);login('one@example.test','Resident-2026!',403);print('PASS 2 dynamic registration, duplicate and pending approval')
   accounts=st(A)['accounts'];ids={x['email']:x['id'] for x in accounts};
   for e in ('one@example.test','two@example.test'):post('users',{'op':'approve','id':ids[e]},A)
   post('users',{'op':'create_security','name':'Gate Guard','email':'guard@example.test','password':'Security-2026!'},A)
   R=login('one@example.test','Resident-2026!');B=login('two@example.test','Resident-2026!');G=login('guard@example.test','Security-2026!');print('PASS 3 admin approval and security provisioning')
   self.assertEqual(c.get('/api/state').status_code,401);post('users',{'op':'disable','id':ids['two@example.test']},R,403);print('PASS 4 authentication and role access')
   date=server.local_today(); ar=act(R,'invite',name='Guest Alpha',date=date,time='10:00',preference='Ask')['arrivals'][0];v=ar['id']; self.assertEqual(ar['flat'],'A-101');self.assertEqual(st(B)['arrivals'],[]);act(B,'reschedule',400,id=v,date=date,time='11:00');print('PASS 5 cross-resident isolation')
   act(R,'reschedule',id=v,date=date,time='11:00');self.assertEqual(st(R)['arrivals'][0]['time'],'11:00');second=act(R,'invite',name='Cancelled Guest',date=date,preference='Ask')['arrivals'][0];act(R,'cancel',id=second['id']);print('PASS 6 calendar reschedule/cancel')
   # Actual OCR
   path=Path('assets/order.png');ocr=post('ocr',h=R,files={'file':('order.png',path.read_bytes(),'image/png')});self.assertIn('amazon',ocr['text'].lower());print('PASS 7 actual OCR on fictional sample screenshot')
   order=act(R,'order',platform='Amazon',product='Keyboard',orderId='ORDER-1',date=date,time='',partner='',contact='private phone',preference='Ask')['orders'][0];oid=order['arrivalId'];self.assertEqual(st(G)['orders'],[]);self.assertEqual(st(B)['orders'],[]);print('PASS 8 order privacy and scheduling')
   suggestions=post('suggest',{'owner':ids['one@example.test'],'mode':'gate','kind':'Delivery','name':'Amazon'},G);self.assertEqual(suggestions['suggested'],oid);post('suggest',{'owner':ids['one@example.test'],'mode':'gate','kind':'Delivery'},B);print('PASS 9 automatic gate context')
   act(G,'register',owner=ids['one@example.test'],arrivalId=oid,name='Courier',kind='Delivery');self.assertEqual(next(a for a in st(R)['arrivals'] if a['id']==oid)['status'],'Pending approval');act(B,'transition',400,id=oid,op='approve');print('PASS 10 gate to correct resident')
   x=act(R,'transition',id=oid,op='approve');token=next(a for a in x['arrivals'] if a['id']==oid)['token'];self.assertEqual(token,next(a for a in st(G)['arrivals'] if a['id']==oid)['token']);act(G,'transition',400,id=oid,op='checkin',token='BAD');act(G,'transition',id=oid,op='checkin',token=token);print('PASS 11 approval + token validation')
   # actual trained CNN inference
   im=Path('assets/visitor-dark.jpg').read_bytes();enh=c.post('/api/enhance',headers=R,files={'file':('dark.jpg',im,'image/jpeg')},data={'condition':'Low light'}).json();self.assertGreater(enh['output_brightness'],enh['input_brightness']);print('PASS 12 real CNN inference',enh['input_brightness'],enh['output_brightness'])
   suggested=post('suggest',{'owner':ids['one@example.test'],'mode':'door'},G);self.assertEqual(suggested['suggested'],oid);raw='data:image/jpeg;base64,'+base64.b64encode(im).decode();act(G,'ring',400,owner=ids['two@example.test'],arrivalId=oid,image=raw,enhanced='');act(G,'ring',owner=ids['one@example.test'],arrivalId=oid,image=raw,enhanced=enh['enhanced'],quality='CNN inference',package='Not assessed');bell=st(R)['doorbells'][0];self.assertEqual(bell['arrivalId'],oid);self.assertEqual(st(B)['doorbells'],[]);act(R,'respond',id=bell['id'],response='Leave at doorstep');print('PASS 13 scoped doorbell, arrival link, response')
   act(R,'transition',id=oid,op='drop');act(R,'transition',id=oid,op='collect');act(G,'transition',id=oid,op='checkout');print('PASS 14 delivery lifecycle')
   svc=act(B,'service',name='Electrical service',description='Repair socket',date='',time='',preference='Ask')['services'][0];act(A,'assign',id=svc['id'],technician='Technician',date=date,time='17:00');self.assertEqual(st(R)['services'],[]);act(B,'complete',id=svc['id']);print('PASS 15 maintenance workflow')
   act(A,'notice',title='Water interruption',body='Tank cleaning',category='Maintenance');self.assertEqual(st(R)['notices'][0]['title'],st(B)['notices'][0]['title']);print('PASS 16 community update')
   post('profile',{'name':'Updated Resident','preference':'Leave at gate'},R);self.assertEqual(st(R)['me']['name'],'Updated Resident');post('password',{'current':'Resident-2026!','password':'New-Resident-2026!'},R);self.assertEqual(c.get('/api/state',headers=R).status_code,401);R=login('one@example.test','New-Resident-2026!');print('PASS 17 profile and password revocation')
   # Reload app module, confirm actual durable DB
   importlib.reload(server)
   with TestClient(server.app) as fresh:self.assertTrue(fresh.get('/api/state',headers=R).json()['orders']);print('PASS 18 persistent data and account after app reload')
   post('users',{'op':'disable','id':ids['two@example.test']},A);self.assertEqual(c.get('/api/state',headers=B).status_code,401);post('logout',{},R);self.assertEqual(c.get('/api/state',headers=R).status_code,401);print('PASS 19 deactivation and logout')
if __name__=='__main__':unittest.main(verbosity=2)
