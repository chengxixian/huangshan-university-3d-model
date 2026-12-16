"""Rebuild the southeast road mesh inside index.html (Python 3.11+, Shapely 2.1+).

Model metres, (east, south, level). Positions were registered from the supplied
map, using Hushi Rd, the dormitory corners, and the two arc-shaped buildings.
Heights at road seams match the existing mesh. Local grades are estimates.
"""
from pathlib import Path
from math import dist, hypot, floor, ceil
from functools import lru_cache
import re, sys
from json import dumps
from shapely import LineString, Polygon, box, union_all, constrained_delaunay_triangles

# The first two routes replace the old through street and the approach north
# of dorm 29. Split roads at entrances, with one common height at each junction.
STREETS = [
    ('胡适路', 10.8, [
        (170.49, 144, 16.795), (170.2, 152, 16.76), (169.9, 158, 16.76),
        (169.7, 174, 16.27), (169.4, 202, 15.32), (169.05, 222, 14.55),
        (168.8, 245, 13.69), (168.6, 258, 13.25), (168.45, 273, 12.74),
        (168.2, 295, 11.98), (168, 317, 11.28), (167.91, 340, 10.7),
        (167.43, 353, 10.16), (166.72, 367, 9.37), (165.71, 379, 9), (164.41, 399, 8.26),
        (164.3, 407.065, 8.26), (164.44, 416, 8.26), (165.37, 437, 8.39),
        (167.12, 464, 7.8), (168.85, 496, 7.41), (169, 522, 7.23),
        (169.2, 546, 6.96), (169.23, 564, 6.48), (169.23, 571.6, 6.48),
        (169.23, 580, 6.48), (169.23, 600, 6.15), (169.23, 620, 5.79),
        (169.23, 636, 5.48), (169.23, 645, 5.336)]),
    ('29 幢北路', 7, [
        (149, 571.6, 6.25), (160, 571.6, 6.48), (169.23, 571.6, 6.48),
        (177, 571.6, 6.48), (192, 571.55, 6.91), (206, 571.7, 7.31),
        (226, 572.5, 7.44), (251, 574.25, 7.93), (260, 574.25, 8),
        (268, 574.25, 8.32), (284, 573, 10.58), (301, 569.8, 13.18),
        (318, 566.9, 15.75), (333, 562.3, 17.19), (345, 557.4, 18.77),
        (355, 551.2, 20.38), (362.5, 542, 22.31), (366.5, 532, 23.57),
        (367, 520, 24.46), (365.6, 507, 25.0), (362, 495, 25.11),
        (356, 479, 24.75), (350.2, 465.4, 23.86)]),
    # The west turn first descends by about 2.5 m, then levels out beside the gate.
    ('活动中心与网球场之间的西坡道', 11.19, [
        (73, 406.993, 3.804), (79, 407, 4.179), (91, 407, 5.176),
        (99, 407.012, 5.701), (104, 407.013, 5.75), (118, 407.03, 5.75),
        (122, 407.035, 5.78), (135, 407.053, 6.408), (147, 407.06, 7.263),
        (154, 407.065, 7.937), (158, 407.065, 8.2), (164.3, 407.065, 8.26)]),
    ('29、30 幢东侧及南侧', 5.1, [
        (260, 574.25, 8), (260, 581, 7.92), (259.7, 595, 7.24),
        (259.5, 611, 6.91), (259.3, 626, 6.59), (259.2, 635.8, 6.23),
        (248, 636.8, 6.13), (213, 637.2, 6.07), (184, 637.2, 5.8),
        (176, 637.2, 5.49), (169.23, 636, 5.48)]),
    ('宾虹南路', 5.8, [
        (223, 495, 11.1), (230, 495, 11.22), (238.2, 494, 11.38),
        (244, 492, 11.51), (251, 489.33, 11.91), (262, 483.1, 12.92),
        (273, 476.35, 14.31), (288, 471.4, 16.12), (304, 468.6, 18.2),
        (321, 467.9, 20.53), (336, 467.5, 22.6), (345, 465.7, 23.78),
        (350.2, 465.4, 23.86)]),
    ('东区公寓至食堂东侧', 8.0, [
        (354.5, 229.53, 20.30), (354.5, 239, 20.82), (354.5, 284, 21.24),
        (354.5, 324, 21.3), (354.5, 351, 21.15), (350.7, 365, 20.97),
        (339.5, 381, 20.7), (331.2, 394, 20.45), (330.35, 411, 20.62),
        (332.2, 431, 21.66), (334.2, 442.6, 22.39), (341.8, 453.8, 23.12),
        (350.2, 465.4, 23.86)]),
    ('二食堂内弧支路', 4.9, [
        (260, 574.25, 8), (267.8, 568, 9.36), (272, 557, 10.95),
        (275.3, 549, 12.05), (279.4, 541, 13.01), (287.8, 532.8, 14.14),
        (299.1, 526.92, 15.15), (311.5, 524.4, 15.82), (322, 525.3, 16.11)]),
    ('高台西路', 5.5, [
        (170.2, 154.8, 16.76), (177.5, 154.8, 16.79), (182.9, 161, 17.37),
        (182.9, 178, 18.17), (182.9, 190, 18.43), (182.9, 210, 18.52),
        (182.9, 218.55, 18.54), (182.9, 226, 18.53), (182.9, 234, 18.4),
        (182.9, 244.6, 18.25), (182.9, 258, 18.25)]),
    ('高台北横路', 8.39, [(182.9, 218.55, 18.54), (190, 218.735, 18.69)]),
    ('高台巷道', 5.76, [
        (182.9, 244.6, 18.25), (191, 244.6, 18.25), (213, 244.6, 18.43),
        (246, 244.6, 18.89), (260.08, 244.6, 19.15)]),
    ('东区公寓西路', 7, [(259.82, 231, 19.03), (260.08, 244.6, 19.15),
        (260.42, 269, 19.46), (260.95, 306, 19.32), (261.42, 350, 18.91)]),
    ('活动中心东侧步道', 2.6, [(261.42, 350, 18.91), (262.4, 369, 18.1),
        (263.3, 402, 17.17), (266.5, 423, 16.51), (271.5, 446, 15.99),
        (279.8, 474.25, 15.19)]),
]

