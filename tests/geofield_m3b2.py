import sys
from pathlib import Path
# Works both in the repository's tests/ and beside the research sources.
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'research'/'geofield'))
import numpy as np
from geofield_periodic import extra_negative_hours,lattice_modules,periodic

# Opposite zero crossings: 0.5 h extra per interval, periodic wrap included.
assert np.allclose(extra_negative_hours([[1],[-1]],[[-1],[-1]],3600),[1.])
# Both endpoints have zero extra frost, but crossings inside an interval differ.
assert np.allclose(extra_negative_hours([[1],[-3]],[[3],[-1]],3600),[0.])
assert np.allclose(extra_negative_hours([[3],[-1]],[[1],[-3]],3600),[1.])
assert np.allclose(extra_negative_hours([[1],[1]],[[1],[1]],3600),[0.])
assert np.allclose(extra_negative_hours([[-1],[-1]],[[-2],[-2]],3600),[0.])
c,p,pts=lattice_modules(3,16,mesh=7.5)
assert len(p)==9 and len(pts)==36
assert sorted(i for ix,_ in p for i in ix)==list(range(len(c)))
assert len({(x.a,x.b) for x in c})==len(c)
assert np.isclose(np.linalg.norm(np.subtract(c[p[1][0][0]].a,c[0].a)),16)
# Energy target recovered independently by the original fixed-inlet calculation.
c,p,pts=lattice_modules(1,16,mesh=7.5)
for hours in [8,24]:
    r=periodic(c,p,years=1,hours=hours,points=pts,annual_target_kWh=300,inlet_bounds=(-5,10))
    fixed=periodic(c,p,years=1,hours=hours,points=pts,tin=r['inlet_C'])
    assert np.isclose(r['annual_kWh'],300,atol=1e-7)
    assert np.isclose(fixed['annual_kWh'],300,atol=1e-5)
    assert np.isclose(r['active_mean_W'],300000/(180*hours),atol=1e-7)
    assert abs(r['energy_balance_W'])<1e-4 and r['residual']<1e-6
    assert np.isclose(r['vertical_kWh']+r['horizontal_kWh'],300,atol=1e-7)
    assert r['horizontal_kWh']<0
try:
    periodic(c,p,years=1,annual_target_kWh=300,inlet_bounds=(-5,-4))
except ValueError as e:
    assert 'inlet outside' in str(e)
else:
    raise AssertionError('infeasible inlet accepted')
# Coupled field: total energy target, not a prescribed allocation to modules.
c,p,pts=lattice_modules(2,16,mesh=15.)
r=periodic(c,p,years=1,annual_target_kWh=1200,points=pts)
assert abs(r['annual_kWh']-1200)<1e-6 and r['energy_balance_W']<1e-4
assert len(r['module_kWh'])==4 and abs(sum(r['module_kWh'])-1200)<1e-6
print('GeoField M3-B2: PASS (sub-bin frost, lattice, energy normalization, independent replay, bounds, coupled field)')
