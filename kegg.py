"""Standalone KEGG compound lookup and flat-file parsing.

Name matches identify KEGG candidates. They do not establish experimental
identification confidence or resolve unspecified stereochemistry.
"""

from copy import deepcopy
from http.client import HTTPException
import re
from threading import Lock
import time
from urllib.parse import quote
from urllib.request import urlopen

from models import KeggClassification, KeggResult, KeggStatus, KeggStereochemistryStatus


BASE_URL = "https://rest.kegg.jp"
COMPOUND_ID = re.compile(r"C\d{5}")
# These characters produced HTTP 400 or 404 in KEGG find/compound probes.
# Reject both braces as a pair when either occurs in a name.
UNSEARCHABLE_CHARACTERS = frozenset("{},%:#/")
_request_lock = Lock()
_last_request = 0.0
_STEREO = re.compile(
    r"\((?:[0-9]*[RSEZrsez](?:,[0-9]*[RSEZrsez])*|[+−-]|±)\)"
    r"|(?<![\w])(?:D|L|d|l|alpha|beta|α|β|cis|trans)-",
    re.IGNORECASE,
)


def normalize_name(name: str) -> str:
    """Normalize whitespace and case while preserving stereo descriptor case."""
    name = " ".join(name.split())
    parts = []
    end = 0
    for match in _STEREO.finditer(name):
        parts.extend((name[end:match.start()].casefold(), match.group()))
        end = match.end()
    parts.append(name[end:].casefold())
    return "".join(parts)


def _stereo_descriptors(name: str) -> dict[str, str]:
    """Recognize common explicit descriptors without inferring structures."""
    descriptors = {}
    for match in _STEREO.finditer(name):
        token = match.group()
        if token.startswith("("):
            value = token[1:-1].replace("−", "-")
            if value in {"+", "-", "±"}:
                descriptors["rotation"] = value
            else:
                for part in value.split(","):
                    locant, symbol = part[:-1], part[-1]
                    descriptors["configuration:" + locant + (
                        ":geometric" if symbol.upper() in "EZ" else ":chiral"
                    )] = symbol
        else:
            value = token[:-1]
            if value in {"D", "L", "d", "l"}:
                key = "configuration" if value.isupper() else "rotation"
            else:
                key = "relative_geometry" if value.lower() in {"cis", "trans"} else "anomer"
                value = {"α": "alpha", "β": "beta"}.get(value.lower(), value.lower())
            descriptors[key] = value
    return descriptors


def stereochemistry_status(input_name: str, primary_name: str) -> KeggStereochemistryStatus:
    """Compare recognized descriptors; never infer equivalence across systems."""
    submitted = _stereo_descriptors(input_name)
    reference = _stereo_descriptors(primary_name)
    shared = submitted.keys() & reference.keys()
    if any(submitted[key] != reference[key] for key in shared):
        return "conflicting"
    for kind in (":chiral", ":geometric"):
        submitted_positions = {k for k in submitted if k.startswith("configuration:") and k.endswith(kind)}
        reference_positions = {k for k in reference if k.startswith("configuration:") and k.endswith(kind)}
        unlocated = "configuration:" + kind
        if len(submitted_positions) == len(reference_positions) == 1:
            if unlocated in submitted_positions | reference_positions:
                a, b = next(iter(submitted_positions)), next(iter(reference_positions))
                if submitted[a] != reference[b]:
                    return "conflicting"
    if reference and not submitted:
        return "unspecified_in_input"
    if submitted and reference:
        # Different descriptor systems cannot establish agreement.
        if submitted.keys() == reference.keys():
            return "consistent"
        return "unspecified_in_input" if reference.keys() - submitted.keys() else "not_applicable"
    return "not_applicable"


def kegg_request(endpoint: str) -> str:
    """Retrieve a KEGG REST text response, spacing requests conservatively."""
    global _last_request
    with _request_lock:
        delay = 0.35 - (time.monotonic() - _last_request)
        if delay > 0:
            time.sleep(delay)
        _last_request = time.monotonic()
    with urlopen(f"{BASE_URL}/{endpoint}", timeout=30) as response:
        return response.read().decode("utf-8")


def search_compound(name: str) -> list[tuple[str, list[str]]]:
    """Return compound IDs and names from the KEGG find response."""
    if UNSEARCHABLE_CHARACTERS.intersection(name):
        raise ValueError("Name contains characters unsupported by KEGG search")
    response = kegg_request(f"find/compound/{quote(name, safe='')}")
    results = []
    for line in response.splitlines():
        fields = line.split("\t", 1)
        if len(fields) != 2:
            if line.strip():
                raise ValueError("Malformed KEGG compound search response")
            continue
        compound_id = fields[0].removeprefix("cpd:")
        if not COMPOUND_ID.fullmatch(compound_id):
            raise ValueError("Invalid KEGG compound identifier in search response")
        results.append((compound_id, _names(fields[1])))
    return results