# Same cut-out rectangles are applied to the old GLB before this mesh is mounted.
CUTS = [(73, 397, 149, 417), (149, 144, 190, 367), (149, 367, 390, 645), (249, 231, 270, 367),
        (300, 232, 390, 367)]
bounds = union_all([box(*r) for r in CUTS]+[box(180, 232, 275, 259),
                   box(344, 229.53, 367, 237)]).difference(box(214,490,223,500))

def blend(a, b, t):
    return tuple(v+(w-v)*t for v,w in zip(a,b))

def curve(points):
    line = [points[0]]
    for a,b,c in zip(points,points[1:],points[2:]):
        radius = min(dist(a[:2],b[:2])*.46, dist(b[:2],c[:2])*.46, 8)
        u = blend(b,a,radius/dist(a[:2],b[:2]))
        v = blend(b,c,radius/dist(b[:2],c[:2]))
        for i in range(7):
            f = i/6
            line.append(blend(blend(u,b,f), blend(b,v,f), f))
    return line+[points[-1]]

lines = [(curve(seq), width/2) for _,width,seq in STREETS]

# The narrow west gate of Binhong South Road meets the 13-step flight.
def road_shape():
    strips = []
    for i,(line,r) in enumerate(lines):
        strip = LineString([p[:2] for p in line]).buffer(r,quad_segs=7)
        if i == 2:
            strip = strip.intersection(box(73,390,178,421))
        if i == 4:
            strip = strip.intersection(box(222.96, 400, 380, 520))
        if i == 5:
            strip = strip.intersection(box(300, 229.37, 390, 480))
        if i == 7:
            strip = strip.intersection(box(150, 150, 189, 258.06))
        strips.append(strip)
    # Tapers fit the asphalt boundary of the four unchanged streets.
    for z,r,half in [(571.6,3.5,6.995)]:
        strips.append(Polygon([(148,z-half),(150,z-half),(162,z-r),
                               (162,z+r),(150,z+half),(148,z+half)]))
    for x,z,s in [(170.49,144,1),(169.23,645,-1)]:
        strips.append(Polygon([(x-7,z-s),(x-7,z+s),(x-5.4,z+13*s),
                               (x+5.4,z+13*s),(x+7,z+s),(x+7,z-s)]))
    surface = union_all(strips).buffer(1.08,quad_segs=6).buffer(-1.08,quad_segs=6)
    assert surface.geom_type == 'Polygon'
    return surface.simplify(.036)

