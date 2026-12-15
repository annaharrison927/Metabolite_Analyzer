"""Scientific analysis prompts, summary validation, and citation checks."""

import re
from collections.abc import Iterable

from MyAI import MyAI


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


def build_analysis_input(combined_abstracts: str, task: str) -> str:
    """Keep the current task-plus-evidence input layout for the model."""
    return task + combined_abstracts


def is_one_sentence(summary: str) -> bool:
    """Check that a model summary has one sentence-ending mark."""
    text = re.sub(r"\[PMID:\s*\d+\]", "", summary, flags=re.IGNORECASE).strip()
    if not text:
        return False
    protected = re.sub(
        r"\b(?:e\.g|i\.e|et al|vs|Dr|Fig|No)\.", "ABBREVIATION", text,
        flags=re.IGNORECASE,
    )
    protected = re.sub(r"(?<=\d)\.(?=\d)", "<DECIMAL>", protected)
    endings = re.findall(r"[.!?]+(?=(?:[\"')\]]*)\s|(?:[\"')\]]*)$)", protected)
    return len(endings) == 1 and bool(re.search(r"[.!?][\"')\]]*$", protected))


def validate_citations(summary: str, eligible_pmids: Iterable[str]) -> list[str]:
    """Require every cited PMID to belong to this analysis's evidence corpus."""
    eligible = {str(pmid).strip() for pmid in eligible_pmids}
    cited = list(dict.fromkeys(
        re.findall(r"PMID:\s*(\d+)", summary, flags=re.IGNORECASE)
    ))
    invalid = [pmid for pmid in cited if pmid not in eligible]
    if invalid:
        raise ValueError(
            "Model cited PMID(s) outside this analysis's evidence: "
            + ", ".join(invalid)
        )
    return cited


def analyze_abstract(
    combined_abstracts: str,
    task: str,
    ai_client: MyAI,
    eligible_pmids: Iterable[str],
) -> dict:
    """Generate a summary, then enforce scientific summary and citation rules."""
    response = ai_client.generate_response(
        input_text=build_analysis_input(combined_abstracts, task),
        system_prompt=system_prompt,
    )
    status = response.get("status")
    summary = response.get("summary")
    summary = summary.strip()
    if not is_one_sentence(summary):
        raise ValueError("Model summary must be exactly one sentence")
    cited_pmids = validate_citations(summary, eligible_pmids)

    return {
        "status": status,
        "summary": summary,
        "cited_pmids": cited_pmids,
        "usage": response.get("usage"),
        "response_id": response.get("response_id"),
    }
