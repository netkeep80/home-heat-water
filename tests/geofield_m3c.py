"""M3-C pre-registered finite numerical audit (#51).

The execution gate detects broken calculations; convergence GAP is an explicit
research result, not a reason to silently alter the accepted physics.
"""
import os
for key in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS"):
    os.environ[key]="1"
import sys
import json
from pathlib import Path
from time import perf_counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"research"/"geofield"))
import numpy as np
from scipy.integrate import quad
from scipy.special import erfc
from geofield_periodic import Cell, DAY, YEAR, periodic_kernel, periodic, lattice_modules, extra_negative_hours

def emit(tag, value):
    print(tag, json.dumps(value,allow_nan=False),flush=True)

# Independent integration in physical arclength: no production substitution,
# no production response or spatial transform. Off-axis, hence no radius clip.
cell=Cell((0,0,1),(0,0,4),.0285,.2)
point=np.array([1.2,.3,2.])
def step(age):
    if age==0: return 0.
    def f(s):
        z=1+s
        distances=[np.linalg.norm(point-np.array([0,0,sign*z])) for sign in (1,-1)]
        return sum(sign*(1 if np.isinf(age) else erfc(d/np.sqrt(4*.7e-6*age)))/d
                   for sign,d in zip((1,-1),distances))/(4*np.pi*1.5)
    return quad(f,0,3,epsabs=1e-13,epsrel=1e-12)[0]
H,tail=periodic_kernel([cell],DAY,years=2,points=[point],order=32)
dc=step(np.inf)-step(2*YEAR)
assert np.isclose(tail[0,0],dc,rtol=1e-7,atol=1e-10)
errors=[]
for i in (0,37,179,364):
    ref=sum(step((365*y+i+1)*DAY)-step((365*y+i)*DAY) for y in range(2))+dc/365
    errors.append(abs(H[i,0,0]-ref))
    assert np.isclose(H[i,0,0],ref,rtol=1e-7,atol=1e-10)
emit("M3-C independent",dict(max_abs_error=max(errors),tail_abs_error=abs(tail[0,0]-dc)))

# Explicit finite OFAT grid. The base point is shared across axes.
base=(2,7.5,8,32)
axes=((0,(2,8,16),"history"),(1,(15,7.5,3.75),"mesh"),
      (2,(8,4,2),"time"),(3,(16,32,64),"quadrature"))
def variant(axis,level):
    x=list(base); x[axis]=level; return tuple(x)

def run(side,hours,z,grid):
    years,mesh,step_h,order=grid; dt=step_h*3600.
    c,p,pts=lattice_modules(side,16,z=z,mesh=mesh)
    t=np.arange(round(YEAR/dt))*dt
    demand=np.where((t<180*DAY)&(t%DAY<hours*3600),side**2*300000/(180*hours),0.)
    profiles={}; start=perf_counter()
    r=periodic(c,p,dt=dt,years=years,hours=hours,points=pts,order=order,
               power_profile_W=demand,lattice=(side,16),compact=True,profile_sink=profiles)
    assert abs(r["annual_kWh"]-300*side**2)<1e-5
    assert r["profile_error_W"]<1e-5 and r["energy_balance_W"]<1e-4
    for k in ("wall_min","wall_max","root","power","components"):
        assert np.all(np.isfinite(profiles[k])),k
    frost=[extra_negative_hours(profiles["natural_root"],profiles["root"]+d,dt)
           for d in (-.1,0.,.1)]
    emit("M3-C run",dict(side=side,hours=hours,z=z,grid=grid,cells=len(c),
          seconds=perf_counter()-start,**r,
          frost_hours_max=[float(v.max()) for v in frost],
          frost_class_uncertain=int(np.sum((frost[0]>1e-9)!=(frost[2]>1e-9)))))
    return r,profiles

