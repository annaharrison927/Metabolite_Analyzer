"""Peptide notation normalization and standalone-peptide filtering."""

import re


AMINO_ACIDS = {'Ala', 'Arg', 'Asn', 'Asp', 'Cys',
               'Glu', 'Gln', 'Gly', 'His', 'Ile',
               'Leu', 'Lys', 'Met', 'Phe', 'Pro',
               'Ser', 'Thr', 'Trp', 'Tyr', 'Val'}


def is_peptide(metabolite: str) -> bool:
    return all(part in AMINO_ACIDS
               for part in metabolite.split("-"))


def normalize_peptide_notation(abstract: str) -> str:
    normalized = abstract
    normalized = normalized.replace("·", "-")
    normalized = normalized.replace("–", "-")
    normalized = normalized.replace("—", "-")
    normalized = normalized.replace("−", "-")
    return normalized


def is_valid_abstract(abstract: str, peptide: str) -> bool:
    """Accept explicit three-letter peptide names, not subsequences of longer peptides."""
    normalized = normalize_peptide_notation(abstract).casefold()
    target = normalize_peptide_notation(peptide).casefold()
    # A hyphen directly before or after the target means it is part of a larger
    # peptide notation. Do not search or match one-letter amino-acid sequences.
    target_pattern = re.compile(
        rf"(?<![a-z]){re.escape(target)}(?![a-z])", re.IGNORECASE
    )
    for match in target_pattern.finditer(normalized):
        if (match.start() > 0 and normalized[match.start() - 1] == "-") or (
            match.end() < len(normalized) and normalized[match.end()] == "-"
        ):
            continue
        # Evaluate embedding language in the sentence containing this occurrence.
        # A separate standalone mention elsewhere in the abstract should remain
        # eligible even when another sentence discusses a protein sequence.
        preceding = normalized[:match.start()]
        following = normalized[match.end():]
        sentence_start = max(
            preceding.rfind("."), preceding.rfind("!"), preceding.rfind("?")
        ) + 1
        sentence_ends = [
            position for position in (
                following.find("."), following.find("!"), following.find("?")
            )
            if position >= 0
        ]
        sentence_end = match.end() + min(sentence_ends) if sentence_ends else len(normalized)
        context = normalized[sentence_start:sentence_end]
        if re.search(
            r"(?:protein|polypeptide|larger peptide|peptide chain).{0,60}"
            r"(?:containing|includes|including|contains|comprises|comprising|sequence|residue)",
            context,
            re.IGNORECASE | re.DOTALL,
        ) or re.search(
            r"(?:containing|includes|including|contains|comprises|comprising|sequence|residue)"
            r".{0,60}(?:protein|polypeptide|larger peptide|peptide chain)",
            context,
            re.IGNORECASE | re.DOTALL,
        ):
            continue
        return True
    return False
