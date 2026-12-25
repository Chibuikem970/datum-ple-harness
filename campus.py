"""Parametric siting and IFC4 writer for phased, rectangular campus programs.

Uses only the client brief, surveyed polygons, program rows and supplied IFC
template. This is a topology search, not a general permitting certifier.
"""
from itertools import pairwise
from math import ceil, dist, hypot, log10, sqrt
import json
import random
import re
from pathlib import Path


def bounds(poly):
    xs, ys = zip(*poly)
    return min(xs), min(ys), max(xs), max(ys)


def corners(rect):
    a, b, c, d = rect
    return [(a,b), (c,b), (c,d), (a,d)]


def center(r):
    return ((r[0]+r[2])/2, (r[1]+r[3])/2)


def gap(a,b):
    return hypot(max(0, a[0]-b[2], b[0]-a[2]), max(0, a[1]-b[3], b[1]-a[3]))


def intercept(a,b,box):
    """Parametric interval where a line of sight crosses an opaque footprint."""
    lo,hi = 0.,1.
    for i in range(2):
        delta = b[i]-a[i]
        if abs(delta)<1e-10:
            if not box[i] <= a[i] <= box[i+2]:
                return
        else:
            t,u = sorted((box[j]-a[i])/delta for j in (i,i+2))
            lo,hi = max(lo,t), min(hi,u)
            if lo>=hi:
                return
    return lo


