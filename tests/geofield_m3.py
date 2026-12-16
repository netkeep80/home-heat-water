import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'research'/'geofield'))
import numpy as np
from scipy.integrate import quad
from scipy.special import erfc
from geofield_m3 import Cell,module,response,solve,simulate,hydraulics

c=[Cell((0,0,1),(0,0,3),.02,.2)]
p=[(0,True)]
G=response(c,3600.)
assert G[0,0]>0
assert np.allclose(response(c,3600.,points=[[1,0,0]]),0,atol=1e-14)
f=lambda z: erfc(np.hypot(.02,z-2)/np.sqrt(4*.7e-6*3600))/np.hypot(.02,z-2)-erfc(np.hypot(.02,z+2)/np.sqrt(4*.7e-6*3600))/np.hypot(.02,z+2)
assert np.isclose(G[0,0],quad(f,1,3,epsabs=1e-10)[0]/(4*np.pi*1.5),rtol=1e-8)
for target in [0.,5.,10.]:
    r=solve(c,p,G,[target],5.,3/60000)
    expected=(target-5)/(c[0].rb+G[0,0]+c[0].length/(2*190))
    assert np.isclose(r['q'][0],expected) and abs(r['balance'])<1e-8
for direction in [True,False]:
    cells,path=module(annulus_down=direction,mesh=2.)
    R=response(cells,3600.)
    r=solve(cells,path,R,np.full(len(cells),7.),7.,3/60000)
    assert np.max(abs(r['q']))<1e-9
    r=solve(cells,path,R,np.full(len(cells),7.),2.,3/60000)
    assert r['power']>0 and abs(r['balance'])<1e-8
    assert hydraulics(cells,path,3/60000)['dp_Pa']>0
    assert hydraulics(cells,path,30/60000)['dp_Pa'] is None
c,p=module(mesh=2.,z=1.)
r=simulate(c,p)
assert all(x['horizontal_W']<0 and x['vertical_W']>0 and abs(x['balance_W'])<1e-8 for x in r)
c,p=module(mesh=1.,z=1.)
s=simulate(c,p)
assert abs(s[-1]['power_W']/r[-1]['power_W']-1)<.02
s2=simulate(c,p,dt=1800.)
assert abs(s2[-1]['power_W']/s[-1]['power_W']-1)<.05
print('GeoField M3-A: PASS (kernel, boundary, analytic cell, sign, energy, mesh/time refinement, hydraulics)')
