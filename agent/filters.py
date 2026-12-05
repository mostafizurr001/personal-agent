"""Deterministic eligibility filter. Unknown fields are never silently passed or
rejected as eligible: they are returned as `flags` so a human (or the LLM stage)
must verify them against the source page."""
from datetime import date


def hard_filter(p, profile, settings, today=None):
    today = today or date.today()
    reasons, flags = [], []
    targets = settings["targets"]

    term = p.get("term")
    if term is None:
        flags.append("term")
    elif term not in targets["terms"]:
        reasons.append("term %r not in targets" % term)

    dl = p.get("deadline")
    if dl is None:
        flags.append("deadline")
    else:
        try:
            if date.fromisoformat(dl) < today:
                reasons.append("deadline %s already passed" % dl)
        except ValueError:
            flags.append("deadline(unparseable)")

    if term and dl:
        try:
            season, yr = term.split()
            start = date(int(yr), 8, 15) if season == "Fall" else date(int(yr), 1, 15)
            if date.fromisoformat(dl) > start:
                flags.append("deadline_after_term_start(check the page)")
        except ValueError:
            pass

    gre = p.get("gre_required")
    if gre is None:
        flags.append("gre_required")
    elif gre and profile.get("constraints", {}).get("no_gre"):
        reasons.append("GRE required")

    min_gpa = p.get("min_gpa")
    ac = profile.get("academics", {})
    best, lowest = ac.get("gpa_best"), ac.get("gpa_lowest")
    if min_gpa is None:
        flags.append("min_gpa")
    elif best is not None and best < min_gpa:
        reasons.append("GPA %.2f (best degree) below minimum %.2f" % (best, min_gpa))
    elif lowest is not None and lowest < min_gpa:
        # Pages rarely say whether the minimum applies to the bachelor's or the master's.
        flags.append("min_gpa(basis unclear: one degree is below %.2f)" % min_gpa)

    country = p.get("country")
    if country is None:
        flags.append("country")
    elif country not in targets["countries"]:
        reasons.append("country %r not in targets" % country)

    return {"passed": not reasons, "reasons": reasons, "flags": flags}
