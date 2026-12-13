# -*- coding: utf-8 -*-
"""gb_drawing_kit — GB/T 机械工程图出图与自动审图套件。"""

from __future__ import annotations

__version__ = "3.0.0"

from .dxf_summary import summarize_dxf
from .dxf_to_dwg import convert_dxf_to_dwg, discover_dwg_converters
from .gb_audit import (
    AUDIT_RULE_I18N,
    audit_dxf,
    audit_file,
    audit_pdf,
    format_rule_label,
    render_audit_overlay,
    render_dxf_audit_overlay,
)
from .gb_image_audit import (
    audit_extracted_annotations,
    audit_image,
    prepare_image_audit_tiles,
    render_image_audit_overlay,
    run_vlm_image_audit,
)
from .gb_drawing_kit import GBDrawingSheet
from .gb_spatial_cutting import (
    ToolAnglesSpec,
    build_oblique_cutter_body,
    export_polyhedron_step,
    verify_tool_angles,
)
from .gb_tables import build_gear_params
from .gb_templates import lookup_iso_tol, lookup_keyway, lookup_spline
from .step_read_part import (
    StepUnavailableError,
    check_step_environment,
    collect_step_summary,
    export_step_hlr_dxf,
    export_step_previews,
    load_step_shape,
    project_section_hlr,
    project_shape_hlr,
    read_step_part,
)
from .sw_read_part import (
    SolidWorksUnavailableError,
    check_environment,
    collect_part_summary,
    read_active_solidworks_part,
    read_solidworks_part,
)

__all__ = [
    "__version__",
    "AUDIT_RULE_I18N",
    "GBDrawingSheet",
    "SolidWorksUnavailableError",
    "StepUnavailableError",
    "ToolAnglesSpec",
    "audit_dxf",
    "audit_extracted_annotations",
    "audit_file",
    "audit_image",
    "audit_pdf",
    "build_gear_params",
    "build_oblique_cutter_body",
    "check_environment",
    "check_step_environment",
    "collect_part_summary",
    "collect_step_summary",
    "convert_dxf_to_dwg",
    "discover_dwg_converters",
    "export_polyhedron_step",
    "export_step_hlr_dxf",
    "export_step_previews",
    "format_rule_label",
    "load_step_shape",
    "lookup_iso_tol",
    "lookup_keyway",
    "lookup_spline",
    "prepare_image_audit_tiles",
    "project_section_hlr",
    "project_shape_hlr",
    "read_active_solidworks_part",
    "read_solidworks_part",
    "read_step_part",
    "render_audit_overlay",
    "render_dxf_audit_overlay",
    "render_image_audit_overlay",
    "run_vlm_image_audit",
    "summarize_dxf",
    "verify_tool_angles",
]
