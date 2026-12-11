# Copyright (c) 2026 Timothy Charles Holborn
# CC BY-NC-ND 4.0 https://creativecommons.org/licenses/by-nc-nd/4.0/
"""Build and query both native benchmark vaults, including mechanism gating."""
from math import isclose
from pathlib import Path
from statistics import fmean
from concurrent.futures import ThreadPoolExecutor
import json,os,subprocess

import native_pipeline as n
from anatomy import ASSET,CAVITIES,JOB,NS,OLD,OLD_CANON,PRODUCER,ROOT,SLUG,prior
from benchmark import HYPOTHESES,RIGHTS,SUBJECTS,GOLDEN,LAYOUT,READER

CANON=ROOT/"canonical-verified"
HEAD=n.HEADER+f"""@prefix a: <{NS}> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix dc: <http://purl.org/dc/elements/1.1/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
"""
SCOPE="Bitemporal benchmarking of three deterministic P64 forecast tensor series against twelve invented adult-reference biological observations. Anatomical context is inherited from the admitted Wave 68 dissection chart."
OPEN=("Engineering benchmark and anatomy teaching scope. Synthetic independent outcomes and hand-set forecast values aid pipeline verification. "
      "Empirical individual calibration, clinical decision-making, real natural-person data, intervention efficacy and operational Sanctuary integration remain outside this release. "
      "All identities are invented. Anatomical specimens are normal-reference teaching crops with a finite open cystic ostium and separate limited renal urine and blood spaces.")

def iri(label):
    return f"<{ASSET}#{label}>"

def strlit(value):
    return json.dumps(str(value),ensure_ascii=False)

def triple(s,p,o):
    return f"{s} {p} {o} ."

def integer(value):
    return f'"{value}"^^xsd:integer'

def decimal(value):
    return f'"{value:.16f}"^^xsd:decimal'

def mechanism(key, carrier, target):
    item=iri("mechanism-"+key)
    return "\n".join((triple(item,"a", "a:BiliaryMechanisticAssertion"),
          triple(item,"a:carrier",strlit(carrier)),triple(item,"a:mechanisticTarget",f"<{target}>"),
          triple(item,"a:forHypothesis",iri("hypothesis-"+key))))+"\n"

def shapes():
    return HEAD+f"""@prefix sh: <http://www.w3.org/ns/shacl#> .
a:BiliaryMechanismShape a sh:NodeShape ; sh:targetClass a:BiliaryMechanisticAssertion ;
  sh:property a:BiliaryCarrierProperty ; sh:property a:BiliaryTargetProperty .
a:BiliaryCarrierProperty a sh:PropertyShape ; sh:path a:carrier ; sh:minCount 1 ; sh:maxCount 1 ; sh:hasValue "bile" .
a:BiliaryTargetProperty a sh:PropertyShape ; sh:path a:mechanisticTarget ; sh:minCount 1 ; sh:maxCount 1 ; sh:hasValue <{CAVITIES[0]}> .
a:PublishedScoreShape a sh:NodeShape ; sh:targetClass a:SyntheticTrajectoryScore ;
  sh:property a:ForecastConfidenceProperty ; sh:property a:ObservedOutcomeProperty ; sh:property a:ScorePredictionProperty .
a:ForecastConfidenceProperty a sh:PropertyShape ; sh:path a:confidence_q8 ; sh:minCount 1 .
a:ObservedOutcomeProperty a sh:PropertyShape ; sh:path a:observedOutcome ; sh:minCount 1 .
a:ScorePredictionProperty a sh:PropertyShape ; sh:path a:forecastProbability ; sh:minCount 1 .
"""

