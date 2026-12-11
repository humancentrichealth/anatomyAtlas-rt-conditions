# Copyright (c) 2026 Timothy Charles Holborn
# CC BY-NC-ND 4.0 https://creativecommons.org/licenses/by-nc-nd/4.0/
"""Native P64 v4 CRC-checked synthetic forecast tensor bank and Wellfair scoring."""
from hashlib import sha256
from math import isfinite,log,log1p
from pathlib import Path
from struct import pack_into,unpack_from
from statistics import fmean
import json

import native_pipeline as n

GOLDEN=Path("C:/github/qualiaDB/vendor/etalon-model-6ace6cc/tests/support/p64_writer_golden/raw-page8.p64")
LAYOUT=GOLDEN.parents[3]/"src/p64/layout.rs"
READER=LAYOUT.with_name("reader.rs")
GOLDEN_SHA="94a939b08f341ebdfa0a11ccf6b6eccf6c8660a11587cb1cb5663129250457ec"
RIGHTS={"copyright":n.RIGHTS,"license":n.LICENSE,"licenseIri":n.LICENSE_IRI}
SUBJECTS=("SYN-01","SYN-02","SYN-03")
HYPOTHESES=("signal-responsive","steady-baseline","inverse-response")
DAYS=(0,14,28,42)
WEIGHTS=(
    ((47,189,154,94),(164,76,219,174),(56,165,95,44)),
    ((96,145,146,132),(139,125,157,148),(120,129,122,101)),
    ((193,73,63,172),(55,204,71,106),(164,108,180,193)),
)
OBSERVED=((0,1,1,0),(1,0,1,1),(0,1,0,0))
POLICY={**RIGHTS,"id":"synthetic-opportunity-v1","q8ThresholdInclusive":166,"probabilityThreshold":.65,
        "windowPredicate":"biological start inclusive <= prediction biological time < end exclusive; issue recorded at or before decision cut; issue biological and transaction time strictly before event observed time and final availability, respectively",
        "missedPoint":"one per matured positive event if qualifying recorded forecast did not alert within the opportunity window",
        "decisionRule":"A forecast alerts if issued within both clocks and q8 >= 166. As-of scoring is a separate retrospective review.",
        "score":"Brier=(q8/255-y)^2; LL=y*ln(p)+(1-y)*ln(1-p); natural log. All fixture q8 values strictly between 0 and 255."}

def crc32c(data):
    acc=0xffffffff
    for byte in data:
        acc^=byte
        for _ in range(8):
            acc=(acc>>1)^(0x82f63b78 if acc&1 else 0)
    return acc^0xffffffff

def parse_p64(blob):
    """Follow P64View::parse structure, metadata CRC32C and all primary tensor CRCs."""
    if len(blob)<64:
        raise ValueError("truncated P64 header")
    magic,version,flags,roles,table,tok,hparams,strings,crc,manifold,count,page=unpack_from("<4sHH9I",blob)
    if magic!=b"p64\0" or version!=4 or not flags&1 or page<256 or page>65536 or page&(page-1):
        raise ValueError("invalid native P64 header")
    if not 64<=hparams<=table-64 or table%64 or manifold%64:
        raise ValueError("misaligned native metadata")
    layers=unpack_from("<I",blob,hparams)[0]+1
    if not table+64*count <= strings <= manifold <= tok <= crc <= len(blob)-4*(count+1) or manifold+64*layers>tok:
        raise ValueError("native metadata outside container")
    if crc32c(blob[:crc])!=unpack_from("<I",blob,crc)[0]:
        raise ValueError("P64 metadata CRC32C mismatch")
    previous=(crc+4*(count+1)+page-1)//page*page
    last_layer=None
    tensors=[]
    for i in range(count):
        at=table+64*i
        name_rel,role,dtype,layer,rank,*dims,offset,length=unpack_from("<IHH8I",blob,at)
        name_start=strings+name_rel
        name_end=blob.find(b"\0",name_start,manifold)
        alignment=256 if flags&2 and last_layer==layer else page
        if not (1<=rank<=4 and 0<=layer<layers and name_end>=name_start and dtype==0
                and length==4*dims[0] and rank==1 and offset%alignment==0 and previous<=offset<=len(blob)-length):
            raise ValueError(f"invalid tensor {i}")
        data=blob[offset:offset+length]
        checksum=unpack_from("<I",blob,crc+4*(i+1))[0]
        if crc32c(data)!=checksum:
            raise ValueError(f"P64 tensor CRC32C mismatch at row {i}")
        tensors.append({"name":blob[name_start:name_end].decode("utf-8"),"dtype":"F32","shape":[dims[0]],
                        "dataOffset":offset,"dataBytes":length,"crc32c":f"{checksum:08x}",
                        "values":list(unpack_from(f"<{dims[0]}f",data))})
        previous=offset+length
        last_layer=layer
    return {"version":version,"flags":flags,"tensorTableOffset":table,"checksumOffset":crc,
            "tensorPageBytes":page,"nativeTensors":tensors,"fullCRC32CPass":True}

