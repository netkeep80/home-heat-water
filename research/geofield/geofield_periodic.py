"""M3-B1: annual periodic, signed coupled conduction; finite array, fixed surface."""
import numpy as np
from scipy.fft import rfft, irfft, fft2, ifft2
from scipy.special import erfc
from scipy.sparse.linalg import LinearOperator, gmres
from numpy.polynomial.legendre import leggauss
from geofield_m3 import Cell, module, solve, natural, response

DAY=86400.; YEAR=365*DAY

def periodic_kernel(cells, dt, years=2, points=None, order=32, k=1.5, alpha=.7e-6):
    """End-of-bin ZOH convolution. Old tail distributed as a constant annual mean.
    tail[i,j] is the unallocated positive step response after years*YEAR.
    Its contribution error is bounded by tail @ (max(q)-min(q)) per receiver.
    """
    N=round(YEAR/dt)
    if dt<=0 or not np.isclose(N*dt,YEAR) or int(years)!=years or years<1:
        raise ValueError('invalid periodic grid')
    A=np.array([c.a for c in cells]); B=np.array([c.b for c in cells]); L=np.linalg.norm(B-A,axis=1)
    X=(A+B)/2 if points is None else np.asarray(points,dtype=float)
    nodes,w=leggauss(order); rmin=np.array([c.radius for c in cells]); H=np.zeros((N,len(X),len(cells)))
    for i,x in enumerate(X):
        ds=[]; ws=[]
        for sign in (1,-1):
            a=A.copy(); b=B.copy(); a[:,2]*=sign; b[:,2]*=sign
            u=(b-a)/L[:,None]; v=x-a; p=np.sum(v*u,axis=1)
            r=np.maximum(np.sqrt(np.maximum(np.sum(v*v,axis=1)-p*p,0.)),rmin)
            lo=np.arcsinh(-p/r); hi=np.arcsinh((L-p)/r); half=(hi-lo)/2
            ds.append(r[:,None]*np.cosh((lo+hi)[:,None]/2+half[:,None]*nodes))
            ws.append(sign*half[:,None]*w/(4*np.pi*k))
        previous=np.zeros(len(cells))
        for y in range(years):
            # one year of step responses at a time; differencing exactly integrates each age bin
            age=(y*N+np.arange(1,N+1))*dt
            g=sum(np.einsum('tjq,jq->tj',erfc(d[None,:,:]/np.sqrt(4*alpha*age[:,None,None])),v) for d,v in zip(ds,ws))
            H[:,i,:]+=np.diff(np.vstack([previous,g]),axis=0); previous=g[-1]
        # use independent analytic steady response below, not quadrature cancellation
    steady=response(cells,np.inf,k,alpha,order,points=X)
    tail=steady-H.sum(axis=0)
    if np.min(H)<-1e-10 or np.min(tail)<-1e-9: raise ValueError('nonpositive thermal kernel')
    H+=tail[None,:,:]/N
    return H,tail

def tail_variation_bound(cells, years, flux_range, k=1.5, alpha=.7e-6, receiver_depths=None):
    """Uniform fixed-profile bound for replacing old periodic history by its mean.

    Applies to the exact finite-line kernel with time-independent radial
    regularization. It bounds neither quadrature nor feedback of the solution.
    Integrate the absolute time derivative of each direct/image impulse kernel.
    """
    ranges=np.asarray(flux_range,dtype=float)
    if ranges.shape!=(len(cells),) or not np.all(np.isfinite(ranges)) or np.any(ranges<0) or not np.isfinite(years) or years<=0 or min(k,alpha)<=0:
        raise ValueError('invalid tail bound inputs')
    # rho*c = k/alpha; differentiate erfc(r/sqrt(4*alpha*t))/(4*pi*k*r).
    C=1/(k*np.sqrt(alpha)*(4*np.pi)**1.5)
    age=years*YEAR
    lengths=np.array([c.length for c in cells])
    # Primitive of zero-mean periodic q from any phase <= YEAR*range(q)/4.
    # Direct and image estimated separately.
    bound=float((YEAR/4)*2*C*(1+2/(3*np.e))*age**(-1.5)*(lengths@ranges))
    if receiver_depths is None:
        return bound
    depths=np.asarray(receiver_depths,dtype=float)
    a=np.array([c.a[2] for c in cells]); b=np.array([c.b[2] for c in cells])
    radii=np.array([c.radius for c in cells])
    if not depths.size or not np.all(np.isfinite(depths)) or np.any(depths<0) or np.any(a<0) or np.any(b<0):
        raise ValueError('image cancellation bound requires nonnegative depths')
    # At common physical arclength the two squared distances differ by
    # 4*z_receiver*z_source plus at most radius^2 from perpendicular
    # radial regularization. Integrating |partial_beta g'| gives C*A^-2.5.
    delta_beta=(4*float(depths.max())*(a+b)/2+radii**2)/(4*alpha)
    paired=float((YEAR/4)*C*age**(-2.5)*((lengths*ranges)@delta_beta))
    return min(bound,paired)


