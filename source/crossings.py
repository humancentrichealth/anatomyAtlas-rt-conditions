# Copyright (c) 2026 Timothy Charles Holborn
# CC BY-NC-ND 4.0 https://creativecommons.org/licenses/by-nc-nd/4.0/
"""Proper edge–face crossing screen adapted from Wave 64 plane-study.py."""

from collections import defaultdict
from itertools import product
import math


def surface_pair_screen(points,faces,report_limit=12):
    size=.005
    data=[]
    bins=defaultdict(list)

    def subtract(a,b):
        return tuple(x-y for x,y in zip(a,b))

    def cross(a,b):
        return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])

    def dot(a,b):
        return sum(x*y for x,y in zip(a,b))

    def pierces(p,q,t):
        a,e1,e2=t
        ray=subtract(q,p)
        normal=cross(ray,e2)
        denom=dot(e1,normal)
        if abs(denom)<1e-14:
            return False
        d=subtract(p,a)
        u=dot(d,normal)/denom
        if not -1e-7<=u<=1+1e-7:
            return False
        e=cross(d,e1)
        v=dot(ray,e)/denom
        s=dot(e2,e)/denom
        return -1e-7<=v and u+v<=1+1e-7 and 1e-7<s<1-1e-7

    results=[]
    candidate_pairs=0
    for key,tri in enumerate(faces):
        vertices=tuple(points[i] for i in tri)
        minimum=tuple(min(v[i] for v in vertices) for i in range(3))
        maximum=tuple(max(v[i] for v in vertices) for i in range(3))
        local_bins=list(product(*(range(math.floor(first/size),math.floor(last/size)+1) for first,last in zip(minimum,maximum))))
        found=set(i for bin in local_bins for i in bins[bin])
        v,u,w=vertices
        shape=(v,subtract(u,v),subtract(w,v))
        face_set=set(tri)
        for i in found:
            past,rest,lower,upper,record=data[i]
            if face_set & past or any(a>d or c>b for a,b,c,d in zip(minimum,maximum,lower,upper)):
                continue
            candidate_pairs+=1
            if (any(pierces(p,q,record) for p,q in zip(vertices,vertices[1:]+vertices[:1]))
                or any(pierces(p,q,shape) for p,q in zip(rest,rest[1:]+rest[:1]))):
                results.append({"triangles":[i,key],"triangleVertices":[rest,vertices]})
        data.append((face_set,vertices,minimum,maximum,shape))
        for bin in local_bins:
            bins[bin].append(key)
    return {"triangleCount":len(faces),"testedPairs":candidate_pairs,
            "crossingPairs":len(results),"firstCrossings":results[:report_limit]}
def axial_lattice_leaks(inner, outer, model_bounds, grid_points=95, padding=.003):
    """Find exact surface-piercing positive edges on a uniform surrogate grid.

    The published field audit still reads native encoded distances and occupancy.
    """
    origin = tuple(v-padding for v in model_bounds[0])
    spacing = tuple((h+padding-o)/(grid_points-1) for h,o in zip(model_bounds[1],origin))
    coordinates=[range(max(0,math.floor((lo-o)/d)),min(grid_points,math.ceil((hi-o)/d)+1))
                 for lo,hi,o,d in zip((.007,.007,-.029),(.05,.05,.025),origin,spacing)]

    def crossings(surface):
        bins=defaultdict(list)
        ys,zs=coordinates[1:]
        for triangle in surface:
            p0,p1,p2=triangle
            ymin,ymax=min(q[1] for q in triangle),max(q[1] for q in triangle)
            zmin,zmax=min(q[2] for q in triangle),max(q[2] for q in triangle)
            yr=range(max(ys.start,math.ceil((ymin-origin[1])/spacing[1])),
                     min(ys.stop-1,math.floor((ymax-origin[1])/spacing[1]))+1)
            zr=range(max(zs.start,math.ceil((zmin-origin[2])/spacing[2])),
                     min(zs.stop-1,math.floor((zmax-origin[2])/spacing[2]))+1)
            uy,uz=p1[1]-p0[1],p1[2]-p0[2]
            vy,vz=p2[1]-p0[1],p2[2]-p0[2]
            determinant=uy*vz-uz*vy
            if abs(determinant)<1e-14:
                continue
            for j,k in product(yr,zr):
                by=origin[1]+spacing[1]*j-p0[1]
                bz=origin[2]+spacing[2]*k-p0[2]
                m=(by*vz-bz*vy)/determinant
                n=(uy*bz-uz*by)/determinant
                if 0<=m and 0<=n and m+n<=1:
                    bins[(j,k)].append(p0[0]+m*(p1[0]-p0[0])+n*(p2[0]-p0[0]))
        return {yz:sorted(set(round(x,9) for x in hits)) for yz,hits in bins.items()}

    lumen=crossings(inner)
    apparent_tissue_extent=crossings(outer)
    inside=set()
    outside=set()

    def contains(row,x):
        return sum(x>threshold for threshold in row)%2

    for i,j,k in product(*coordinates):
        x=origin[0]+spacing[0]*i
        if contains(lumen.get((j,k),()),x):
            inside.add((i,j,k))
        elif not contains(apparent_tissue_extent.get((j,k),()),x):
            outside.add((i,j,k))

    steps=[tuple(sign*v for v in stride)
           for stride in product((0,1),repeat=3) if any(stride) for sign in (-1,1)]

    def world(point):
        return [round(1000*(o+x*d),4) for o,x,d in zip(origin,point,spacing)]

    found=[]
    for cell in inside:
        for step in steps:
            neighbor=tuple(x+y for x,y in zip(cell,step))
            if neighbor in outside:
                found.append([world(cell),world(neighbor)])
    return sorted(found)

