# Copyright (c) 2026 Timothy Charles Holborn
# CC BY-NC-ND 4.0 https://creativecommons.org/licenses/by-nc-nd/4.0/
"""Seal and verify native anatomical, P64 and Q42 benchmark members."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import native_pipeline as n
from anatomy import ASSET,CAVITIES,JOB,KEYS,OLD_EXPORT,PRODUCER,ROOT,SLUG,WALLS,prior
from benchmark import RIGHTS,prepare as score_prepare,read_bank,score_as_of
from crossings import surface_pair_screen
from replay import audit
from semantics import CANON,OPEN,SCOPE,prepare as semantics_prepare,compliance

SCRIPTS=("anatomy.py","benchmark.py","crossings.py","native_pipeline.py","semantics.py","replay.py","release.py")

def inputs():
    files={}
    for key in KEYS:
        folder=ROOT/"native"/key
        files[f"authoring/{key}.vibe"]=folder/"source.vibe"
        if key=="native-geometry":
            continue
        for item in sorted((folder/"export").rglob("*")):
            if item.is_file():
                member=item.relative_to(folder/"export").as_posix()
                assert member not in files
                files[member]=item
    for name in ("element.n3","element.q42",f"{SLUG}.q42","element.shacl.ttl","element.shex","partonomy-rules.n3",
                 "manifest.q42.yaml","species.md","rights/authorship.n3","source-register.json","vault-readback.json"):
        files[name]=CANON/name
    files.update({f"scoring/{path.name}":path for path in sorted((CANON/"scoring").iterdir()) if path.is_file()})
    files.update({f"authoring/{name}":ROOT/name for name in SCRIPTS})
    return files

def seal():
    bundle=CANON/f"{SLUG}.hmc"
    if bundle.exists():
        return bundle
    args=[]; binds=[]
    defaults={".py":"text",".p64":"binary",".sdfb":"binary"}
    for i,(key,source) in enumerate(inputs().items()):
        kind=defaults.get(source.suffix,source.suffix[1:])
        tag=f"item-{i:02}"
        binds.append(f'{{key:"{key}", kind:"{kind}", input:"{tag}"}}')
        args.extend(("--input",tag,kind,source))
    repack=CANON/"canonical-pack.vibe"
    n.write_text(repack,n.HEADER.replace("# ","// ")+"let mut asset={files:[\n"+",\n".join(binds)+"\n]};\n")
    n.native(CANON,["produce","--profile","files","--quality-profile","production16","--source",repack,"--out",bundle,
                    "--export-dir",CANON/"export","--present",CANON/f"{SLUG}.html",*args],CANON/"pack.log")
    return bundle

def previews(bundle,leaf):
    folder=CANON/"preview"
    if not folder.exists():
        n.native(CANON,["preview","--asset",leaf,"--out",folder,"--hmc",bundle,"--asset-key",f"outputs/{SLUG}.10d"],
                 CANON/"preview.log",gpu=True)
    return {key:n.pin(folder/f"{view}-view-assumed.png") for key,view in
         (("front","front"),("side","side"),("threeQuarter","three-quarter"))}

def strict_members(bundle):
    strict=CANON/"strict"/bundle.name
    strict.parent.mkdir(exist_ok=True)
    if not strict.exists():
        n.native(CANON,["produce","--reopen",bundle,"--out",strict,"--export-dir",strict.parent/"export"],
                 CANON/"strict.log",timeout=1200)
    assert n.sha(bundle)==n.sha(strict)
    member_check=[]
    for key,original in inputs().items():
        exported=CANON/"export"/key
        reopened=strict.parent/"export"/key
        assert n.sha(exported)==n.sha(reopened)==n.sha(original),key
        member_check.append({"memberKey":f"outputs/{key}","sha256":n.sha(reopened)})
    n.write_json(CANON/"strict-members.json",{**RIGHTS,"pass":True,"reopenByteEqual":True,"members":member_check,
                                          "bundle":n.pin(bundle),"strict":n.pin(strict)})
    return strict

def native_geometry(leaf):
    original=OLD_EXPORT/leaf.name
    assert n.section_bytes(original,1)==n.section_bytes(leaf,1)
    same=[]
    for key in (SLUG,*prior.FRAGMENTS):
        now=CANON/"export"/(key+".10d")
        old=OLD_EXPORT/now.name
        assert n.section_bytes(old,1)==n.section_bytes(now,1)
        fld=now.with_suffix(".sdfb")
        assert fld.read_bytes()==(OLD_EXPORT/fld.name).read_bytes()==n.section_bytes(now,24)
        same.append({"member":now.name,"current":n.pin(now),"prior":n.pin(old),"geometryBytesMatch":True,"SDFBBytesMatch":True})
    meta=n.identity_from_10d(leaf)
    assert all(meta[k] for k in ("has_holo","has_skl2","has_sdfb","has_cbld","inline_mesh")) and not meta["has_aref"]
    p,faces,lower,upper=n.mesh_sections(leaf)
    points=[[lo+(hi-lo)*q/65535 for lo,hi,q in zip(lower,upper,xyz)] for xyz in p]
    topology=prior.topology_probe(leaf)
    assert prior.no_edge_faults(topology),topology
    crossings=surface_pair_screen(points,faces)
    assert crossings["crossingPairs"]==0,crossings
    n.write_json(CANON/"geometry-carryforward.json",{**RIGHTS,"pass":True,"source":"Admitted Wave 68 adult anatomical reference regenerated with r3 identities.",
                  "sourceCorrespondence":same,"identity":meta,"topology":topology,"properTriangleTests":crossings})
    return meta

def verify_outputs():
    result=n.native(CANON,["verify-outputs",CANON/"export"],timeout=360)
    doc=json.loads(result.stdout)
    assert doc["overall_technical_status"]=="pass",doc
    return n.write_json(CANON/"verify-native.json",{**RIGHTS,**doc})

def verify_scoring(strict):
    latest=[]
    for directory in (CANON/"export/scoring",strict.parent/"export/scoring"):
        receipt=json.loads((directory/"benchmark-score-receipt.json").read_bytes())
        cohort=json.loads((directory/"synthetic-cohort.json").read_bytes())
        rescored=score_as_of(read_bank(directory),cohort,receipt["asOf"])
        assert rescored==receipt["scoreRows"]
        latest.append(audit(directory))
    assert latest[0]==latest[1]
    return n.write_json(CANON/"scoring-replay.json",{**latest[0],"strictNativeBenchmarkReplayEqual":True})

def register_prior_checker():
    prior.CANON=CANON
    prior.ASSET_IRI=ASSET
    prior.CAVITIES=CAVITIES
    prior.WALLS=WALLS

def run():
    report=score_prepare(CANON/"scoring")
    if not (CANON/"vault-readback.json").exists():
        semantics_prepare(CANON,report)
    n.write_json(CANON/"scoring/independent-audit.json",audit(CANON/"scoring"))
    bundle=seal()
    leaf=CANON/"export"/f"{SLUG}.10d"
    register_prior_checker()
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs=[pool.submit(call) for call in (
            lambda:strict_members(bundle),lambda:previews(bundle,leaf),verify_outputs,
            lambda:prior.validate_overlay(leaf),lambda:native_geometry(leaf),lambda:prior.cavity_gate(leaf))]
        strict,views,verified,validation,meta,cavity=[j.result() for j in jobs]
    assert validation["shacl_extension_validation"]["conforms"]
    assert cavity["pass"] and all(plan["lumen_triangles"]>=350 for plan in cavity["sections"])
    replay=verify_scoring(strict)
    docs=("geometry-carryforward.json","cavity-iri-gate.json","field-topology.json","strict-members.json",
          "vault-readback.json","model-validation.json","source-register.json","scoring/mechanism-gate-receipt.json",
          "scoring/benchmark-score-receipt.json","scoring/window-policy.json","scoring/synthetic-cohort.json")
    evidence=[n.pin(CANON/key) for key in docs]+[verified,replay]
    files={"leaf":n.pin(leaf),"field":n.pin(leaf.with_suffix(".sdfb")),"bundle":n.pin(bundle),
           "elementVault":n.pin(CANON/"element.q42"),"structureVault":n.pin(CANON/f"{SLUG}.q42")}
    row={**RIGHTS,"assetId":ASSET,"job":JOB,"producer":PRODUCER,"scope":SCOPE,"openScope":OPEN,
         "mode":"repaired","packageRoot":ROOT.as_posix(),"files":files,"strictHmc":n.pin(strict),
         "threeViews":views,"reviewEvidence":evidence}
    n.write_json(ROOT/"selection.json",row)
    pins=(*[ROOT/name for name in SCRIPTS],ROOT/"selection.json",
          *(p for p in CANON.rglob("*") if p.is_file() and p.suffix!=".lock" and "/strict/export/" not in p.as_posix()))
    result={**RIGHTS,"schema":"qualia.anatomy.producer-handoff/v1","assetId":ASSET,"job":JOB,"producer":PRODUCER,
            "memberKey":f"outputs/{SLUG}.10d","scope":SCOPE,"openScope":OPEN,"identity":meta,
            "reopenMatch":True,"strictHmc":n.pin(strict),"threeViews":views,
            "byHypothesis":report["byHypothesis"],"arithmeticTotals":report["overall"],
            "bitemporalDenominator":{"uniqueEpisodes":12,"scoredForecastOutcomePairs":36},
            "nativeAnatomicalPicks":cavity["sections"],"artifacts":[n.pin(p.resolve()) for p in dict.fromkeys(pins)]}
    n.write_json(ROOT/"producer-handoff.json",result)
    print(JOB,n.sha(bundle),n.sha(ROOT/"selection.json"),n.sha(ROOT/"producer-handoff.json"),flush=True)

if __name__=="__main__":
    run()