surface = road_shape()
segments = []
for line,r in lines:
    group = []
    for (a,b,h),(c,d,k) in zip(line,line[1:]):
        u,v=c-a,d-b
        if hypot(u,v)>.0001:
            group.append((a,b,u,v,1/(u*u+v*v),h,k-h))
    segments.append((r,group))

@lru_cache(None)
def grade(x,z):
    near = []
    for j,(r,group) in enumerate(segments):
        if 169 < z < 269 and ((x < 177 and j in (7,8,9)) or (x >= 177 and j==0)):
            continue
        best = 1e6
        for a,b,u,v,inv,h,dh in group:
            t=max(0,min(1,((x-a)*u+(z-b)*v)*inv))
            d2=(x-a-u*t)**2 + (z-b-v*t)**2
            if d2 < best:
                best, level = d2,h+dh*t
        near.append((best**.5/r,level))
    near.sort()
    lo,h = near[0]
    for gap,level in near[1:]:
        if gap-lo>=1:
            break
        h+=.5*(level-h)*(1-(gap-lo))**2
    if z>641 and x<190:
        h+=(x-169.23)*.0028*(z-641)/4
    return round(h,4)

def pieces(p):
    if p.geom_type=='Polygon':
        if p.area>1e-8:
            yield p
    elif hasattr(p,'geoms'):
        for g in p.geoms:
            yield from pieces(g)


def triangles(region):
    # Tile before triangulation, so a long bend never becomes a flat chord.
    from shapely import prepare, intersection
    a,b,c,d=region.bounds
    prepare(region)
    for x in range(floor(a/6)*6,ceil(c),6):
        for z in range(floor(b/6)*6,ceil(d),6):
            tile=box(x,z,x+6,z+6)
            if not region.intersects(tile):
                continue
            for p in pieces(intersection(region,tile,grid_size=.001)):
                yield from constrained_delaunay_triangles(p).geoms


def points(line):
    return [(x,z) for x,z,_ in line]


def paint(asphalt):
    from shapely.ops import substring
    white, yellow=[],[]
    for i in [0,1,2,3,4,5,7,8,9,10]:
        line,r=lines[i]
        axis=LineString(points(line))
        mask=union_all([LineString(points(q)).buffer(w+.85)
                        for k,(q,w) in enumerate(lines) if i!=k])
        if i==0:
            for s in [-1,1]:
                edge=axis.offset_curve(s*(r-.64)).buffer(.055,cap_style=2)
                white.append(edge.difference(mask))
            # Painted white bars at the crossings leave both wheel tracks clear.
            for z in [163,288,394,417,561,582]:
                x=axis.interpolate(axis.project(LineString([(168,z),(169,z)]).centroid)).x
                white.extend(box(x+j*.74-.19,z-1.55,x+j*.74+.19,z+1.55)
                             for j in range(-5,6))
                mask=mask.union(box(156,z-3,181,z+3))
        if i == 2:
            for s in [-1,1]:
                white.append(axis.offset_curve(s*(r-.57)).buffer(.058,cap_style=2).difference(mask))
            yellow.append(axis.buffer(.067,cap_style=2).difference(mask))
            continue
        if i in (7,8,9):
            continue
        step=9 if i==0 else 7
        for u in range(1,int(axis.length)-1,step):
            dash=substring(axis,u,min(axis.length,u+step*.48))
            (yellow if i==0 else white).append(dash.buffer(.069,cap_style=2).difference(mask))
    return [union_all(q).intersection(asphalt) for q in (white,yellow)]