def compare(a,b,ga,gb,side):
    ra,pa=a; rb,pb=b
    ratio=round(ga[2]/gb[2])
    if ratio<1 or not np.isclose(ga[2],ratio*gb[2]):
        raise AssertionError("comparison grids must be nested coarse to fine")
    temp={}; power={}; energy={}; violations=[]
    probe_keys=("fixed",) if "fixed" in pa and "fixed" in pb else ()
    assert ("fixed" in pa)==("fixed" in pb)
    for k in ("inlet","outlet","wall_min","wall_max","root")+probe_keys:
        u=pa[k]; v=pb[k][ratio-1::ratio]
        assert u.shape==v.shape and np.array_equal(np.isnan(u),np.isnan(v)),k
        # Compare matched time endpoints and separately the global extrema.
        diff=float(np.nanmax(abs(u-v)))
        extrema=max(abs(float(np.nanmin(u))-float(np.nanmin(pb[k]))),
                    abs(float(np.nanmax(u))-float(np.nanmax(pb[k]))))
        temp[k]=dict(profile_K=diff,extrema_K=extrema)
        if max(diff,extrema)>.1: violations.append(k)
    for k in ("power","components"):
        u=pa[k]; raw=pb[k]; v=raw.reshape(len(u),ratio,u.shape[1]).mean(axis=1)
        err=np.max(abs(u-v),axis=0)
        tol=np.maximum(1.,.01*np.max(abs(raw),axis=0))
        power[k]=dict(max_W=float(err.max()),max_error_over_tolerance=float(np.max(err/tol)))
        if np.any(err>tol): violations.append(k+"_profile")
        eu=u.sum(axis=0)*ga[2]/1000; ev=raw.sum(axis=0)*gb[2]/1000
        eerr=abs(eu-ev); etol=np.maximum(1.,.01*abs(ev))
        energy[k]=dict(max_kWh=float(eerr.max()),max_error_over_tolerance=float(np.max(eerr/etol)))
        if np.any(eerr>etol): violations.append(k+"_energy")
    # Total signed vertical/horizontal annual contributions.
    for k in ("horizontal_kWh","vertical_kWh"):
        err=abs(ra[k]-rb[k]); tol=max(side**2,.01*abs(rb[k]))
        energy[k]=dict(max_kWh=err,max_error_over_tolerance=err/tol)
        if err>tol: violations.append(k)
    return dict(temperature=temp,power=power,energy=energy,violations=violations)

gaps=[]; count=0
for side,hours,z in ((1,8,1.),(1,24,1.),(3,8,1.),(1,8,.5)):
    cache={}
    for axis,levels,name in axes:
        grids=[variant(axis,x) for x in levels]
        for grid in grids:
            if grid not in cache:
                cache[grid]=run(side,hours,z,grid); count+=1
        for index,(ga,gb) in enumerate(zip(grids,grids[1:])):
            row=compare(cache[ga],cache[gb],ga,gb,side)
            row.update(side=side,hours=hours,z=z,axis=name,from_grid=ga,to_grid=gb,
                       final_pair=index==1)
            emit("M3-C comparison",row)
            if index==1 and row["violations"]:
                gaps.append({k:row[k] for k in ("side","hours","z","axis","violations")})
assert count==36
emit("M3-C outcome",dict(status="HOLD" if gaps else "OBSERVED_CONVERGENCE",
     cases=count,gaps=gaps,strict_coupled_error_bound="GAP",
     ecological_classification="UNKNOWN",
     wall_spatial_comparison="temporal envelopes, not pointwise wall error across meshes"))

# M3-C2: only the authorized sensitive single-module experiment.
# Grid tuple: years, vertical mesh (m), step (h), quadrature, horizontal mesh (m).
# Fixed soil receivers are NOT a new wall-temperature solver.
from geofield_m3 import module
c0,p0=module(z=.5,mesh=3.75)
c1,p1=module(z=.5,mesh=3.75,mesh_h=2.)
assert c0==c1 and p0==p1
for bad in (0.,-1.,float("nan"),float("inf")):
    try: module(mesh_h=bad)
    except ValueError: pass
    else: raise AssertionError("invalid horizontal mesh accepted")
