"""Static type contracts for the metabolite analyzer's existing dictionaries.

These definitions document runtime data only. They do not validate, transform,
or replace the dictionaries produced by the application.
"""

from typing import Literal, TypedDict


KeggStatus = Literal[
    "matched", "no_match", "ambiguous", "error", "not_requested", "not_searchable"
]
KeggMatchBasis = Literal["exact_primary_name", "exact_synonym"]
KeggStereochemistryStatus = Literal[
    "consistent", "unspecified_in_input", "conflicting", "not_applicable"
]


class KeggExternalIds(TypedDict):
    cas: list[str]
    pubchem: list[str]
    chebi: list[str]
    lipid_maps: list[str]


class KeggClassification(TypedDict):
    hierarchy: str
    brite_id: str
    path: list[str]


class KeggResult(TypedDict):
    """KEGG lookup metadata, independent of the input identification confidence."""

    status: KeggStatus
    kegg_id: str | None
    compound_name: str | None
    match_basis: KeggMatchBasis | None
    stereochemistry_status: KeggStereochemistryStatus | None
    formula: str | None
    exact_mass: str | None
    external_ids: KeggExternalIds
    classifications: list[KeggClassification]
    error: str | None


def unavailable_kegg_result(
    status: Literal["not_requested", "error"], error: str | None = None
) -> KeggResult:
    """Build a result when no KEGG identification is available."""
    return {
        "status": status,
        "kegg_id": None,
        "compound_name": None,
        "match_basis": None,
        "stereochemistry_status": None,
        "formula": None,
        "exact_mass": None,
        "external_ids": {"cas": [], "pubchem": [], "chebi": [], "lipid_maps": []},
        "classifications": [],
        "error": error,
    }


RetrievalStatus = Literal[
    "abstracts_retrieved",
    "no_results",
    "no_usable_abstracts",
    "error",
]

SummaryStatus = Literal[
    "complete",
    "no_relevant_results",
    "not_analyzed",
    "error",
]

ModelStatus = Literal["complete", "no_relevant_results"]
AnalysisName = Literal["general", "context_specific"]
WorkbookStatus = Literal[
    "complete",
    "no_search_results",
    "no_usable_abstracts",
    "no_relevant_results",
    "error",
    "",
]
CsvRetrievalStatus = RetrievalStatus | Literal["not_applicable"]
CsvSummaryStatus = SummaryStatus | Literal["not_applicable"]
ReferenceOrigin = Literal["General", "Context-specific", "Both"]


class TokenUsage(TypedDict):
    """OpenAI response token counts; unavailable values remain ``None``."""

    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None


class ArticleRecord(TypedDict):
    """Usable PubMed article record passed to an independent analysis."""

    pmid: str
    author: str
    title: str
    abstract: str


class ModelResponse(TypedDict):
    """Parsed API response returned by ``MyAI.generate_response``."""

    status: ModelStatus
    summary: str
    usage: TokenUsage
    response_id: str | None


class AnalysisResult(TypedDict):
    """Result for one general or context-specific analysis."""

    query: str
    retrieval_status: RetrievalStatus
    summary_status: SummaryStatus
    summary: str
    cited_pmids: list[str]
    search_pmids: list[str]
    pmids: list[str]
    usage: TokenUsage | None


class MetaboliteResult(TypedDict):
    """Top-level result returned for one input metabolite."""

    metabolite: str
    keyword: str
    general: AnalysisResult
    context_specific: AnalysisResult | None
    kegg: KeggResult


class ModelUsageRecord(TypedDict):
    """One successful model call recorded separately from report results."""

    model: str
    analysis: AnalysisName
    metabolite: str
    usage: TokenUsage
    response_id: str | None


class AggregatedUsage(TypedDict):
    """Run-level token and cost summary shown by the Streamlit interface."""

    model: str
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    estimated_usd: float | None
    rate_effective_date: str | None
    successful_calls: int


ExcelSummaryRow = TypedDict(
    "ExcelSummaryRow",
    {
        "Metabolite": str,
        "General Summary": str,
        "General Status": WorkbookStatus,
        "Context-specific Summary": str,
        "Context-specific Status": WorkbookStatus,
        "KEGG Identification": str,
    },
)

ReferenceRow = TypedDict(
    "ReferenceRow",
    {
        "Metabolite": str,
        "PMID": str,
        "PubMed URL": str,
        "Analysis": ReferenceOrigin,
    },
)


CsvRow = TypedDict(
    "CsvRow",
    {
        "Metabolite": str,
        "Keyword": str,
        "General Summary": str,
        "General Retrieval Status": CsvRetrievalStatus,
        "General Summary Status": CsvSummaryStatus,
        "General PMIDs": str,
        "Context-specific Summary": str,
        "Context-specific Retrieval Status": CsvRetrievalStatus,
        "Context-specific Summary Status": CsvSummaryStatus,
        "Context-specific PMIDs": str,
        "KEGG Identification": str,
    },
)
