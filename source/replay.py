# Copyright (c) 2026 Timothy Charles Holborn
# CC BY-NC-ND 4.0 https://creativecommons.org/licenses/by-nc-nd/4.0/
"""Independent exact-q8 / Decimal scoring audit for an exported Wellfair benchmark."""
from collections import defaultdict
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from struct import unpack_from
import json
import sys

COPYRIGHT="Copyright (c) 2026 Timothy Charles Holborn"
LICENSE="CC BY-NC-ND 4.0"
LICENSE_IRI="https://creativecommons.org/licenses/by-nc-nd/4.0/"

def admit_public_fixture(cohort):
    subjects={"SYN-01","SYN-02","SYN-03"}
    stages={"t0","t1","t2","t3"}
    fixtures={f"{person}-{time}" for person in subjects for time in stages}
    if cohort.get("synthetic") is not True:
        raise ValueError("public benchmark accepts only the authored synthetic fixture")
    if {w["episode"] for w in cohort["windows"]}!=fixtures or len(cohort["windows"])!=len(fixtures):
        raise ValueError("public benchmark accepts only the fixed synthetic episode keys")
    if any(w["subject"] not in subjects or w["timepoint"] not in stages or
           w["episode"]!=f"{w['subject']}-{w['timepoint']}" for w in cohort["windows"]):
        raise ValueError("subject and episode key do not form an admitted synthetic record")
    if any(o["episode"] not in fixtures for o in cohort["outcomeRevisions"]):
        raise ValueError("outcome is outside the admitted synthetic cohort")


def audit(scoring):
    receipt=json.loads((scoring/"benchmark-score-receipt.json").read_bytes())
    cohort=json.loads((scoring/"synthetic-cohort.json").read_bytes())
    policy=json.loads((scoring/"window-policy.json").read_bytes())
    admit_public_fixture(cohort)
    for name,key in (("synthetic-cohort.json","cohort"),("window-policy.json","policy")):
        assert sha256((scoring/name).read_bytes()).hexdigest()==receipt[key]["sha256"]
    foreign=json.loads(json.dumps(cohort))
    foreign["windows"][0]["subject"]="NON-SYNTHETIC-FIXTURE-KEY"
    for test in ({**cohort,"synthetic":False},foreign):
        try:
            admit_public_fixture(test)
        except ValueError:
            continue
        raise AssertionError("public benchmark accepted a non-synthetic cohort")
    windows={row["episode"]:row for row in cohort["windows"]}
    settled={row["episode"]:row for row in sorted(cohort["outcomeRevisions"],key=lambda r:r["revision"])
             if row["status"]=="verified-synthetic"}
    series={}
    for p64 in sorted(scoring.glob("*.p64")):
        data=p64.read_bytes()
        assert data[:6]==b"p64\x00\x04\x00"
        assert sha256(data).hexdigest()==receipt["modelBank"][p64.stem]["model"]["sha256"]
        entries_start,=unpack_from("<I",data,12)
        pool,=unpack_from("<I",data,24)
        count,=unpack_from("<I",data,36)
        assert count==3
        for index in range(count):
            entry=entries_start+64*index
            start=pool+unpack_from("<I",data,entry)[0]
            name=data[start:data.index(0,start)].decode("utf-8")
            points=unpack_from("<I",data,entry+16)[0]
            offset,count_bytes=unpack_from("<II",data,entry+32)
            assert points==4 and count_bytes==16
            series[p64.stem,name]=[int(value) for value in unpack_from("<4f",data,offset)]
    grouped=defaultdict(list)
    exact=[]
    with localcontext() as ctx:
        ctx.prec=40
        for row in receipt["scoreRows"]:
            w,o=windows[row["episode"]],settled[row["episode"]]
            q=series[row["hypothesis"],w["subject"]][int(w["timepoint"][1:])]
            y=o["value"]
            assert row["confidence_q8"]==q and row["outcomeRevision"]==o["revision"]
            assert w["forecastBio"]<o["tBio"]<=w["horizonBioInclusive"]<=receipt["asOf"]["tBio"]
            assert w["forecastRecorded"]<o["tEpistemic"]<=receipt["asOf"]["tEpistemic"]
            s=Fraction(q-255*y,255)**2
            ll=(Decimal(q if y else 255-q)/255).ln()
            on_time=w["windowStartBio"]<=w["forecastBio"]<w["windowEndBioExclusive"]<=o["tBio"]
            on_time &= w["forecastRecorded"]<=w["decisionRecordedThrough"]<o["tEpistemic"]
            on_time &= w["windowRecorded"]<=w["decisionRecordedThrough"]
            miss=int(y==1 and not (on_time and q>=policy["q8ThresholdInclusive"]))
            assert abs(float(s)-row["brier"])<1e-14 and abs(float(ll)-row["logLikelihood"])<1e-14
            assert row["missedWindowPoint"]==miss
            grouped[row["hypothesis"]].append((s,ll,miss,q,y))
            exact.append({"hypothesis":row["hypothesis"],"episode":row["episode"],
                          "brierFraction":str(s),"logLikelihoodDecimal":str(ll),"missedPoint":miss})
        aggregates={}
        for hypothesis,rows in sorted(grouped.items()):
            count=len(rows)
            total=sum(x[0] for x in rows)
            ll=sum(x[1] for x in rows)
            miss=sum(x[2] for x in rows)
            original=receipt["byHypothesis"][hypothesis]
            assert count==12 and abs(float(total)-original["brierTotal"])<1e-14
            assert abs(float(ll)-original["logLikelihoodTotal"])<1e-13 and miss==original["missedWindowPoints"]
            bins=[]
            for lower,upper in ((0,64),(64,128),(128,192),(192,256)):
                members=[(q,y) for _,_,_,q,y in rows if lower<=q<upper]
                if members:
                    bins.append({"q8RangeLowerInclusiveUpperExclusive":[lower,upper],"count":len(members),
                                 "meanForecast":sum(q for q,_ in members)/(255*len(members)),
                                 "syntheticEventRate":sum(y for _,y in members)/len(members)})
            aggregates[hypothesis]={"totalExactBrier":str(total),"meanExactBrier":str(total/count),
                "jointLogLikelihoodDecimal":str(ll),"missedWindowPoints":miss,"reliabilityBins":bins}
    return {"copyright":COPYRIGHT,"license":LICENSE,"licenseIri":LICENSE_IRI,"pass":True,
            "publicFixtureAdmission": "The fixed synthetic cohort passed. Non-synthetic labeling and foreign subject keys were denied.",
            "uniqueObservationEpisodes":len(settled),"correlatedForecastOutcomePairs":len(exact),
            "aggregateInferenceLimit":"Each episode is reused across competing forecasts. The 36 score pairs represent 12 synthetic outcomes.",
            "independentExactAndDecimalScores":exact,"byHypothesis":aggregates}

if __name__=="__main__":
    print(json.dumps(audit(Path(sys.argv[1])),indent=2),flush=True)
