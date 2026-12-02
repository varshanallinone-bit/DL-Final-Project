"""Download publisher artifacts with verified SHA-256. PackDet is academic/non-commercial only."""
from pathlib import Path
from urllib.request import urlopen,Request
import argparse,hashlib,os,time
ROOT=Path(__file__).resolve().parent/'models'
FACES=[('face_detection_yunet_2023mar.onnx','https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx','8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'),('face_recognition_sface_2021dec.onnx','https://huggingface.co/opencv/face_recognition_sface/resolve/main/face_recognition_sface_2021dec.onnx','0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79')]
PACKAGE=('parcel.pt','https://huggingface.co/industoai/Package-Detection/resolve/main/model/package_detection.pt','702dfcfa7dfbc44c91a27d25b9004bcb833b80f548f91f1bc6d6b7288acac20b')
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def fetch(name,url,expected):
 dest=ROOT/name;tmp=dest.with_suffix('.tmp')
 if dest.exists() and sha(dest)==expected:print(name,'already verified');return
 for attempt in range(3):
  try:
   with urlopen(Request(url,headers={'User-Agent':'NivasConnect-model-setup/2.1'}),timeout=90) as r,tmp.open('wb') as f:
    while block:=r.read(1024*1024):f.write(block)
   if sha(tmp)!=expected:raise ValueError('SHA256 mismatch; refusing to install')
   os.replace(tmp,dest);print(name,'downloaded and verified');return
  except Exception as e:
   tmp.unlink(missing_ok=True)
   if attempt==2:raise RuntimeError(f'Could not install {name}: {e}') from e
   time.sleep(2)
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--package',action='store_true',help='Also download PackDet non-commercial academic weights');ap.add_argument('--package-only',action='store_true');a=ap.parse_args();ROOT.mkdir(exist_ok=True)
 for item in ([] if a.package_only else FACES)+([PACKAGE] if a.package or a.package_only else []):fetch(*item)
