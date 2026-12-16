"""G1 emergence audit: stratify native restart errors; compare shadow policies only."""
import argparse
import json
from pathlib import Path
import numpy as np
from netCDF4 import Dataset
from .fsd import read_grid
from .g1_restart import DIAMETER, TOL, AREA_MIN, mapping

# Edges are diagnostic strata, NOT constitutive thresholds.
EDGES=(0.,1e-8,1e-6,1e-4,.001,.01,.05,.15,.5,.8,1.000000001)
ERRORS=(1e-10,1e-8,1e-6,1e-4,1e-3,1e-2,.05)

def assess(a,f):
    total,ba,ina,bf,bc,ok,fl,g,k=mapping(a,f)
    occupied=(a>0)&~ina[None]&~ba[None]
    sums=f.sum(axis=0)
    invalid=occupied & ((~np.isfinite(f)|(f<0)|(f>1+TOL)).any(axis=0)|~np.isfinite(sums)|(sums<=0))
    closure=np.abs(sums-1)
    usable=occupied&~invalid
    # Counterfactual only: bounded conditional distribution, no state mutation.
    with np.errstate(divide='ignore',invalid='ignore'):
        ratio=np.divide(f[DIAMETER>300].sum(axis=0),sums,out=np.zeros_like(a),where=usable)
        candidate=np.divide((np.where(usable,a,0)*ratio).sum(axis=0),total,out=np.zeros_like(total),where=total>AREA_MIN)
    admissible=~ba&~ina&~invalid.any(axis=0)&~(usable&(closure>.05)).any(axis=0)
    admissible &= np.isfinite(candidate)&(candidate>=0)&(candidate<=1+TOL)
    shadow=np.where(admissible,.2*(.05+.95*np.clip(candidate,0,1)),np.nan)
    return total,ba,ina,bf,occupied,invalid,usable,closure,shadow

def record():
    return dict(categories=0,ice_km2=0.,invalid_bins_or_zero=0,invalid_ice_km2=0.,
                max_closure_error=0.,threshold_counts=[0]*len(ERRORS),
                threshold_ice_km2=[0.]*len(ERRORS))

def accumulate(r,sel,weights,invalid,usable,closure):
    r['categories']+=int(sel.sum())
    r['ice_km2']+=float(weights[sel].sum())
    bad=sel&invalid
    r['invalid_bins_or_zero']+=int(bad.sum())
    r['invalid_ice_km2']+=float(weights[bad].sum())
    good=sel&usable
    if good.any(): r['max_closure_error']=max(r['max_closure_error'],float(closure[good].max()))
    for i,t in enumerate(ERRORS):
        m=good&(closure>t)
        r['threshold_counts'][i]+=int(m.sum())
        r['threshold_ice_km2'][i]+=float(weights[m].sum())

def audit(path,grid):
    mask,lat,area=grid
    regions={}
    with Dataset(path) as ds:
        av=ds['aicen']
        bins=[ds[f'fsd{k:03d}'] for k in range(1,13)]
        if av.dimensions!=('ncat','nj','ni') or av.shape[1:]!=mask.shape or any(v.dimensions!=av.dimensions or v.shape!=av.shape for v in bins) or 'fsd013' in ds.variables:
            raise ValueError('Unexpected restart layout')
        for name in ('global','SH','NH'):
            regions[name]=dict(by_cell_concentration=[record() for _ in EDGES[:-1]],
                by_category_occupancy=[record() for _ in EDGES[:-1]],
                by_thickness_category=[record() for _ in range(av.shape[0])],
                bad_area_cells=0,strict_failed_cells=0,shadow_recovered_cells=0,
                shadow_recovered_ice_km2=0.,shadow_unresolved_cells=0)
        for j in range(0,mask.shape[0],32):
            sl=slice(j,j+32)
            a=np.ma.asarray(av[:,sl,:],dtype=float).filled(np.nan)
            f=np.stack([np.ma.asarray(v[:,sl,:],dtype=float).filled(np.nan) for v in bins])
            total,ba,ina,bf,occ,invalid,usable,closure,shadow=assess(a,f)
            weights=a*area[sl][None]
            for name,r in regions.items():
                wet=mask[sl]==1
                if name!='global': wet &= (lat[sl]<0 if name=='SH' else lat[sl]>=0)
                sel=occ&wet[None]
                r['bad_area_cells']+=int((wet&ba).sum())
                failed=wet&bf
                recovered=failed&np.isfinite(shadow)
                r['strict_failed_cells']+=int(failed.sum())
                r['shadow_recovered_cells']+=int(recovered.sum())
                r['shadow_unresolved_cells']+=int((failed&~recovered).sum())
                r['shadow_recovered_ice_km2']+=float((total*area[sl])[recovered].sum())
                for key,field in [('by_cell_concentration',total[None]),('by_category_occupancy',a)]:
                    for i,(lo,hi) in enumerate(zip(EDGES[:-1],EDGES[1:])):
                        accumulate(r[key][i],sel&(field>=lo)&(field<hi),weights,invalid,usable,closure)
                for i,row in enumerate(r['by_thickness_category']):
                    accumulate(row,sel[i],weights[i],invalid[i],usable[i],closure[i])
    return dict(restart=str(path),unknown_mask=int(np.isnan(mask).sum()),regions=regions)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--grid-history',type=Path,required=True)
    p.add_argument('restarts',type=Path,nargs='+')
    args=p.parse_args()
    grid=read_grid(args.grid_history)
    print(json.dumps(dict(concentration_edges=EDGES,closure_thresholds=ERRORS,
        shadow_policy='diagnostic only; category ratio; reject closure above 0.05 or invalid bins',
        results=[audit(p,grid) for p in args.restarts]),indent=2,allow_nan=False))

if __name__=='__main__':
    main()
