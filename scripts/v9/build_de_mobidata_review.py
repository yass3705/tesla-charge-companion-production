"""Build an isolated exact Wirelane review candidate; no pointer write to GitHub.
Requalify only verified raw and current national proof upstream. This output is
review-only, intended for a local redirected browser and preservation checks.
"""
import argparse,json,gzip,hashlib,copy
from pathlib import Path
from de_mobidata_readonly_admission import sha,require
ALL="snapshot-inputs/DE/all.json.gz"
TILE="snapshot-inputs/DE/tiles/t_104_21.json.gz"
TILES="snapshot-inputs/DE/tiles/manifest.json"
SITE="bnetza-site:579c437054d48825f2fc"
TARGET="DEWLNEP000709"
def encode(x):return (json.dumps(x,ensure_ascii=False,separators=(",",":"),sort_keys=True)+"\n").encode()
def build(base,proof,out):
    base_manifest=(base/"data-manifest.json").read_bytes()
    require(sha(base_manifest)==proof["parentManifestSha"],"review_base_manifest")
    require(proof["publicationEligible"] is False and proof["proofStatus"]=="current_signed_national_identity_and_complete_retained_source_scope","review_proof")
    m=json.loads(base_manifest);old=m["files"].copy()
    def read(path):
        b=(base/path).read_bytes();require(sha(b)==m["files"][path],"base_file_sha "+path)
        return json.loads(gzip.decompress(b) if path.endswith(".gz") else b)
    def write(path,obj):
        b=encode(obj)
        if path.endswith(".gz"):b=gzip.compress(b,mtime=0)
        p=out/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);m["files"][path]=sha(b)
        return len(b)
    rows=read(ALL);tile=read(TILE);tiles=read(TILES)
    a=[s for s in rows["sites"] if s["id"]==SITE];t=[s for s in tile if s["id"]==SITE]
    require(len(a)==len(t)==1 and a[0]==t[0],"candidate_site_identity")
    offer=proof["reviewOnlyMobidataDirectOffers"];profiles=proof["nativeConnectorProfiles"]
    require(len(offer)==1 and offer[0]["siteId"]==SITE and offer[0]["evseId"]==TARGET and set(profiles)==set(a[0]["evseIds"]),"exact_review_scope")
    require(not a[0].get("pricing",{}).get("directCpo") and not a[0].get("pricing",{}).get("stagingPreferredTariff"),"incumbent_direct")
    require(not a[0].get("mobidataDirectOffers") or all(o["evseId"]==TARGET for o in a[0]["mobidataDirectOffers"]),"incumbent_unowned")
    # Any old offer for this reviewed exact EVSE is retained outside this function
    # if requalification fails. Only replace after native/current identity proof.
    for s in (a[0],t[0]):
        s["nativeConnectorProfiles"]={**s.get("nativeConnectorProfiles",{}),**profiles}
        s["mobidataDirectOffers"]=offer
    require(a[0]==t[0],"candidate_site_equality")
    size=write(TILE,tile);write(ALL,rows)
    match=[x for x in tiles["tiles"] if x["file"]=="t_104_21.json.gz"]
    require(len(match)==1 and match[0]["count"]==len(tile),"tile_manifest_identity")
    match[0].update({"sha256":m["files"][TILE],"bytes":size});write(TILES,tiles)
    require(set(m["files"])==set(old) and {k for k in old if old[k]!=m["files"][k]}=={ALL,TILE,TILES},"candidate_scope")
    manifest=encode(m);(out/"data-manifest.json").write_bytes(manifest)
    (out/"current.json").write_bytes(encode({"schemaVersion":1,"revision":proof["parentRevision"],"manifestSha256":sha(manifest)}))
    (out/"candidate-review.json").write_bytes(encode({"publication":False,"parentManifestSha":proof["parentManifestSha"],
        "changed":[ALL,TILE,TILES],"candidateManifestSha":sha(manifest),"siteId":SITE,"exactEvse":TARGET}))
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("base","proof","out"):p.add_argument(name,type=Path)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    build(a.base,json.loads(a.proof.read_bytes()),a.out)