def assemble_p64(weights):
    seed_bytes=GOLDEN.read_bytes()
    assert sha256(seed_bytes).hexdigest()==GOLDEN_SHA and crc32c(b"123456789")==0xe3069283
    original=parse_p64(seed_bytes)
    assert [x["values"] for x in original["nativeTensors"]]==[[1.,-2.],[3.,-4.],[5.,-6.]]
    data=bytearray(seed_bytes)+b"\0"*8
    table=original["tensorTableOffset"]
    strings,checksum,manifold=unpack_from("<3I",data,24)
    data[strings:manifold]=b"\0"*(manifold-strings)
    name_pos=1
    for i,(subject,values,tensor) in enumerate(zip(SUBJECTS,weights,original["nativeTensors"])):
        at=table+64*i
        raw=subject.encode("utf-8")+b"\0"
        data[strings+name_pos:strings+name_pos+len(raw)]=raw
        pack_into("<I",data,at,name_pos)
        pack_into("<H",data,at+4,65534)
        pack_into("<I",data,at+16,len(values))
        pack_into("<I",data,at+36,4*len(values))
        pack_into("<Q",data,at+40,16*i)
        pack_into("<Q",data,at+48,n.q_hash(subject))
        offset=tensor["dataOffset"]
        pack_into("<4f",data,offset,*values)
        pack_into("<I",data,checksum+4*(i+1),crc32c(data[offset:offset+16]))
        name_pos+=len(raw)
    pack_into("<I",data,checksum,crc32c(data[:checksum]))
    return bytes(data)

def read_bank(scoring):
    bank={}
    for key in HYPOTHESES:
        path=scoring/f"{key}.p64"
        parsed=parse_p64(path.read_bytes())
        tensors=parsed["nativeTensors"]
        assert [t["name"] for t in tensors]==list(SUBJECTS) and all(t["shape"]==[4] for t in tensors)
        for t in tensors:
            assert all(isfinite(x) and x.is_integer() and 0<x<255 for x in t["values"])
        bank[key]={"model":n.pin(path),"formatReadback":parsed}
    if len({r["model"]["sha256"] for r in bank.values()})!=3:
        raise ValueError("non-distinct P64 trajectory files")
    return bank

def events():
    windows=[]
    revisions=[]
    for subject,labels in zip(SUBJECTS,OBSERVED):
        for i,(valid,y) in enumerate(zip(DAYS,labels)):
            episode=f"{subject}-t{i}"
            windows.append({"episode":episode,"subject":subject,"timepoint":f"t{i}","endpoint":"short-horizon-biliary-outflow-limit",
                "forecastBio":valid,"forecastRecorded":valid+1,"windowStartBio":valid-1,
                "windowEndBioExclusive":valid+4,"windowRecorded":valid,
                "decisionRecordedThrough":valid+2,"horizonBioInclusive":valid+11})
            if subject=="SYN-02" and i==1:
                revisions.append({"episode":episode,"tBio":valid+5,"tEpistemic":valid+8,"revision":1,"status":"withheld"})
                revisions.append({"episode":episode,"tBio":valid+5,"tEpistemic":valid+16,"revision":2,"status":"verified-synthetic","value":y})
            else:
                revisions.append({"episode":episode,"tBio":valid+5,"tEpistemic":valid+8,"revision":1,"status":"verified-synthetic","value":y})
    return {"windows":windows,"outcomeRevisions":revisions}

