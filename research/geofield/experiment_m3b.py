"""Reproduce the seven documented M3-B1 scenarios; JSON to stdout."""
import json
from geofield_periodic import array_module, periodic

points=[[2,.15,.5],[2,.15,1.],[4,.15,1.],[4,.15,2.],[8,2,.5],[8,2,1.]]
cases=[(None,5,28800,2,.18),(None,5,28800,8,.18),(None,5,28800,16,.18),(16,5,28800,8,.18),(None,2.5,14400,8,.18),(None,5,28800,8,1.),(None,5,28800,8,10.)]
rows=[]
for b,mesh,dt,y,rb in cases:
    c,p=array_module(b,mesh=mesh,rb_h=rb)
    r=periodic(c,p,dt=dt,years=y,points=points)
    rows.append(dict(spacing=b,mesh=mesh,dt=dt,years=y,rb=rb,**r))
print(json.dumps(rows,indent=2,allow_nan=False))
