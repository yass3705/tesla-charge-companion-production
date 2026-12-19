"""Reports from the exact selected Morocco provider payloads."""


def morocco_inventory_counts(sources):
    """Describe the exact chosen payloads, never historical constants."""
    from v9_evgo_refresh import runtime_coverage

    result = {}
    if "EVGO" in sources:
        stations = runtime_coverage(sources["EVGO"])
        result["EVGO"] = {"stations": len(stations), "evses": sum(map(len, stations.values()))}
    if "FastVolt" in sources:
        payload = sources["FastVolt"]
        rows = payload["chargers"]
        count = sum(row.get("production_candidate") is True for row in rows)
        if payload.get("truncated") is True or payload["summary"]["production_candidate_count"] != count or not count:
            raise ValueError("Invalid FastVolt source census")
        result["FastVolt"] = {"productionCandidates": count}
    if "Kilowatt inventory" in sources:
        payload = sources["Kilowatt inventory"]
        count = sum(row.get("production_candidate") is True for row in payload["stations"])
        if payload["summary"]["production_candidates"] != count or not count:
            raise ValueError("Invalid Kilowatt inventory census")
        result["Kilowatt"] = {"productionStations": count}
        if "Kilowatt overlay" in sources:
            overlay = sources["Kilowatt overlay"]
            free = {str(x) for x in overlay["freeStationIds"]}
            # This authority is separate from network inventory. New stations
            # never inherit tariff policy merely because they appear in inventory.
            resolved = len(free) + len(overlay["stationTariffs"])
            result["Kilowatt"]["tariffResolvedStations"] = resolved
    if "TotalEnergies native" in sources:
        payload = sources["TotalEnergies native"]
        rows = payload["results"]
        connectors = [point for row in rows for point in (row.get("connectors") or [])]
        counts = {
            "stations": len(rows),
            "connectors": len(connectors),
            "pricedConnectors": sum(point.get("rate") is not None and bool(point.get("tariffType"))
                                    and bool(point.get("currencyType")) for point in connectors),
            "liveStatusConnectors": sum((item.get("status_meta") or {}).get("status") == 200
                                        for row in rows for item in (row.get("live_status") or [])),
        }
        if not counts["stations"] or not counts["connectors"]:
            raise ValueError("Empty TotalEnergies inventory")
        result["TotalEnergies"] = counts
    return result
