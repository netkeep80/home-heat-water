"""M2: screening only; prescribed extraction and ideal isolation, not a coupled fluid solver."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1';os.environ['OMP_NUM_THREADS']='1'
import math,json,itertools
from pathlib import Path
import numpy as np
from geofield_module_screening import setup,response,baseline,YEAR,DUTY,K,ALPHA
from multiprocessing import Pool

def calc(p):
 a,b,h,z,cut,grid,ls,ds=p
 xy=np.array([[0,0],[a,0],[1.5*a,math.sqrt(3)*a/2],[.5*a,math.sqrt(3)*a/2]])
 bottom=z+h
 if cut>=bottom: raise ValueError('inactive bore')
 seg=[];obs=[];kind=[]
 def add(v,k):obs.append(v);kind.append(k)
 for point in xy[1:]:
  seg.append((np.r_[point,cut],np.r_[point,bottom],0))
  seg.append((np.r_[point,z],np.r_[point,cut],1))
  for dep in np.linspace(cut+.03,bottom-.03,11):
   for off in [[.0285,0],[0,.0285]]: add(np.r_[point+off,dep],0)
  for dep in [.5,1,1.5,2]:
   for off in [.1,.5]:add(np.r_[point+[off,0],dep],1)
 for i in range(4):
  A=xy[i];B=xy[(i+1)%4];seg.append((np.r_[A,z],np.r_[B,z],1))
  u=(B-A)/a;normal=np.array([-u[1],u[0]])
  for f in [.15,.5,.85]:
   for dep in [.5,1,1.5,2]:add(np.r_[A+f*(B-A)+.1*normal,dep],1)
 edges,age,phase,W=setup(ls,ds)
 shifts=[np.array([b*i+b/2*j,math.sqrt(3)*b/2*j,0]) for i in range(-(grid//2),grid//2+1) for j in range(-(grid//2),grid//2+1)]
 G,S=response(seg,np.array(obs),age,shifts)
 A=np.einsum('okt,pt->opk',G,W,optimize=True)
 integ=np.einsum('okt,t->ok',G,np.diff(edges),optimize=True)
 A=np.maximum(A+(S-integ)[:,None,:]*DUTY,0)
 obs=np.array(obs);wall=np.array(kind)==0
 T=baseline(obs[:,2,None],phase[None,:]); natmin=T.min(axis=1)
 rows=[]
 for cap in [.1,.5]:
  B=np.where(wall[:,None],T-1.,cap)
  mask=(~wall)&(natmin>0)
  B[mask]=np.minimum(B[mask],T[mask])
  for leak in [0,.05,.1]:
   R=A[:,:,0]+leak*A[:,:,1]
   q=max(0.,float(np.min(B/np.maximum(R,1e-30))))
   P=q*(3*(bottom-cut)+leak*(4*a+3*(cut-z)))
   loc=np.unravel_index(np.argmin(B/np.maximum(R,1e-30)),B.shape)
   flow=P/(3.8e6*3);mu=.005;ro=.0326/2;ri=.02/2
   rhor=128*mu/(np.pi*.018**4); rinn=128*mu/(np.pi*.016**4)
   rann=8*mu/(np.pi*(ro**4-ri**4-(ro**2-ri**2)**2/np.log(ro/ri)))
   dp=flow*(rhor*4*a+(rinn+rann)*3*h)
   rows.append(dict(root_cap_K=cap,leak_ratio=leak,P_W=P,q_active_W_m=q,limiting='active_wall' if wall[loc[0]] else 'root',limit_depth_m=float(obs[loc[0],2]),min_active_wall_C=float(np.min((T-R*q)[wall])),max_root_anomaly_K=float(np.max((R*q)[~wall])),flow_L_min=flow*60000,dp_kPa=dp/1000))
 return dict(a=a,b=b,bore_length=h,horizontal_depth=z,active_start_depth=cut,grid=grid,logstep=ls,daystep=ds,cell_area_m2=math.sqrt(3)/2*b*b,local_horizontal_m=4*a,vertical_m=3*h,active_vertical_m=3*(bottom-cut),scenarios=rows)

if __name__=='__main__':
 params=[(a,b,h,z,cut,3,.07,7) for a,b in [(4,16),(8,16),(4,24),(8,24)] for h in [15,20,30] for z,cut in [(1,3),(1,5)]]
 params += [(4,16,20,.5,3,3,.07,7),(4,16,20,.5,5,3,.07,7)]
 out=[]
 with Pool(4) as pool:
  for r in pool.imap_unordered(calc,params):
   out.append(r);print(len(out),r['a'],r['b'],r['bore_length'],r['horizontal_depth'],r['active_start_depth'],round(r['scenarios'][0]['P_W']),flush=True)
 out.sort(key=lambda r:(r['a'],r['b'],r['bore_length'],r['horizontal_depth'],r['active_start_depth']))
 Path(__file__).with_name('geofield_m2_shallow_results.json').write_text(json.dumps({'model':'GF-M2 linear conduction screening','warning':'Prescribed linear loads; leak ratio sensitivity not insulation sizing. 3x3 finite array central module. Root points sampled, not ecological validation. Shared feeders omitted. Fixed surface temperature. Assumed climate and geology.','results':out},indent=2),encoding='utf8')
