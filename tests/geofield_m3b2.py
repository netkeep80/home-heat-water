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

# M3-B2 R2: direct inverse of the periodic one-cell energy and wall equations.
from geofield_periodic import Cell,periodic_kernel,natural,DAY,YEAR
from scipy.fft import rfft,irfft
cell=Cell((0,0,1),(0,0,3),.02,.2)
c=[cell]; p=[([0],[(0,True)])]; dt=DAY
demand=np.zeros(365); demand[:180]=np.linspace(10,30,180)
r=periodic(c,p,dt=dt,hours=24,years=1,power_profile_W=demand)
H,_=periodic_kernel(c,dt,years=1)
q=demand/2
wall=natural(2.,-90+np.arange(1,366))-irfft(rfft(q)*rfft(H[:,0,0]),n=365)
expected=wall[:180]-.2*q[:180]-demand[:180]/(2*190)
assert np.isclose(r['min_inlet_C'],expected.min(),atol=1e-7)
assert np.isclose(r['max_inlet_C'],expected.max(),atol=1e-7)
assert r['profile_error_W']<1e-6 and r['energy_balance_W']<1e-4
assert np.isclose(r['annual_kWh'],demand.sum()*24/1000)
for kwargs in [dict(inlet_bounds=(100,101)),dict(outlet_bounds=(100,101)),dict(annual_target_kWh=300)]:
    try: periodic(c,p,dt=dt,hours=24,years=1,power_profile_W=demand,**kwargs)
    except ValueError: pass
    else: raise AssertionError('infeasible or conflicting input accepted')
for invalid in [np.full(365,-1.),np.ones(365),np.zeros(364),np.full(365,np.nan)]:
    try: periodic(c,p,dt=dt,hours=24,years=1,power_profile_W=invalid)
    except ValueError: pass
    else: raise AssertionError('invalid demand accepted')
# Equal energy and exactly equal daily power for all active bins, not just annual integral.
# Coarse grid for the native smoke experiment; no ecological acceptance.
import json
for hours in [8,24]:
    c,p,pts=lattice_modules(1,16,mesh=7.5)
    dt=28800.; t=np.arange(round(YEAR/dt))*dt
    active=(t<180*DAY)&(t%DAY<hours*3600)
    demand=np.where(active,300000/(180*hours),0.)
    r=periodic(c,p,dt=dt,years=2,hours=hours,power_profile_W=demand,points=pts)
    assert r['profile_error_W']<1e-6 and r['energy_balance_W']<1e-4
    assert np.isclose(r['annual_kWh'],300,atol=1e-7)
    assert np.isclose(r['min_active_W'],300000/(180*hours),atol=1e-6)
    assert np.isclose(r['peak_W'],300000/(180*hours),atol=1e-6)
    print('M3-B2 R2 equal power scenario:',json.dumps(r,allow_nan=False))
# Two-by-two coupled paths, total demand only; no forced uniform branch allocation.
c,p,pts=lattice_modules(2,16,mesh=15.)
t=np.arange(round(YEAR/28800))*28800
demand=np.where((t<180*DAY)&(t%DAY<28800),4*300000/(180*8),0.)
r=periodic(c,p,years=1,power_profile_W=demand)
assert r['profile_error_W']<1e-6 and r['energy_balance_W']<1e-4
assert np.isclose(sum(r['module_kWh']),1200,atol=1e-6)
print('GeoField M3-B2 R2: PASS (power profile, analytical inverse, bounds, equal energy, multiple paths)')

# M3-B2 R3: translated blocks must reproduce the existing dense kernel.
from geofield_periodic import lattice_kernel
from dataclasses import replace
c,p,pts=lattice_modules(2,16,mesh=15.)
for receivers in [None,pts]:
    direct,dtail=periodic_kernel(c,DAY,years=1,points=receivers)
    blocks,btail=lattice_kernel(c,DAY,1,(2,16),points=receivers)
    assert np.allclose(blocks,direct,rtol=1e-8,atol=1e-12)
    assert np.allclose(btail,dtail,rtol=1e-8,atol=1e-12)
