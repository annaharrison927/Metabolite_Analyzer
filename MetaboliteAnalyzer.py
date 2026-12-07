import os
import tempfile
import re
import csv
import io
from collections.abc import Iterable
from dotenv import load_dotenv
from markdown_pdf import MarkdownPdf, Section
from MyAI import MyAI
from peptides import is_peptide, normalize_peptide_notation, is_valid_abstract
from pubmed import (
    CONTEXT_SEARCH_CAP,
    GENERAL_SEARCH_CAP,
    HEADERS,
    NCBI_API_KEY,
    NCBI_BASE_URL,
    Method,
    build_abstract_corpus,
    build_abstract_records,
    build_pubmed_query,
    create_url,
    exponential_backoff_request,
    fetch_abstracts,
    fetch_article_records,
    format_abstract_corpus,
    search_pubmed,
)
import usage
from usage import MODEL_PRICING, estimate_model_cost

# --- Configuration & Setup ---
RETRIEVAL_STATUSES = {"abstracts_retrieved", "no_results", "no_usable_abstracts", "error"}
SUMMARY_STATUSES = {"complete", "no_relevant_results", "not_analyzed", "error"}

load_dotenv()

model_name = os.environ.get("OPENAI_MODEL", "gpt-6-luna")

system_prompt = (
    "You are a biomedical literature assistant specializing in metabolite research. "
    "Synthesize the provided PubMed abstracts into a concise, objective summary of the "
    "biological function of each metabolite. Treat the abstracts as the evidence base; "
    "do not present a reported association as proof of causation or a finding in one species "
    "as established in all species.\n\n"
    "Return the fields required by the response schema. The summary must be exactly one "
    "concise grammatical sentence, with exactly one sentence-ending punctuation mark, "
    "no heading, and no other commentary. Prioritize the main supported finding; do not "
    "make the sentence excessively long by trying to include every finding in the corpus.\n\n"
    "Use status complete when the abstracts support a metabolite function relevant to the "
    "search focus (or a clear biological function when no focus is provided). Use status "
    "no_relevant_results when abstracts were retrieved but do not support a relevant function.\n"
    "Include one to three plain-text PMID citations only when they directly support a "
    "function stated in the summary, using this format: [PMID: 1234567].\n\n"
    "- Cite only abstracts that directly support a relevant function. Do not cite abstracts "
    "merely because they were provided, and never list PMIDs without an associated claim.\n"
    "- If multiple abstracts support a relevant function, use a separate citation for each source "
    "(e.g., [PMID: 27090191], [PMID: 2382591]).\n"
    "- If status is no_relevant_results, say briefly in the summary that the abstracts do not "
    "support a function relevant to the search focus and include no citations.\n"
    "### EVIDENCE AND STYLE RULES ###\n"
    "- Synthesize the main relevant themes across the abstracts rather than listing "
    "individual findings or abstracts.\n"
    "- If a search focus or keywords are provided, prioritize relevant findings only "
    "when supported by the abstracts. If they do not address the focus, state this "
    "concisely; do not infer the requested property from the search terms alone.\n"
    "- Never invent or guess a PMID or other detail.\n"
    "- If findings are mixed or context-dependent, convey the key qualification briefly "
    "within the sentence.\n"
    "- If the abstracts do not support a clear biological role or finding, say so in one "
    "sentence rather than inventing a conclusion.\n"
    "- Do not infer that a metabolite has no effect merely because the provided abstracts "
    "do not report one.\n"
    "- Be concise and factual. Omit introductory or closing commentary."
)

my_ai = MyAI(model_name=model_name,system_prompt=system_prompt)

def is_one_sentence(summary: str) -> bool:
    """Check that a model summary has one sentence-ending mark."""
    text = re.sub(r"\[PMID:\s*\d+\]", "", summary, flags=re.IGNORECASE).strip()
    if not text:
        return False
    # Common abbreviations and decimal points do not end sentences.
    protected = re.sub(
        r"\b(?:e\.g|i\.e|et al|vs|Dr|Fig|No)\.", "ABBREVIATION", text,
        flags=re.IGNORECASE,
    )
    protected = re.sub(r"(?<=\d)\.(?=\d)", "<DECIMAL>", protected)
    endings = re.findall(r"[.!?]+(?=(?:[\"')\]]*)\s|(?:[\"')\]]*)$)", protected)
    return len(endings) == 1 and bool(re.search(r"[.!?][\"')\]]*$", protected))

