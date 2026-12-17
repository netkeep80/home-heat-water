"""Предметные проверки исследовательской модели M1/M2."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"research"/"geofield"))
import os
os.environ["OPENBLAS_NUM_THREADS"]="1"
os.environ["OMP_NUM_THREADS"]="1"
import numpy as np
import geofield_module_screening as m1
import geofield_m2_shallow as m2

seg,obs,kind=m1.geometry(4,20,1)
assert len(seg)==7 and np.allclose([np.linalg.norm(b-a) for a,b,k in seg],[20]*3+[4]*4)
assert np.isclose(m1.cum(m1.YEAR)-m1.cum(0),180*8*3600)
g,s=m1.response([(np.array([0.,0.,1.]),np.array([0.,0.,3.]),0)],np.array([[2.,0.,0.],[2.,0.,2.]]),np.array([1e5,1e7]),[np.zeros(3)])
assert np.allclose(g[0],0) and np.allclose(s[0],0) and s[1,0]>0
r=m2.calc((4,16,20,1,3,1,.1,14))
assert len(r["scenarios"])==6
for x in r["scenarios"]:
    assert x["P_W"]>=0 and x["min_active_wall_C"]>=1-1e-8 and x["max_root_anomaly_K"]<=x["root_cap_K"]+1e-8
print("GeoField M1/M2 screening: PASS")
