# PubMed Metabolite Analyzer (NCBI & OpenAI)

This Streamlit application searches PubMed through NCBI E-utilities, retrieves abstracts for metabolites, and uses the OpenAI Responses API to produce concise, evidence-based summaries. With an optional keyword, it runs separate general and context-specific searches and analyses.

The default model is `gpt-6-luna`. The model and API key are configurable through environment variables.

## Setup

Create and activate a Python virtual environment, then install the dependencies:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Create a `.env` file in the project root. Add your own keys locally; never commit this file:

```text
OPENAI_API_KEY=your_openai_api_key
NCBI_API_KEY=your_ncbi_api_key
OPENAI_MODEL=gpt-6-luna
```

`OPENAI_MODEL` is optional and defaults to `gpt-6-luna`. The application requires both API keys to run analysis. Keep `.env` excluded from version control.

## Run the app

```powershell
streamlit run ClientUI.py
```

Upload a CSV file whose first column is named `Metabolites`, enter optional search keywords, agree to the NCBI terms, and start the analysis. The general search uses the metabolite phrase alone and retrieves up to 25 results. If keywords are supplied, a second search combines the metabolite phrase with the comma- or semicolon-separated keyword alternatives and retrieves up to 100 results. These limits are independent. Search terms remain restricted to PubMed title and abstract fields.

## Results and downloads

Each generated summary is validated to contain exactly one sentence. With a keyword, results include a general summary and a context-specific summary, each with its own status and validated citations; without a keyword, only the general summary is generated. The app offers PDF, CSV, and Excel workbook downloads:

- The PDF formats validated PMID citations as clickable PubMed links.
- The CSV contains one row per metabolite with separate summary, retrieval status, summary status, and cited-PMID columns for both analyses, plus the keyword.
- The Excel `Summaries` sheet contains `Metabolite`, `General Summary`, `General Status`, `Context-specific Summary`, and `Context-specific Status`. Its compact statuses are `complete`, `no_search_results`, `no_usable_abstracts`, `no_relevant_results`, or `error`; the context-specific cells are blank when no keyword was supplied. `References` retains its existing columns and lists only cited PMIDs, with clickable PubMed links and a `General`, `Context-specific`, or `Both` origin.

Detailed retrieval status remains independent of summary status in the internal result records and Streamlit diagnostics. Retrieval values are `abstracts_retrieved`, `no_results`, `no_usable_abstracts`, and `error`; summary values are `complete`, `no_relevant_results`, `not_analyzed`, and `error`. The diagnostics expander shows each query and searched/usable PMIDs. Citations are checked against the PMIDs available to that analysis before they are linked or exported. The CSV continues to expose detailed retrieval and summary status columns for both analyses.

For peptide inputs, evidence is limited to explicit standalone three-letter peptide notation. Matches embedded in larger hyphenated peptide sequences or described as part of a larger protein are excluded. Search is not broadened to one-letter amino-acid sequences.

After analysis, the app displays input, output, and total token counts and an estimated API cost separately from the downloadable report. The estimate uses the configured model's standard, uncached input/output rates. The `gpt-6-luna` rates in the application were checked on 2026-11-16 and are stored with an effective date in `MetaboliteAnalyzer.py`; rates may change. Prompt caching, account-specific pricing, and billing adjustments can make the estimate differ from the billed amount. Unknown token usage or an unconfigured model rate is shown as unavailable.

The OpenAI request uses structured JSON output. It does not set a temperature; the model/API default applies. The request uses system instructions and schema validation for status and summary fields, followed by application validation that rejects summaries that are not exactly one sentence. The prompt asks for the main supported finding in a concise sentence rather than trying to include every finding. NCBI retrieval and its rate-limiting behavior remain separate from model summarization.

## Manual scientific evaluation checklist

Automated regression tests use mocked responses and do not contact PubMed or OpenAI. Before scientific use, follow the separate checklist in [`docs/evaluation/manual-scientific-evaluation.md`](docs/evaluation/manual-scientific-evaluation.md). It defines a fixed comparison set and separates retrieved-PMID coverage review from summary-quality review. Live API evaluation requires explicit authorization.

## Configuration and troubleshooting

- If analysis reports a missing OpenAI key, set `OPENAI_API_KEY` in `.env` and restart Streamlit.
- If NCBI search fails because its key is missing, set `NCBI_API_KEY` in `.env` and restart Streamlit. NCBI key usage is subject to NCBI's E-utilities policies.
- If you change `OPENAI_MODEL`, confirm that the model is available to your API account and supports structured outputs. Cost estimates are available only for models with a configured rate entry.
- Install dependencies in the same virtual environment used to run Streamlit with `python -m pip install -r requirements.txt`.

This project uses NCBI E-utilities. By using it, you agree to NCBI's [Disclaimer and Copyright notice](https://www.ncbi.nlm.nih.gov/About/disclaimer.html).
