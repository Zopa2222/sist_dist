"""
Results Service — Business Logic
Pure functions for ranking, merging, and data transformation.
No gRPC or proto dependencies — operates on plain dicts/lists.
"""


def rank_scores(scores, key="total", reverse=True):
    """
    Sort a list of score objects (proto messages or dicts) by *key*.
    Returns a sorted copy (does not mutate the original).
    """
    def _get(item, k):
        if isinstance(item, dict):
            return item.get(k, 0.0)
        return getattr(item, k, 0.0)

    return sorted(scores, key=lambda s: _get(s, key), reverse=reverse)


def merge_with_roster(score, gym_map):
    """
    Enrich a single score with gymnast info from the roster map.
    Returns (name, club, order).
    Falls back to using the RUT as name when roster data is unavailable.
    """
    info = gym_map.get(score.gymnast_rut)
    name = info.name if info else score.gymnast_rut
    club = info.club if info else ""
    order = info.order if info else 0
    return name, club, order


def build_report_rows(sorted_scores, gym_map):
    """
    Build a list of dicts suitable for export (xlsx/pdf).
    Each dict contains: position, name, club, db, da, a, e, descuento, total.
    """
    rows = []
    for pos, score in enumerate(sorted_scores, start=1):
        name, club, _ = merge_with_roster(score, gym_map)
        rows.append({
            "position": pos,
            "name": name,
            "club": club,
            "db": score.db,
            "da": score.da,
            "a": list(score.a),
            "e": list(score.e),
            "descuento": score.descuento,
            "total": score.total,
        })
    return rows