def benchmark_graph(report,cohort,diagnostic_sha):
    rows=[HEAD, triple(f"<{ASSET}>","a","a:WellfairSyntheticBenchmark"),
          triple(f"<{ASSET}>","dct:creator",strlit("Timothy Charles Holborn")),
          triple(f"<{ASSET}>","dct:rights",strlit(n.RIGHTS)),
          triple(f"<{ASSET}>","dc:rights",strlit(n.RIGHTS)),
          triple(f"<{ASSET}>","dct:license",f"<{n.LICENSE_IRI}>"),
          triple(f"<{ASSET}>","a:empiricalIndividualCalibration",strlit("pending")),
          triple(f"<{ASSET}>","a:privacyBoundary",strlit("Invented identifiers only; no natural-person data admitted.")),
          triple(f"<{ASSET}>","a:policySha256",strlit(report["policy"]["sha256"])),
          triple(f"<{ASSET}>","a:cohortSha256",strlit(report["cohort"]["sha256"]))]
    for i,lumen in enumerate(CAVITIES):
        rows.extend((triple(f"<{ASSET}>","a:hasAnatomicalCavity",f"<{lumen}>"),
                     triple(f"<{lumen}>","a","a:AnatomicalCavity"),
                     triple(f"<{lumen}>","a:carrier",strlit(prior.MEDIA[i])),
                     triple(f"<{lumen}>","a:ontologyReference",f"<{prior.OBO+prior.SOURCE_UBERON[i]}>")))
    for name,plane,i,_ in prior.PLANES:
        rows.extend((triple(iri(name),"a:sectionKey",strlit(name)),triple(iri(name),"a:sectionLumen",f"<{CAVITIES[i]}>"),
                     triple(iri(name),"a:planeABCD",strlit(plane))))
    for subject in SUBJECTS:
        rows.extend((triple(iri(subject),"a","a:SyntheticSubject"),triple(iri(subject),"a:subjectKey",strlit(subject))))
    for key in HYPOTHESES:
        subject=iri("hypothesis-"+key)
        outcome=report["byHypothesis"][key]
        rows.extend((triple(subject,"a","a:TierCHypothesis"),triple(subject,"a:hypothesisKey",strlit(key)),
                     triple(subject,"a:p64Sha256",strlit(report["modelBank"][key]["model"]["sha256"])),
                     triple(subject,"a:p64Member",strlit(f"scoring/{key}.p64")),
                     triple(subject,"a:mechanisticGate",strlit("reject" if key=="inverse-response" else "pass")),
                     triple(subject,"a:scoreDenominator",integer(outcome["count"])),
                     triple(subject,"a:brierMean",decimal(outcome["brierMean"])),
                     triple(subject,"a:logLikelihoodTotal",decimal(outcome["logLikelihoodTotal"])),
                     triple(subject,"a:missedWindowTotal",integer(outcome["missedWindowPoints"]))))
    rows.extend([mechanism(key,"bile",CAVITIES[0]) for key in HYPOTHESES[:2]])
    rows.append(triple(iri("inverse-audit"),"a:rejectedFixtureSha256",strlit(diagnostic_sha)))
    for event in cohort["outcomeRevisions"]:
        subject=iri(f"observation-{event['episode']}-r{event['revision']}")
        rows.extend((triple(subject,"a","a:SyntheticOutcomeRevision"),
                     triple(subject,"a:episode",strlit(event["episode"])),
                     triple(subject,"a:tBio",integer(event["tBio"])),
                     triple(subject,"a:tEpistemic",integer(event["tEpistemic"])),
                     triple(subject,"a:observationStatus",strlit(event["status"]))))
        if "value" in event:
            rows.append(triple(subject,"a:observedValue",integer(event["value"])))
    for s in report["scoreRows"]:
        subject=iri(f"score-{s['hypothesis']}-{s['episode']}")
        rows.extend((triple(subject,"a","a:SyntheticTrajectoryScore"),
                     triple(subject,"a:predictionTier",strlit("C")),
                     triple(subject,"a:hypothesisKey",strlit(s["hypothesis"])),
                     triple(subject,"a:subjectKey",strlit(s["subject"])),
                     triple(subject,"a:timepoint",strlit(s["timepoint"])),
                     triple(subject,"a:outcomeRevision",iri(f"observation-{s['episode']}-r{s['outcomeRevision']}"))))
        for predicate,field in (("confidence_q8","confidence_q8"),("observedOutcome","observed"),
                ("predictionBio","forecastBio"),("predictionRecorded","forecastRecorded"),
                ("outcomeBio","outcomeBio"),("outcomeRecorded","outcomeRecorded"),("windowStartBio","windowStartBio"),
                ("windowEndBioExclusive","windowEndBioExclusive"),("windowRecorded","windowRecorded"),
                ("decisionRecordedThrough","decisionRecordedThrough"),("missedWindowPoint","missedWindowPoint")):
            rows.append(triple(subject,"a:"+predicate,integer(s[field])))
        for predicate,field in (("forecastProbability","probability"),("brierScore","brier"),("logLikelihood","logLikelihood")):
            rows.append(triple(subject,"a:"+predicate,decimal(s[field])))
    totals=report["overall"]
    rows.extend((triple(iri("aggregate"),"a:scoreDenominator",integer(totals["count"])),
                 triple(iri("aggregate"),"a:brierMean",decimal(totals["brierMean"])),
                 triple(iri("aggregate"),"a:logLikelihoodTotal",decimal(totals["logLikelihoodTotal"])),
                 triple(iri("aggregate"),"a:missedWindowTotal",integer(totals["missedWindowPoints"]))))
    return "\n".join(rows)+"\n"

