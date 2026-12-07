"""Pass marks as PROPOSED in docs/project_brief.md section 9 (decision D3, waiting on the leads).

They are frozen at G2 (tracker task P2-17), when configs/thresholds.yaml is committed and the
leads sign them off as the DPO persona. Until then every report labels them "proposed".
After G2 nobody edits them (hard rule 9).

Which recall the marks apply to (strict span recall or character recall) is not fixed in
docs/project_brief.md, so the report checks both and says so. That choice belongs to the leads with D3.
"""

from __future__ import annotations

from dataclasses import dataclass

STATUS = "proposed"


@dataclass(frozen=True)
class Mark:
    recall: float
    precision_floor: float
    also_report_recall: float | None = None


PASS_MARKS: dict[str, Mark] = {
    "checksum_ids": Mark(recall=0.99, precision_floor=0.95),
    "other_structured": Mark(recall=0.97, precision_floor=0.90),
    "dob": Mark(recall=0.95, precision_floor=0.85),
    "name": Mark(recall=0.92, precision_floor=0.85, also_report_recall=0.95),
    "address": Mark(recall=0.88, precision_floor=0.80, also_report_recall=0.90),
}

OVERALL_PRECISION_FLOOR = 0.85
"""All must-mask types, micro-averaged. On top of every per-group floor."""

HYBRID_TYPES = ("NAME", "ADDRESS")
"""C or D must beat A on these, with the bootstrap interval on the difference excluding 0."""
