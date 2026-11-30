import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from posixpath import normpath
from typing import Any
import openpyxl


MANDATORY_FAIRE_PROJECT_TERMS = [
    "project_id",
    "project_name",
    "project_contact",
    "checkls_ver",
    "assay_name",
    "assay_type",
    "target_gene",
    "pcr_primer_forward",
    "pcr_primer_reverse",
]

RECOMMENDED_FAIRE_PROJECT_TERMS = [
    "sop",
    "otu_db",
    "otu_class_appr",
    "seq_meth",
]

MANDATORY_FAIRE_SAMPLE_TERMS = [
    "samp_name",
    "eventDate",
    "decimalLatitude",
    "decimalLongitude",
    "geo_loc_name",
    "env_broad_scale",
    "env_local_scale",
    "env_medium",
    "samp_collect_device",
]

FAIRE_SOVEREIGNTY_BRIDGE_TERMS = [
    "informationWithheld",
    "dataGeneralization",
]

MANDATORY_DETECTION_COLUMNS = [
    "samp_name",
    "asv_id",
    "scientific_name",
    "read_count",
    "confidence",
    "dna_sequence",
]

_NON_VALUE_PROJECT_COLS = {
    "term_name",
    "section",
    "section_name",
    "requirement_level",
    "requirement_level_code",
    "description",
    "definition",
    "example",
    "examples",
    "notes",
}


def _is_float(val: Any) -> bool:
    try:
        float(str(val).strip())
        return True
    except (TypeError, ValueError):
        return False


def validate_faire_payload(
    *,
    project_metadata: dict[str, Any],
    samples: list[dict[str, Any]],
    detections: list[dict[str, Any]],
    indigenous_bundle: dict[str, Any] | None = None,
    tk_bc_labels: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    missing_project_mandatory = [
        term for term in MANDATORY_FAIRE_PROJECT_TERMS if not str(project_metadata.get(term, "")).strip()
    ]
    missing_project_recommended = [
        term for term in RECOMMENDED_FAIRE_PROJECT_TERMS if not str(project_metadata.get(term, "")).strip()
    ]

    sample_gaps: list[dict[str, Any]] = []
    sample_ids_seen: set[str] = set()
    for idx, row in enumerate(samples):
        sname = str(row.get("samp_name", "")).strip() or f"row_{idx + 1}"
        sample_ids_seen.add(sname)
        missing_cols = [
            col
            for col in MANDATORY_FAIRE_SAMPLE_TERMS
            if row.get(col) in (None, "") or str(row.get(col)).strip() == ""
        ]
        for coord_col in ("decimalLatitude", "decimalLongitude"):
            if coord_col not in missing_cols and not _is_float(row.get(coord_col)):
                missing_cols.append(f"{coord_col} (must be numeric)")
        if missing_cols:
            sample_gaps.append({"samp_name": sname, "missing_mandatory_terms": missing_cols})

    orphan_detections: list[str] = []
    detection_gaps: list[dict[str, Any]] = []
    for idx, det in enumerate(detections):
        sname = str(det.get("samp_name", "")).strip()
        if sname and sname not in sample_ids_seen:
            orphan_detections.append(sname)
        missing_det = [
            col
            for col in MANDATORY_DETECTION_COLUMNS
            if det.get(col) in (None, "") or str(det.get(col)).strip() == ""
        ]
        if "read_count" not in missing_det and not _is_float(det.get("read_count")):
            missing_det.append("read_count (must be integer)")
        if "confidence" not in missing_det and not _is_float(det.get("confidence")):
            missing_det.append("confidence (must be numeric)")
        if missing_det:
            detection_gaps.append({"row": idx + 1, "missing_columns": missing_det})

    sovereignty_warnings: list[str] = []
    if not indigenous_bundle or not indigenous_bundle.get("governing_authority"):
        sovereignty_warnings.append(
            "FAIRe only defines 'informationWithheld' and 'dataGeneralization'; add Indigenous Metadata Bundle 'governing_authority' and 'fpic_agreement_id' for full CARE provenance."
        )
    if not tk_bc_labels:
        sovereignty_warnings.append(
            "No Local Contexts TK/BC Labels or Notices attached yet; recommended before any Gate 3 biodiversity export."
        )

    is_valid = (
        len(missing_project_mandatory) == 0
        and len(sample_gaps) == 0
        and len(orphan_detections) == 0
        and len(detection_gaps) == 0
        and len(samples) > 0
    )

    present_faire_fields = sorted(
        set(k for k, v in project_metadata.items() if v not in (None, ""))
        | set(k for s in samples for k, v in s.items() if v not in (None, ""))
    )

    total_checks = len(MANDATORY_FAIRE_PROJECT_TERMS) + len(MANDATORY_FAIRE_SAMPLE_TERMS)
    failed_checks = len(missing_project_mandatory) + (1 if sample_gaps else 0)
    completeness_pct = round(max(0.0, (total_checks - failed_checks) / total_checks) * 100, 1)

    return {
        "valid": is_valid,
        "checklist_version": project_metadata.get("checkls_ver", "FAIRe-NOAA-v1.0.2"),
        "completeness_percent": completeness_pct,
        "sample_count": len(samples),
        "detection_count": len(detections),
        "present_faire_terms": present_faire_fields,
        "missing_project_mandatory": missing_project_mandatory,
        "missing_project_recommended": missing_project_recommended,
        "sample_mandatory_gaps": sample_gaps,
        "detection_gaps": detection_gaps,
        "orphan_detection_samples": sorted(set(orphan_detections)),
        "indigenous_governance_advisories": sovereignty_warnings,
    }


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _col_letters_to_index(cell_ref: str) -> int | None:
    m = re.match(r"^([A-Za-z]+)", cell_ref or "")
    if not m:
        return None
    idx = 0
    for ch in m.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _extract_si_text(el: ET.Element) -> str:
    parts: list[str] = []
    for child in el:
        cname = _local_tag(child.tag)
        if cname == "rPh":
            continue
        if cname == "t":
            parts.append(child.text or "")
        else:
            for sub in child.iter():
                if _local_tag(sub.tag) == "t":
                    parts.append(sub.text or "")
    return "".join(parts)


def _coerce_xml_scalar(raw: str | None) -> Any:
    if raw is None:
        return None
    s = raw.strip()
    if s == "":
        return ""
    if re.fullmatch(r"[+-]?\d+", s):
        try:
            return int(s)
        except ValueError:
            return raw
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?", s) or re.fullmatch(
        r"[+-]?\d+[eE][+-]?\d+", s
    ):
        try:
            return float(s)
        except ValueError:
            return raw
    return raw


