import numpy as np
from scipy.special import erf
from scipy.optimize import linprog
import json, math, sys, itertools
from pathlib import Path
DAY=86400.; YEAR=365*DAY; RUN=8*3600.; HEAT=180; DUTY=HEAT*RUN/YEAR
ALPHA=.7e-6; K=1.5; RHO_C=K/ALPHA
# This is a linear heat-conduction screening model, NOT a coupled fluid/soil solver.
# Oct 15 origin; coldest surface day 92. Fixed surface temperature anomaly 0.
def baseline(z,phase,mean=7.,amp=10.):
    delta=np.sqrt(ALPHA*YEAR/np.pi)
    return mean-amp*np.exp(-z/delta)*np.cos(2*np.pi*(phase/DAY-92)/365-z/delta)
def cum(t):
    y=np.floor(t/YEAR); rem=t-y*YEAR; d=np.floor(rem/DAY)
    return y*HEAT*RUN+np.minimum(d,HEAT)*RUN+np.where(d<HEAT,np.minimum(rem-d*DAY,RUN),0)
def setup(logstep=.035,daystep=5):
    end=1000*YEAR
    edges=np.r_[0.,np.geomspace(.01,end,int(np.log(end/.01)/logstep)+1)]
    # exact horizon cuts and age zero; integration within each bin uses geometric midpoint.
    edges=np.unique(np.r_[edges,[YEAR,50*YEAR,100*YEAR,end]])
    age=np.sqrt(edges[:-1]*edges[1:]); age[0]=edges[1]/2
    days=np.unique(np.r_[np.arange(0,365,daystep),179,180,364]); phase=(days[:,None]*DAY+np.array([8,24])[None,:]*3600).ravel()
    # Use phase within a year, 365-day end is represented as YEAR (end of day 364).
    weights=cum(phase[:,None]-edges[:-1])-cum(phase[:,None]-edges[1:])
    return edges,age,phase,weights

def geometry(a,h,z):
    xy=np.array([[0,0],[a,0],[1.5*a,np.sqrt(3)*a/2],[.5*a,np.sqrt(3)*a/2]])
    # 3 boreholes, collector at corner 0. Four horizontal heat-exchanging legs.
    horiz=[(np.r_[xy[i],z],np.r_[xy[(i+1)%4],z],1) for i in range(4)]
    vert=[(np.r_[p,z],np.r_[p,z+h],0) for p in xy[1:]]
    obs=[]; kind=[]
    for A,B,_ in vert:
        for depth in np.unique(np.r_[.15,.5,1,2,np.linspace(.05*h,.95*h,9),h-.15]):
            if 0<depth<h:
                # sample two azimuths, exterior bore radius
                for v in [[0,.0285,0],[.0285,0,0]]:
                    obs.append(A+np.array(v)+[0,0,depth]);kind.append(0)
    for A,B,_ in horiz:
        for f in [.015,.1,.25,.5,.75,.9,.985]:
            # top surface of horizontal pipe
            p=A+(B-A)*f
            obs.append(p+[0,0,-.0125]);kind.append(1)
            # root zone sensors directly above route, conservative chosen depths
            for depth in [.5,1.]:
                obs.append([p[0],p[1],depth]);kind.append(2)
    for p in xy[1:]:
        for depth in [.5,1.]:obs.append([*p,depth]);kind.append(2)
    return vert+horiz,np.array(obs),np.array(kind)

def response(segs,obs,age,shifts):
    # Analytic spatial integral of the instantaneous 3D point-source kernel along a line.
    # Image subtraction implements fixed surface anomaly. At t->infty the time integral is 1/(4*pi*k*r).
    dt=4*ALPHA*age; root=np.sqrt(dt)
    pref=1/(8*np.pi*K*age) # sqrt(pi*alpha*t)/(rho_c*(4*pi*alpha*t)^1.5) = 1/(8*pi*k*t)
    result=np.zeros((len(obs),2,len(age)))
    steady=np.zeros((len(obs),2))
    for shift in shifts:
        for A,B,k in segs:
            A=A+shift;B=B+shift
            for sign in [1,-1]:
                a=A.copy();b=B.copy();a[2]*=sign;b[2]*=sign
                u=b-a; L=np.linalg.norm(u);u/=L
                v=obs-a;p=v@u; r2=np.maximum(np.sum(v*v,axis=1)-p*p,1e-14)
                r=np.sqrt(r2)
                # avoids floating point cancellation for projection far outside segment in steady term
                steady[:,k]+=sign*(np.arcsinh((L-p)/r)+np.arcsinh(p/r))/(4*np.pi*K)
                term=np.exp(-r2[:,None]/dt)*(erf((L-p[:,None])/root)+erf(p[:,None]/root))*pref
                result[:,k,:]+=sign*term
    return np.maximum(result,0),steady