broken=list(c); broken[-1]=replace(broken[-1],radius=.03)
try: lattice_kernel(broken,DAY,1,(2,16))
except ValueError: pass
else: raise AssertionError('nonidentical geometry accepted')
# Same physical field, same prescribed power, unchanged solver.
t=np.arange(round(YEAR/28800))*28800
demand=np.where((t<180*DAY)&(t%DAY<28800),4*300000/(180*8),0.)
a=periodic(c,p,years=1,power_profile_W=demand,points=pts)
b=periodic(c,p,years=1,power_profile_W=demand,points=pts,lattice=(2,16))
for key in ['min_inlet_C','max_inlet_C','horizontal_kWh','vertical_kWh','root_max_cooling_K','root_tail_bound_K','root_interpolated_extra_negative_hours']:
    assert np.isclose(a[key],b[key],rtol=1e-7,atol=1e-7),key
assert np.allclose(a['module_kWh'],b['module_kWh'],rtol=1e-7,atol=1e-7)
print('GeoField M3-B2 R3: PASS (direct kernel identity, geometry refusal, coupled replay)')
# Coarse finite 25-module experiment, still a screening case, not ecological acceptance.
from time import perf_counter
c,p,pts=lattice_modules(5,16,mesh=15.)
demand=np.where((t<180*DAY)&(t%DAY<28800),25*300000/(180*8),0.)
start=perf_counter()
r=periodic(c,p,years=2,power_profile_W=demand,points=pts,lattice=(5,16))
assert r['profile_error_W']<1e-5 and r['energy_balance_W']<1e-4
assert np.isclose(sum(r['module_kWh']),7500,atol=1e-5)
print('M3-B2 R3 field25:',json.dumps(dict(seconds=perf_counter()-start,**r),allow_nan=False))

# M3-B2 R4: compact spatial convolution must equal the finite dense operator.
from geofield_periodic import lattice_operator
rng=np.random.default_rng(42)
for side in [1,2,3]:
    c,p,pts=lattice_modules(side,16,mesh=15.)
    for receivers in [None,pts]:
        H,tail=lattice_kernel(c,DAY,1,(side,16),points=receivers)
        K=rfft(H,axis=0)
        conv,H0,ctail,storage=lattice_operator(c,DAY,1,(side,16),points=receivers)
        assert np.allclose(H0,H[0],rtol=1e-12,atol=1e-12)
        assert np.allclose(ctail,tail,rtol=1e-12,atol=1e-12)
        for q in [rng.normal(size=(365,len(c))),np.eye(365,len(c))]:
            expected=irfft(np.einsum('fij,fj->fi',K,rfft(q,axis=0)),n=365,axis=0)
            assert np.allclose(conv(q),expected,rtol=1e-9,atol=1e-11)
        assert storage<=K.nbytes
# Verify all three control modes against the existing dense calculation.
c,p,pts=lattice_modules(2,16,mesh=15.)
t=np.arange(round(YEAR/28800))*28800
demand=np.where((t<180*DAY)&(t%DAY<28800),4*300000/(180*8),0.)
for mode in [dict(tin=2.),dict(annual_target_kWh=1200),dict(power_profile_W=demand)]:
    a=periodic(c,p,years=1,points=pts,lattice=(2,16),**mode)
    b=periodic(c,p,years=1,points=pts,lattice=(2,16),compact=True,**mode)
    for key in ['annual_kWh','min_inlet_C','max_inlet_C','horizontal_kWh','vertical_kWh','root_max_cooling_K','root_tail_bound_K','root_interpolated_extra_negative_hours']:
        assert np.isclose(a[key],b[key],rtol=1e-7,atol=1e-7),key
    assert np.allclose(a['module_kWh'],b['module_kWh'],rtol=1e-7,atol=1e-7)
print('GeoField M3-B2 R4: PASS (finite convolution, signed and impulse inputs, all three control modes)')
# Keep R3's 25-module dense experiment and compare the identical compact case.
c,p,pts=lattice_modules(5,16,mesh=15.)
demand=np.where((t<180*DAY)&(t%DAY<28800),25*300000/(180*8),0.)
start=perf_counter()
r4=periodic(c,p,years=2,power_profile_W=demand,points=pts,lattice=(5,16),compact=True)
for key in ['min_inlet_C','max_inlet_C','horizontal_kWh','vertical_kWh','root_max_cooling_K','root_tail_bound_K','root_interpolated_extra_negative_hours']:
    assert np.isclose(r[key],r4[key],rtol=1e-7,atol=1e-7),key
