# Copyright (c) 2026 Timothy Charles Holborn
# CC BY-NC-ND 4.0 https://creativecommons.org/licenses/by-nc-nd/4.0/
"""Verify r3 SDF geometry independently of revision-specific brick identities."""
from hashlib import sha256
from pathlib import Path
from struct import unpack_from
import json,os,subprocess

import native_pipeline as n
import release as r

def metric_sdf_bytes(raw):
    """Project a native SDFB brick bank to its geometry and metric payload."""
    assert raw[:4]==b"SDFB"
    version,encoding,count=unpack_from("<HBxI",raw,4)
    assert version in (2,3) and encoding==1 and count>0 and len(raw)==64+1152*count
    result=[raw[:52],raw[56:64]]
    for i in range(count):
        offset=64+1152*i
        result.extend((raw[offset:offset+16],raw[offset+32:offset+1152]))
    return b"".join(result)

def native_geometry(leaf):
    history=[]
    for stem in (r.SLUG,*r.prior.FRAGMENTS):
        current=r.CANON/"export"/(stem+".10d")
        old=r.OLD_EXPORT/current.name
        assert n.section_bytes(old,1)==n.section_bytes(current,1)
        current_field=current.with_suffix(".sdfb")
        original_field=old.with_suffix(".sdfb")
        new_raw,old_raw=current_field.read_bytes(),original_field.read_bytes()
        assert new_raw==n.section_bytes(current,24)
        metric=metric_sdf_bytes(new_raw)
        assert metric==metric_sdf_bytes(old_raw),(stem,len(metric))
        history.append({"member":current.name,"current":n.pin(current),"prior":n.pin(old),
               "meshSectionBytesEqual":True,"nativeFieldEqualsEmbeddedSection":True,"metricFieldBytesEqual":True,
               "fieldRegistrationDigest":sha256(metric).hexdigest(),"rawFieldsCarryDifferentRevisionIdentity":old_raw!=new_raw})
    meta=n.identity_from_10d(leaf)
    assert all(meta[k] for k in ("has_holo","has_skl2","has_sdfb","has_cbld","inline_mesh")) and not meta["has_aref"]
    q,faces,lower,upper=n.mesh_sections(leaf)
    points=[[lo+(hi-lo)*v/65535 for lo,hi,v in zip(lower,upper,p)] for p in q]
    topology=r.prior.topology_probe(leaf)
    assert r.prior.no_edge_faults(topology),topology
    collisions=r.surface_pair_screen(points,faces)
    assert collisions["crossingPairs"]==0,collisions
    evidence={**r.RIGHTS,"pass":True,"geometrySourceCorrespondence":history,"identity":meta,
              "topology":topology,"properTriangleTests":collisions,"metricComparisonReader":n.pin(Path(__file__)),
              "fieldRevisionMetadata":"Raw SDFB bytes include revision identities in every brick header and separately differ in the matching header checksum. Grid metadata, distances and occupancy are equal."}
    n.write_json(r.CANON/"geometry-carryforward.json",evidence)
    return meta

def validate_final_model(leaf):
    root=r.CANON
    parameter_source=r.ROOT/"canonical/parameter-ledger.json"
    parameters=json.loads(parameter_source.read_bytes())
    for shape in parameters["shexSamples"]:
        fragment=shape["did"].split("#")[-1]
        path=root/"export"/(fragment+".10d")
        source=path.read_bytes()
        table,count=unpack_from("<II",source,56)
        assert shape["sdf_buffer_offset"]==next(unpack_from("<I",source,table+24*i+4)[0] for i in range(count)
                                                if source[table+24*i]==24)
    n.write_json(root/"parameter-ledger.json",parameters)
    data=root/"element.n3"
    shapes=root/"element.shacl.ttl"
    payload={"subject_class":"HumanAnatomy","asset_10d_path":str(leaf),"fields":parameters["fields"],
             "shex_nodes":parameters["shexSamples"],"data_ttl":data.read_text(encoding="utf-8"),
             "shapes_ttl":shapes.read_text(encoding="utf-8")}
    requests=(
        {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},
             "clientInfo":{"name":r.PRODUCER,"version":"1"}}},
        {"jsonrpc":"2.0","method":"notifications/initialized"},
        {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"synth_validate_model","arguments":payload}},
    )
    env=dict(os.environ,SYNTH_INPUT_ROOT="C:/github",SYNTH_OUTPUT_ROOT=str(r.ROOT))
    assert n.sha(n.SYNTH)==n.SYNTH_SHA
    result=subprocess.run([str(n.SYNTH),"mcp"],cwd=r.ROOT,env=env,input="\n".join(map(json.dumps,requests))+"\n",
                          capture_output=True,encoding="utf-8",timeout=240,check=True)
    resp=next(m for line in result.stdout.splitlines() if line.startswith("{") and (m:=json.loads(line)).get("id")==2)
    body=resp["result"].get("structuredContent") or json.loads(resp["result"]["content"][0]["text"])
    assert body["status"]=="pass" and body["shacl_extension_validation"]["conforms"],body["qudt_and_citation_violations"]
    n.write_json(root/"model-validation.json",{**r.RIGHTS,"response":resp,"dataSource":n.pin(data),"shapeSource":n.pin(shapes),
       "numericCardinalityGate":n.pin(root/"vault-readback.json")})
    return body


if __name__=="__main__":
    r.native_geometry=native_geometry
    r.prior.validate_overlay=validate_final_model
    r.run()
    handoff=r.ROOT/"producer-handoff.json"
    report=json.loads(handoff.read_bytes())
    report["artifacts"].append(n.pin(Path(__file__)))
    n.write_json(handoff,report,overwrite=True)
    print("final handoff",n.sha(handoff),flush=True)
