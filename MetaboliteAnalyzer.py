import os
from typing import TYPE_CHECKING
from dotenv import load_dotenv
from MyAI import MyAI
import analysis
from models import KeggResult, unavailable_kegg_result
from pubmed import (
    NCBI_API_KEY,
    build_pubmed_query,
    fetch_article_records,
    format_abstract_corpus,
    search_pubmed,
)

if TYPE_CHECKING:
    from kegg import KeggLookup

# --- Configuration & Setup ---
RETRIEVAL_STATUSES = {"abstracts_retrieved", "no_results", "no_usable_abstracts", "error"}

load_dotenv()

model_name = os.environ.get("OPENAI_MODEL", "gpt-6-luna")


def _lookup_kegg(
    metabolite: str, enabled: bool, lookup: "KeggLookup | None"
) -> KeggResult:
    if not enabled:
        return unavailable_kegg_result("not_requested")
    if lookup is None:
        raise ValueError("KEGG lookup is enabled but no KeggLookup instance was supplied.")
    try:
        return lookup.lookup(metabolite)
    except Exception as exc:
        return unavailable_kegg_result("error", str(exc))


def _empty_analysis(query: str, retrieval_status: str, message: str) -> dict:
    if retrieval_status not in RETRIEVAL_STATUSES:
        raise ValueError(f"Unsupported retrieval status: {retrieval_status!r}")
    return {
        "query": query,
        "retrieval_status": retrieval_status,
        "summary_status": "not_analyzed",
        "summary": message,
        "cited_pmids": [],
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
    ai_client: MyAI,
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
        model_result = analysis.analyze_abstract(
            format_abstract_corpus(available), analysis_task, ai_client,
            eligible_pmids=retained_pmids,
        )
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
            "cited_pmids": model_result.get("cited_pmids", []),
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
            "cited_pmids": [],
            "search_pmids": search_pmids,
            "pmids": retained_pmids,
            "usage": None,
        }


def process_metabolite(
    metabolite: str,
    keyword: str = "",
    usage_collector: list[dict] | None = None,
    ai_client: MyAI | None = None,
    *,
    enable_kegg: bool = False,
    kegg_lookup: "KeggLookup | None" = None,
) -> dict:
    """Run independent general and optional context-specific analyses."""
    metabolite = str(metabolite)
    keyword = keyword or ""
    kegg_result = _lookup_kegg(metabolite, enable_kegg, kegg_lookup)
    if ai_client is None:
        ai_client = MyAI(model_name=model_name)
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
                "cited_pmids": [], "search_pmids": [], "pmids": [], "usage": None,
            }
        elif fetch_error and outcome["search_pmids"]:
            analyses[name] = {
                "query": outcome["query"],
                "retrieval_status": "error",
                "summary_status": "not_analyzed",
                "summary": f"PubMed abstract retrieval failed: {fetch_error}",
                "cited_pmids": [], "search_pmids": outcome["search_pmids"],
                "pmids": [], "usage": None,
            }
        else:
            analyses[name] = _analyze_search_result(
                metabolite, focus, outcome["query"], outcome["search_pmids"], records,
                usage_collector, name, ai_client,
            )
    return {
        "metabolite": metabolite,
        "keyword": keyword.strip(),
        "general": analyses["general"],
        "context_specific": analyses.get("context_specific"),
        "kegg": kegg_result,
    }

def analyze_metabolite(
    metabolite: str,
    keyword: str,
    usage_collector: list[dict] | None = None,
    ai_client: MyAI | None = None,
    *,
    enable_kegg: bool = False,
    kegg_lookup: "KeggLookup | None" = None,
) -> dict:
    if not NCBI_API_KEY:
        error = "NCBI API key not found. Check your .env file."
    elif not os.environ.get("OPENAI_API_KEY", "").strip():
        error = "OpenAI API key not found. Set OPENAI_API_KEY in your .env file."
    else:
        return process_metabolite(
            metabolite, keyword=keyword, usage_collector=usage_collector,
            ai_client=ai_client, enable_kegg=enable_kegg, kegg_lookup=kegg_lookup,
        )
    failed = {
        "query": "",
        "retrieval_status": "error",
        "summary_status": "not_analyzed",
        "summary": error,
        "cited_pmids": [],
        "search_pmids": [],
        "pmids": [],
        "usage": None,
    }
    return {
        "metabolite": str(metabolite), "keyword": (keyword or "").strip(),
        "general": dict(failed),
        "context_specific": dict(failed) if (keyword or "").strip() else None,
        "kegg": _lookup_kegg(str(metabolite), enable_kegg, kegg_lookup),
    }