def generate():
    from shapely import intersection, prepare
    asphalt=intersection(surface,bounds,grid_size=.001)
    assert asphalt.geom_type=='Polygon' and asphalt.is_valid
    footway=intersection(surface.buffer(1.17,quad_segs=5).simplify(.035),bounds,
                        grid_size=.001).difference(asphalt,grid_size=.001)
    markings=paint(asphalt)
    for q in markings:
        prepare(q)
    V,lookup=[],{}
    def vertex(x,y,z):
        xyz=(round(x,3),round(y,4),round(z,3))
        if xyz not in lookup:
            lookup[xyz]=len(V)//3
            V.extend(xyz)
        return lookup[xyz]

    def triangle(t,idx,f):
        (x,z),(u,v),(r,s)=list(t.exterior.coords)[:3]
        area=(u-x)*(s-z)-(v-z)*(r-x)
        if abs(area)<1e-7:
            return
        if area>0:
            u,v,r,s=r,s,u,v
        vs=[vertex(a,f(a,b),b) for a,b in ((x,z),(u,v),(r,s))]
        if len(set(vs))==3:
            idx.extend(vs)

    road,paving,curbs,white,yellow=[],[],[],[],[]
    # Compute line heights from the actual triangle plane, also across junctions.
    for t in triangles(asphalt):
        triangle(t,road,grade)
        (a,b),(c,d),(e,f)=list(t.exterior.coords)[:3]
        det=(c-a)*(f-b)-(d-b)*(e-a)
        if abs(det)<1e-7:
            continue
        x0,y0,z0=grade(a,b),grade(c,d),grade(e,f)
        def plane(x,z):
            m=((x-a)*(f-b)-(z-b)*(e-a))/det
            n=((c-a)*(z-b)-(d-b)*(x-a))/det
            return x0+.012+(y0-x0)*m+(z0-x0)*n
        for ink,q in zip((white,yellow),markings):
            if q.intersects(t):
                for u in pieces(q.intersection(t)):
                    for item in constrained_delaunay_triangles(u).geoms:
                        triangle(item,ink,plane)

    for t in triangles(footway):
        triangle(t,paving,lambda x,z:grade(x,z)+.07)

    # Use triangulated boundary edges, including every grid crossing.
    edges={}
    for i in range(0,len(paving),3):
        a,b,c=paving[i:i+3]
        for j,k in ((a,b),(b,c),(c,a)):
            if (k,j) in edges:
                del edges[k,j]
            else:
                edges[j,k]=1
    from shapely import Point
    rim=asphalt.boundary
    for a,b in edges:
        x,y,z=V[3*a:3*a+3]
        u,v,w=V[3*b:3*b+3]
        mid=Point((x+u)/2,(z+w)/2)
        if mid.distance(bounds.boundary)<.001:
            continue
        depth=.16 if mid.distance(rim)<.002 else 3.55
        c,d=vertex(x,y-depth,z),vertex(u,v-depth,w)
        curbs.extend([b,a,c,b,c,d])
    print('Unified road area %.1f m², %d vertices, %d asphalt triangles'%
          (asphalt.area,len(V)//3,len(road)//3))
    return dict(cuts=CUTS,paths=[(r,[[round(v,4) for v in p] for p in line]) for line,r in lines],
                vertices=V,road=road,verge=paving,curb=curbs,white=white,yellow=yellow)

if __name__=='__main__':
    data=dumps(generate(),separators=(',',':'))
    if len(sys.argv)>1:
        Path(sys.argv[1]).write_bytes(data.encode())
    else:
        f=Path(__file__).resolve().parents[1]/'index.html'
        html=f.read_text('utf8')
        out,n=re.subn(r'const hsuSE = \{.*?\};','const hsuSE = '+data+';',html)
        assert n==1
        f.write_bytes(out.encode())