def fields_leaf():
    return ROOT/"native/native-geometry/export/wall_mesh.10d"

def mechanism_receipt(root,leaf):
    calls=[]
    for serial,key in enumerate(HYPOTHESES,2):
        good=key!="inverse-response"
        path=root/"scoring"/f"{key}-mechanism.n3"
        n.write_text(path,HEAD+mechanism(key,"bile" if good else "blood",CAVITIES[0 if good else 2]))
        args={"subject_class":"HumanAnatomy","asset_10d_path":str(leaf),
            "data_ttl":path.read_text(encoding="utf-8"),"shapes_ttl":shapes()}
        raw={"height_or_length_m":.17,"body_mass_kg":"Unknown","cortical_bmd_g_cm3":"Unknown",
             "kinematic_solver_regime":"static","joint_swing_twist_limits":[0,0,0,0],
             "musculotendon_actuation_pathways":"outside scope","multiscale_strata_l0_l6":["L0","L1","L2","L3","L4","L5","L6QuantumPhysics"]}
        args["fields"]=[{"name":n_,"value":v,"claim_basis":"ModelAssumption"} for n_,v in raw.items()]
        calls.append({"jsonrpc":"2.0","id":serial,"method":"tools/call","params":{"name":"synth_validate_model","arguments":args}})
    initial=[{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26",
        "capabilities":{},"clientInfo":{"name":PRODUCER,"version":"1"}}},
        {"jsonrpc":"2.0","method":"notifications/initialized"}]
    assert n.sha(n.SYNTH)==n.SYNTH_SHA
    result=subprocess.run([str(n.SYNTH),"mcp"],cwd=ROOT,
        env=dict(os.environ,SYNTH_INPUT_ROOT=r"C:\github",SYNTH_OUTPUT_ROOT=str(ROOT)),
        input="\n".join(map(json.dumps,initial+calls))+"\n",capture_output=True,encoding="utf-8",timeout=180,check=True)
    messages={x["id"]:x["result"] for line in result.stdout.splitlines() if line.startswith("{")
        and (x:=json.loads(line)).get("id") in range(2,5)}
    receipts={}
    for i,key in enumerate(HYPOTHESES,2):
        response=messages[i]
        body=response.get("structuredContent") or json.loads(response["content"][0]["text"])
        shacl=body["shacl_extension_validation"]
        good=key!="inverse-response"
        assert shacl["conforms"]==good,body
        if not good:
            assert len(shacl["results"])>=1
            assert all(r["focus_node"].strip("<>")==ASSET+"#mechanism-"+key for r in shacl["results"])
        receipts[key]={"encoding":n.pin(root/"scoring"/f"{key}-mechanism.n3"),"conforms":good,
                       "belongsInCanonicalAssertionGraph":good,"shacl":shacl}
    n.write_json(root/"scoring/mechanism-gate-receipt.json",{**RIGHTS,"nativeTool":"synth_validate_model","pass":True,
        "sameOutcomeDomainForAllArithmeticScores":True,"receipts":receipts})
    return receipts

def graph_query(vault,statement):
    rr=n.native(CANON,["sparql","--vault",vault,"--query",statement,"--format","json","--limit",1000])
    return json.loads(rr.stdout)["bindings"]

def lex(value):
    return str(value).split("^^",1)[0].strip('"')

