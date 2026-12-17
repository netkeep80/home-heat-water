"""M3-A: signed quasi-steady fluid / transient homogeneous soil coupling."""
from dataclasses import dataclass
import numpy as np
from scipy.special import erfc
from numpy.polynomial.legendre import leggauss

@dataclass(frozen=True)
class Cell:
    a: tuple
    b: tuple
    radius: float
    rb: float
    cross: float = 0.0

    @property
    def length(self):
        return float(np.linalg.norm(np.subtract(self.b, self.a)))


def module(a=4., h=15., z=1., mesh=2., rb_h=.18, rb_v=.20, cross=.8, annulus_down=True, mesh_h=None):
    # Optional independent horizontal resolution for numerical convergence audits.
    mesh_h=mesh if mesh_h is None else mesh_h
    if not np.isfinite(mesh_h) or mesh_h<=0:
        raise ValueError('invalid horizontal mesh')
    if not (a>0 and h>0 and .5<=z<=1 and mesh>0 and min(rb_h,rb_v)>0 and cross>=0):
        raise ValueError('invalid module parameters')
    xy=np.array([[0,0],[a,0],[1.5*a,np.sqrt(3)*a/2],[.5*a,np.sqrt(3)*a/2]])
    cells=[]; path=[]
    def line(A,B,r,rb,g=0.,step=None):
        step=mesh if step is None else step
        p=np.linspace(A,B,int(np.ceil(np.linalg.norm(B-A)/step))+1)
        idx=[]
        for x,y in zip(p[:-1],p[1:]):
            idx.append(len(cells)); cells.append(Cell(tuple(x),tuple(y),r,rb,g))
        return idx
    for i in range(4):
        hs=line(np.r_[xy[i],z],np.r_[xy[(i+1)%4],z],.0125,rb_h,step=mesh_h)
        path.extend((j,True) for j in hs)
        if i<3:
            v=line(np.r_[xy[i+1],z],np.r_[xy[i+1],z+h],.0285,rb_v,cross)
            path.extend((j,annulus_down) for j in v)
            path.extend((j,not annulus_down) for j in reversed(v))
    return cells,path


def response(cells,age,k=1.5,alpha=.7e-6,order=32,points=None):
    """Step response K m/W, fixed surface anomaly, finite line sources.
    Midpoint receivers, radius regularization. Optional arbitrary receivers for screening.
    """
    if age<0 or min(k,alpha)<=0: raise ValueError('invalid soil or age')
    A=np.array([c.a for c in cells]); B=np.array([c.b for c in cells]); L=np.linalg.norm(B-A,axis=1)
    X=(A+B)/2 if points is None else np.asarray(points,dtype=float)
    if age==0: return np.zeros((len(X),len(cells)))
    nodes,w=leggauss(order); out=np.zeros((len(X),len(cells)))
    for sign in (1,-1):
        a=A.copy(); b=B.copy(); a[:,2]*=sign; b[:,2]*=sign
        U=(b-a)/L[:,None]; v=X[:,None,:]-a
        p=np.einsum('ijk,jk->ij',v,U)
        r=np.sqrt(np.maximum(np.sum(v*v,axis=2)-p*p,0.))
        r=np.maximum(r,np.array([c.radius for c in cells])[None,:])
        lo=np.arcsinh(-p/r); hi=np.arcsinh((L-p)/r)
        mid=(hi+lo)/2; half=(hi-lo)/2
        d=r[:,:,None]*np.cosh(mid[:,:,None]+half[:,:,None]*nodes)
        integrand=np.ones_like(d) if np.isinf(age) else erfc(d/np.sqrt(4*alpha*age))
        out+=sign*half*(integrand@w)/(4*np.pi*k)
    return out


def natural(depth,day,alpha=.7e-6,mean=7.,amp=10.):
    delta=np.sqrt(alpha*365*86400/np.pi)
    return mean-amp*np.exp(-np.asarray(depth)/delta)*np.cos(2*np.pi*day/365-np.asarray(depth)/delta)