assert np.allclose(r['module_kWh'],r4['module_kWh'],rtol=1e-7,atol=1e-7)
assert r4['thermal_spectrum_bytes']<r['thermal_spectrum_bytes']
print('M3-B2 R4 field25:',json.dumps(dict(seconds=perf_counter()-start,**r4),allow_nan=False))
c,p,pts=lattice_modules(7,16,mesh=15.)
demand=np.where((t<180*DAY)&(t%DAY<28800),49*300000/(180*8),0.)
start=perf_counter()
r49=periodic(c,p,years=2,power_profile_W=demand,points=pts,lattice=(7,16),compact=True)
assert r49['profile_error_W']<1e-5 and r49['energy_balance_W']<1e-4
assert np.isclose(sum(r49['module_kWh']),14700,atol=1e-5)
print('M3-B2 R4 field49:',json.dumps(dict(seconds=perf_counter()-start,**r49),allow_nan=False))

# M3-B2 R5: independent fixed-profile bound for the old history.
# Compare the computed contribution of years 2..16 to their annual-mean replacement.
# Its difference has the same bound as the infinite tail (endpoints are whole years).
from geofield_periodic import tail_variation_bound
c=[Cell((0,0,1),(0,0,16),.0285,.2)]
pts=[[0,0,8.5],[16,0,1],[0,0,0]]
H2,_=periodic_kernel(c,DAY,2,points=pts)
H16,_=periodic_kernel(c,DAY,16,points=pts)
q=(np.sin(2*np.pi*np.arange(365)/365)+.4*np.cos(4*np.pi*np.arange(365)/365))[:,None]
delta=irfft(np.einsum('fij,fj->fi',rfft(H16-H2,axis=0),rfft(q,axis=0)),n=365,axis=0)
bound=tail_variation_bound(c,2,np.ptp(q,axis=0))
assert np.max(abs(delta))<=bound
paired=tail_variation_bound(c,2,np.ptp(q,axis=0),receiver_depths=np.array(pts)[:,2])
assert np.max(abs(delta))<=paired<=bound
# Absolute normalization: derivative of the independently specified point step.
# This catches the alpha factor even if a different profile passes the tail inequality.
from scipy.special import erfc
alpha=.7e-6; k=1.5; radius=2.; age=2*YEAR; h=100.
step=lambda t: erfc(radius/np.sqrt(4*alpha*t))/(4*np.pi*k*radius)
impulse=(step(age+h)-step(age-h))/(2*h)
expected_impulse=np.exp(-radius**2/(4*alpha*age))/(k*np.sqrt(alpha)*(4*np.pi)**1.5*age**1.5)
assert np.isclose(impulse,expected_impulse,rtol=1e-6,atol=0)
# Recover the dimensional coefficient independently from the public bound.
expected_bound=(YEAR/4)*2*expected_impulse*np.exp(radius**2/(4*alpha*age))*(1+2/(3*np.e))*15*np.ptp(q)
assert np.isclose(bound,expected_bound,rtol=1e-12,atol=0)
# Test image cancellation against separate receiver depths, including the surface.
for i,point in enumerate(pts):
    bound_i=tail_variation_bound(c,2,np.ptp(q,axis=0),receiver_depths=[point[2]])
    assert np.max(abs(delta[:,i]))<=bound_i
assert tail_variation_bound(c,16,[1],receiver_depths=[.5])<tail_variation_bound(c,16,[1])

assert tail_variation_bound(c,2,[0])==0
assert np.isclose(tail_variation_bound(c,8,[1])/tail_variation_bound(c,2,[1]),1/8)
# Independent numerical integration of the point-impulse derivative envelope.
from scipy.integrate import quad
for beta in [0.,.1,1.,10.,100.]:
    # ages scaled to cutoff A=1
    val=quad(lambda u: abs(-1.5+beta/u)*np.exp(-beta/u)*u**(-2.5),1,np.inf)[0]
    assert val<=1+2/(3*np.e)+1e-10
    paired_integral=quad(lambda u: abs(2.5-beta/u)*np.exp(-beta/u)*u**(-3.5),1,np.inf)[0]
    assert paired_integral<=1+1e-10
print('GeoField M3-B2 R5: PASS (old-tail fixed-profile bound)')
# Vary memory independently of grid for nine modules; use same target and geometry.
c,p,pts=lattice_modules(3,16,mesh=7.5)
t=np.arange(round(YEAR/28800))*28800
demand=np.where((t<180*DAY)&(t%DAY<28800),9*300000/(180*8),0.)
for years in [2,8,16]:
    start=perf_counter()
    rr=periodic(c,p,years=years,power_profile_W=demand,points=pts,lattice=(3,16),compact=True)
    assert rr['profile_error_W']<1e-5 and rr['energy_balance_W']<1e-4
    print('M3-B2 R5 memory:',json.dumps(dict(years=years,seconds=perf_counter()-start,**rr),allow_nan=False))