def analyze_abstract(combined_abstracts: str, task: str) -> dict:
    input_text = task + combined_abstracts
    response = my_ai.generate_response(input_text=input_text)
    if not isinstance(response, dict):
        raise ValueError("Model response must be a JSON object")
    status = response.get("status")
    summary = response.get("summary")
    allowed_statuses = {"complete", "no_relevant_results"}
    if status not in allowed_statuses:
        raise ValueError(f"Model returned an unsupported status: {status!r}")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("Model response did not include a summary")
    if not is_one_sentence(summary.strip()):
        raise ValueError("Model summary must be exactly one sentence")

    usage = response.get("usage")
    if not isinstance(usage, dict):
        usage = {"input_tokens": None, "output_tokens": None, "total_tokens": None}
    normalized_usage = {
        key: usage.get(key) if isinstance(usage.get(key), int) and usage.get(key) >= 0 else None
        for key in ("input_tokens", "output_tokens", "total_tokens")
    }
    if (normalized_usage["total_tokens"] is None
            and normalized_usage["input_tokens"] is not None
            and normalized_usage["output_tokens"] is not None):
        normalized_usage["total_tokens"] = (
            normalized_usage["input_tokens"] + normalized_usage["output_tokens"]
        )

    return {
        "status": status,
        "summary": summary.strip(),
        "usage": normalized_usage,
        "response_id": response.get("response_id"),
    }

def link_valid_pmids(text: str, pmids: Iterable[str]) -> str:
    """Link plain PMID citations when their IDs are in the supplied PMID list."""

    valid_pmids = {str(pmid).strip() for pmid in pmids}
    citation_pattern = re.compile(
        r"\[(PMID:\s*\d+(?:\s*,\s*PMID:\s*\d+)*)](?!\s*\()",
        re.IGNORECASE,
    )

    def replace_group(match: re.Match) -> str:
        citations = re.findall(r"PMID:\s*(\d+)", match.group(1), re.IGNORECASE)
        linked_citations = []

        for pmid in citations:
            citation = f"[PMID: {pmid}]"
            if pmid in valid_pmids:
                citation = (
                    f"[PMID: {pmid}]"
                    f"(https://pubmed.ncbi.nlm.nih.gov/{pmid}/)"
                )
            linked_citations.append(citation)

        return ", ".join(linked_citations)

    return citation_pattern.sub(replace_group, text)


def _cited_pmids(analysis: dict | None) -> list[str]:
    if not analysis:
        return []
    allowed = {str(pmid).strip() for pmid in analysis.get("pmids", [])}
    return list(dict.fromkeys(
        pmid for pmid in re.findall(
            r"PMID:\s*(\d+)", analysis.get("summary", ""), re.IGNORECASE
        ) if pmid in allowed
    ))


def overall_analysis_status(analysis: dict | None) -> str:
    """Map detailed retrieval/summary state to the compact workbook status."""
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
]


def get_excel_summary_rows(results: list[dict]) -> list[dict]:
    """Return the compact Summaries sheet rows for both workbook and UI preview."""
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
        })
    return rows

def _empty_analysis(query: str, retrieval_status: str, message: str) -> dict:
    if retrieval_status not in RETRIEVAL_STATUSES:
        raise ValueError(f"Unsupported retrieval status: {retrieval_status!r}")
    return {
        "query": query,
        "retrieval_status": retrieval_status,
        "summary_status": "not_analyzed",
        "summary": message,
        "search_pmids": [],
        "pmids": [],
        "usage": None,
    }


def _analyze_search_result(
    metabolite: str,
    keyword: str,
    query: str,
    search_pmids: list[str],
    records: dict[str, dict],
    usage_collector: list[dict] | None,
    analysis_name: str,
) -> dict:
    if not search_pmids:
        result = _empty_analysis(query, "no_results", "PubMed returned no results for this analysis.")
        result["search_pmids"] = []
        return result
    available = [records[pmid] for pmid in search_pmids if pmid in records]
    retained_pmids = [record["pmid"] for record in available]
    if not available:
        result = _empty_analysis(
            query, "no_usable_abstracts",
            "PubMed returned papers, but no usable abstracts were available for this analysis.",
        )
        result["search_pmids"] = search_pmids
        return result

    analysis_focus = keyword if analysis_name == "context_specific" else ""
    analysis_task = (
        f"Summarize the biological roles or findings supported by the provided PubMed "
        f"abstracts for the metabolite {metabolite}."
        + (f" Focus only on findings relevant to this search topic: {analysis_focus}; "
           "do not transfer findings from unrelated organisms or experimental systems."
           if analysis_focus else
           " Include broader findings across organisms and experimental systems, clearly "
           "distinguishing their contexts.")
        + " Follow the evidence and style rules in your system instructions. "
          "Use only the provided abstracts as evidence."
    )
    try:
        model_result = analyze_abstract(format_abstract_corpus(available), analysis_task)
        if usage_collector is not None:
            usage_collector.append({
                "model": model_name,
                "analysis": analysis_name,
                "metabolite": str(metabolite),
                "usage": model_result["usage"],
                "response_id": model_result.get("response_id"),
            })
        return {
            "query": query,
            "retrieval_status": "abstracts_retrieved",
            "summary_status": model_result["status"],
            "summary": model_result["summary"],
            "search_pmids": search_pmids,
            "pmids": retained_pmids,
            "usage": model_result["usage"],
        }
    except Exception as exc:
        return {
            "query": query,
            "retrieval_status": "abstracts_retrieved",
            "summary_status": "error",
            "summary": f"Summary generation failed: {exc}",
            "search_pmids": search_pmids,
            "pmids": retained_pmids,
            "usage": None,
        }