def periodic(cells,paths,dt=28800.,years=2,tin=2.,flow=3/60000,day0=-90.,hours=8,points=None,order=32,annual_target_kWh=None,inlet_bounds=None,power_profile_W=None,outlet_bounds=None,lattice=None,compact=False,profile_sink=None):
    """Separate hydraulic paths, jointly coupled soil. Repeated year, fixed inlet.
    Each path is (indices into global cells, local path). No off-state fluid exchange.
    Optional annual energy target determines a common constant inlet. Alternatively a nonnegative
    whole-year net power profile determines a common inlet per active bin; fixed equal flows.
    Zero demand in an active bin means circulating at zero net power, not pump shutdown.
    """
    N=round(YEAR/dt); n=len(cells); t=np.arange(1,N+1)*dt
    if not np.isclose(DAY/dt,round(DAY/dt)) or not np.isclose(hours*3600/dt,round(hours*3600/dt)) or not 0<hours<=24: raise ValueError('duty grid')
    active=(np.arange(N)*dt<180*DAY)&(np.arange(N)*dt%DAY<hours*3600)
    if power_profile_W is not None:
        demand=np.asarray(power_profile_W,dtype=float)
        if annual_target_kWh is not None or demand.shape!=(N,) or not np.all(np.isfinite(demand)) or np.any(demand<0) or np.any(demand[~active]!=0):
            raise ValueError('invalid power profile')
    else:
        demand=None
    ids=np.flatnonzero(active); depth=np.array([(c.a[2]+c.b[2])/2 for c in cells]); L=np.array([c.length for c in cells]); T=natural(depth[None,:],day0+t[:,None]/DAY)
    if compact and lattice is None: raise ValueError('compact mode requires lattice')
    def operator(points=None):
        if compact:
            return lattice_operator(cells,dt,years,lattice,points,order)
        H,tail=(periodic_kernel(cells,dt,years,points,order) if lattice is None else
                lattice_kernel(cells,dt,years,lattice,points,order))
        H0=H[0].copy(); K=rfft(H,axis=0); del H
        return lambda q: irfft(np.einsum('fij,fj->fi',K,rfft(q,axis=0)),n=N,axis=0), H0, tail, K.nbytes
    conv,H0,tail,storage=operator()
    B=np.zeros((n,n)); offset=np.zeros(n); counts=np.zeros(n,int)
    for ix,p in paths:
        ix=np.asarray(ix); counts[ix]+=1; local=[cells[i] for i in ix]; z=np.zeros((len(ix),len(ix)))
        offset[ix]=solve(local,p,z,np.zeros(len(ix)),tin,flow)['q']
        for j in range(len(ix)):
            basis=np.zeros(len(ix)); basis[j]=1
            B[ix,ix[j]]=solve(local,p,z,basis,tin,flow)['q']-offset[ix]
    if not np.all(counts==1):raise ValueError('paths must partition cells')
    def full(x):
        q=np.zeros((N,n));q[ids]=x.reshape(-1,n);return q
    if demand is not None:
        # Eliminate the scalar common inlet from q=B@(wall-tin) and L@q=P.
        b=B.sum(axis=1); conductance=float(L@b)
        if not np.isfinite(conductance) or conductance<=0:
            raise RuntimeError('invalid power sensitivity')
        effective=B-np.outer(b,L@B)/conductance
        rhs=(T[ids]@effective.T+np.outer(demand[ids],b)/conductance).ravel()
    else:
        effective=B
        rhs=(T[ids]@B.T+offset).ravel()
    def matvec(x):return (x.reshape(-1,n)+conv(full(x))[ids]@effective.T).ravel()
    M=np.linalg.inv(np.eye(n)+effective@H0); pre=LinearOperator((len(ids)*n,)*2,matvec=lambda x:(x.reshape(-1,n)@M.T).ravel())
    op=LinearOperator(pre.shape,matvec=matvec)
    def linear_solve(b):
        x,info=gmres(op,b,M=pre,rtol=1e-9,atol=1e-10,restart=40,maxiter=100)
        if info!=0:raise RuntimeError('periodic solve failed: '+str(info))
        return x
    x=linear_solve(rhs)
    if annual_target_kWh is not None:
        if not np.isfinite(annual_target_kWh) or annual_target_kWh<=0:
            raise ValueError('annual target must be positive and finite')
        # Fluid equations are translation invariant: q(T,tin)=B@(T-tin).
        drhs=np.broadcast_to(-B.sum(axis=1),(len(ids),n)).ravel()
        dx=linear_solve(drhs)
        slope=float((dx.reshape(-1,n)@L).sum()*dt/3.6e6)
        if not np.isfinite(slope) or slope>=0:raise RuntimeError('invalid energy sensitivity')
        change=(annual_target_kWh-float((x.reshape(-1,n)@L).sum()*dt/3.6e6))/slope
        tin+=change; x+=change*dx; rhs+=change*drhs
    q=full(x); wall=T-conv(q); err=np.max(abs(matvec(x)-rhs)); powers=q@L
    if demand is not None:
        inlet=(wall[ids]@(L@B)-demand[ids])/conductance
        if not np.allclose(powers,demand,rtol=1e-8,atol=1e-6):
            raise RuntimeError('power profile residual')
    else:
        inlet=np.full(len(ids),tin)
    def enforce(bounds,values,label):
        if bounds is not None:
            low,high=bounds
            if not np.isfinite(low+high) or low>high or not np.all((values>=low)&(values<=high)):
                raise ValueError(label+' outside specified bounds')
    enforce(inlet_bounds,inlet,'inlet')
    energy=powers.sum()*dt/3.6e6; power=[]; balance=0.; outlet=[]
    for ix,p in paths:
        ix=np.asarray(ix); local=[cells[i] for i in ix]; lp=L[ix]; pp=q[:,ix]@lp
        power.append(pp);outlet.append(inlet+pp[ids]/(flow*3.8e6))
        for m,j in enumerate(ids):
            r=solve(local,p,np.zeros((len(ix),len(ix))),wall[j,ix],inlet[m],flow)
            balance=max(balance,abs(r['power']-pp[j]),abs(r['balance']))
    horizontal=np.array([c.a[2]==c.b[2] for c in cells]); result=dict(annual_kWh=float(energy),peak_W=float(powers.max()),min_active_W=float(powers[ids].min()),winter_end_W=float(powers[ids[np.argmin(abs(t[ids]/DAY+day0))]]),horizontal_kWh=float((q[:,horizontal]@L[horizontal]).sum()*dt/3.6e6),vertical_kWh=float((q[:,~horizontal]@L[~horizontal]).sum()*dt/3.6e6),min_wall_C=float(wall.min()),min_active_wall_C=float(wall[ids].min()),min_outlet_C=float(np.min(outlet)),max_outlet_C=float(np.max(outlet)),residual=float(err),energy_balance_W=float(balance),tail_wall_bound_K=float(np.max(np.abs(tail)@np.ptp(q,axis=0))),module_kWh=[float(p.sum()*dt/3.6e6) for p in power])
    enforce(outlet_bounds,np.asarray(outlet),'outlet')
    result.update(inlet_C=float(tin) if demand is None else None,
                  min_inlet_C=float(inlet.min()),max_inlet_C=float(inlet.max()),
                  min_module_active_W=float(min(p[ids].min() for p in power)),
                  profile_error_W=None if demand is None else float(np.max(abs(powers-demand))),
                  active_mean_W=float(powers[ids].mean()),hours_per_day=hours,
                  annual_target_kWh=annual_target_kWh,thermal_spectrum_bytes=int(storage),compact=compact,
                  tail_variation_bound_K=tail_variation_bound(cells,years,np.ptp(q,axis=0)),
                  tail_paired_bound_K=tail_variation_bound(cells,years,np.ptp(q,axis=0),receiver_depths=depth))
    if annual_target_kWh is not None and not np.isclose(energy,annual_target_kWh,rtol=1e-8,atol=1e-7):
        raise RuntimeError('annual energy target residual')
    if points is not None:
        point_conv,_,ptail,point_storage=operator(points)
        anomaly=point_conv(q); del point_conv
        result['receiver_spectrum_bytes']=int(point_storage)
        result['root_tail_paired_bound_K']=tail_variation_bound(cells,years,np.ptp(q,axis=0),
                                                                receiver_depths=np.array(points)[:,2])
        natural_T=natural(np.array(points)[None,:,2],day0+t[:,None]/DAY); actual=natural_T-anomaly
        # Interpolate zero crossings between samples of the repeated year; not latent-heat physics.
        extra=extra_negative_hours(natural_T,actual,dt)
        result.update(root_interpolated_extra_negative_hours=float(extra.max()),
                      root_points_with_extra_negative_time=int(np.sum(extra>1e-9)),root_max_cooling_K=float(anomaly.max()),root_max_extra_frozen_hours=float(np.max(np.sum((actual<0)&(natural_T>=0),axis=0))*dt/3600),root_new_frost_points=int(np.sum(np.any((actual<0)&(natural_T>=0),axis=0))),root_tail_bound_K=float(np.max(np.abs(ptail)@np.ptp(q,axis=0))))
    if profile_sink is not None:
        # Optional numerical-audit observation only; no change to the solve.
        inlet_full=np.full(N,np.nan); inlet_full[ids]=inlet
        outlet_full=np.full((N,len(paths)),np.nan); outlet_full[ids]=np.asarray(outlet).T
        component_power=[]
        for ix,_ in paths:
            ix=np.asarray(ix)
            for mask in (horizontal[ix],~horizontal[ix]):
                jj=ix[mask]; component_power.append(q[:,jj]@L[jj])
        profile_sink.update(inlet=inlet_full[:,None],outlet=outlet_full,
                            wall_min=wall.min(axis=1)[:,None],wall_max=wall.max(axis=1)[:,None],
                            power=np.asarray(power).T,components=np.asarray(component_power).T)
        if points is not None:
            profile_sink.update(root=actual,natural_root=natural_T)
    return result