def score_as_of(bank,cohort,cut):
    """Frozen forecast/observation clocks enforce period maturity and no postdictions."""
    assert set(cut)=={"tBio","tEpistemic"}
    scores=[]
    for key,model in bank.items():
        values={t["name"]:t["values"] for t in model["formatReadback"]["nativeTensors"]}
        for window in cohort["windows"]:
            episode=window["episode"]
            q8=int(values[window["subject"]][int(window["timepoint"][1:])])
            row={"hypothesis":key,"P64Sha256":model["model"]["sha256"],"tier":"C","confidence_q8":q8,**window}
            if window["forecastBio"]>cut["tBio"] or window["forecastRecorded"]>cut["tEpistemic"]:
                scores.append({**row,"status":"prediction-unavailable"})
                continue
            if cut["tBio"]<window["horizonBioInclusive"]:
                scores.append({**row,"status":"biological-horizon-unmatured"})
                continue
            revisions=[v for v in cohort["outcomeRevisions"] if v["episode"]==episode and
                       v["tBio"]<=min(cut["tBio"],window["horizonBioInclusive"]) and
                       v["tEpistemic"]<=cut["tEpistemic"]]
            if not revisions:
                scores.append({**row,"status":"outcome-unavailable"})
                continue
            observed=max(revisions,key=lambda v:(v["tEpistemic"],v["revision"]))
            if observed["status"]!="verified-synthetic":
                scores.append({**row,"status":"outcome-withheld"})
                continue
            if observed["tBio"]<=window["forecastBio"] or observed["tEpistemic"]<=window["forecastRecorded"]:
                scores.append({**row,"status":"postdiction-denied"})
                continue
            eligible=(window["windowStartBio"]<=window["forecastBio"]<window["windowEndBioExclusive"]<=observed["tBio"]
                      and window["windowRecorded"]<=window["decisionRecordedThrough"]
                      and window["forecastRecorded"]<=window["decisionRecordedThrough"]<observed["tEpistemic"])
            p,y=q8/255,observed["value"]
            alert=eligible and q8>=POLICY["q8ThresholdInclusive"]
            scores.append({**row,"status":"scored","outcomeBio":observed["tBio"],"outcomeRecorded":observed["tEpistemic"],
                           "outcomeRevision":observed["revision"],"observed":y,"probability":p,
                           "brier":(p-y)**2,"logLikelihood":log(p) if y else log1p(-p),
                           "eligibleDecision":eligible,"alert":alert,
                           "missedWindowPoint":int(y==1 and not alert),"falseAlertPoint":int(y==0 and alert)})
    return scores

def summary(rows):
    selected=[r for r in rows if r["status"]=="scored"]
    return {"count":len(selected),"observedPositive":sum(r["observed"] for r in selected),
            "brierMean":fmean(r["brier"] for r in selected),"brierTotal":sum(r["brier"] for r in selected),
            "logLikelihoodMean":fmean(r["logLikelihood"] for r in selected),
            "logLikelihoodTotal":sum(r["logLikelihood"] for r in selected),
            "missedWindowPoints":sum(r["missedWindowPoint"] for r in selected),
            "falseAlertPoints":sum(r["falseAlertPoint"] for r in selected)}