def compliance(root,report):
    roles={
        "subject":"subjectKey","hyp":"hypothesisKey","stage":"timepoint","q8":"confidence_q8","p":"forecastProbability",
        "y":"observedOutcome","brier":"brierScore","log":"logLikelihood","miss":"missedWindowPoint",
        "issueBio":"predictionBio","issueTx":"predictionRecorded","outcomeBio":"outcomeBio","outcomeTx":"outcomeRecorded"}
    patterns=" ".join(f"?r <{NS}{predicate}> ?{v} ." for v,predicate in roles.items())
    statement="SELECT ?r "+" ".join("?"+v for v in roles)+" WHERE { "+patterns+" }"
    expected={(r["hypothesis"],r["subject"],r["timepoint"]):r for r in report["scoreRows"]}
    expected_scales={"q8":"confidence_q8","p":"probability","y":"observed","brier":"brier","log":"logLikelihood",
            "miss":"missedWindowPoint","issueBio":"forecastBio","issueTx":"forecastRecorded","outcomeBio":"outcomeBio",
            "outcomeTx":"outcomeRecorded"}
    readback=[]
    for name in ("element",SLUG):
        vault=root/f"{name}.q42"
        if not vault.exists():
            n.native(root,["compile","--source",root/"element.n3","--out",vault,"--format","n3"],root/(name+".compile.log"))
        recovered=graph_query(vault,statement)
        assert len(recovered)==36,recovered[:2]
        found=set()
        for row in recovered:
            key=(lex(row["?hyp"]),lex(row["?subject"]),lex(row["?stage"]))
            assert key in expected and key not in found
            found.add(key)
            for query_key,original in expected_scales.items():
                assert isclose(float(lex(row["?"+query_key])),expected[key][original],rel_tol=0,abs_tol=5.000001e-7),row
        endpoints={}
        for key,model in report["byHypothesis"].items():
            terms={"denominator":"scoreDenominator","brier":"brierMean","logTotal":"logLikelihoodTotal","misses":"missedWindowTotal",
                   "p64":"p64Sha256","mechanism":"mechanisticGate"}
            sql="SELECT "+" ".join("?"+var for var in terms)+" WHERE { "+" ".join(
                f"{iri('hypothesis-'+key)} <{NS}{prop}> ?{var} ." for var,prop in terms.items())+" }"
            rows=graph_query(vault,sql)
            assert len(rows)==1 and float(lex(rows[0]["?denominator"]))==12
            assert isclose(float(lex(rows[0]["?brier"])),model["brierMean"],rel_tol=0,abs_tol=5.000001e-7)
            assert isclose(float(lex(rows[0]["?logTotal"])),model["logLikelihoodTotal"],rel_tol=0,abs_tol=5.000001e-7)
            assert int(lex(rows[0]["?misses"]))==model["missedWindowPoints"]
            assert lex(rows[0]["?p64"])==report["modelBank"][key]["model"]["sha256"]
            assert lex(rows[0]["?mechanism"])==("reject" if key=="inverse-response" else "pass")
            endpoints[key]=rows[0]
        rights=[]
        for uri,val in (("http://purl.org/dc/terms/rights",n.RIGHTS),("http://purl.org/dc/elements/1.1/rights",n.RIGHTS),
                        ("http://purl.org/dc/terms/creator","Timothy Charles Holborn"),
                        ("http://purl.org/dc/terms/license",n.LICENSE_IRI)):
            rights_result=graph_query(vault,f"SELECT ?v WHERE {{ <{ASSET}> <{uri}> ?v . }}")
            assert len(rights_result)==1 and lex(rights_result[0]["?v"]).strip("<>")==val,rights_result
            rights.append({"predicate":uri,"readback":rights_result[0]["?v"]})
        rejected=graph_query(vault,f"SELECT ?v WHERE {{ {iri('mechanism-inverse-response')} <{NS}carrier> ?v . }}")
        assert not rejected,rejected
        readback.append({"vault":n.pin(vault),"scoreRows":recovered,"hypothesisMetrics":endpoints,"rights":rights,
                         "rejectedMechanismAbsentFromAssertions":True})
    assert readback[0]["scoreRows"]==readback[1]["scoreRows"]
    path=root/"vault-readback.json"
    n.write_json(path,{**RIGHTS,"pass":True,"query":statement,"vaults":readback,"nativeScoreRowCount":36,"nativeRightsPass":True,"exactlyOneProjectedTuplePerHypothesisSubjectTimepoint":True,"cliDecimalFractionDigits":6,"scoreComparisonToleranceAbsolute":5.000001e-7})
    return path