def design(data,budget):
    site = data["site"]
    rows = sorted(data["program"], key=lambda r:r.get("phase",1))
    by_type = lambda name: [r for r in rows if r["type"]==name]
    halls = by_type("data_hall")
    sub,gen,cool,berm,pond = [by_type(k)[0] for k in
        ("substation","generator_yard","cooling_plant","berm","stormwater_retention")]
    if len(rows)!=7 or len(halls)!=2 or len(set(r["id"] for r in rows))!=len(rows):
        raise ValueError("unsupported program")
    first,second = halls
    brief = data["brief_document"]
    def number(pattern,default=None):
        match = re.search(pattern,brief,re.I)
        if match:
            return float(match[1])
        if default is None:
            raise ValueError("missing design parameter: "+pattern)
        return default
    yard=number(r"set back not less than ([\d.]+) m")
    reserve=number(r"([\d.]+) percent of the total impervious")/100
    fire=number(r"within ([\d.]+) m of a conforming access road")
    hazard=number(r"H-1 [^\n:]+: ([\d.]+) m")
    limit=number(r"exceed ([\d.]+) dB")
    caps=[float(x) for x in re.findall(r"shall not exceed (\d+(?:\.\d+)?)\s*\.",brief)]
    weights=data["objective"]["weights"]
    west,south,east,north=bounds(site["parcel"])
    if site["crs"]!="local_meters" or site["frontage_edge"]!=[0] or site["parcel"][0][1]!=south:
        raise ValueError("needs a south-fronting metre survey")
    exclusion=[]
    for zone in site["exclusions"]:
        a,b,c,d=bounds(zone["polygon"])
        w=zone["buffer_m"]
        exclusion.append((a-w,b-w,c+w,d+w))
    left,right=sorted(exclusion)
    origin=next(u["point"] for u in site["utility_entries"] if u["kind"]=="power")
    receivers=[r["point"] for r in site["receptors"]]
    width=number(r"road width (?:of )?([\d.]+) m",6.)
    roadhalf=width/2
    ceiling=number(r"structure shall exceed ([\d.]+) m in height above",12.)
    limits=number(r"([\d.]+) percent of the gross lot",100)/100
    xlo,xhi=left[2]+roadhalf+1,right[0]-roadhalf-1
    if xlo>xhi:
        raise ValueError("no straight corridor")
    rng=random.Random(17)
    best=None
    count=0
    def size(row,aspect):
        area=row["min_area_m2"]
        w=ceil(sqrt(area*aspect))
        return w,ceil((area+.1)/w)
    def dims(row,aspect):
        a,b=size(row,aspect)
        return a,b
    def near(p,r):
        return [max(r[i],min(r[i+2],p[i])) for i in (0,1)]
    def road_gap(block,path):
        return min(gap(block,bounds([a,b])) for a,b in pairwise(path))
    for attempt in range(budget):
        spine=rng.uniform(xlo,xhi)
        # Access spine through the gap, cross aisle on the utility side.
        lane=right[3]+rng.uniform(30,43)
        path_offset=rng.uniform(roadhalf+2,min(fire-1,14))
        bank=spine-path_offset
        w,h=dims(first,rng.uniform(1.45,min(first.get("aspect_max",2),2.22)))
        below=left[1]-rng.uniform(1,6)
        lower=(bank-w,below-h,bank,below)
        w,h=dims(second,rng.uniform(1.12,2.1))
        upper=(bank-w,north-yard-h-1,bank,north-yard-1)
        x=spine+rng.uniform(roadhalf+2,fire-2)
        sw,sh=dims(sub,rng.uniform(1.65,2.7))
        base=lane-roadhalf-2
        bus=(x,base-sh,x+sw,base)
        cw,ch=dims(cool,rng.uniform(.8,1.55))
        gw,gh=dims(gen,rng.uniform(.7,1.5))
        row_y=lane+rng.uniform(roadhalf+6,fire-1)
        plant=(x+5,row_y,x+5+cw,row_y+ch)
        gx=east-yard-gw-rng.uniform(1,9)
        diesel=(gx,row_y,gx+gw,row_y+gh)
        blocks=[lower,upper,bus,diesel,plant]
        uses=[first,second,sub,gen,cool]
        if any(a<west+yard or b<south+yard or c>east-yard or d>north-yard for a,b,c,d in blocks):
            continue
        if any(gap(b,z)<.1 for b in blocks for z in exclusion):
            continue
        if any(gap(b,t)<(hazard+.05 if diesel in (b,t) else .5)
               for i,b in enumerate(blocks) for t in blocks[:i]):
            continue
        if any(max((r[2]-r[0])/(r[3]-r[1]),(r[3]-r[1])/(r[2]-r[0]))>p.get("aspect_max",100)
               for p,r in zip(uses,blocks)):
            continue
        road=[(spine,south),(spine,lane),(gx+gw/2,lane)]
        if any(not roadhalf+.5<road_gap(b,road)<fire for b in blocks):
            continue
        if any(road_gap(z,road)<=roadhalf for z in exclusion):
            continue
        roads=sum(dist(a,b) for a,b in pairwise(road))
        roof=sum((c-a)*(d-b) for a,b,c,d in blocks)
        if roof>limits*(north-south)*(east-west):
            continue
        basin=max(pond["min_area_m2"], reserve*(roof+width*(roads+2*width))*1.08)
        bw=ceil(sqrt(basin))
        pool=(west+2,south+2,west+2+bw,south+2+ceil(basin/bw))
        if any(gap(pool,b)<1 for b in blocks+exclusion) or road_gap(pool,road)<roadhalf:
            continue
        # Build an L-shaped screen on the two exposed sides. Keep it outside pavement.
        a,b,c,d=x,row_y-5,diesel[2]+2,max(plant[3],diesel[3])+3
        thick=max(3.,ceil(berm["min_area_m2"]/(c-a+d-b-4)))
        screen=[(a,b),(c,b),(c,b+thick),(a+thick,b+thick),(a+thick,d),(a,d)]
        bars=[(a,b,c,b+thick),(a,b,a+thick,d)]
        if (thick>=5 or d>north or c>east or
                any(road_gap(z,road)<=roadhalf+.2 for z in bars)):
            continue
        floors=[max(1,ceil(r.get("min_gfa_m2",0)/((box[2]-box[0])*(box[3]-box[1]))))
                for r,box in zip(uses,blocks)]
        heights=[n*4.5 if u.get("min_gfa_m2") else min(ceiling,5.) for n,u in zip(floors,uses)]
        if max(heights)>ceiling:
            continue
        barrier=min(ceiling,6.)
        # Route from an actual service point on each footprint. The substation
        # acts as a bus, so the branch lines need not share a connection point.
        feeds=[(origin,near(origin,bus))]
        for dest in (lower,upper):
            src=near(center(dest),bus)
            feeds.append((src,near(src,dest)))
        if any(dist(u,v)<.5 for u,v in feeds):
            continue
        if any(intercept(*feeds[2],q) is not None for q in (plant,diesel,lower,pool,*bars)):
            continue
        costs=[sum(dist(*e) for e in feeds[:n])*weights["mv_cable_length"]+
               weights["road_length"]*roads for n in (2,3)]
        penalties=sum(max(0,value-cap) for value,cap in zip(costs,reversed(caps)))
        levels=[]
        for phase in sorted({u.get("phase",1) for u in uses}):
            for receiver in receivers:
                energy=0.
                for box,u,h in zip(blocks,uses,heights):
                    if u.get("phase",1)>phase or "sound_power_db" not in u:
                        continue
                    point=center(box)
                    def screened(eye):
                        panels=[(z,barrier) for z in bars]
                        panels.extend((z,t) for z,t,v in zip(blocks,heights,uses)
                                      if z!=box and v.get("phase",1)<=phase)
                        for wall,t in panels:
                            enter=intercept(receiver,point,wall)
                            if enter is not None and eye+enter*(h-eye)<t:
                                return True
                        return False
                    if box==diesel and not screened(1.7):
                        penalties+=100
                    distance=hypot(dist(receiver,point),max(2,h)-1.5)
                    level=u["sound_power_db"]-20*log10(distance)-11-10*screened(1.5)
                    energy+=10**(level/10)
                levels.append(10*log10(energy))
        penalties+=100*max(0,max(levels)-limit)
        count+=1
        rank=(penalties,costs[-1])
        if best is not None and best[0]<=rank:
            continue
        solids=list(zip(uses,map(corners,blocks),heights,floors))
        solids.extend([(berm,screen,barrier,1),(pond,corners(pool),0.,1)])
        networks=[dict(id="access",type="road",geom=road,width_m=width,phase=1)]
        edges=[]
        for i,points in enumerate(feeds):
            u,v=("GRID",sub["id"]) if i==0 else (sub["id"],halls[i-1]["id"])
            name="MV"+str(i+1)
            networks.append(dict(id=name,type="mv_power",geom=points,width_m=0.,
                                 phase=1 if i==0 else halls[i-1].get("phase",1)))
            edges.append(dict(u=u,v=v,type="utility_feed" if i==0 else "power_feed",via=name))
        graph=dict(nodes=[r["id"] for r in rows]+["GRID"],edges=edges)
        metrics=dict(costs=costs,peak_dBA=max(levels),road_m=roads,roof_m2=roof,
                     min_hazard_gap_m=min(gap(diesel,z) for z in blocks if z!=diesel),
                     max_access_m=max(road_gap(z,road) for z in blocks),penalty=penalties)
        best=rank,solids,dict(networks=networks,graph=graph),metrics
    if best is None:
        raise ValueError("no layouts passed geometry filters")
    best[3].update(sampled=budget,admissible=count)
    return best[1:]