def run_tests(bank,cohort,rows):
    assert len(rows)==36 and all(r["status"]=="scored" for r in rows)
    assert {key:len([r for r in rows if r["hypothesis"]==key]) for key in HYPOTHESES}==dict.fromkeys(HYPOTHESES,12)
    controls={}
    for label,cut in (("biological-horizon-pending",{"tBio":10,"tEpistemic":12}),
                      ("observed-but-not-recorded",{"tBio":11,"tEpistemic":7}),
                      ("by-delayed-revision-withheld",{"tBio":25,"tEpistemic":24}),
                      ("released-after-forecast-t2",{"tBio":39,"tEpistemic":31})):
        groups=score_as_of(bank,cohort,cut)
        controls[label]={"asOf":cut,"statuses":{s:sum(r["status"]==s for r in groups) for s in sorted({r["status"] for r in groups})},
                         "SYN-02-t1":next(r["status"] for r in groups if r["episode"]=="SYN-02-t1")}
    assert controls["biological-horizon-pending"]["statuses"]["biological-horizon-unmatured"]==9
    assert controls["observed-but-not-recorded"]["statuses"]["outcome-unavailable"]==9
    assert controls["by-delayed-revision-withheld"]["SYN-02-t1"]=="outcome-withheld"
    assert controls["released-after-forecast-t2"]["SYN-02-t1"]=="scored"
    p=Path(bank[HYPOTHESES[0]]["model"]["path"]).read_bytes()
    for at in (80,len(p)-1):
        changed=bytearray(p)
        changed[at]^=1
        try:
            parse_p64(changed)
        except ValueError:
            continue
        raise AssertionError("corrupted metadata or tensor was accepted")
    altered=json.loads(json.dumps(cohort))
    altered["windows"][1]["forecastRecorded"]=70
    future=score_as_of(bank,altered,{"tBio":56,"tEpistemic":72})
    assert all(r["status"]=="postdiction-denied" for r in future if r["episode"]=="SYN-01-t1")
    altered=json.loads(json.dumps(cohort))
    altered["windows"][1]["forecastRecorded"]=altered["windows"][1]["decisionRecordedThrough"]+1
    late=score_as_of(bank,altered,{"tBio":56,"tEpistemic":58})
    assert all(r["status"]=="scored" and not r["alert"] and r["missedWindowPoint"]==1
               for r in late if r["episode"]=="SYN-01-t1")
    return {"clockControls":controls,"metadataAndWeightCorruptionDenied":True,"postdictionDenied":True,
            "lateTransactionFlaggedAsMissedOpportunity":True,"allFrozenSyntheticForecastersScored":True}

def prepare(scoring):
    scoring.mkdir(parents=True,exist_ok=True)
    for name,weights in zip(HYPOTHESES,WEIGHTS):
        path=scoring/(name+".p64")
        raw=assemble_p64(weights)
        if not path.exists():
            path.open("xb").write(raw)
        assert path.read_bytes()==raw
    bank=read_bank(scoring)
    cohort={**RIGHTS,"synthetic":True,"source":"Deterministic invented cohort. No source person or identifying data.",**events()}
    cut={"tBio":56,"tEpistemic":58}
    rows=score_as_of(bank,cohort,cut)
    results={**RIGHTS,"synthetic":True,"asOf":cut,"policy":n.write_json(scoring/"window-policy.json",POLICY),
             "cohort":n.write_json(scoring/"synthetic-cohort.json",cohort),
             "modelBank":bank,"scoreRows":rows,"overall":summary(rows),
             "byHypothesis":{key:summary([r for r in rows if r["hypothesis"]==key]) for key in HYPOTHESES},
             "selfCheck":run_tests(bank,cohort,rows),"empiricalCalibration":"pending",
             "interpretation":"Three hand-set synthetic forecast tensor trajectories. No learned model or patient inference executed."}
    n.write_json(scoring/"benchmark-score-receipt.json",results)
    return results

if __name__=="__main__":
    r=prepare(n.HERE/"canonical/scoring")
    print(json.dumps(r["byHypothesis"],indent=2),flush=True)