def evaluate(a,h,z,grid=3,logstep=.035,daystep=5,horiz=True,mean=7.,amp=10.,strict=False):
    edges,age,phase,W=setup(logstep,daystep);segs,obs,kind=geometry(a,h,z)
    # 2a pitch in each triangular basis direction; exactly one assigned cell per module.
    shifts=[np.array([2*a*i+a*j,np.sqrt(3)*a*j,0]) for i in range(-(grid//2),grid//2+1) for j in range(-(grid//2),grid//2+1)]
    G,S=response(segs,obs,age,shifts)
    # For 1000 years the cutoff is relative to beginning of current-year season.
    # Here finite ages are counted before observation, i.e. 1000 full years of prior periodic operation.
    A=np.einsum('okt,pt->opk',G,W,optimize=True)
    # Tail extrapolation to infinite past using exact steady integral minus numerical integral.
    # Use tail only beyond 1000 years; discretization error in integral is checked by refinement.
    integ=np.einsum('okt,t->ok',G,np.diff(edges),optimize=True)
    # midpoint error can be signed; correct total using analytic steady response for DC.
    correction=(S-integ)*DUTY
    Ainf=np.maximum(A+correction[:,None,:],0)
    T=baseline(obs[:,2,None],phase[None,:],mean,amp); wall=kind!=2
    # Root zone screen: additional cooling <=0.5K; NOT a proof of no additional natural frost.
    b=np.where(wall[:,None],T-1.,.1 if strict else .5)
    if strict:
        protected=(~wall)&(np.min(T,axis=1)>0)
        b[protected]=np.minimum(b[protected],T[protected])
    # For wall criterion no artificial freezing, 1C buffer. If naturally colder, reject this design.
    lengths=np.array([3*h,4*a]); c=-lengths
    def solve(A,mask=None):
        if np.any(b<0):return np.array([0.,0.]),0.,'baseline'
        opt=linprog(c,A_ub=A.reshape(-1,2),b_ub=b.ravel(),bounds=[(0,None),(0,None if horiz else 0)],method='highs')
        if not opt.success: return np.array([0.,0.]),0.,'infeasible'
        x=opt.x; ratios=(A@x)/np.maximum(b,1e-10); idx=np.unravel_index(np.argmax(ratios),ratios.shape); lim=['vertical','horizontal','root'][kind[idx[0]]]
        return x,float(lengths@x),lim
    x,P,lim=solve(Ainf)
    # equal linear extraction screen, optionally compare with ideal independent allocation
    same=np.min(b/np.maximum(Ainf.sum(axis=2),1e-30));same=max(0.,same)
    # Diagnostic worst values under the selected extraction profile.
    anomaly=Ainf@x; Tmin=float(np.min((T-anomaly)[wall])); root=float(np.max(anomaly[~wall]))
    # conservative hydraulic resistance at laminar 25x3.5 horiz, 20x2 inner and 40x3.7 outer.
    mu=.005; dh=.018; di=.016; ro=.0326/2; ri=.02/2
    rhor=128*mu/(np.pi*dh**4); rinn=128*mu/(np.pi*di**4)
    rann=8*mu/(np.pi*(ro**4-ri**4-(ro**2-ri**2)**2/np.log(ro/ri)))
    flow=P/(3.8e6*3); dp=flow*(rhor*lengths[1]+(rinn+rann)*lengths[0]); area=2*np.sqrt(3)*a*a
    vhor=np.pi*dh**2/4*lengths[1]*1000; vvert=np.pi*(.0326**2-.02**2+.016**2)/4*lengths[0]*1000
    horizons={}
    for yr in [1,50,100,1000]:
        use=edges[1:]<=yr*YEAR
        ah=np.einsum('okt,pt->opk',G[:,:,use],W[:,use],optimize=True)
        xx,pp,ll=solve(ah)
        horizons[str(yr)]={'P_W':pp,'Tmin_at_asymptotic_load':float(np.min((T-ah@x)[wall]))}
    return dict(root_min_1m=float(np.min((T-anomaly)[(~wall)&(obs[:,2]==1)])),root_natural_min_1m=float(np.min(T[(~wall)&(obs[:,2]==1)])),mean=mean,amp=amp,strict=strict,horizons=horizons,a=a,h=h,z=z,grid=grid,P_W=P,qv=float(x[0]),qh=float(x[1]),P_equal=float(same*sum(lengths)),limit=lim,Tmin=Tmin,root=root,area=area,area_kw=area/(P/1000) if P>0 else None,annual_kWh=P/1000*1440,flow_lmin=flow*60000,dp_kPa=dp/1000,vol_L=vhor+vvert,hor_m=float(lengths[1]),vert_m=float(lengths[0]),tail_correction_max=float(np.max(abs(correction))), min_base=float(np.min(T[wall])))

def worker(args):return evaluate(*args)
if __name__=='__main__':
    from multiprocessing import Pool
    out=[]
    params=list(itertools.product([8,12,16,20],[5,10,15,20,30],[1.5,2,3]))+[(14,h,z) for h in [5,10,15,20,30] for z in [1.5,2,2.5,3]]
    with Pool(4) as pool:
        for r in pool.imap_unordered(worker,params):
            out.append(r)
            print(r['a'],r['h'],r['z'],round(r['P_W']),r['limit'],flush=True)
            # optional progress retained in stdout
    out.sort(key=lambda r:(r['a'],r['h'],r['z']))
    path=Path(__file__).with_name('geofield_module_screening_results.json');path.write_text(json.dumps({'model':'GF-M1 linear screening','assumptions':{'k_W_mK':K,'alpha_m2_s':ALPHA,'surface_mean_C':7,'surface_amplitude_C':10,'heating_days':HEAT,'hours_per_day':8,'wall_min_C':1,'root_max_anomaly_K':.5,'root_depths_m':[.5,1],'module_array':'3x3','cell_area_formula':'2 sqrt(3) a^2','flux_model':'two uniform prescribed linear loads, not coupled fluid transport'},'results':out},indent=2),encoding='utf8')
