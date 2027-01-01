"""Scope and compare-and-swap content for the shared TCC public-data writer."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
from carry_fr_electroverse_exact import carry
from retain_direct_last_good import retain as retain_direct
from ev_fr_preserve_native import preserve
from stage_ev_fr_latest import retain as retain_ev_fr_latest
from retain_it_de_native_inventory import retained
from native_country_source_renewals import annotate as native_footer
from retain_uk_pcpr_latest import retain as retain_uk
from retain_kerb_status_latest import retain as retain_kerb_status
from retain_atlante_latest import retain as retain_atlante
from retain_lidl_plus_latest import retain as retain_lidl_plus
from retain_belib_latest import retain as retain_belib
from stage_electra_scoped import preserve as preserve_electra_scopes
from retain_electra_latest import retain as retain_electra_latest
from retain_electra_abroad import retain as retain_electra_abroad
from retain_ev_abroad import retain as retain_ev_abroad
from stage_open_national import retain as retain_open_national
from retain_electra_hold_requalification import retain as retain_electra_hold_requalification
from retain_electra_local_hold import retain as retain_electra_local_hold
from retain_electra_native_positive import retain as retain_electra_native_positive
from retain_fr_exact_direct_latest import retain as retain_fr_exact
from retain_e55c_native import retain as retain_e55c
from retain_bump_native import retain as retain_bump
from retain_fr_official_scope import retain as retain_official_scope
from retain_evgo_lbb_latest import retain as retain_evgo_lbb
from retain_plenitude_latest import retain as retain_plenitude
from retain_zunder_latest import retain as retain_zunder
from retain_fr_latest_direct import retain as retain_fr_latest
from retain_ionity_abroad import retain as retain_ionity_abroad
from retain_swiss_national import retain as retain_swiss_national
from retain_germany_national import retain as retain_germany_national
from retain_official_cards import retain as retain_official_cards
from retain_electra_direct_energy import retain as retain_electra_direct
from reve_source_receipt import FOOTER, row_for as reve_row, matched as reve_matched, replace_row as replace_reve_row, validate as validate_reve_footer, encode as encode_reve_footer

OFFERS = "runtime/data/v9/spain-reve-offers/"
STATIC = "runtime/data/v9/spain-static/"
DIGEST = re.compile(r"[a-f0-9]{64}")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe(name):
    p = Path(name)
    if p.is_absolute() or any(x in (".", "..") for x in name.split("/")) or name != p.as_posix():
        raise ValueError("Unsafe public data path")
    return p


def lost_offers(old, new):
    """Price lists served today that the new build does not hold any more."""
    return sorted(p for p in old if re.fullmatch(r"runtime/data/v9/[\w-]*offers[\w-]*\.json(\.gz)?", p) and p not in new)


def scoped(items, prefix):
    return {k:v for k,v in items.items() if k.startswith(prefix)}


def one_format(old, new):
    """Two Spanish lists of charging points that every engine reads alike: stage_reve_completion.py renews the served one."""
    try:
        a, b = (json.loads((root / STATIC / "manifest.json").read_bytes()) for root in (old, new))
        return a["schemaVersion"] == b["schemaVersion"] == 4 and a["country"] == b["country"] == "ES"
    except (OSError, ValueError, KeyError, TypeError):
        return False


def load_reve_footer(path, expected):
    if digest(path) != expected:
        raise ValueError("REVE source-renewals bytes differ from verified manifest")
    return json.loads(path.read_bytes())


def writer(target, source, *, delta=False):
    manifest = json.loads((source / "data-manifest.json").read_bytes())
    previous = target / "data-manifest.json"
    old = json.loads(previous.read_bytes()) if previous.exists() else None
    files = manifest["files"]
    if delta:
        if old is None or manifest["engine"] != old["engine"] or manifest["snapshotId"] != old["snapshotId"]:
            raise ValueError("Live site or snapshot changed during REVE overlay")
        marker = manifest.get("reveOverlay") or {}
        if (type(marker.get("runId")) is not int or type(marker.get("artifactId")) is not int
                or not DIGEST.fullmatch(str(marker.get("generation")))
                or int((old.get("reveOverlay") or {}).get("runId") or 0) > marker["runId"]
                or {k:v for k,v in manifest.items() if k not in {"files","reveOverlay"}} !=
                   {k:v for k,v in old.items() if k not in {"files","reveOverlay"}}):
            raise ValueError("Invalid or stale REVE delta sequence")
        basemap = old["files"]
        changed = {k:v for k,v in files.items() if basemap.get(k) != v}
        prior_marker = old.get("reveOverlay") or {}
        same = prior_marker.get("runId") == marker["runId"]
        offer_changes = {k for k in changed if k.startswith(OFFERS)}
        if same and not changed:
            raise ValueError("Invalid or stale REVE delta sequence")
        if (files.keys() != basemap.keys() or not changed or
                (FOOTER in basemap and FOOTER not in changed) or
                not all(k.startswith(OFFERS) or k == FOOTER for k in changed)
                or (offer_changes and OFFERS+"manifest.json" not in offer_changes)
                or (not offer_changes and FOOTER not in changed)):
            raise ValueError("Publication delta is not strictly Spain REVE offers/receipt")
        if same and (prior_marker != marker or offer_changes or FOOTER not in changed):
            raise ValueError("Invalid or stale REVE delta sequence")
        if FOOTER in changed:
            before = load_reve_footer(target / FOOTER, basemap[FOOTER])
            after = load_reve_footer(source / FOOTER, files[FOOTER])
            if same and reve_matched(reve_row(before),marker):
                raise ValueError("Invalid or stale REVE receipt sequence")
            validate_reve_footer(before, after, marker)
    else:
        native_keep=retained(target,old,manifest) if old else set()
        # The build holds its own copy of a kept inventory: later steps must read the one that is published.
        for p in native_keep:
            kept=source / safe(p)
            kept.parent.mkdir(parents=True, exist_ok=True)
            kept.write_bytes((target / safe(p)).read_bytes())
        if old:
            if old["engine"] != manifest["engine"]:
                carry_report = carry(source, old["files"], files, lambda p: (target / safe(p)).read_bytes())
                files.update({p: row["sha256"] for p, row in carry_report.items()})
                report = {"crossEngineExact": sorted(carry_report)} if carry_report else None
            else:
                report=preserve(target,source,old,manifest)
            if report:
                print(json.dumps({"electroverseNativeRetention":report},separators=(",",":")))
        if old:
            latest_ev=retain_ev_fr_latest(target,source,old,manifest)
            if latest_ev:
                print(json.dumps({"electroverseLatestRetention":latest_ev},separators=(",",":")))
        if old:
            direct_report = retain_direct(source, old["files"], files, lambda p: (target / safe(p)).read_bytes())
            files.update({p: row["sha256"] for p, row in direct_report.items()})
            if direct_report:
                print(json.dumps({"directLastGoodRetention": direct_report}, separators=(",",":")))
        if old and old['engine'] == manifest['engine']:
            uk_report = retain_uk(source, old['files'], files, lambda p: (target / safe(p)).read_bytes())
            files.update({p: row['sha256'] for p,row in uk_report.items()})
            if uk_report:
                print(json.dumps({'ukPcprLatestRetention':uk_report}, separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            kerb_status_report=retain_kerb_status(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in kerb_status_report.items()})
            if kerb_status_report:
                print(json.dumps({'kerbNativeStatusRetention':kerb_status_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            atlante_report=retain_atlante(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in atlante_report.items()})
            if atlante_report:
                print(json.dumps({'atlanteLatestRetention':atlante_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            lidl_report=retain_lidl_plus(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in lidl_report.items()})
            if lidl_report:
                print(json.dumps({'lidlPlusLatestRetention':lidl_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            belib_report=retain_belib(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in belib_report.items()})
            if belib_report:
                print(json.dumps({'belibLatestRetention':belib_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            exact_report=retain_fr_exact(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in exact_report.items()})
            if exact_report:
                print(json.dumps({'frExactDirectRetention':exact_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            e55c_report=retain_e55c(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in e55c_report.items()})
            if e55c_report:
                print(json.dumps({'e55cLatestRetention':e55c_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            bump_report=retain_bump(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in bump_report.items()})
            if bump_report:
                print(json.dumps({'bumpLatestRetention':bump_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            official_scope_report=retain_official_scope(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in official_scope_report.items()})
            if official_scope_report:
                print(json.dumps({'officialScopeReceiptRetention':official_scope_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            evgo_lbb_report=retain_evgo_lbb(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in evgo_lbb_report.items()})
            if evgo_lbb_report:
                print(json.dumps({'evgoLbbNativeRetention':evgo_lbb_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            plenitude_report=retain_plenitude(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in plenitude_report.items()})
            if plenitude_report:
                print(json.dumps({'plenitudeNativeRetention':plenitude_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            zunder_report=retain_zunder(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in zunder_report.items()})
            if zunder_report:
                print(json.dumps({'zunderNativeRetention':zunder_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            latest_report=retain_fr_latest(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in latest_report.items()})
            if latest_report:
                print(json.dumps({'frLatestDirectRetention':latest_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            ionity_report=retain_ionity_abroad(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in ionity_report.items()})
            if ionity_report:
                print(json.dumps({'ionityAbroadRetention':ionity_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            swiss_report=retain_swiss_national(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in swiss_report.items()})
            if swiss_report:
                print(json.dumps({'swissNationalRetention':swiss_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            germany_report=retain_germany_national(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in germany_report.items()})
            if germany_report:
                print(json.dumps({'germanyNationalRetention':germany_report},separators=(',',':')))
        if old:  # Before the price pages, which are settled on these points.
            open_national_report=retain_open_national(target,source,old,manifest)
            if open_national_report:
                print(json.dumps({'openNationalRetention':open_national_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            cards_report=retain_official_cards(source,old['files'],files,lambda p:(target / safe(p)).read_bytes(),spanish_served=bool(old.get('reveOverlay')))
            files.update({p:row['sha256'] for p,row in cards_report.items()})
            if cards_report:
                print(json.dumps({'officialTariffCardsRetention':cards_report},separators=(',',':')))
        if old:
            electra_latest_report=retain_electra_latest(target,source,old,manifest)
            if electra_latest_report:
                print(json.dumps({'electraLatestRetention':electra_latest_report},separators=(',',':')))
        if old:
            electra_abroad_report=retain_electra_abroad(target,source,old,manifest)
            if electra_abroad_report:
                print(json.dumps({'electraAbroadRetention':electra_abroad_report},separators=(',',':')))
        if old:
            ev_abroad_report=retain_ev_abroad(target,source,old,manifest)
            if ev_abroad_report:
                print(json.dumps({'electroverseAbroadRetention':ev_abroad_report},separators=(',',':')))
            electra_report=preserve_electra_scopes(target,source,old,manifest)
            if electra_report:
                print(json.dumps({'electraScopedRetention':electra_report},separators=(',',':')))
        if old and old['engine'] == manifest['engine']:
            exact_hold_report=retain_electra_hold_requalification(target,source,old,manifest)
            if exact_hold_report:
                print(json.dumps({'electraExactHoldRetention':exact_hold_report},separators=(',',':')))
            local_hold_report=retain_electra_local_hold(target,source,old,manifest)
            if local_hold_report:
                print(json.dumps({'electraLocalHoldRetention':local_hold_report},separators=(',',':')))
            native_electra_report=retain_electra_native_positive(target,source,old,manifest)
            if native_electra_report:
                print(json.dumps({'electraNativeScheduledRetention':native_electra_report},separators=(',',':')))
        if old:
            electra_direct_report=retain_electra_direct(source,old['files'],files,lambda p:(target / safe(p)).read_bytes())
            files.update({p:row['sha256'] for p,row in electra_direct_report.items()})
            if electra_direct_report:
                print(json.dumps({'electraDirectEnergyRetention':electra_direct_report},separators=(',',':')))
        native_footer(source, manifest)
        if old and old.get("reveOverlay"):
            old_files = old["files"]
            keep = scoped(old_files, OFFERS)
            if scoped(old_files, STATIC) != scoped(files, STATIC):
                if old["engine"] != manifest["engine"] and not one_format(target, source):
                    raise ValueError("Spain identity and data engine changed; qualify compatible Spain bundle")
                # A changed Spain identity export must not block other countries
                # on the same supported engine. Preserve both Spain groups as a pair.
                static = scoped(old_files, STATIC)
                if not static:
                    raise ValueError("Cannot preserve Spain without its identity bundle")
                keep.update(static)
                for p in list(scoped(files, STATIC)):
                    del files[p]
            if not keep or not all(digest(target / safe(p)) == d for p,d in keep.items()):
                raise ValueError("Cannot preserve verified REVE Spain overlay")
            for p in list(scoped(files, OFFERS)):
                del files[p]
            files.update(keep)
            manifest["reveOverlay"] = old["reveOverlay"]
            if FOOTER in old_files and FOOTER in files:
                previous_footer = load_reve_footer(target / FOOTER, old_files[FOOTER])
                incoming_footer = load_reve_footer(source / FOOTER, files[FOOTER])
                # The Spain offer group remains the active generation, so its
                # receipt must survive unrelated full-data publications as well.
                body = encode_reve_footer(replace_reve_row(incoming_footer, reve_row(previous_footer)))
                (source / FOOTER).write_bytes(body)
                files[FOOTER] = digest(source / FOOTER)
            changed = {k:v for k,v in files.items() if k not in keep and k not in native_keep}
        else:
            changed = {k:v for k,v in files.items() if k not in native_keep}
        lost = lost_offers(old['files'], files) if old else []
        if lost:
            raise ValueError(f"served price lists would disappear: {lost}")
        if old and files == old["files"] and manifest["engine"] == old["engine"]:
            return
    for name,val in changed.items():
        relative = safe(name)
        if not DIGEST.fullmatch(val) or digest(source / relative) != val:
            raise ValueError("Public data bytes differ from verified manifest")
    if old:
        for name in old["files"].keys() - files.keys():
            (target / safe(name)).unlink(missing_ok=True)
    for name in changed:
        relative = safe(name)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / relative, destination)
    previous.write_text(json.dumps(manifest,sort_keys=True,separators=(",",":"))+"\n")


if __name__ == "__main__":
    writer(Path(sys.argv[1]), Path(sys.argv[2]), delta=sys.argv[3] == "reve-only")