def _names(value: str) -> list[str]:
    return [name.strip() for name in value.split(";") if name.strip()]


def _record_fields(record: str) -> dict[str, list[str]]:
    fields: dict[str, list[str]] = {}
    current = None
    for line in record.splitlines():
        if line.strip() == "///":
            break
        field = line[:12].strip()
        if field:
            current = field
            fields.setdefault(current, []).append(line[12:])
        elif current is not None:
            fields[current].append(line[12:])
    return fields


def extract_brite_classifications(record: str, compound_id: str) -> list[KeggClassification]:
    """Extract paths ending at the selected compound from BRITE sections."""
    lines = _record_fields(record).get("BRITE", [])
    classifications: list[KeggClassification] = []
    stack: list[tuple[int, str]] = []
    hierarchy = ""
    brite_id = ""
    for line in lines:
        if not line.strip():
            continue
        label = line.strip()
        root = re.search(r"\[BR:(br\d+)\]", label, re.IGNORECASE)
        if root:
            brite_id = root.group(1)
            hierarchy = label[:root.start()].strip()
            stack = []
            continue
        indentation = len(line) - len(line.lstrip())
        while stack and stack[-1][0] >= indentation:
            stack.pop()
        entry = re.search(r"\[CPD:(C\d{5})\]", label, re.IGNORECASE)
        if entry is None:
            entry = re.match(r"(C\d{5})(?=\s|$)", label)
        if entry:
            if entry.group(1).upper() == compound_id and brite_id:
                item: KeggClassification = {
                    "hierarchy": hierarchy,
                    "brite_id": brite_id,
                    "path": [text for _, text in stack],
                }
                if item["path"] and item not in classifications:
                    classifications.append(item)
            continue
        stack.append((indentation, label))
    return classifications


def _empty_result(status: KeggStatus, error: str | None = None) -> KeggResult:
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


def _parse_record(record: str, compound_id: str) -> tuple[list[str], KeggResult]:
    fields = _record_fields(record)
    entry = fields.get("ENTRY", [""])[0].split()
    if not entry or entry[0] != compound_id:
        raise ValueError("KEGG record does not identify the requested compound")
    names = _names(" ".join(fields.get("NAME", [])))
    if not names:
        raise ValueError("KEGG compound record has no name")
    result = _empty_result("matched")
    result["kegg_id"] = compound_id
    result["compound_name"] = names[0]
    for field, key in (("FORMULA", "formula"), ("EXACT_MASS", "exact_mass")):
        values = fields.get(field, [])
        if values:
            result[key] = " ".join(values).strip() or None
    id_labels = {
        "cas": "cas", "pubchem": "pubchem", "chebi": "chebi",
        "lipidmaps": "lipid_maps", "lipid maps": "lipid_maps",
    }
    for line in fields.get("DBLINKS", []):
        if ":" not in line:
            continue
        label, values = line.split(":", 1)
        key = id_labels.get(label.strip().casefold())
        if key:
            for value in values.split():
                if value not in result["external_ids"][key]:
                    result["external_ids"][key].append(value)
    result["classifications"] = extract_brite_classifications(record, compound_id)
    return names, result


class KeggLookup:
    """Run-scoped lookup cache; transient errors are never cached."""

    def __init__(self) -> None:
        self._cache: dict[str, KeggResult] = {}

    def lookup(self, name: str) -> KeggResult:
        if UNSEARCHABLE_CHARACTERS.intersection(name):
            return _empty_result("not_searchable")
        normalized = normalize_name(name)
        if not normalized:
            return _empty_result("no_match")
        if normalized in self._cache:
            return deepcopy(self._cache[normalized])
        try:
            candidates = search_compound(name.strip())
            matches = []
            seen = set()
            for compound_id, _ in candidates:
                if compound_id in seen:
                    continue
                seen.add(compound_id)
                # find may display only the primary name even when a synonym
                # matched, so verify all candidate names in the full record.
                record = kegg_request(f"get/{compound_id}")
                record_names, result = _parse_record(record, compound_id)
                exact = [i for i, n in enumerate(record_names) if normalize_name(n) == normalized]
                if not exact:
                    continue
                stereo = stereochemistry_status(name, record_names[0])
                if stereo == "conflicting":
                    continue
                if stereo == "not_applicable" and _stereo_descriptors(name):
                    stereo = stereochemistry_status(name, record_names[exact[0]])
                result["match_basis"] = "exact_primary_name" if 0 in exact else "exact_synonym"
                result["stereochemistry_status"] = stereo
                matches.append(result)
            if len(matches) > 1:
                result = _empty_result("ambiguous")
            elif matches:
                result = matches[0]
            else:
                result = _empty_result("no_match")
        except (OSError, ValueError, UnicodeError, HTTPException) as exc:
            return _empty_result("error", str(exc))
        self._cache[normalized] = deepcopy(result)
        return result
