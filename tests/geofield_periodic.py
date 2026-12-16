import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'research'/'geofield'))
import numpy as np
from geofield_periodic import Cell,periodic_kernel,periodic,array_module,response,YEAR

c=[Cell((0,0,1),(0,0,3),.02,.2)]
H,tail=periodic_kernel(c,86400.,years=2)
assert np.allclose(H.sum(axis=0),response(c,np.inf))
assert np.allclose(tail,response(c,np.inf)-response(c,2*YEAR))
assert np.min(H)>=-1e-10
# All bins, including wraparound, must retain the exact static response.
from scipy.fft import rfft,irfft
q=np.full(365,2.)
assert np.allclose(irfft(rfft(q)*rfft(H[:,0,0]),n=365),2*response(c,np.inf)[0,0])
# First two retained years are direct bin integrals, not a periodic steady source approximation.
expected=sum(response(c,j*YEAR+86400)-response(c,j*YEAR) for j in range(2))
assert np.allclose(H[0]-tail/365,expected,rtol=1e-9)
pts=[[2,.15,.5],[2,.15,1.],[4,.15,1.],[4,.15,2.],[8,2,.5],[8,2,1.]]
c,p=array_module(mesh=5.)
a=periodic(c,p,years=2,points=pts);b=periodic(c,p,years=8,points=pts)
assert b['tail_wall_bound_K']<a['tail_wall_bound_K']
assert abs(a['annual_kWh']/b['annual_kWh']-1)<.01
assert b['energy_balance_W']<1e-4 and b['residual']<1e-6
assert abs(b['annual_kWh']-b['vertical_kWh']-b['horizontal_kWh'])<1e-8
assert b['horizontal_kWh']<0 and b['root_new_frost_points']>0
c,p=array_module(16,mesh=5.)
d=periodic(c,p,years=2,points=pts)
assert d['energy_balance_W']<1e-4 and len(d['module_kWh'])==2
assert 0<d['annual_kWh']<2*a['annual_kWh']
assert abs(sum(d['module_kWh'])-d['annual_kWh'])<1e-8
print('GeoField M3-B1: PASS (static kernel, retained history, wraparound, tail, signed annual energy, interacting paths, frost diagnostic)')
