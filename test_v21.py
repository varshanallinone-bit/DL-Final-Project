import os,tempfile,unittest,base64,importlib
from pathlib import Path
from fastapi.testclient import TestClient
os.environ['NIVAS_DB_PATH']=str(Path(tempfile.mkdtemp())/'v21.db');os.environ['NIVAS_ADMIN_EMAIL']='admin@example.test';os.environ['NIVAS_ADMIN_PASSWORD']='Test-admin-2026!'
import server
class TestV21(unittest.TestCase):
 def test_lifecycle(self):
  with TestClient(server.app) as c:
   def post(path,d,h=None,code=200):
    r=c.post('/api/'+path,json=d,headers=h or {});self.assertEqual(r.status_code,code,r.text[:500]);return r.json()
   def get(path,h):
    r=c.get('/api/'+path,headers=h);self.assertEqual(r.status_code,200,r.text[:500]);return r.json()
   def login(email,pw='Resident-2026!'):
    return {'Authorization':'Bearer '+post('login',{'email':email,'password':pw})['token']}
   def act(h,a,code=200,**d):return post('action',{'action':a,'data':d},h,code)
   def state(h):return get('state',h)
   def arrival(h,id):return next(a for a in state(h)['arrivals'] if a['id']==id)
   A=login('admin@example.test','Test-admin-2026!')
   for n,e,f in [('One','one','A-101'),('Two','two','B-202')]:post('register',{'name':n,'email':e+'@example.test','flat':f,'password':'Resident-2026!'},code=201)
   self.assertEqual(state(A)['unreadAlerts'],2)
   ids={u['email'].split('@')[0]:u['id'] for u in state(A)['accounts']}
   for i in ('one','two'):post('users',{'op':'approve','id':ids[i]},A)
   post('users',{'op':'create_security','name':'Guard','email':'guard@example.test','password':'Guard-2026!'},A)
   R=login('one@example.test');B=login('two@example.test');G=login('guard@example.test','Guard-2026!');date=server.local_today();raw='data:image/jpeg;base64,'+base64.b64encode(Path('assets/visitor-dark.jpg').read_bytes()).decode()
   def order(h,platform,oid):return act(h,'order',platform=platform,product='Private item',orderId=oid,date=date,time='09:00',contact='private contact',preference='Ask')['orders'][0]['arrivalId']
   d1=order(R,'Amazon','ORDER-A');d2=order(B,'Swiggy','ORDER-B');self.assertEqual(arrival(G,d1)['orderDetails']['orderId'],'ORDER-A');self.assertEqual(arrival(G,d2)['orderDetails']['orderId'],'ORDER-B');self.assertNotIn('product',arrival(G,d1)['orderDetails']);self.assertEqual(len(state(R)['orders']),1);print('PASS 1 two orders; guard sees correct order IDs and instructions, not private product/contact')
   act(G,'register',owner=ids['one'],arrivalId=d1,name='Courier',kind='Delivery',photo=raw);self.assertEqual(arrival(R,d1)['photo'],raw);self.assertTrue(any(x['title']=='Visitor at gate' for x in state(R)['alerts']));self.assertFalse(any(x['title']=='Visitor at gate' for x in state(B)['alerts']));print('PASS 2 guard photo and personalised arrival notification')
   post('messages',{'owner':ids['one'],'body':'Parcel arrived. Gate or door?','arrivalId':d1},G);self.assertEqual(state(R)['unreadMessages'],1);self.assertEqual(state(B)['unreadMessages'],0);self.assertEqual(get('messages?owner='+ids['one'],B)['messages'],[]);self.assertEqual(len(get('messages',R)['messages']),1);self.assertEqual(state(R)['unreadMessages'],0)
   post('messages',{'owner':ids['two'],'body':'Keep at gate','arrivalId':d1},R);self.assertEqual(state(G)['unreadMessages'],1);self.assertEqual(len(get('messages?owner='+ids['one'],G)['messages']),2);self.assertEqual(get('messages?owner='+ids['two'],G)['messages'],[]);post('messages',{'owner':ids['two'],'body':'Bad ref','arrivalId':d1},G,400);post('messages',{'owner':ids['one'],'body':'Admin should not see chat'},A,403);print('PASS 3 two-way stored chat, unread counts, owner isolation, invalid reference and admin rejection')
   act(B,'transition',400,id=d1,op='gate');act(R,'transition',id=d1,op='gate');act(G,'transition',id=d1,op='receive');act(G,'transition',403,id=d1,op='collect');act(R,'transition',id=d1,op='collect');self.assertEqual(arrival(G,d1)['status'],'Collected');self.assertEqual(state(R)['orders'][0]['status'],'Collected');self.assertTrue(arrival(R,d1)['receivedAt']);print('PASS 4 gate handover, only resident closes receipt, order state synced')
   act(G,'register',owner=ids['two'],arrivalId=d2,name='Food courier',kind='Delivery',photo=raw);act(B,'transition',id=d2,op='approve');tok=arrival(B,d2)['token'];self.assertEqual(arrival(G,d2)['token'],tok);self.assertEqual(len(tok),16);act(G,'transition',400,id=d2,op='checkin',token='bad');act(G,'transition',id=d2,op='checkin',token=tok);act(G,'transition',400,id=d2,op='checkin',token=tok);print('PASS 5 issued unique token, bad/reused token rejected')
   act(B,'ring',403,image=raw);act(G,'ring',400,owner=ids['one'],arrivalId=d2,image=raw);act(G,'ring',owner=ids['two'],arrivalId=d2,image=raw,condition='Low light',enhanced='',quality='fake client prediction',package='fake');bell=state(B)['doorbells'][0];self.assertTrue(bell['enhanced'].startswith('data:image/jpeg'));self.assertIn('CNN brightness',bell['quality']);self.assertNotIn('fake',bell['quality']+bell['package']);self.assertEqual(state(R)['doorbells'],[]);act(B,'respond',id=bell['id'],response='Leave at doorstep');self.assertEqual(state(G)['doorbells'][0]['response'],'Leave at doorstep');print('PASS 6 external ring only, actual server inference, correct resident and response')
   act(G,'transition',id=d2,op='checkout');self.assertEqual(arrival(B,d2)['status'],'Awaiting receipt');act(B,'transition',id=d2,op='collect');self.assertEqual(state(B)['orders'][0]['status'],'Collected');print('PASS 7 courier checkout does not close delivery; resident confirms afterward')
   svc=act(R,'service',name='Electrician',description='Socket',date='',preference='Ask')['services'][0];act(A,'assign',id=svc['id'],date=date,time='17:00',technician='Tech');sid=state(R)['services'][0]['arrivalId'];act(G,'register',owner=ids['one'],arrivalId=sid,name='Tech',kind='Service',photo=raw);self.assertEqual(state(R)['services'][0]['status'],'At gate');act(R,'transition',id=sid,op='approve');act(G,'transition',id=sid,op='checkin',token=arrival(R,sid)['token']);self.assertEqual(state(R)['services'][0]['status'],'In progress');act(G,'ring',owner=ids['one'],arrivalId=sid,image=raw,condition='Normal');act(R,'respond',id=state(R)['doorbells'][0]['id'],response='Come in');act(R,'complete',id=svc['id']);act(G,'transition',id=sid,op='checkout');self.assertEqual(state(R)['services'][0]['status'],'Completed');print('PASS 8 maintenance appointment, gate, doorbell, completion and checkout')
   guest=act(R,'invite',name='Friend',date=date,preference='Pre-approved')['arrivals'][0]['id'];act(G,'register',owner=ids['one'],arrivalId=guest,name='Friend',kind='Guest',photo=raw);act(G,'transition',id=guest,op='preapprove');self.assertNotEqual(arrival(G,guest)['token'],tok);act(G,'transition',id=guest,op='checkin',token=arrival(G,guest)['token']);act(G,'transition',id=guest,op='checkout');self.assertEqual(arrival(R,guest)['status'],'Checked out');print('PASS 9 pre-approved guest and gate checkout')
   post('alerts/read',{},R);self.assertEqual(state(R)['unreadAlerts'],0);self.assertGreater(state(B)['unreadAlerts'],0);print('PASS 10 independent notification read status')
   importlib.reload(server)
   with TestClient(server.app) as fresh:
    self.assertEqual(len(fresh.get('/api/messages',headers=R).json()['messages']),2);self.assertEqual(fresh.get('/api/state',headers=R).json()['orders'][0]['status'],'Collected')
   print('PASS 11 durable chat, orders and session after app reload')
if __name__=='__main__':unittest.main(verbosity=2)
