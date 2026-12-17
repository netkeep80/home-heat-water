"""M3-B2 R1: equal annual net energy, single module and finite field."""
import json
from geofield_periodic import lattice_modules,periodic

cases=[(1,5,14400,4,8),(1,5,14400,4,24),(1,2.5,7200,4,8),
       (1,2.5,7200,4,24),(1,7.5,28800,2,8),(1,7.5,28800,2,24),
       (3,7.5,28800,2,8),(3,7.5,28800,2,24)]
rows=[]
for side,mesh,dt,y,hours in cases:
    c,p,pts=lattice_modules(side,16,mesh=mesh)
    r=periodic(c,p,dt=dt,years=y,hours=hours,points=pts,
               annual_target_kWh=300*side**2,inlet_bounds=(-5,10))
    rows.append(dict(side=side,mesh=mesh,dt=dt,years=y,hours=hours,**r))
print(json.dumps(rows,indent=2,allow_nan=False))
