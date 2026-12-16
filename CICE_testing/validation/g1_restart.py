"""G1 read-only restart audit matching the strict Fortran DTSF mapper."""
import argparse
import json
from pathlib import Path
import numpy as np
from netCDF4 import Dataset
from .fsd import read_grid

# Icepack nfsd=12 radius bounds; diameter centres are adjacent sums.
BOUNDS = np.array([.0665,5.31030847,14.2865861,29.0576686,52.4122136,
                   87.8691405,139.518470,211.635752,308.037274,
                   431.203059,581.277225,755.141047,945.812834])
DIAMETER = BOUNDS[:-1]+BOUNDS[1:]
TOL=1e-10
AREA_MIN=1e-12

def mapping(a,f,threshold=300.,gmin=.05,ktens=.2):
    """Arrays: category,y,x and bin,category,y,x; no input repair."""
    total=a.sum(axis=0)
    badarea=(~np.isfinite(a)|(a<0)|(a>1+TOL)).any(axis=0)|~np.isfinite(total)|(total>1+TOL)
    inactive=~badarea & (total<=AREA_MIN)
    occupied=(a>0)&~inactive[None]&~badarea[None]
    sums=f.sum(axis=0)
    badcat=occupied & ((~np.isfinite(f)|(f<0)|(f>1+TOL)).any(axis=0)|~np.isfinite(sums)|(np.abs(sums-1)>TOL))
    badfsd=badcat.any(axis=0)
    # Ignore invalid or empty category values without altering source arrays.
    large=np.where(occupied,f[DIAMETER>threshold].sum(axis=0),0.)
    with np.errstate(invalid="ignore",divide="ignore"):
        fraction=(np.where(occupied,a,0.)*large).sum(axis=0)/total
    active=~badarea&~inactive&~badfsd
    badfsd |= active & (~np.isfinite(fraction)|(fraction < -TOL)|(fraction>1+TOL))
    valid=~badarea&~inactive&~badfsd
    fraction=np.where(valid,np.clip(fraction,0,1),np.nan)
    g=np.where(inactive,1.,gmin+(1-gmin)*fraction)
    return total,badarea,inactive,badfsd,badcat,valid,fraction,g,ktens*g

def audit(path,grid):
    mask,lat,area=grid
    out={r:dict(wet=0,inactive=0,bad_area=0,bad_fsd=0,bad_categories=0,
                valid=0,valid_ice_km2=0.,bad_fsd_ice_km2=0.,bad_category_ice_km2=0.,
                weighted_fraction=0.,fraction_min=None,fraction_max=None,
                g_min=None,g_max=None,ktens_min=None,ktens_max=None)
         for r in ('global','SH','NH')}
    examples=[]
    with Dataset(path) as ds:
        av=ds['aicen']
        bins=[ds[f'fsd{k:03d}'] for k in range(1,13)]
        if av.dimensions!=('ncat','nj','ni') or av.shape[1:]!=mask.shape or any(v.dimensions!=av.dimensions or v.shape!=av.shape for v in bins):
            raise ValueError('Restart/grid shape or dimension mismatch')
        if 'fsd013' in ds.variables:
            raise ValueError('Expected exactly 12 FSD bins')
        for j in range(0,mask.shape[0],32):
            sl=slice(j,j+32)
            a=np.ma.asarray(av[:,sl,:],dtype=float).filled(np.nan)
            f=np.stack([np.ma.asarray(v[:,sl,:],dtype=float).filled(np.nan) for v in bins])
            total,ba,ina,bf,bc,ok,fl,g,k=mapping(a,f)
            wet=mask[sl]==1
            for n,y,x in np.argwhere(bc & wet[None])[:max(0,20-len(examples))]:
                vals=f[:,n,y,x]
                examples.append(dict(category=int(n+1),j=int(j+y+1),i=int(x+1),
                    aicen=float(a[n,y,x]),sum_fsd=float(vals.sum()) if np.isfinite(vals.sum()) else None))
            for region,s in out.items():
                m=wet if region=='global' else wet & ((lat[sl]<0) if region=='SH' else (lat[sl]>=0))
                for key,sel in [('wet',m),('inactive',m&ina),('bad_area',m&ba),('bad_fsd',m&bf),('valid',m&ok)]:
                    s[key]+=int(sel.sum())
                selected=m[None]&bc
                s['bad_categories']+=int(selected.sum())
                weights=a*np.broadcast_to(area[sl],a.shape)
                s['bad_category_ice_km2']+=float(weights[selected].sum())
                w=total*area[sl]
                s['bad_fsd_ice_km2']+=float(w[m&bf].sum())
                v=m&ok
                s['valid_ice_km2']+=float(w[v].sum())
                s['weighted_fraction']+=float((w[v]*fl[v]).sum())
                if v.any():
                    for name,arr in [('fraction',fl),('g',g),('ktens',k)]:
                        for suffix,fun in [('min',min),('max',max)]:
                            key=name+'_'+suffix
                            val=float(getattr(arr[v],suffix)())
                            s[key]=val if s[key] is None else fun(s[key],val)
    for s in out.values():
        s['weighted_fraction']=s['weighted_fraction']/s['valid_ice_km2'] if s['valid_ice_km2'] else None
    unknown=int(np.isnan(mask).sum())
    s=out['global']
    status='FAIL' if unknown or s['bad_area'] or s['bad_fsd'] else ('NO_ACTIVE_ICE' if not s['valid'] else 'PASS_SNAPSHOT')
    return dict(restart=str(path),status=status,unknown_mask=unknown,regions=out,examples=examples)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--grid-history',type=Path,required=True)
    p.add_argument('restarts',type=Path,nargs='+')
    args=p.parse_args()
    grid=read_grid(args.grid_history)
    results=[audit(path,grid) for path in args.restarts]
    print(json.dumps(dict(gmin=.05,ktens=.2,threshold_m=300.,diameters_m=DIAMETER.tolist(),
                          results=results),indent=2,allow_nan=False))
    if any(r['status']=='FAIL' for r in results):
        raise SystemExit(2)

if __name__=='__main__':
    main()
