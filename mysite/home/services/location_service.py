"""Location hierarchy (Tamil Nadu & national) and Haversine distance filtering."""

import math
from typing import Optional


TAMIL_NADU_DISTRICTS = {
    "Chennai": (13.0827, 80.2707),
    "Coimbatore": (11.0168, 76.9558),
    "Madurai": (9.9252, 78.1198),
    "Tiruchirappalli": (10.7905, 78.7047),
    "Trichy": (10.7905, 78.7047),
    "Salem": (11.6643, 78.1460),
    "Tirunelveli": (8.7139, 77.7567),
    "Erode": (11.3410, 77.7172),
    "Vellore": (12.9165, 79.1325),
    "Thoothukudi": (8.7642, 78.1348),
    "Thanjavur": (10.7870, 79.1378),
    "Dindigul": (10.3624, 77.9695),
    "Kanchipuram": (12.8342, 79.7036),
    "Tiruppur": (11.1085, 77.3411),
    "Karur": (10.9601, 78.0766),
    "Nagercoil": (8.1833, 77.4119),
    "Kanyakumari": (8.0883, 77.5385),
    "Hosur": (12.7409, 77.8253),
    "Krishnagiri": (12.5186, 78.2137),
    "Cuddalore": (11.7480, 79.7714),
    "Nagapattinam": (10.7672, 79.8449),
    "Villupuram": (11.9401, 79.4861),
    "Sivaganga": (9.8433, 78.4809),
    "Virudhunagar": (9.5680, 77.9624),
    "Namakkal": (11.2189, 78.1674),
    "Pudukkottai": (10.3797, 78.8208),
    "Ramanathapuram": (9.3639, 78.8395),
    "Theni": (10.0104, 77.4768),
    "Dharmapuri": (12.1211, 78.1582),
    "Tiruvannamalai": (12.2253, 79.0747),
    "Chengalpattu": (12.6921, 79.9756),
    "Tiruvallur": (13.1431, 79.9089),
    "Ranipet": (12.9275, 79.3330),
    "Tirupathur": (12.4950, 78.5678),
    "Kallakurichi": (11.7384, 78.9639),
    "Tenkasi": (8.9590, 77.3152),
    "Ariyalur": (11.1401, 79.0786),
    "Perambalur": (11.2342, 78.8807),
    "Nilgiris": (11.4916, 76.7337),
    "Tiruvarur": (10.7661, 79.6344),
    "Mayiladuthurai": (11.1018, 79.6520),
}

DISTRICT_ALIASES = {
    "trichy": "Tiruchirappalli",
    "tiruchirappalli": "Tiruchirappalli",
}

DISTRICT_CHOICES = sorted(k for k in TAMIL_NADU_DISTRICTS if k != "Trichy")


def normalize_district(name: str) -> str:
    """Normalize common district aliases such as Trichy -> Tiruchirappalli."""
    clean = (name or "").strip()
    return DISTRICT_ALIASES.get(clean.lower(), clean)


def get_district_coords(district: str) -> Optional[tuple[float, float]]:
    """Return reference coordinates for a known district when explicit coords are absent."""
    clean = normalize_district(district)
    return TAMIL_NADU_DISTRICTS.get(clean) or TAMIL_NADU_DISTRICTS.get(district.strip())


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 points."""
    earth_radius_km = 6371.0
    phi1 = math.radians(float(lat1))
    phi2 = math.radians(float(lat2))
    d_phi = math.radians(float(lat2) - float(lat1))
    d_lambda = math.radians(float(lon2) - float(lon1))

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(earth_radius_km * c, 2)


def matches_location_hierarchy(area_obj, district: str = "", town: str = "", village: str = "", area: str = "", pincode: str = "") -> bool:
    """Check whether a ProviderServiceArea or ProviderProfile matches the requested location filters."""
    if pincode and getattr(area_obj, "pincode", ""):
        if area_obj.pincode.strip() != pincode.strip():
            return False
    elif pincode and not getattr(area_obj, "pincode", ""):
        return False

    if district:
        target = normalize_district(district).lower()
        cand = normalize_district(getattr(area_obj, "district", "")).lower()
        if cand != target:
            return False

    if town:
        cand_town = (getattr(area_obj, "town", "") or "").strip().lower()
        if cand_town and cand_town != town.strip().lower():
            return False
        if not cand_town and town:
            return False

    if village:
        cand_village = (getattr(area_obj, "village", "") or "").strip().lower()
        if cand_village != village.strip().lower():
            return False

    if area:
        cand_area = (getattr(area_obj, "area", "") or "").strip().lower()
        if area.strip().lower() not in cand_area:
            return False

    return True