probe_points=[[x,-.0125,.5] for x in (1.,2.,3.)]+[[4.0285,0.,z] for z in (1.5,8.,14.5)]
def run_c2(grid):
    years,mesh,step_h,order,mesh_h=grid
    dt=step_h*3600.; c,p,pts=lattice_modules(1,16,z=.5,mesh=mesh,mesh_h=mesh_h)
    horiz=[i for i in c if i.a[2]==i.b[2]]
    vert=[i for i in c if i.a[2]!=i.b[2]]
    assert len(horiz)==round(16/mesh_h) and len(vert)==round(45/mesh)
    assert np.allclose([i.length for i in horiz],mesh_h)
    assert np.allclose([i.length for i in vert],mesh)
    assert np.isclose(sum(i.length for i in horiz),16.)
    assert np.isclose(sum(i.length for i in vert),45.)
    nroot=len(pts)
    t=np.arange(round(YEAR/dt))*dt
    demand=np.where((t<180*DAY)&(t%DAY<8*3600),300000/(180*8),0.)
    profiles={}; start=perf_counter()
    r=periodic(c,p,dt=dt,years=years,hours=8,points=pts+probe_points,order=order,
               power_profile_W=demand,lattice=(1,16),compact=True,profile_sink=profiles)
    assert abs(r["annual_kWh"]-300)<1e-5
    assert r["profile_error_W"]<1e-5 and r["energy_balance_W"]<1e-4
    profiles["fixed"]=profiles["root"][:,nroot:]
    profiles["root"]=profiles["root"][:,:nroot]
    profiles["natural_root"]=profiles["natural_root"][:,:nroot]
    for k in ("wall_min","wall_max","root","fixed","power","components"):
        assert np.all(np.isfinite(profiles[k])),k
    frost=[extra_negative_hours(profiles["natural_root"],profiles["root"]+d,dt)
           for d in (-.1,0.,.1)]
    emit("M3-C2 run",dict(grid=grid,cells=len(c),horizontal_cells=len(horiz),
          vertical_cells=len(vert),seconds=perf_counter()-start,
          frost_hours_max=[float(v.max()) for v in frost],
          frost_class_uncertain=int(np.sum((frost[0]>1e-9)!=(frost[2]>1e-9))),
          fixed_min_C=profiles["fixed"].min(axis=0).tolist(),
          root_max_cooling_K=float(np.max(profiles["natural_root"]-profiles["root"])),
          **{k:r[k] for k in ("annual_kWh","min_inlet_C","max_inlet_C",
            "horizontal_kWh","vertical_kWh","profile_error_W","energy_balance_W","residual",
            "thermal_spectrum_bytes","receiver_spectrum_bytes","tail_paired_bound_K")}))
    return r,profiles

coarse=(2,3.75,8,32,2.)
h_only=(2,3.75,8,32,1.)
v_only=(2,1.875,8,32,2.)
spatial=[coarse,(2,1.875,8,32,1.),(2,.9375,8,32,.5)]
temporal=[(2,3.75,h,32,2.) for h in (2,1,.5)]
c2_cache={}; c2_gaps=[]
# Diagnostic perturbations first, then nested spatial and temporal sequences.
for grid in [coarse,h_only,v_only]+spatial[1:]+temporal:
    assert grid not in c2_cache
    c2_cache[grid]=run_c2(grid)
    if grid in (h_only,v_only):
        row=compare(c2_cache[coarse],c2_cache[grid],coarse,grid,1)
        emit("M3-C2 diagnostic",dict(axis="horizontal" if grid==h_only else "vertical",
              from_grid=coarse,to_grid=grid,**row))
for axis,grids in (("space",spatial),("time",temporal)):
    for i,(ga,gb) in enumerate(zip(grids,grids[1:])):
        row=compare(c2_cache[ga],c2_cache[gb],ga,gb,1)
        emit("M3-C2 comparison",dict(axis=axis,from_grid=ga,to_grid=gb,
              final_pair=i==1,**row))
        if i==1 and row["violations"]:
            c2_gaps.append(dict(axis=axis,violations=row["violations"]))
assert len(c2_cache)==8
emit("M3-C2 outcome",dict(status="HOLD" if c2_gaps else "SINGLE_MODULE_OBSERVED_CONVERGENCE",
     cases=len(c2_cache),gaps=c2_gaps,strict_coupled_error_bound="GAP",
     ecological_classification="UNKNOWN",field_confirmation="NOT_RUN",
     next="OWNER_DECISION" if c2_gaps else "PREREGISTER_FIELD_CONFIRMATION"))
