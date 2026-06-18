from __future__ import annotations

from src.core.schemas import ImageTask, RegionProposal
from src.domains.base import DomainProfile


class DoorHandleDomain(DomainProfile):
    name = "door_handle"

    def mandatory_region_queries(self) -> list[str]:
        return [
            "door latch tongue",
            "beveled latch face",
            "visible text or logo",
            "directional mechanical protrusion",
        ]

    def preserve_list(self) -> list[str]:
        return [
            "handle shape",
            "rosettes",
            "thumb turn",
            "lock body",
            "face plate",
            "screws",
            "screw holes",
            "visible holes and slots",
            "metal texture and color",
            "product-photo crop and background",
        ]

    def analysis_prompt(self, task: ImageTask) -> str:
        queries = "\n".join(f"- {item}" for item in self.mandatory_region_queries())
        preserve = "\n".join(f"- {item}" for item in self.preserve_list())
        return f"""
You are analyzing a product photo of a door lock/handle mechanism after it has
already been horizontally mirrored to show the opposite side.

Find only the regions that may be physically or semantically wrong after a plain
mirror. The most important required check is the latch tongue: a simple mirror
often flips its beveled/curved face into an impossible orientation.

Return tight bounding boxes around only the pixels that need editing. Do not
select the whole face plate, whole lock body, or long vertical strip unless the
entire part is truly wrong. For text/logo, box only the visible letters. For the
latch tongue, box only the protruding latch/tongue and its bevel, not the whole
metal plate.

For the latch tongue, include a polygon field when possible. The polygon should
tightly trace the visible protruding latch/tongue silhouette and exclude the
face plate, cutouts, screw holes, and background.

Mandatory things to inspect:
{queries}

Things that should normally be preserved and should not be selected unless they
are direction-sensitive:
{preserve}

Return strict JSON only, with this shape:
{{
  "regions": [
    {{
      "id": "region_00",
      "label": "door latch tongue",
      "bbox": {{"x1": 0.0, "y1": 0.0, "x2": 1.0, "y2": 1.0}},
      "reason": "why this region needs repair",
      "confidence": 0.0,
      "source": "vlm",
      "edit_instruction": "what must be changed inside this region",
      "polygon": [{{"x": 0.0, "y": 0.0}}, {{"x": 0.0, "y": 0.0}}, {{"x": 0.0, "y": 0.0}}]
    }}
  ]
}}

Use normalized bbox coordinates in [0, 1]. If no region is visible, return
{{"regions": []}}.
Task type: {task.task_type}.
""".strip()

    def edit_prompt(self, task: ImageTask, regions: list[RegionProposal]) -> str:
        region_lines = "\n".join(
            f"- {region.label}: {region.reason} {region.edit_instruction or ''}".strip()
            for region in regions
        )
        preserve = ", ".join(self.preserve_list())
        return f"""
You are editing a product photo of a door lock/handle mechanism.

The image has already been horizontally reversed to show the mechanism from the
opposite side. Edit only the white masked area. Keep every black/unmasked pixel
unchanged.

Repair these direction-sensitive regions:
{region_lines or "- No detected regions. Preserve the image."}

For the latch tongue, make it physically correct for this new side: same size,
same gray/metal material, same lighting, same position through the face plate,
but the bevel/curved face must be oriented like a real non-mirrored door latch.

Do not change: {preserve}.
Do not invent extra parts. Keep product-photo background and crop.
""".strip()

    def validation_prompt(self, task: ImageTask) -> str:
        preserve = "\n".join(f"- {item}" for item in self.preserve_list())
        return f"""
Validate this final product image for the reverse-side door-handle task.

Return strict JSON:
{{
  "passed": true,
  "checklist": {{
    "latch_physically_correct": true,
    "not_plain_mirrored_latch": true,
    "main_geometry_preserved": true,
    "materials_preserved": true,
    "no_extra_parts": true,
    "product_photo_style": true
  }},
  "notes": "short explanation"
}}

Preserve expectations:
{preserve}
""".strip()


def get_domain(name: str) -> DomainProfile:
    if name == DoorHandleDomain.name:
        return DoorHandleDomain()
    raise ValueError(f"Unsupported domain: {name}")
