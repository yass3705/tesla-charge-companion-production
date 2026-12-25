"""The Belgian national pages, cut by zone: the same locations, so that the application only reads the pages around the driver."""
import gzip
import json

MOST = 350


def split(rows):
    """Halves along the longer side until a page is small enough: every page is a rectangle of the country."""
    if len(rows) <= MOST:
        return [rows]
    lat, lon = (lambda r: r["latitude"]), (lambda r: r["longitude"])
    side = lat if max(map(lat, rows)) - min(map(lat, rows)) > .64 * (max(map(lon, rows)) - min(map(lon, rows))) else lon
    rows = sorted(rows, key=lambda r: (side(r), str(r["id"])))
    return split(rows[:len(rows) // 2]) + split(rows[len(rows) // 2:])


def by_zone(manifest_path, source, target):
    manifest = json.loads(manifest_path.read_bytes())
    rows, first = [], None
    for page in manifest["pages"]:
        document = json.loads(gzip.decompress((source / page["canonicalPath"].rsplit("/", 1)[1]).read_bytes()))
        first = first or {k: v for k, v in document.items() if k not in ("locations", "locationCount")}
        rows += document["locations"]
    if len(rows) != manifest["totals"]["locations"]:
        raise SystemExit("Belgian pages differ from their manifest")
    placed = [r for r in rows if type(r.get("latitude")) in (int, float) and type(r.get("longitude")) in (int, float)]
    lost = [r for r in rows if r not in placed] if len(placed) < len(rows) else []
    pages = []
    (target / "pages").mkdir(parents=True, exist_ok=True)
    for index, zone in enumerate(split(placed) + ([lost] if lost else [])):
        name = f"nap-belgium-{index * 1000:06d}.json.gz"
        content = {**first, "locationCount": len(zone), "locations": zone}
        (target / "pages" / name).write_bytes(gzip.compress(json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode(), 9, mtime=0))
        bounds = {} if zone is lost else {f"{edge}{axis}": pick(r[field] for r in zone) for axis, field in (("Lat", "latitude"), ("Lon", "longitude")) for edge, pick in (("min", min), ("max", max))}
        pages.append({"pageIndex": index, "locationCount": len(zone), "canonicalPath": f"data/belgium/pages/{name}", **bounds})
    manifest.update(pages=pages, pageCount=len(pages), pageSize=MOST, order="zone")
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
