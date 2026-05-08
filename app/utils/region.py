"""
app/utils/region.py

Maps plan_id strings to regional backends.

Rules:
  - Australia plans: plan_id starts with "au_", contains "australia",
    contains "_au_", or ends with "_au".
  - Everything else → India (safe default).

Keep in sync with:
  - Router: shared/region.py  get_region_from_plan()
  - Frontend: src/api/marketplaceApi.js  getEnvironmentFromPlan()
"""


def get_region_from_plan(plan_id: str) -> str:
    """
    Returns "australia" or "india" for a given plan_id string.
    India is the safe default for any unrecognised plan.

    Current LexQuill plans and their regions:
        lexquill_lite_yearly    → india
        lexquill_lite_monthly   → india
        lexquill_pro_yearly     → india
        lexquill_pro_monthly    → india
        lexquill_elite_yearly   → india
        lexquill_elite_monthly  → india
        free_trial              → india

    To add Australian plans, prefix them with "au_" in Partner Center
    (e.g. "au_lexquill_lite_monthly") and they will route automatically.
    """
    if not plan_id:
        return "india"

    lower = plan_id.lower()

    if (
        lower.startswith("au_")
        or "australia" in lower
        or "_au_" in lower
        or lower.endswith("_au")
    ):
        return "australia"

    return "india"