"""Markdown, CSV, Excel, and PDF presentation for validated analysis results."""

import csv
import io
import os
import re
import tempfile
from collections.abc import Iterable

from markdown_pdf import MarkdownPdf, Section


def link_valid_pmids(text: str, cited_pmids: Iterable[str]) -> str:
    """Render already validated PMID citations as clickable PubMed links."""
    validated = {str(pmid).strip() for pmid in cited_pmids}
    citation_pattern = re.compile(
        r"\[(PMID:\s*\d+(?:\s*,\s*PMID:\s*\d+)*)](?!\s*\()",
        re.IGNORECASE,
    )

    def replace_group(match: re.Match) -> str:
        citations = re.findall(r"PMID:\s*(\d+)", match.group(1), re.IGNORECASE)
        linked_citations = []
        for pmid in citations:
            citation = f"[PMID: {pmid}]"
            if pmid in validated:
                citation = (
                    f"[PMID: {pmid}]"
                    f"(https://pubmed.ncbi.nlm.nih.gov/{pmid}/)"
                )
            linked_citations.append(citation)
        return ", ".join(linked_citations)

    return citation_pattern.sub(replace_group, text)


def overall_analysis_status(analysis: dict | None) -> str:
    """Map detailed retrieval and summary state to the compact workbook status."""
    if analysis is None:
        return ""
    retrieval_status = analysis.get("retrieval_status")
    summary_status = analysis.get("summary_status")
    if retrieval_status == "error" or summary_status == "error":
        return "error"
    if retrieval_status == "no_results":
        return "no_search_results"
    if retrieval_status == "no_usable_abstracts":
        return "no_usable_abstracts"
    if retrieval_status == "abstracts_retrieved":
        if summary_status == "complete":
            return "complete"
        if summary_status == "no_relevant_results":
            return "no_relevant_results"
    return "error"


SUMMARY_SHEET_COLUMNS = [
    "Metabolite", "General Summary", "General Status",
    "Context-specific Summary", "Context-specific Status",
    "KEGG Identification",
]


def format_kegg_identification(result: dict) -> str:
    """Format a metabolite's KEGG result consistently for every report."""
    if "kegg" not in result:
        return "Not requested"
    lookup = result["kegg"]
    if not isinstance(lookup, dict):
        return "Invalid KEGG result"
    status = lookup.get("status")
    if not isinstance(status, str):
        return "Invalid KEGG result"
    labels = {
        "not_requested": "Not requested",
        "not_searchable": "Not searchable (unsupported characters)",
        "no_match": "No exact match",
        "ambiguous": "Ambiguous match",
        "error": "Lookup error",
    }
    if status in labels:
        return labels[status]
    if status != "matched":
        return "Invalid KEGG result"
    compound_id = lookup.get("kegg_id")
    name = lookup.get("compound_name")
    stereo = lookup.get("stereochemistry_status")
    if (not isinstance(compound_id, str) or not re.fullmatch(r"C\d{5}", compound_id)
            or not isinstance(name, str) or not name.strip()
            or not isinstance(stereo, str)
            or stereo not in {"consistent", "unspecified_in_input", "not_applicable"}):
        return "Invalid KEGG result"
    qualification = " (input stereochemistry unspecified)" if stereo == "unspecified_in_input" else ""
    return f"{compound_id} — {name}{qualification}"


def get_excel_summary_rows(results: list[dict]) -> list[dict]:
    """Return the compact Summaries sheet rows for workbook and UI preview."""
    rows = []
    for result in results:
        general = result.get("general") or {}
        context = result.get("context_specific")
        rows.append({
            "Metabolite": result.get("metabolite", ""),
            "General Summary": general.get("summary", ""),
            "General Status": overall_analysis_status(general),
            "Context-specific Summary": context.get("summary", "") if context else "",
            "Context-specific Status": overall_analysis_status(context),
            "KEGG Identification": format_kegg_identification(result),
        })
    return rows


def build_markdown_report(results: list[dict]) -> str:
    """Format separate analyses and statuses as Markdown for display and PDF."""
    report = "# Metabolite Report\n"
    for result in results:
        metabolite = result.get("metabolite", "Unknown metabolite")
        report += f"\n## {metabolite}\n"
        report += f"\nKEGG Identification: {format_kegg_identification(result)}\n"
        for key, title in (("general", "General summary"),
                           ("context_specific", "Context-specific summary")):
            analysis = result.get(key)
            if analysis is None:
                continue
            linked_summary = link_valid_pmids(
                analysis.get("summary", ""), analysis.get("cited_pmids", [])
            )
            report += (
                f"\n### {title}\n\n"
                f"Retrieval status: `{analysis.get('retrieval_status', 'error')}`  \n"
                f"Summary status: `{analysis.get('summary_status', 'not_analyzed')}`\n\n"
                f"{linked_summary}\n"
            )
    return report


