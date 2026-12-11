# Copyright (c) 2026 Timothy Charles Holborn
# CC BY-NC-ND 4.0 https://creativecommons.org/licenses/by-nc-nd/4.0/
"""Regenerate the admitted Wave 68 Wellfair anatomy in the Wave 71 identity."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import importlib.util

import native_pipeline as n

ROOT=n.HERE
OLD=ROOT.parents[1]/"anatomy-wave68"/"rt-conditions-wellfair-scoring-r2"
OLD_CANON=OLD/"canonical"
OLD_EXPORT=OLD_CANON/"export"
spec=importlib.util.spec_from_file_location("prior_native_author", OLD/"author.py")
prior=importlib.util.module_from_spec(spec)
spec.loader.exec_module(prior)

OLD_ID=prior.ASSET_IRI
prior.HERE=ROOT
ASSET=OLD_ID.removesuffix(":r2")+":r3"
SLUG=ASSET.split(":")[-2]
JOB="RT-CONDITIONS"
PRODUCER="w71-p7-wellfair-longitudinal-benchmark"
NS=prior.NS
CAVITIES=tuple(ASSET+"#"+frag for frag in prior.FRAGMENTS)
WALLS=tuple(iri.replace(OLD_ID,ASSET) for iri in prior.WALLS)
KEYS=("native-field-0","native-field-1","native-field-2-refined","native-geometry")

def regenerate(key):
    folder=ROOT/"native"/key
    historic=OLD_EXPORT/"authoring"/(key+".vibe")
    text=historic.read_text(encoding="utf-8-sig")
    assert OLD_ID in text
    source=folder/"source.vibe"
    n.write_text(source,text.replace(OLD_ID,ASSET))
    bundle=folder/"native.hmc"
    if not bundle.exists():
        n.native(folder,["produce","--profile","files","--quality-profile","production16","--source",source,
                         "--out",bundle,"--export-dir",folder/"export"],folder/"produce.log")
    return folder/"export"

if __name__=="__main__":
    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(regenerate,KEYS):
            print(result,flush=True)
