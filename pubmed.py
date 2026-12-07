"""PubMed query construction, retrieval, and abstract parsing."""

import os
import random
import re
import time
import xml.etree.ElementTree as ElementTree
from enum import Enum, auto
from typing import List, Tuple
from urllib.parse import urlencode

import requests
from dotenv import load_dotenv
from requests import Response

from peptides import is_peptide, is_valid_abstract, normalize_peptide_notation


NCBI_BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
HEADERS = {'Content-Type': 'application/json'}
GENERAL_SEARCH_CAP = 25
CONTEXT_SEARCH_CAP = 100

load_dotenv()
NCBI_API_KEY = os.environ.get("NCBI_API_KEY")


class Method(Enum):
    SEARCH = auto()
    FETCH = auto()


def exponential_backoff_request(url: str, method: str = "GET", payload: dict = None, max_retries: int = 5) -> (
        requests.Response | None):
    """
        Makes an HTTP request with exponential backoff for handling rate limits (429) and server errors.
    """
    for attempt in range(max_retries):
        try:
            if method == "GET":
                response = requests.get(url)
            else:
                response = requests.post(url, headers=HEADERS, json=payload)

            if response.status_code != 429 and response.status_code < 500:
                response.raise_for_status()
                return response

            if response.status_code == 429:
                print(f"RATE LIMIT HIT (429) on attempt {attempt + 1}. Retrying...")
            else:
                print(f"Server Error ({response.status_code}) on attempt {attempt + 1}. Retrying...")

            delay = (2 ** attempt) + random.uniform(0, 1)
            print(f"Waiting for {delay:.2f} seconds before retry.")
            time.sleep(delay)

        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}. Retrying...")
            delay = (2 ** attempt) + random.uniform(0, 1)
            time.sleep(delay)

    raise RuntimeError(f"Failed to retrieve data after {max_retries} attempts.")


def build_pubmed_query(metabolite: str, keyword: str = "") -> str:
    """Build a PubMed query for a metabolite and optional keywords."""

    def as_title_abstract_phrase(term: str) -> str:
        phrase = term.strip().strip('"').replace('"', "")
        return f'"{phrase}"[tiab]'

    metabolite_term = as_title_abstract_phrase(metabolite)
    keywords = [
        term.strip()
        for term in re.split(r"[,;]", keyword or "")
        if term.strip()
    ]

    if not keywords:
        return metabolite_term

    keyword_terms = " OR ".join(
        as_title_abstract_phrase(term)
        for term in keywords
    )
    return f"({metabolite_term}) AND ({keyword_terms})"


def create_url(
    query_value: str,
    keyword: str = "",
    method: Method = Method.SEARCH,
    search_cap: int | None = None,
) -> str:
    """Create an ESearch or EFetch URL for PubMed."""

    if method == Method.FETCH:
        params = {
            "db": "pubmed",
            "id": query_value,
            "retmode": "xml",
            "rettype": "abstract",
        }
        endpoint = "efetch.fcgi"
    else:
        if search_cap is None:
            search_cap = (
                GENERAL_SEARCH_CAP if not (keyword or "").strip()
                else CONTEXT_SEARCH_CAP
            )
        params = {
            "db": "pubmed",
            "term": build_pubmed_query(query_value, keyword),
            "retmode": "json",
            "retmax": search_cap,
            "sort": "relevance",
        }
        endpoint = "esearch.fcgi"

    if NCBI_API_KEY:
        params["api_key"] = NCBI_API_KEY

    return f"{NCBI_BASE_URL}{endpoint}?{urlencode(params)}"


def build_abstract_records(response: Response, metabolite: str) -> dict[str, dict]:
    """Parse PubMed XML into deduplicated, usable article records."""
    root = ElementTree.fromstring(response.text)
    records = {}
    seen_pmids = set()

    for article in root.findall('.//PubmedArticle'):
        pmid_el = article.find(".//PMID")
        article_pmid = pmid_el.text if pmid_el is not None else "UnknownPMID"

        title_el = article.find(".//ArticleTitle")
        title = title_el.text if title_el is not None else "No Title"

        if article_pmid in seen_pmids:
            continue

        seen_pmids.add(article_pmid)

        author_el = article.find(".//Author/LastName")
        author = author_el.text if author_el is not None else "Unknown"

        abstract_text = ""
        abstract_elements = article.findall('.//AbstractText')
        peptide = is_peptide(metabolite)
        for element in abstract_elements:
            if element.text:
                abstract_text += element.text + " "
        if peptide:
            normalized_abstract = normalize_peptide_notation(abstract_text)
            if not is_valid_abstract(normalized_abstract, metabolite):
                continue
        if abstract_text:
            records[str(article_pmid)] = {
                "pmid": str(article_pmid),
                "author": author,
                "title": title,
                "abstract": abstract_text.strip(),
            }

    return records


def format_abstract_corpus(records: List[dict]) -> str:
    return "\n\n".join(
        f"--- ARTICLE PMID {record['pmid']} | AUTHOR: {record['author']}\n"
        f"TITLE: {record['title']}---\n{record['abstract']}"
        for record in records
    )


def build_abstract_corpus(response: Response, metabolite: str) -> str:
    """Retain the existing string corpus interface for individual XML responses."""
    return format_abstract_corpus(build_abstract_records(response, metabolite).values())


def fetch_abstracts(metabolite: str, keyword: str) -> Tuple[str, List[str]] | None:
    """Retrieve abstracts using the matching general or focused search cap."""
    esearch_url = create_url(metabolite, keyword, Method.SEARCH)
    response = exponential_backoff_request(esearch_url)
    if not response:
        return "", []

    search_data = response.json()
    pmids = search_data['esearchresult']['idlist']
    if not pmids:
        return "", []

    pmid_list_str = ",".join(pmids)
    efetch_url = create_url(pmid_list_str, keyword, Method.FETCH)
    response = exponential_backoff_request(efetch_url)
    if not response:
        return "", []

    combined_abstract_text = build_abstract_corpus(response, metabolite)
    included_pmids = re.findall(r"--- ARTICLE PMID (\d+)", combined_abstract_text)
    return combined_abstract_text.strip(), included_pmids


def search_pubmed(metabolite: str, keyword: str = "") -> tuple[str, list[str]]:
    """Search PubMed and return the exact query plus its ordered PMID list."""
    query = build_pubmed_query(metabolite, keyword)
    url = create_url(metabolite, keyword, Method.SEARCH)
    response = exponential_backoff_request(url)
    if response is None:
        raise RuntimeError("PubMed search returned no response.")
    return query, [str(pmid) for pmid in response.json()["esearchresult"]["idlist"]]


def fetch_article_records(pmids: list[str], metabolite: str) -> dict[str, dict]:
    """Fetch a deduplicated PMID list once and return usable abstract records."""
    if not pmids:
        return {}
    url = create_url(",".join(pmids), method=Method.FETCH)
    response = exponential_backoff_request(url)
    if response is None:
        raise RuntimeError("PubMed abstract retrieval returned no response.")
    return build_abstract_records(response, metabolite)