def process_metabolite(
    metabolite: str,
    keyword: str = "",
    usage_collector: list[dict] | None = None,
) -> dict:
    """Run independent general and optional context-specific analyses."""
    metabolite = str(metabolite)
    keyword = keyword or ""
    include_context = bool(keyword.strip())
    searches = {"general": ""}
    if include_context:
        searches["context_specific"] = keyword

    outcomes = {}
    for name, focus in searches.items():
        try:
            query, pmids = search_pubmed(metabolite, focus)
            outcomes[name] = {"query": query, "search_pmids": pmids, "error": None}
        except Exception as exc:
            outcomes[name] = {
                "query": build_pubmed_query(metabolite, focus),
                "search_pmids": [],
                "error": str(exc),
            }

    union_pmids = list(dict.fromkeys(
        pmid for outcome in outcomes.values() for pmid in outcome["search_pmids"]
    ))
    records = {}
    fetch_error = None
    if union_pmids:
        try:
            records = fetch_article_records(union_pmids, metabolite)
        except Exception as exc:
            fetch_error = str(exc)

    analyses = {}
    for name, focus in searches.items():
        outcome = outcomes[name]
        if outcome["error"]:
            analyses[name] = {
                "query": outcome["query"],
                "retrieval_status": "error",
                "summary_status": "not_analyzed",
                "summary": f"PubMed search failed: {outcome['error']}",
                "search_pmids": [], "pmids": [], "usage": None,
            }
        elif fetch_error and outcome["search_pmids"]:
            analyses[name] = {
                "query": outcome["query"],
                "retrieval_status": "error",
                "summary_status": "not_analyzed",
                "summary": f"PubMed abstract retrieval failed: {fetch_error}",
                "search_pmids": outcome["search_pmids"], "pmids": [], "usage": None,
            }
        else:
            analyses[name] = _analyze_search_result(
                metabolite, focus, outcome["query"], outcome["search_pmids"], records,
                usage_collector, name,
            )
    return {
        "metabolite": metabolite,
        "keyword": keyword.strip(),
        "general": analyses["general"],
        "context_specific": analyses.get("context_specific"),
    }

def build_markdown_report(results: list[dict]) -> str:
    """Format separate analyses and statuses as Markdown for display and PDF."""
    report = "# Metabolite Report\n"
    for result in results:
        metabolite = result.get("metabolite", "Unknown metabolite")
        report += f"\n## {metabolite}\n"
        for key, title in (("general", "General summary"),
                           ("context_specific", "Context-specific summary")):
            analysis = result.get(key)
            if analysis is None:
                continue
            linked_summary = link_valid_pmids(
                analysis.get("summary", ""), analysis.get("pmids", [])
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
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()

    for result in results:
        row = {"Metabolite": result.get("metabolite", ""),
               "Keyword": result.get("keyword", "")}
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
            row[f"{prefix} PMIDs"] = "; ".join(_cited_pmids(analysis))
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
        for key, label in (("general", "General"),
                           ("context_specific", "Context-specific")):
            analysis = result.get(key)
            for pmid in _cited_pmids(analysis):
                references.setdefault(pmid, set())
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

    for column, width in {"A": 24, "B": 90, "C": 24, "D": 90, "E": 24}.items():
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
    """Generates a PDF from markdown and returns the raw bytes."""
    pdf = MarkdownPdf()
    pdf.add_section(Section(report_text))

    # Permission fix: Use a manual path to ensure file is closed
    fd, temp_path = tempfile.mkstemp(suffix=".pdf")
    try:
        os.close(fd)  # Close the file descriptor immediately
        pdf.save(temp_path)  # Let the library write to the closed path

        with open(temp_path, "rb") as f:
            pdf_bytes = f.read()

        return pdf_bytes
    finally:
        # Now it is safe to remove because no process is holding the file
        if os.path.exists(temp_path):
            os.remove(temp_path)

def analyze_metabolite(
    metabolite: str,
    keyword: str,
    usage_collector: list[dict] | None = None,
) -> dict:
    if not NCBI_API_KEY:
        error = "NCBI API key not found. Check your .env file."
    elif not os.environ.get("OPENAI_API_KEY", "").strip():
        error = "OpenAI API key not found. Set OPENAI_API_KEY in your .env file."
    else:
        return process_metabolite(
            metabolite, keyword=keyword, usage_collector=usage_collector
        )
    failed = {
        "query": "",
        "retrieval_status": "error",
        "summary_status": "not_analyzed",
        "summary": error,
        "search_pmids": [],
        "pmids": [],
        "usage": None,
    }
    return {
        "metabolite": str(metabolite), "keyword": (keyword or "").strip(),
        "general": dict(failed),
        "context_specific": dict(failed) if (keyword or "").strip() else None,
    }


def aggregate_model_usage(usage_records: list[dict]) -> dict:
    """Compatibility wrapper for the usage module's run-level aggregation."""
    return usage.aggregate_model_usage(usage_records, default_model=model_name)


def main(metabolite: str, keyword: str):
    return analyze_metabolite(metabolite, keyword)

if __name__ == "__main__":
    pass