def prepare(root,report):
    cohort=json.loads((root/"scoring/synthetic-cohort.json").read_bytes())
    verify=mechanism_receipt(root,fields_leaf())
    n.write_text(root/"element.n3",benchmark_graph(report,cohort,verify["inverse-response"]["encoding"]["sha256"]))
    n.write_text(root/"element.shacl.ttl",shapes())
    n.write_text(root/"element.shex",n.HEADER+f"""PREFIX a: <{NS}>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
<ForecastScore> {{ a:confidence_q8 xsd:integer ; a:observedOutcome xsd:integer ; a:brierScore xsd:decimal ; a:logLikelihood xsd:decimal }}
<BiliaryMechanism> {{ a:carrier ["bile"] ; a:mechanisticTarget [<{CAVITIES[0]}>] }}
""")
    n.write_text(root/"partonomy-rules.n3",HEAD+"{ ?x a:partOf ?y . ?y a:partOf ?z . } => { ?x a:partOf ?z . } .\n")
    n.write_text(root/"rights/authorship.n3",HEAD+f'<{ASSET}> dct:creator "Timothy Charles Holborn" ; dct:rights "{n.RIGHTS}" ; dct:license <{n.LICENSE_IRI}> .\n')
    n.write_text(root/"manifest.q42.yaml",n.HEADER+f"""schema: yaml-ld-q42/v2
assetId: "{ASSET}"
asset_id: "{ASSET}"
jobId: {JOB}
status: engineering-candidate
geometry: {SLUG}.10d
field: {SLUG}.sdfb
benchmark: scoring/benchmark-score-receipt.json
benchmarkClinicalCalibration: pending
strata:
  L0: "Signed organ tissues and cavities"
  L1: "SKL2 regional mechanisms and anatomical identities"
  L2: "Static medial surfaces and lumina"
  L3: "Molecular kinetics outside scope"
  L4: "Synthetic thresholded biological outcome markers"
  L5: "Invented cohort with measurement domains"
  L6: L6QuantumPhysics
  L6QuantumPhysics: "Outside benchmark scope"
rights:
  copyright: "{n.RIGHTS}"
  license: "{n.LICENSE}"
  licenseIri: "{n.LICENSE_IRI}"
""")
    n.write_text(root/"species.md",n.HEADER+f"""# Wellfair synthetic longitudinal calibration fixture

{SCOPE}

{OPEN}

Outcomes correspond to a single artificial short-horizon binary biliary outflow marker on the common endpoint with three subjects and four checkpoints. Synthetic calendar days are relative. Three native P64 v4 files directly carry q8 vectors; no learned inference or measurement is asserted. Retrospective arithmetic calibration includes the rejected mechanism as a labeled negative control. Passing mechanism assertions are the only mechanism claims admitted to the canonical graph.

The opportunity policy uses a fixed cutoff q8 of 166. It scores whether a signal was available within the pre-event intervention opportunity, independently of clinical benefit. Recorded outcomes enter only after each forecast and the declared biological horizon.
""")
    n.write_json(root/"source-register.json",{**RIGHTS,"priorNativePackage":n.pin(OLD/"producer-handoff.json"),
        "priorAnatomicalIdentity":prior.ASSET_IRI,"anatomicalTemplates":n.pin(OLD/"author.py"),
        "retainedGeometry":n.pin(OLD_CANON/"export"/(SLUG+".10d")),
        "modelWriterReference":n.pin(GOLDEN),"nativeP64Layout":n.pin(LAYOUT),"nativeP64ReaderReference":n.pin(READER),
        "dyad":n.pin(prior.SOURCE_DYAD),"nativeOntologyReadback":prior.confirm_identity(),"scope":OPEN})
    return compliance(root,report)

if __name__=="__main__":
    manifest=json.loads((CANON/"scoring/benchmark-score-receipt.json").read_bytes())
    print(prepare(CANON,manifest),flush=True)
