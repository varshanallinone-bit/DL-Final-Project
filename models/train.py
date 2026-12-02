"""Train a small RGB correction CNN on synthetic low-light/haze pairs.
Uses procedurally generated color fields; not a field-validated model.
Produces a JSON checkpoint consumed by both browser and server.
"""
import json, math, pathlib, torch
from torch import nn
import numpy as np
ROOT=pathlib.Path(__file__).parent
torch.manual_seed(43); torch.set_num_threads(2)
class Restore(nn.Module):
 def __init__(self):
  super().__init__(); self.net=nn.Sequential(nn.Conv2d(5,24,1),nn.ReLU(),nn.Conv2d(24,24,1),nn.ReLU(),nn.Conv2d(24,3,1),nn.Sigmoid())
 def forward(self,x):return self.net(x)
def make(n,seed):
 g=torch.Generator().manual_seed(seed); y=torch.rand(n,3,12,12,generator=g)*.96+.02
 # Corruption strength is fixed per condition for reproducible controlled tests.
 mode=torch.randint(0,3,(n,1,1,1),generator=g); dark=(mode==0).float(); haze=(mode==1).float(); both=(mode==2).float()
 x=y*(1-haze)+ (y*.60+.40*.82)*haze
 x=torch.where((dark+both).bool(), (x.pow(2.2)*.72), x)
 x=torch.where(both.bool(),x*.78+.22*.82,x)
 x=(x+torch.randn(x.shape,generator=g)*.008).clamp(0,1)
 return torch.cat([x,(dark+both).expand(n,1,12,12),(haze+both).expand(n,1,12,12)],1),y
m=Restore(); opt=torch.optim.Adam(m.parameters(),lr=.004); loss=nn.L1Loss(); trainx,trainy=make(1024,101); vx,vy=make(128,102); tx,ty=make(128,103); hist=[]
for ep in range(60):
 m.train(); order=torch.randperm(len(trainx)); total=0
 for idx in order.split(64):
  opt.zero_grad(); l=loss(m(trainx[idx]),trainy[idx]); l.backward(); opt.step(); total+=float(l.detach())*len(idx)
 if ep%10==0 or ep==59:
  with torch.no_grad(): hist.append({'epoch':ep+1,'train_mae':round(total/len(trainx),5),'validation_mae':round(float(loss(m(vx),vy)),5)})
with torch.no_grad():
 pred=m(tx); metrics={}
 for label,mode in [('low_light',(tx[:,3,0,0]==1)&(tx[:,4,0,0]==0)),('haze',(tx[:,3,0,0]==0)&(tx[:,4,0,0]==1)),('combined',(tx[:,3,0,0]==1)&(tx[:,4,0,0]==1))]:
  mse=lambda a:float(((a-ty[mode])**2).mean()); metrics[label]={'input_psnr':round(-10*math.log10(mse(tx[mode,:3])),2),'output_psnr':round(-10*math.log10(mse(pred[mode])),2),'mae':round(float(loss(pred[mode],ty[mode])),4),'test_patches':int(mode.sum())}
weights=[{'w':l.weight.detach().numpy()[:,:,0,0].tolist(),'b':l.bias.detach().tolist()} for l in m.net if isinstance(l,nn.Conv2d)]
(ROOT/'restore.json').write_text(json.dumps({'layers':weights,'metrics':metrics,'history':hist,'training':{'train_patches':1024,'validation_patches':128,'test_patches':128,'epochs':60,'seed':43,'source':'synthetic random RGB patches, not real-world images'}}))
torch.save(m.state_dict(),ROOT/'restore.pt'); print(json.dumps(metrics,indent=2))