def array_module(spacing=None, **kw):
    cells,p=module(**kw); n=len(cells); paths=[(list(range(n)),p)]
    if spacing is not None:
        shift=np.array([spacing,0,0]);cells+= [Cell(tuple(np.array(c.a)+shift),tuple(np.array(c.b)+shift),c.radius,c.rb,c.cross) for c in cells];paths.append((list(range(n,2*n)),p))
    return cells,paths


def extra_negative_hours(natural_T,actual_T,dt):
    """Duration of actual < 0 and natural >= 0, with periodic linear interpolation.
    Arrays [time,receiver]. This is a temperature diagnostic, not phase change.
    """
    natural_T=np.asarray(natural_T,dtype=float);actual_T=np.asarray(actual_T,dtype=float)
    if natural_T.shape!=actual_T.shape or natural_T.ndim!=2 or len(natural_T)<2 or dt<=0 or not np.isfinite(dt) or not np.all(np.isfinite(natural_T)) or not np.all(np.isfinite(actual_T)):
        raise ValueError('invalid temperature grid')
    def interval(x):
        y=np.roll(x,-1,axis=0); down=(x>=0)&(y<0); up=(x<0)&(y>=0)
        crossing=np.divide(x,x-y,out=np.zeros_like(x),where=down|up)
        lo=np.where(down,crossing,0.);hi=np.where(up,crossing,np.where((x>=0)&(y>=0),0.,1.))
        return lo,hi
    a,b=interval(actual_T);c,d=interval(natural_T)
    return (np.maximum(0.,b-a-np.maximum(0.,np.minimum(b,d)-np.maximum(a,c)))).sum(axis=0)*dt/3600


