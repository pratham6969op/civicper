"""Nearby open duplicate detection using the haversine formula."""

import math
from .models import Incident

EARTH_RADIUS_METERS = 6371000.0
DUPLICATE_RADIUS_METERS = 50.0
SUPPORT_ESCALATION_THRESHOLD = 3


def haversine_meters(lat1, lon1, lat2, lon2):
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_METERS * c


def find_nearby_open_incidents(category, lat, lon, radius_m=DUPLICATE_RADIUS_METERS, limit=3):
    """Return up to `limit` open incidents in same category within `radius_m`.

    Intentionally excludes reporter names, phone numbers, descriptions, and photos.
    """
    if not category or lat is None or lon is None:
        return []

    candidates = Incident.query.filter(
        Incident.category == category,
        Incident.status.notin_(("Completed", "Rejected")),
        Incident.latitude.isnot(None),
        Incident.longitude.isnot(None),
    ).all()

    matches = []
    for inc in candidates:
        dist = haversine_meters(lat, lon, inc.latitude, inc.longitude)
        if dist <= radius_m:
            matches.append({
                "code": inc.code,
                "sub_issue": inc.sub_issue,
                "status": inc.status,
                "distance_m": round(dist),
                "reported_date": inc.created_at.strftime("%d %b %Y"),
                "created_at": inc.created_at.isoformat(),
            })

    matches.sort(key=lambda m: (m["distance_m"], m["created_at"]))
    return matches[:limit]
