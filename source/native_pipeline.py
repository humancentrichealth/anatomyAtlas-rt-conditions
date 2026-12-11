# Copyright (c) 2026 Timothy Charles Holborn
# CC BY-NC-ND 4.0 https://creativecommons.org/licenses/by-nc-nd/4.0/
"""Shared pinned Synth execution and sealed anatomy readback adapted from Wave 68."""
from collections import Counter,defaultdict,deque
from datetime import datetime,timezone
from hashlib import sha256
from itertools import product
from math import sqrt
from pathlib import Path
from struct import unpack_from
from time import sleep
import json,os,subprocess

HERE=Path(__file__).resolve().parent
SYNTH=Path(r"C:\github\synth\target-prod\debug\synth.exe")
SYNTH_SHA="8f482ddbda9bf10644d927b88e6f6a25159f6f4ace2f8bcd087a06382a177e04"
RIGHTS="Copyright (c) 2026 Timothy Charles Holborn"
LICENSE="CC BY-NC-ND 4.0"
LICENSE_IRI="https://creativecommons.org/licenses/by-nc-nd/4.0/"
HEADER=f"# {RIGHTS}\n# {LICENSE} {LICENSE_IRI}\n"
VAULT_FMA=Path(r"C:\github\ontology\biomedical\FMA\fma.q42")
VAULT_UBERON=Path(r"C:\github\ontology\biomedical\uberon\uberon.q42")


def heartbeat():
    folder=HERE
    folder.mkdir(parents=True,exist_ok=True)
    (folder/"heartbeat.txt").write_text(HEADER+datetime.now(timezone.utc).isoformat()+"\n",encoding="utf-8")


