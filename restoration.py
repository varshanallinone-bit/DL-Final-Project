"""CPU inference using the included trained CNN's exported parameters, no PyTorch runtime."""
from pathlib import Path
import json, numpy as np
from PIL import Image
import io, base64
ROOT=Path(__file__).parent
MODEL=json.loads((ROOT/'models'/'restore.json').read_text())
LAYERS=[(np.array(x['w'],np.float32),np.array(x['b'],np.float32)) for x in MODEL['layers']]
def enhance(im,condition):
    if condition not in ('Normal','Low light','Haze','Combined'):raise ValueError('Invalid image condition.')
    im=im.convert('RGB');im.thumbnail((340,340));p=np.asarray(im,dtype=np.float32)/255
    original=float(p.mean());flat=p.reshape(-1,3)
    if condition!='Normal':
        x=np.column_stack((flat,np.full(len(flat),condition in ('Low light','Combined'),np.float32),np.full(len(flat),condition in ('Haze','Combined'),np.float32)))
        for i,(w,b) in enumerate(LAYERS):
            x=x@w.T+b
            x=np.maximum(x,0) if i<2 else 1/(1+np.exp(-np.clip(x,-60,60)))
        p=x.reshape(p.shape)
    result=Image.fromarray(np.rint(p*255).clip(0,255).astype('uint8'))
    b=io.BytesIO();result.save(b,format='JPEG',quality=90)
    return {'enhanced':'data:image/jpeg;base64,'+base64.b64encode(b.getvalue()).decode(),'input_brightness':round(original*100,2),'output_brightness':round(float(p.mean())*100,2),'engine':'Trained 5→24→24→3 CNN (NumPy inference)','condition':condition,'quality':'Very dark input — retake recommended' if original<.035 else 'Human review required'}