def lattice_modules(side,spacing,**kw):
    """Finite triangular lattice, same orientation of each module, no common feeders."""
    if not isinstance(side,int) or side<1 or spacing<=2*kw.get('a',4.):
        raise ValueError('invalid lattice geometry')
    base,path=module(**kw);cells=[];paths=[];points=[]
    a=kw.get('a',4.)
    for i in range(side):
        for j in range(side):
            shift=np.array([spacing*(i+j/2),spacing*np.sqrt(3)*j/2,0.])
            first=len(cells)
            cells.extend(Cell(tuple(np.array(c.a)+shift),tuple(np.array(c.b)+shift),c.radius,c.rb,c.cross) for c in base)
            paths.append((list(range(first,len(cells))),path))
            points.extend((np.array(p)+shift).tolist() for p in [(a/2,.15,.5),(a/2,.15,1.),(a,.15,1.),(a,.15,2.)])
    return cells,paths,points


def _lattice_geometry(cells,lattice,points):
    """Validate translation-equivalence and return one source and receiver block."""
    side,spacing=lattice
    if not isinstance(side,int) or side<1 or not np.isfinite(spacing) or spacing<=0:
        raise ValueError('invalid lattice')
    count=side**2
    if not cells or len(cells)%count:
        raise ValueError('invalid lattice cell count')
    n=len(cells)//count; base=cells[:n]
    shifts=np.array([[spacing*(i+j/2),spacing*np.sqrt(3)*j/2,0.] for i in range(side) for j in range(side)])
    for m,shift in enumerate(shifts):
        for c,b in zip(cells[m*n:(m+1)*n],base):
            if (not np.allclose(c.a,np.array(b.a)+shift,rtol=0,atol=1e-10)
                or not np.allclose(c.b,np.array(b.b)+shift,rtol=0,atol=1e-10)
                or (c.radius,c.rb,c.cross)!=(b.radius,b.rb,b.cross)):
                raise ValueError('nonidentical lattice geometry')
    if points is None:
        X=np.array([(np.array(c.a)+c.b)/2 for c in base])
    else:
        points=np.asarray(points,dtype=float)
        if points.ndim!=2 or points.shape[1]!=3 or not len(points) or len(points)%count:
            raise ValueError('invalid lattice points')
        X=points[:len(points)//count]
        for m,shift in enumerate(shifts):
            if not np.allclose(points[m*len(X):(m+1)*len(X)],X+shift,rtol=0,atol=1e-10):
                raise ValueError('nonidentical lattice receivers')
    return side,spacing,base,X


def _lattice_blocks(base,X,side,spacing,dt,years,order):
    """Single source of translated responses for both representations."""
    for di in range(1-side,side):
        for dj in range(1-side,side):
            shift=np.array([spacing*(di+dj/2),spacing*np.sqrt(3)*dj/2,0.])
            shifted=[Cell(tuple(np.array(c.a)+shift),tuple(np.array(c.b)+shift),c.radius,c.rb,c.cross) for c in base]
            block,rest=periodic_kernel(shifted,dt,years,points=X,order=order)
            yield di,dj,block,rest


def _block_positions(side,nr,n,di,dj):
    for i in range(max(0,-di),min(side,side-di)):
        for j in range(max(0,-dj),min(side,side-dj)):
            a=i*side+j; b=(i+di)*side+j+dj
            yield slice(a*nr,(a+1)*nr),slice(b*n,(b+1)*n)


def lattice_kernel(cells,dt,years,lattice,points=None,order=32):
    """Dense reference representation of the finite translated blocks."""
    side,spacing,base,X=_lattice_geometry(cells,lattice,points)
    count=side**2; n=len(base); nr=len(X); N=round(YEAR/dt)
    H=np.empty((N,count*nr,count*n)); tail=np.empty((count*nr,count*n))
    for di,dj,block,rest in _lattice_blocks(base,X,side,spacing,dt,years,order):
        for rows,cols in _block_positions(side,nr,n,di,dj):
            H[:,rows,cols]=block; tail[rows,cols]=rest
    return H,tail


def lattice_operator(cells,dt,years,lattice,points=None,order=32):
    """Finite spatial block-Toeplitz convolution, circular in time only.

    Zero-pad sources in both spatial lattice coordinates to 2*side-1.
    The kernel indexed by receiver minus source is embedded modulo that size.
    No full time-dependent receiver-by-source matrix is allocated. The
    instantaneous matrix and tail bound matrix remain dense.
    """
    side,spacing,base,X=_lattice_geometry(cells,lattice,points)
    count=side**2; n=len(base); nr=len(X); N=round(YEAR/dt); pad=2*side-1
    spectrum=np.empty((N//2+1,pad,pad,nr,n),dtype=complex)
    H0=np.empty((count*nr,count*n)); tail=np.empty_like(H0)
    for di,dj,block,rest in _lattice_blocks(base,X,side,spacing,dt,years,order):
        spectrum[:,(-di)%pad,(-dj)%pad]=rfft(block,axis=0)
        for rows,cols in _block_positions(side,nr,n,di,dj):
            H0[rows,cols]=block[0]; tail[rows,cols]=rest
    spectrum=fft2(spectrum,axes=(1,2),overwrite_x=True)
    def conv(q):
        q=np.asarray(q)
        if q.shape!=(N,count*n) or not np.isrealobj(q):raise ValueError('invalid convolution input')
        Q=rfft(q.reshape(N,side,side,n),axis=0)
        Q=fft2(Q,s=(pad,pad),axes=(1,2))
        Y=np.einsum('fxyij,fxyj->fxyi',spectrum,Q,optimize=True)
        Y=ifft2(Y,axes=(1,2),overwrite_x=True)[:,:side,:side,:]
        return irfft(Y,n=N,axis=0).reshape(N,count*nr)
    return conv,H0,tail,spectrum.nbytes