def sha(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def pin(path, expected=None):
    actual = sha(path)
    if expected and actual != expected:
        raise SystemExit(f"digest mismatch {path}\n expected {expected}\n actual   {actual}")
    return {"path": Path(path).as_posix(), "sha256": actual, "bytes": Path(path).stat().st_size}


def write_text(path, text, overwrite=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        prior = path.read_text(encoding="utf-8")
        if prior != text and not overwrite:
            raise SystemExit(f"refusing to overwrite differing {path}")
        if prior == text:
            return pin(path)
    path.write_text(text, encoding="utf-8", newline="\n")
    return pin(path)


def write_json(path, doc, overwrite=False):
    return write_text(path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n", overwrite=overwrite)


def fmt(value):
    text = f"{value:.9f}".rstrip("0").rstrip(".")
    if text == "-0":
        return "0"
    return text


def identity_from_10d(path):
    data = Path(path).read_bytes()
    if data[:6] != b"10d\0\2\0":
        raise SystemExit(f"not a v2 10d: {path}")
    table, count = unpack_from("<II", data, 56)
    sections = {}
    for j in range(count):
        row = table + 24 * j
        kind = data[row]
        offset, size = unpack_from("<II", data, row + 4)
        sections[kind] = data[offset : offset + size]
    mid = sections.get(15, b"")
    fields = {}
    for j in range(112, len(mid), 48):
        kind = unpack_from("<H", mid, j + 8)[0]
        section = unpack_from("<I", mid, j + 20)[0]
        offset, size = unpack_from("<QQ", mid, j + 28)
        fields.setdefault(kind, []).append(sections.get(section, b"")[offset : offset + size])
    holo = fields.get(0x306, [b""])[0]
    sdfb = fields.get(0x307, [b""])[0]
    cbld = fields.get(0x305, [b""])[0]
    mesh = sections.get(1, b"")
    mesh_vertices = unpack_from("<I", mesh, 4)[0] if len(mesh) >= 12 else 0
    mesh_triangles = unpack_from("<I", mesh, 8)[0] if len(mesh) >= 12 else 0
    blob = data
    return {
        "sha256": sha256(data).hexdigest(),
        "archetype_entity_id": mid[16:32].hex() if len(mid) >= 32 else None,
        "bytes": len(data),
        "typed": {f"0x{kind:03x}": len(payloads) for kind, payloads in sorted(fields.items())},
        "section_types": {f"0x{kind:02x}": len(payload) for kind, payload in sorted(sections.items())},
        "has_sdfb": 0x307 in fields or 24 in sections,
        "has_holo": 0x306 in fields and holo[:4] == b"HOLO",
        "has_cbld": 0x305 in fields,
        "has_aref": 0x301 in fields,
        "has_iovr": 0x302 in fields,
        "has_inst": 0x303 in fields,
        "has_skl2": 0x10 in sections,
        "holo_magic": holo[:4].decode("ascii", errors="replace") if holo else None,
        "sdfb_magic": sdfb[:4].decode("ascii", errors="replace") if sdfb else (
            sections.get(24, b"")[:4].decode("ascii", errors="replace") if 24 in sections else None
        ),
        "cbld_magic": cbld[:4].decode("ascii", errors="replace") if cbld else None,
        "inline_mesh": 1 in sections,
        "mesh_vertex_count": mesh_vertices,
        "mesh_triangle_count": mesh_triangles,
    }


def gpu_busy(text):
    lowered = (text or "").lower()
    return any(
        token in lowered
        for token in (
            "gpu busy",
            "gpu is busy",
            "device busy",
            "resource busy",
            "slot busy",
            "in use by another",
            "vk_error_device_lost",
            "vk_not_ready",
            "failed to create device",
            "queue is busy",
        )
    )


def native(cwd, args, log=None, timeout=3600, check=True, gpu=False):
    heartbeat()
    if sha(SYNTH) != SYNTH_SHA:
        raise SystemExit("synth.exe digest is not 0.0.41.21")
    env = os.environ.copy()
    env["SYNTH_INPUT_ROOT"] = r"C:\github"
    env["SYNTH_OUTPUT_ROOT"] = str(HERE)
    command = [str(SYNTH), *map(str, args)]
    delays = (0, 120, 180) if gpu else (0,)
    last = None
    for attempt, delay in enumerate(delays):
        heartbeat()
        if delay:
            sleep(delay)
        if log is None:
            result = subprocess.run(
                command, cwd=cwd, env=env, timeout=timeout, capture_output=True, encoding="utf-8"
            )
            text = (result.stdout or "") + "\n" + (result.stderr or "")
        else:
            log.parent.mkdir(parents=True, exist_ok=True)
            mode = "wb" if attempt == 0 else "ab"
            with log.open(mode) as handle:
                if attempt:
                    handle.write(f"\n--- GPU retry after {delay}s ---\n".encode("utf-8"))
                result = subprocess.run(
                    command, cwd=cwd, env=env, timeout=timeout, stdout=handle, stderr=subprocess.STDOUT
                )
            text = log.read_text(encoding="utf-8", errors="replace") if result.returncode else ""
        last = result
        if result.returncode == 0:
            return result
        if not gpu or not gpu_busy(text) or attempt == len(delays) - 1:
            if check:
                raise subprocess.CalledProcessError(result.returncode, command, output=text)
            return result
    return last


def read_label(vault, iri, label):
    query = ("SELECT ?p ?label WHERE { "
             f"<{iri}> ?p ?label }}")
    result = native(HERE,["sparql","--vault",vault,"--query",query,"--format","json","--limit",180])
    bindings = json.loads(result.stdout).get("bindings",[])
    labels = [str(row["?label"]).removesuffix("@en") for row in bindings
              if str(row.get("?p","")).endswith(("#label","preferred_name","hasExactSynonym"))]
    if label.casefold() not in {x.casefold() for x in labels}:
        raise ValueError(f"Missing {label} at {iri}: {labels}")
    return {"vault":pin(vault),"iri":iri,"requiredLabel":label,"returnedLabels":labels}


def mesh_sections(path):
    """Read canonical quantized vertices and the native index buffer."""
    data = path.read_bytes()
    table, count = unpack_from("<II",data,56)
    start, length = next(
        unpack_from("<II", data, table+24*i+4) for i in range(count)
        if data[table+24*i] == 1
    )
    mesh = data[start:start+length]
    flags, verts, tris = unpack_from("<H2xII",mesh,0)
    positions = [unpack_from("<3H",mesh,40+6*i) for i in range(verts)]
    face_format = "<3H" if flags & 1 else "<3I"
    width = 6 if flags & 1 else 12
    faces = [unpack_from(face_format,mesh,40+6*verts+width*j) for j in range(tris)]
    mins = unpack_from("<3f",mesh,12)
    maxs = unpack_from("<3f",mesh,24)
    return positions, faces, mins, maxs


def cut_contours(surface, plane, all_areas=False, keep_polygon=False):
    """Measure closed cavity contours in the native triangle surface."""
    pivot = max(range(3), key=lambda axis: abs(plane[axis]))
    axes = [axis for axis in range(3) if axis != pivot]
    graph = defaultdict(set)
    for triangle in surface:
        values = [sum(p[i]*plane[i] for i in range(3)) + plane[3] for p in triangle]
        hits = set()
        for i in range(3):
            j = (i + 1) % 3
            if (values[i] < 0) == (values[j] < 0):
                continue
            t = values[i] / (values[i] - values[j])
            hits.add(tuple(round((triangle[i][axis] + t*(triangle[j][axis] - triangle[i][axis])) * 1e8)
                           for axis in axes))
        if len(hits) == 2:
            first, second = hits
            graph[first].add(second)
            graph[second].add(first)
    remaining = set(graph)
    loops = []
    open_vertices = sum(len(neighbors) != 2 for neighbors in graph.values())
    while remaining:
        first = min(remaining)
        stack, component = [first], {first}
        while stack:
            point = stack.pop()
            unseen = graph[point] - component
            component.update(unseen)
            stack.extend(unseen)
        remaining.difference_update(component)
        if len(component) < 3 or any(len(graph[point]) != 2 for point in component):
            continue
        points, visited = [first], {first}
        previous, point = first, min(graph[first])
        while point not in visited:
            points.append(point)
            visited.add(point)
            following, = graph[point] - {previous}
            previous, point = point, following
        if point != first or visited != component:
            raise ValueError("Closed mesh section failed to trace a simple polygon")
        pairs = list(zip(points, points[1:] + points[:1]))
        moments = [(a[0]*b[1]-a[1]*b[0], a, b) for a, b in pairs]
        twice_area = sum(c for c, _, _ in moments)
        if abs(twice_area) < 1:
            continue
        xyz = [0.0, 0.0, 0.0]
        for k, axis in enumerate(axes):
            xyz[axis] = sum(c*(a[k]+b[k]) for c, a, b in moments) * 1e-8 / (3*twice_area)
        xyz[pivot] = -(plane[3] + sum(plane[axis]*xyz[axis] for axis in axes)) / plane[pivot]
        area = abs(twice_area) * 0.5 * 1e-10 / abs(plane[pivot])
        detail={"centroidM":xyz,"areaMm2":area}
        if keep_polygon:
            detail["polygonOnPlaneM"]=[tuple(value*1e-8 for value in p) for p in points]
        loops.append((points,detail))

    def contains(polygon, point):
        x, y = point
        inside = False
        for p, q in zip(polygon, polygon[1:] + polygon[:1]):
            if (p[1] > y) != (q[1] > y):
                inside ^= x < p[0] + (q[0] - p[0]) * (y - p[1]) / (q[1] - p[1])
        return inside

    cavities = [meta for polygon, meta in loops
                if sum(contains(outer, polygon[0]) for outer, other in loops
                       if other["areaMm2"] > meta["areaMm2"]) % 2]
    report={"openVertices":open_vertices,"wallAndCavityContourCount":len(loops),"cavities":cavities}
    if all_areas:
        report["allContourAreasMm2"]=[meta["areaMm2"] for _,meta in loops]
    return report


def mesh_surface(path):
    quantized,faces,lo,hi = mesh_sections(path)
    points = [tuple(a+(b-a)*q/65535 for q,a,b in zip(p,lo,hi)) for p in quantized]
    return [tuple(points[i] for i in tri) for tri in faces]


def topology_probe(path):
    vertices,faces,lo,hi = mesh_sections(path)
    counts = Counter()
    signs = Counter()
    adjacent = defaultdict(set)
    degenerate = 0
    for f in faces:
        triangle = [vertices[i] for i in f]
        if len(set(triangle))<3:
            degenerate += 1
            continue
        for a,b in zip(triangle,triangle[1:]+triangle[:1]):
            edge = tuple(sorted((a,b)))
            counts[edge] += 1
            signs[edge] += 1 if a<b else -1
            adjacent[a].add(b)
            adjacent[b].add(a)
    unseen = set(adjacent)
    components = []
    lookup = {}
    while unseen:
        root = unseen.pop()
        stack = [root]
        component = [root]
        index = len(components)
        lookup[root] = index
        while stack:
            point=stack.pop()
            fresh = adjacent[point]&unseen
            stack.extend(fresh)
            component.extend(fresh)
            lookup.update((p,index) for p in fresh)
            unseen.difference_update(fresh)
        bounds = [[lo[a]+(hi[a]-lo[a])*func(q[a] for q in component)/65535 for a in range(3)]
                  for func in (min,max)]
        components.append({"vertices":len(component),"boundsM":bounds,"signedVolumeMm3":0.0,
                           "openEdges":0,"nonmanifoldEdges":0,"windingDefects":0})
    for (a,b),count in counts.items():
        comp = components[lookup[a]]
        comp["openEdges"] += count==1
        comp["nonmanifoldEdges"] += count>2
        comp["windingDefects"] += signs[(a,b)]!=0
    for a,b,c in mesh_surface(path):
        q = tuple(round((v-u)*65535/(w-u)) for v,u,w in zip(a,lo,hi))
        cross = (b[1]*c[2]-b[2]*c[1], b[2]*c[0]-b[0]*c[2], b[0]*c[1]-b[1]*c[0])
        components[lookup[q]]["signedVolumeMm3"] += 1e9*sum(x*y for x,y in zip(a,cross))/6
    negative = sum(c["signedVolumeMm3"]<0 for c in components)
    strict = len(components)==9 and negative==3 and degenerate==0 and all(
        not(c["openEdges"] or c["nonmanifoldEdges"] or c["windingDefects"]) for c in components)
    return {"triangles":len(faces),"degenerateTriangles":degenerate,"components":components,
            "negativeComponents":negative,"pass":strict}


def decode_field(field):
    raw=field.read_bytes()
    version,encoding,count=unpack_from("<HBxI",raw,4)
    assert raw[:4]==b"SDFB" and version in (2,3) and encoding==1
    origin=unpack_from("<3f",raw,12)
    spacing=unpack_from("<3f",raw,24)
    scale=unpack_from("<f",raw,36)[0]
    size=tuple(8*n for n in unpack_from("<3I",raw,40))
    stride=(len(raw)-64)//count
    levels=defaultdict(dict)
    for i in range(count):
        start=64+i*stride
        x,y,z,level=unpack_from("<IIIB",raw,start)
        for j,val in enumerate(unpack_from("<512h",raw,start+64)):
            occupied=bool(raw[start+1088+j//8] & (1 << (j%8)))
            value=val*scale if val else (-scale/4 if occupied else scale/4)
            levels[level][(x*8+j%8,y*8+j//8%8,z*8+j//64)]=value
    top=max(levels)
    factor=2**top
    spacing=tuple(value/factor for value in spacing)
    size=tuple((count-1)*factor+1 for count in size)

    def distance(cell,level=top):
        if level==0:
            return levels[0].get(cell,32767*scale)
        exact=levels[level].get(cell)
        if exact is not None:
            return exact
        weights=[[(v//2,1)] if v%2==0 else [(v//2,.5),(v//2+1,.5)] for v in cell]
        return sum(wx*wy*wz*distance((x,y,z),level-1)
                   for (x,wx),(y,wy),(z,wz) in product(*weights))

    def cell_at(point):
        return tuple(round((p*.001-o)/d) for p,o,d in zip(point,origin,spacing))
    return size,spacing,top,distance,cell_at


def point_surface_distance(point,surface):
    """Minimum Euclidean distance to oriented native triangles."""
    def sub(a,b):
        return tuple(x-y for x,y in zip(a,b))
    def dot(a,b):
        return sum(x*y for x,y in zip(a,b))
    def segment_distance(a,b):
        ab=sub(b,a)
        fraction=max(0,min(1,dot(sub(point,a),ab)/dot(ab,ab)))
        return sum((p-(x+fraction*d))**2 for p,x,d in zip(point,a,ab))
    closest=float("inf")
    for a,b,c in surface:
        ab,ac,ap=sub(b,a),sub(c,a),sub(point,a)
        d00,d01,d11=dot(ab,ab),dot(ab,ac),dot(ac,ac)
        d20,d21=dot(ap,ab),dot(ap,ac)
        den=d00*d11-d01*d01
        if den>1e-30:
            v=(d11*d20-d01*d21)/den
            w=(d00*d21-d01*d20)/den
            if v>=0 and w>=0 and v+w<=1:
                d=sum((p-(x+v*y+w*z))**2 for p,x,y,z in zip(point,a,ab,ac))
                closest=min(closest,d)
                continue
        closest=min(closest,segment_distance(a,b),segment_distance(b,c),segment_distance(c,a))
    return sqrt(closest)


def q_hash(iri):
    value=0xcbf29ce484222325
    for byte in iri.encode("utf-8"):
        value=((value ^ byte)*0x100000001b3) & 0xffffffffffffffff
    return value & 0x0fffffffffffffff


def section_bytes(path, want):
    data = path.read_bytes()
    table,count = unpack_from("<II",data,56)
    for i in range(count):
        row = table+24*i
        if data[row]==want:
            pos,size=unpack_from("<II",data,row+4)
            return data[pos:pos+size]
    raise ValueError(f"Missing 10D section {want}")