def render(template,solids,net):
    """Extend the provided empty site. Coordinates and heights are in metres."""
    lines=template.split("DATA;",1)[1].split("ENDSEC;")[0].strip().splitlines()
    def ref(kind):
        return next(s.split("=")[0] for s in lines if "="+kind+"(" in s)
    site,context=ref("IFCSITE"),ref("IFCGEOMETRICREPRESENTATIONCONTEXT")
    def string(t):
        return "'"+str(t).replace("'","''")+"'"
    payload=string(json.dumps(net,separators=(",",":"),allow_nan=False))
    index=next(i for i,s in enumerate(lines) if "IFCPROPERTYSINGLEVALUE('json'" in s)
    lines[index]=lines[index].split("=")[0]+"=IFCPROPERTYSINGLEVALUE('json',$,IFCTEXT("+payload+"),$);"
    seq=max(int(s.split("=")[0][1:]) for s in lines if s.startswith("#"))
    rng=random.Random(41)
    def guid():
        alphabet="0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
        return string(str(rng.randrange(4))+"".join(rng.choices(alphabet,k=21)))
    def entity(name,*args):
        nonlocal seq
        seq+=1
        key="#"+str(seq)
        lines.append(key+"=IFC"+name+"("+",".join(args)+");")
        return key
    def group(refs):
        return "("+",".join(refs)+")"
    def point(*xyz):
        return entity("CARTESIANPOINT",group(f"{v:.8f}" for v in xyz))
    def aggregate(owner,parts):
        entity("RELAGGREGATES",guid(),"$","$","$",owner,group(parts))
    vertical=entity("DIRECTION","(0.,0.,1.)")
    axis=entity("DIRECTION","(1.,0.,0.)")
    buildings=[]
    for item,poly,height,n in solids:
        key=item["id"]
        area=abs(sum(x*v-y*u for (x,y),(u,v) in pairwise(poly+poly[:1])))/2
        if area+1e-5<item["min_area_m2"] or area*n<item.get("min_gfa_m2",0):
            raise ValueError("area shortfall: "+key)
        pts=[point(*p) for p in poly]
        curve=entity("POLYLINE",group(pts+pts[:1]))
        profile=entity("ARBITRARYCLOSEDPROFILEDEF",".AREA.","$",curve)
        bottom=0. if height else -.3
        place=entity("AXIS2PLACEMENT3D",point(0,0,bottom),vertical,axis)
        body=entity("EXTRUDEDAREASOLID",profile,place,vertical,f"{height-bottom:.6f}")
        shape=entity("SHAPEREPRESENTATION",context,"'Body'","'SweptSolid'",group([body]))
        rep=entity("PRODUCTDEFINITIONSHAPE","$","$",group([shape]))
        obj=entity("BUILDING",guid(),"$",string(key),"$","$","$",rep,"$",".ELEMENT.","$","$","$")
        buildings.append(obj)
        stories=[entity("BUILDINGSTOREY",guid(),"$",string(key+"_"+str(k+1)),
                        "$","$","$","$","$",".ELEMENT.",f"{k*height/n:.6f}") for k in range(n)]
        aggregate(obj,stories)
        props={"LayoutId":"IFCTEXT("+string(key)+")","LayoutType":"IFCTEXT("+string(item["type"])+")",
               "Phase":f"IFCINTEGER({item.get('phase',1)})","HeightM":f"IFCREAL({height:.6f})",
               "GrossFloorAreaM2":f"IFCREAL({area*n:.6f})"}
        values=[entity("PROPERTYSINGLEVALUE",string(k),"$",v,"$") for k,v in props.items()]
        pset=entity("PROPERTYSET",guid(),"$","'DCD_Layout'","$",group(values))
        entity("RELDEFINESBYPROPERTIES",guid(),"$","$","$",group([obj]),pset)
    aggregate(site,buildings)
    return template.split("DATA;",1)[0]+"DATA;\n"+"\n".join(lines)+"\nENDSEC;\nEND-ISO-10303-21;\n"


def build(data,template,budget):
    solids,net,metrics=design(data,budget)
    return render(template,solids,net),metrics