def read_xlsx_sheets_resilient(workbook_bytes: bytes) -> dict[str, list[list[Any]]]:
    """
    Resilient pure-XML .xlsx reader that tolerates Apple Numbers, Google Sheets,
    LibreOffice, and NOAA FAIReSheets `sharedStrings.xml` quirks (such as empty
    `<si/>`, rich-text runs, or out-of-range shared string indices that crash
    `openpyxl` with `IndexError: list index out of range`).
    """
    if not workbook_bytes or not zipfile.is_zipfile(io.BytesIO(workbook_bytes)):
        raise ValueError(
            "Uploaded file is not a valid .xlsx Excel workbook. If using Apple Numbers, export via File → Export To → Excel (.xlsx)."
        )

    with zipfile.ZipFile(io.BytesIO(workbook_bytes), "r") as zf:
        namemap = {n.lower(): n for n in zf.namelist()}
        if "xl/workbook.xml" not in namemap:
            raise ValueError(
                "Uploaded archive is missing 'xl/workbook.xml' (not an Excel .xlsx file; Apple .numbers files must be exported to .xlsx first)."
            )

        shared_strings: list[str] = []
        if "xl/sharedstrings.xml" in namemap:
            sst_root = ET.fromstring(zf.read(namemap["xl/sharedstrings.xml"]))
            for child in sst_root:
                if _local_tag(child.tag) == "si":
                    shared_strings.append(_extract_si_text(child))

        rels: dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in namemap:
            rels_root = ET.fromstring(zf.read(namemap["xl/_rels/workbook.xml.rels"]))
            for rel in rels_root:
                if _local_tag(rel.tag) == "Relationship":
                    rid = rel.attrib.get("Id", "")
                    target = rel.attrib.get("Target", "")
                    if rid and target:
                        clean = target.lstrip("/")
                        if not clean.lower().startswith("xl/"):
                            clean = normpath(f"xl/{clean}")
                        else:
                            clean = normpath(clean)
                        rels[rid] = clean

        wb_root = ET.fromstring(zf.read(namemap["xl/workbook.xml"]))
        sheets_out: dict[str, list[list[Any]]] = {}
        sheet_counter = 0
        for el in wb_root.iter():
            if _local_tag(el.tag) != "sheet":
                continue
            sheet_counter += 1
            sname = el.attrib.get("name", f"Sheet{sheet_counter}")
            rid = ""
            for k, v in el.attrib.items():
                if _local_tag(k) == "id" and v in rels:
                    rid = v
                    break
            ws_path = rels.get(rid, f"xl/worksheets/sheet{sheet_counter}.xml")
            actual_ws_path = namemap.get(ws_path.lower())
            if not actual_ws_path:
                continue

            ws_root = ET.fromstring(zf.read(actual_ws_path))
            rows_parsed: list[list[Any]] = []
            for row_el in ws_root.iter():
                if _local_tag(row_el.tag) != "row":
                    continue
                row_vals: list[Any] = []
                next_col = 0
                for cell_el in row_el:
                    if _local_tag(cell_el.tag) != "c":
                        continue
                    c_ref = cell_el.attrib.get("r", "")
                    col_idx = _col_letters_to_index(c_ref)
                    if col_idx is None:
                        col_idx = next_col
                    next_col = col_idx + 1

                    ctype = cell_el.attrib.get("t", "")
                    v_text: str | None = None
                    inline_el: ET.Element | None = None
                    for sub in cell_el:
                        stag = _local_tag(sub.tag)
                        if stag == "v":
                            v_text = sub.text
                        elif stag == "is":
                            inline_el = sub

                    if ctype == "inlineStr" or (inline_el is not None and v_text is None):
                        val: Any = _extract_si_text(inline_el) if inline_el is not None else ""
                    elif ctype == "s":
                        if v_text is not None and v_text.strip().lstrip("-").isdigit():
                            s_idx = int(v_text.strip())
                            val = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else ""
                        else:
                            val = ""
                    elif ctype == "b":
                        val = True if (v_text or "").strip() == "1" else False
                    elif ctype in ("str", "e"):
                        val = v_text or ""
                    else:
                        val = _coerce_xml_scalar(v_text)

                    while len(row_vals) <= col_idx:
                        row_vals.append(None)
                    row_vals[col_idx] = val

                rows_parsed.append(row_vals)
            sheets_out[sname] = rows_parsed

    return sheets_out