def get_csv_bytes(results: list[dict]) -> bytes:
    """Serialize structured metabolite results as UTF-8 CSV bytes."""
    output = io.StringIO(newline="")
    fieldnames = [
        "Metabolite", "Keyword",
        "General Summary", "General Retrieval Status", "General Summary Status", "General PMIDs",
        "Context-specific Summary", "Context-specific Retrieval Status",
        "Context-specific Summary Status", "Context-specific PMIDs",
        "KEGG Identification",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()

    for result in results:
        row = {"Metabolite": result.get("metabolite", ""),
               "Keyword": result.get("keyword", ""),
               "KEGG Identification": format_kegg_identification(result)}
        for key, prefix in (("general", "General"),
                            ("context_specific", "Context-specific")):
            analysis = result.get(key) or {}
            summary = str(analysis.get("summary", ""))
            summary = re.sub(
                r"\[PMID:\s*(\d+)\]\(https://pubmed\.ncbi\.nlm\.nih\.gov/\1/?\)",
                r"[PMID: \1]", summary, flags=re.IGNORECASE,
            )
            row[f"{prefix} Summary"] = summary
            row[f"{prefix} Retrieval Status"] = analysis.get(
                "retrieval_status", "not_applicable"
            )
            row[f"{prefix} Summary Status"] = analysis.get(
                "summary_status", "not_applicable"
            )
            row[f"{prefix} PMIDs"] = "; ".join(analysis.get("cited_pmids", []))
        writer.writerow(row)

    return output.getvalue().encode("utf-8-sig")


def get_xlsx_bytes(results: list[dict]) -> bytes:
    """Build an Excel workbook with summaries and clickable PMID references."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    workbook = Workbook()
    summaries_sheet = workbook.active
    summaries_sheet.title = "Summaries"
    summaries_sheet.append(SUMMARY_SHEET_COLUMNS)

    references_sheet = workbook.create_sheet("References")
    references_sheet.append(["Metabolite", "PMID", "PubMed URL", "Analysis"])

    for sheet in (summaries_sheet, references_sheet):
        sheet.freeze_panes = "A2"
        for cell in sheet[1]:
            cell.font = Font(bold=True)

    summary_rows = get_excel_summary_rows(results)
    for result, summary_row in zip(results, summary_rows):
        metabolite = str(result.get("metabolite", ""))
        summaries_sheet.append([summary_row[column] for column in SUMMARY_SHEET_COLUMNS])
        for column in (2, 4):
            summaries_sheet.cell(summaries_sheet.max_row, column).alignment = Alignment(
                vertical="top", wrap_text=True
            )

        references = {}
        for key, _label in (("general", "General"),
                            ("context_specific", "Context-specific")):
            analysis = result.get(key)
            for pmid in (analysis or {}).get("cited_pmids", []):
                references.setdefault(str(pmid).strip(), set())
        # The reference origin describes search provenance, not which summary
        # happened to cite the PMID.
        for pmid in references:
            for key, label in (("general", "General"),
                               ("context_specific", "Context-specific")):
                analysis = result.get(key)
                if analysis and pmid in {
                    str(value).strip() for value in analysis.get("search_pmids", [])
                }:
                    references[pmid].add(label)
                elif analysis and pmid in {
                    str(value).strip() for value in analysis.get("pmids", [])
                }:
                    references[pmid].add(label)
        for pmid, origins in references.items():
            url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
            origin = "Both" if len(origins) == 2 else next(iter(origins))
            references_sheet.append([metabolite, f"PMID: {pmid}", url, origin])
            pmid_cell = references_sheet.cell(references_sheet.max_row, 2)
            pmid_cell.hyperlink = url
            pmid_cell.style = "Hyperlink"

    for column, width in {"A": 24, "B": 90, "C": 24, "D": 90, "E": 24, "F": 52}.items():
        summaries_sheet.column_dimensions[column].width = width
    for row in summaries_sheet.iter_rows(min_row=2):
        summaries_sheet.row_dimensions[row[0].row].height = 45

    references_sheet.column_dimensions["A"].width = 24
    references_sheet.column_dimensions["B"].width = 22
    references_sheet.column_dimensions["C"].width = 42
    references_sheet.column_dimensions["D"].width = 20
    summaries_sheet.auto_filter.ref = summaries_sheet.dimensions
    references_sheet.auto_filter.ref = references_sheet.dimensions

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def write_report(report: str, file_name: str):
    with open(f"{file_name}.md", "w", encoding="utf-8") as md_file:
        md_file.write(report)
    with open(f"{file_name}.md", "r", encoding="utf-8") as md_file:
        markdown_content = md_file.read()

    pdf = MarkdownPdf()
    pdf.add_section(Section(markdown_content))
    pdf.save(f"{file_name}.pdf")


def get_pdf_bytes(report_text: str):
    """Generate PDF bytes from a Markdown report."""
    pdf = MarkdownPdf()
    pdf.add_section(Section(report_text))

    fd, temp_path = tempfile.mkstemp(suffix=".pdf")
    try:
        os.close(fd)
        pdf.save(temp_path)
        with open(temp_path, "rb") as file_handle:
            pdf_bytes = file_handle.read()
        return pdf_bytes
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