def solve(cells,path,G,ground,tin,flow,cv=3.8e6):
    """Flow m3/s. Ground is undisturbed temperature minus previous extraction.
    Positive q extracts heat from soil; negative q injects heat into soil.
    """
    n=len(cells); m=len(path); C=flow*cv
    G=np.asarray(G); ground=np.asarray(ground)
    if not np.isfinite(C) or C<=0 or G.shape!=(n,n) or ground.shape!=(n,): raise ValueError('invalid input')
    L=np.array([c.length for c in cells]); ext={}; inner={}
    for j,(i,outer) in enumerate(path):
        dest=ext if outer else inner
        if i in dest: raise ValueError('duplicate cell channel')
        dest[i]=j
    if set(ext)!=set(range(n)) or set(inner)!={i for i,c in enumerate(cells) if c.cross>0}:
        # cross=0 may also represent a physically present, perfectly insulated inner channel.
        if set(ext)!=set(range(n)) or not {i for i,c in enumerate(cells) if c.cross>0}<=set(inner):
            raise ValueError('invalid channel mapping')
    mat=np.zeros((m+n,m+n)); rhs=np.zeros(m+n)
    means=np.zeros((m,m+n)); offset=np.zeros(m)
    for j in range(m):
        means[j,j]=.5
        if j: means[j,j-1]=.5
        else: offset[j]=tin/2
    for j,(i,outer) in enumerate(path):
        mat[j,j]=C
        if j: mat[j,j-1]=-C
        else: rhs[j]=C*tin
        if outer: mat[j,m+i]=-L[i]
        if i in inner:
            other=inner[i] if outer else ext[i]; g=cells[i].cross*L[i]
            mat[j]+=g*(means[j]-means[other]); rhs[j]-=g*(offset[j]-offset[other])
    for i,c in enumerate(cells):
        j=ext[i]; mat[m+i]=means[j]; mat[m+i,m:]=G[i]; mat[m+i,m+i]+=c.rb
        rhs[m+i]=ground[i]-offset[j]
    sol=np.linalg.solve(mat,rhs); q=sol[m:]; t=sol[:m]; wall=ground-G@q
    return dict(q=q,outlet=float(t[-1]),fluid=t,wall=wall,power=float(L@q),balance=float(C*(t[-1]-tin)-L@q))


def hydraulics(cells,path,flow,mu=.005,rho=1030.):
    """Laminar straight-channel screen; refuses transitional flow rather than extrapolating."""
    if min(flow,mu,rho)<=0: raise ValueError('invalid fluid')
    n=len(cells); vertical={i for i,outer in path if not outer}
    ro=.0326/2; ri=.02/2
    lengths=[sum(c.length for i,c in enumerate(cells) if i not in vertical),sum(c.length for i,c in enumerate(cells) if i in vertical)]
    specs=[(.018,np.pi*.018**2/4,128*mu/(np.pi*.018**4),lengths[0]),(.016,np.pi*.016**2/4,128*mu/(np.pi*.016**4),lengths[1]),(2*(ro-ri),np.pi*(ro**2-ri**2),8*mu/(np.pi*(ro**4-ri**4-(ro**2-ri**2)**2/np.log(ro/ri))),lengths[1])]
    re=[rho*flow*d/(mu*area) for d,area,r,l in specs]
    return dict(reynolds=re,dp_Pa=sum(flow*r*l for d,area,r,l in specs) if max(re)<2300 else None)


def simulate(cells,path,days=2,dt=3600.,tin=2.,flow=3/60000,day0=0.,order=32):
    """Piecewise constant hourly flux, 8 h/day; off-state exchange omitted.
    Fixed inlet, not a prescribed heat-pump output. Isolated module.
    """
    steps=int(round(days*86400/dt))
    if steps<1 or not np.isclose(steps*dt,days*86400) or not np.isclose(28800/dt,round(28800/dt)) or not np.isclose(86400/dt,round(86400/dt)):
        raise ValueError('time grid must resolve duty')
    G=[response(cells,j*dt,order=order) for j in range(steps+1)]
    weights=np.diff(G,axis=0); history=[]; rows=[]
    depth=np.array([(c.a[2]+c.b[2])/2 for c in cells]); L=np.array([c.length for c in cells]); horizontal=np.array([c.a[2]==c.b[2] for c in cells])
    for j in range(steps):
        past=sum((weights[j-k]@q for k,q in enumerate(history)),np.zeros(len(cells)))
        ground=natural(depth,day0+(j+1)*dt/86400)-past
        if j*dt%86400<28800:
            r=solve(cells,path,weights[0],ground,tin,flow); q=r['q']
            rows.append(dict(hour=(j+1)*dt/3600,power_W=r['power'],horizontal_W=float(L[horizontal]@q[horizontal]),vertical_W=float(L[~horizontal]@q[~horizontal]),outlet_C=r['outlet'],min_wall_C=float(min(r['wall'])),balance_W=r['balance']))
        else: q=np.zeros(len(cells))
        history.append(q)
    return rows