def _load_workbook_sheets(workbook_bytes: bytes) -> dict[str, list[list[Any]]]:
    if not workbook_bytes or not zipfile.is_zipfile(io.BytesIO(workbook_bytes)):
        raise ValueError(
            "Uploaded file is not a valid .xlsx Excel workbook. If using Apple Numbers, export via File → Export To → Excel (.xlsx)."
        )
    try:
        wb = openpyxl.load_workbook(io.BytesIO(workbook_bytes), data_only=True)
        out: dict[str, list[list[Any]]] = {}
        for name in wb.sheetnames:
            ws = wb[name]
            out[name] = [list(r) for r in ws.iter_rows(values_only=True)]
        return out
    except Exception:
        # Fallback to pure-XML reader (handles Apple Numbers / malformed sharedStrings.xml cleanly)
        return read_xlsx_sheets_resilient(workbook_bytes)


def _norm_sheet_key(name: str) -> str:
    return re.sub(r"[\s_\-]+", "", name.strip().lower())


def parse_fairesheets_xlsx(workbook_bytes: bytes) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Parses a FAIReSheets-style Excel workbook (.xlsx) containing:
      - `projectMetadata` (term_name / value rows, matching NOAA AOML FAIReSheets vertical layout)
      - `sampleMetadata` (tabular rows, 1 row per physical sample)
      - `detections` or `taxaRaw` (tabular ASV/OTU detections linked via samp_name)
    """
    sheets = _load_workbook_sheets(workbook_bytes)
    norm_map = {_norm_sheet_key(name): name for name in sheets.keys()}

    proj_sheet_name = (
        norm_map.get("projectmetadata")
        or norm_map.get("project")
        or norm_map.get("studymetadata")
    )
    samp_sheet_name = (
        norm_map.get("samplemetadata")
        or norm_map.get("samples")
        or norm_map.get("sample")
    )
    det_sheet_name = (
        norm_map.get("detections")
        or norm_map.get("taxaraw")
        or norm_map.get("taxafinal")
        or norm_map.get("otutable")
        or norm_map.get("otufinal")
        or norm_map.get("asvtable")
    )

    if not proj_sheet_name or not samp_sheet_name:
        found = ", ".join(sheets.keys()) or "none"
        raise ValueError(
            f"FAIRe workbook must include 'projectMetadata' and 'sampleMetadata' worksheets (found sheets: {found})."
        )

    # Parse vertical term_name -> project_level/assay value in projectMetadata
    project_meta: dict[str, Any] = {}
    proj_rows = sheets[proj_sheet_name]
    if proj_rows:
        hdr_row_idx: int | None = None
        for idx, r in enumerate(proj_rows[:15]):
            norm_cells = [str(c).strip().lower() if c is not None else "" for c in r]
            if "term_name" in norm_cells:
                hdr_row_idx = idx
                break

        if hdr_row_idx is not None:
            headers = [str(c).strip() if c is not None else "" for c in proj_rows[hdr_row_idx]]
            headers_lower = [h.lower() for h in headers]
            term_idx = headers_lower.index("term_name")
            if "project_level" in headers_lower:
                val_idx = headers_lower.index("project_level")
            elif "value" in headers_lower:
                val_idx = headers_lower.index("value")
            else:
                val_idx = min(term_idx + 1, max(0, len(headers) - 1))

            candidate_val_indices = [val_idx] + [
                i
                for i, h in enumerate(headers_lower)
                if i != term_idx and i != val_idx and h not in _NON_VALUE_PROJECT_COLS
            ]

            for r in proj_rows[hdr_row_idx + 1 :]:
                if not r or len(r) <= term_idx or r[term_idx] in (None, ""):
                    continue
                term = str(r[term_idx]).strip()
                if not term:
                    continue
                chosen_val: Any = None
                for c_idx in candidate_val_indices:
                    if c_idx < len(r) and r[c_idx] not in (None, "") and str(r[c_idx]).strip() != "":
                        chosen_val = r[c_idx]
                        break
                if chosen_val is not None:
                    project_meta[term] = chosen_val
        else:
            for r in proj_rows:
                if r and len(r) >= 2 and r[0] is not None and str(r[0]).strip() != "":
                    project_meta[str(r[0]).strip()] = r[1]

    def rows_to_dicts(rows: list[list[Any]]) -> list[dict[str, Any]]:
        if len(rows) < 2:
            return []
        header_idx = 0
        for idx, r in enumerate(rows[:15]):
            lowered = {str(c).strip().lower() for c in r if c is not None}
            if lowered & {"samp_name", "sample_id", "sample_name", "asv_id", "scientific_name"}:
                header_idx = idx
                break

        raw_hdrs = [str(h).strip() if h is not None else "" for h in rows[header_idx]]
        alias_map = {
            "sample_id": "samp_name",
            "sample_name": "samp_name",
            "taxon": "scientific_name",
            "reads": "read_count",
        }
        hdrs = [alias_map.get(h, h) for h in raw_hdrs]
        out: list[dict[str, Any]] = []
        for r in rows[header_idx + 1 :]:
            if not r or all(v is None or str(v).strip() == "" for v in r):
                continue
            item: dict[str, Any] = {}
            for i in range(min(len(hdrs), len(r))):
                if hdrs[i]:
                    val = r[i]
                    item[hdrs[i]] = val.strip() if isinstance(val, str) else val
            if item:
                out.append(item)
        return out

    samples = rows_to_dicts(sheets[samp_sheet_name])
    detections = rows_to_dicts(sheets[det_sheet_name]) if det_sheet_name else []
    return project_meta, samples, detections


def parse_tsv_text(content: str) -> list[dict[str, Any]]:
    delimiter = "\t" if "\t" in content.splitlines()[0] else ","
    reader = csv.DictReader(io.StringIO(content), delimiter=delimiter)
    return [dict(row) for row in reader if any(v and str(v).strip() for v in row.values())]


def build_fairesheets_xlsx(
    *,
    project_metadata: dict[str, Any],
    samples: list[dict[str, Any]],
    detections: list[dict[str, Any]],
) -> bytes:
    wb = openpyxl.Workbook()
    ws_proj = wb.active
    assert ws_proj is not None
    ws_proj.title = "projectMetadata"
    ws_proj.append(["term_name", "project_level"])
    for k, v in project_metadata.items():
        ws_proj.append([k, v])

    ws_samp = wb.create_sheet("sampleMetadata")
    samp_headers = list(samples[0].keys()) if samples else MANDATORY_FAIRE_SAMPLE_TERMS
    ws_samp.append(samp_headers)
    for s in samples:
        ws_samp.append([s.get(h, "") for h in samp_headers])

    ws_det = wb.create_sheet("detections")
    det_headers = list(detections[0].keys()) if detections else MANDATORY_DETECTION_COLUMNS
    ws_det.append(det_headers)
    for d in detections:
        ws_det.append([d.get(h, "") for h in det_headers])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
