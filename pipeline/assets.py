"""Collapse trial records into assets (one asset = one drug) per company.

A single drug generates many trial records: one registration per
indication, sub-studies, open-label extensions, investigator-initiated
work. This module groups the cached trials (``pipeline.fetch.load_trials``)
into distinct drugs and records, for each, its names, indications, highest
phase reached, trial count and latest update.

It groups only what it can group deterministically, and sends everything
else to ``curation/unmatched_drugs.csv`` for review instead of guessing.

Pipeline
--------
1. **Mentions.** Every intervention of type DRUG or BIOLOGICAL in a
   company's trials (lead-sponsored or collaborator). Dropped: interventions
   used only in comparator arms (active, placebo or sham comparator, no
   intervention), and names that are placebo, vehicle, sham, saline or
   standard/usual/best supportive care.
2. **Normalization** (``normalize_name``): Unicode, case and whitespace;
   trademark signs; parenthetical text (kept as evidence, see 5);
   descriptive appositives (", an engineered anti-PD-L1 antibody"); dose
   strengths; dosing frequency, route and dosage-form words; trailing salt
   words (hydrochloride, sodium, mesylate, ...); separators inside code
   names ("AZD-9291" -> "azd9291"). Esters and other parts of the molecule
   name are kept (fluticasone furoate != fluticasone propionate).
3. **Aliases.** ``curation/drug_aliases.json`` merges names normalization
   cannot know are the same molecule (LY3437943 = retatrutide).
4. **Ownership.** A group is the company's asset only with evidence: one of
   its names (including otherNames) carries one of the company's
   ``code_prefixes`` from ``curation/sponsors.json``, or the name is listed
   as owned in ``curation/owned_drugs.json``. Without evidence the name is
   not counted and goes to the review queue. A code in the intervention's
   own name always counts; a code in otherNames/parentheses counts only if
   no other intervention in the same trial carries that code too (in
   interaction and combination studies registrants often copy the study
   drug's code onto midazolam, dexamethasone, etc.).
5. **Review queue.** ``curation/unmatched_drugs.csv`` lists, per company,
   ordered by trial count: combination names (never split automatically),
   names without ownership evidence, and owned assets whose own records
   name another owned asset (in otherNames or parentheses) that no alias
   resolves, i.e. likely duplicates that are currently counted twice.

Counted vs excluded
-------------------
Assets that cannot be placed confidently are kept in the output with
``status = "excluded"`` and an ``exclusion_reason``, and are not counted:

- ownership resting on a single otherNames code mention;
- likely duplicates: when owned assets' records name each other (and no
  alias resolves it), the one with the most trials is counted and the rest
  are excluded. They are NOT merged; resolve them in drug_aliases.json.

Phase
-----
A trial's phase is its registered phase; a mixed registration
("Phase 1/Phase 2") counts as the LOWER phase. Withdrawn trials (never
enrolled) do not count toward the phase reached. "NA" phases are ignored.
An asset's highest phase is the maximum over its trials. Phase 4 means a
post-approval study.

Usage (from the repository root, after ``python -m pipeline.fetch``)::

    python -m pipeline.assets

Writes ``output/assets.json`` and ``output/assets.csv`` (all companies) and
``curation/unmatched_drugs.csv``.
"""

import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from pipeline.fetch import ROOT, load_sponsors, load_trials

CURATION = ROOT / "curation"
OUTPUT = ROOT / "output"
ALIASES_PATH = CURATION / "drug_aliases.json"
OWNED_PATH = CURATION / "owned_drugs.json"
UNMATCHED_PATH = CURATION / "unmatched_drugs.csv"
MERGES_PATH = CURATION / "auto_merges.csv"

DRUG_TYPES = {"DRUG", "BIOLOGICAL"}
COMPARATOR_ARMS = {"ACTIVE_COMPARATOR", "PLACEBO_COMPARATOR", "SHAM_COMPARATOR", "NO_INTERVENTION"}

PHASE_ORDER = {"EARLY_PHASE1": 0, "PHASE1": 1, "PHASE2": 2, "PHASE3": 3, "PHASE4": 4}
PHASE_LABEL = {0: "Early Phase 1", 1: "Phase 1", 2: "Phase 2", 3: "Phase 3", 4: "Phase 4"}

# --------------------------------------------------
# Name normalization
# --------------------------------------------------

# Placebo / standard-of-care terms. A name that STARTS with one ("Placebo",
# "Matching placebo for LY3437943", "Standard of care") is dropped; a drug
# name that merely contains one ("Durvalumab or placebo") goes to review.
NON_DRUG_TERMS = (r"(?:placebos?|vehicle|sham|saline|normal saline|standard[- ]of[- ]care|"
                  r"standard care|standard therapy|usual care|best supportive care|"
                  r"supportive care|no treatment|background (?:therapy|treatment)|soc)")
NON_DRUG_START = re.compile(rf"^\W*(?:matching\s+|matched\s+)?{NON_DRUG_TERMS}\b", re.I)
NON_DRUG_ANY = re.compile(rf"\b{NON_DRUG_TERMS}\b", re.I)

DOSE_UNIT = (r"(?:mg|mcg|µg|μg|ug|ng|g|kg|ml|l|iu|units?|u|mmol|meq|%|vp|cfu|pfu|"
             r"tcid50|copies|cells|gy|mbq|mci)")
DOSE = re.compile(
    rf"(?<![a-z0-9.,])\d+(?:[.,]\d+)?(?:\s*(?:-|to)\s*\d+(?:[.,]\d+)?)?\s*{DOSE_UNIT}"
    rf"(?:\s*/\s*(?:kg|m2|m\^2|m²|ml|day|d|dose|week|wk|h|hr|hour|actuation|puff|spray|vial))*(?![a-z])",
    re.I)

FORM_WORDS = [
    # frequency
    "once daily", "twice daily", "three times daily", "once weekly", "once a week",
    "every \\d+ weeks?", "every week", "every day", "daily", "weekly", "monthly",
    "qd", "bid", "tid", "qid", "qw", "q\\d+w", "qod", "qhs", "prn",
    # route
    "oral", "orally", "intravenous", "intravenously", "iv", "i\\.v\\.", "subcutaneous",
    "subcutaneously", "sc", "s\\.c\\.", "sq", "intramuscular", "im", "i\\.m\\.",
    "topical", "inhaled", "intranasal", "nasal", "ophthalmic", "intravitreal",
    "intrathecal", "transdermal", "sublingual", "rectal", "vaginal",
    # dosage forms
    "tablets?", "film[- ]coated", "capsules?", "injections?", "infusions?",
    "solution", "suspension", "emulsion", "powder", "lyophili[sz]ed", "concentrate",
    "for injection", "for infusion", "for oral suspension", "cream", "ointment", "gel",
    "lotion", "foam", "patch", "inhaler", "inhalation", "aerosol", "spray",
    "nebuli[sz]ed", "drops", "eye drops", "syrup", "elixir", "granules", "sachet",
    "pre-?filled syringe", "pre-?filled pen", "autoinjector", "auto-injector", "pen",
    "vial", "extended[- ]release", "modified[- ]release", "sustained[- ]release",
    "delayed[- ]release", "immediate[- ]release", "controlled[- ]release",
    "er", "xr", "xl", "sr", "ir", "dr", "cr", "formulation", "dose", "doses",
    "low dose", "high dose", "fixed dose", "oral solution", "oral tablet",
]
FORMS = re.compile(r"\b(?:" + "|".join(FORM_WORDS) + r")\b", re.I)

SALT_WORDS = [
    "hydrochloride", "dihydrochloride", "hcl", "hydrobromide", "sodium", "disodium",
    "potassium", "calcium", "magnesium", "mesylate", "mesilate", "dimesylate",
    "maleate", "fumarate", "hemifumarate", "succinate", "tartrate", "bitartrate",
    "citrate", "besylate", "besilate", "tosylate", "sulfate", "sulphate", "bisulfate",
    "phosphate", "diphosphate", "acetate", "bromide", "chloride", "lactate",
    "gluconate", "malate", "oxalate", "nitrate", "trihydrate", "dihydrate",
    "monohydrate", "hemihydrate", "hydrate", "anhydrous", "free base", "base",
]
TRAILING_SALT = re.compile(r"\s+(?:" + "|".join(SALT_WORDS) + r")$", re.I)

# Study-design labels that registrants attach to a drug name to tell arms
# apart: "Part A: AZD8186", "MEDI534, cohort 3", "VH4524184 Formulation A SC",
# "LY3016859 ISA" (Lilly's intervention-specific appendix). They name a
# study arm, not a different drug, so they are stripped.
DESIGN_UNIT = (r"(?:part|cohort|group|arm|stage|dosing period|period|regimen|level|dose level|"
               r"variant|formulation|treatment|device|dpi device)")
DESIGN_PREFIX = re.compile(rf"^(?:{DESIGN_UNIT})\s*[a-z0-9]{{1,3}}\s*[:,\-]?\s+", re.I)
DESIGN_SUFFIX = re.compile(rf"[\s,:\-]+(?:{DESIGN_UNIT})\s*[a-z0-9]{{1,3}}$", re.I)
DESIGN_WORDS = re.compile(r"[\s,:\-]+(?:monotherapy|isa|reference|test|formulated|medium|mid|"
                          r"administered|intervention|dosing|enteric-coated|non-coated|nebuli[sz]er|"
                          r"pressuri[sz]ed|escalation phase|confirmation phase|push|nanomilled|"
                          r"micronized|micronised|free acid|na salt|salt)$", re.I)
CODE_ONLY = r"[a-z]{2,5}\d{3,}"
CODE_TRAILING_LABEL = re.compile(rf"^({CODE_ONLY})\s+(?:[a-z]|\d{{1,2}}|new \d{{1,2}})$")
# Letter suffix on a long code marks a salt or formulation of the same
# compound ("GSK3862995B", "SR58611A", "GW685698X").
CODE_SUFFIX_LETTER = re.compile(r"\b([a-z]{2,5}\d{5,})[a-z]\b")

PARENS = re.compile(r"\(([^()]*)\)|\[([^\[\]]*)\]")
APPOSITIVE = re.compile(r",\s*(?:an?|the)\s.*$", re.I)
CODE_JOIN = re.compile(r"\b([a-z]{2,5})[\s-]+(\d{3,}[a-z]?)\b")
COMBINATION = re.compile(r"\+|/|;|&|\b(?:and|plus|with|or|versus|vs\.?|followed by|combined with|in combination)\b", re.I)


def _clean(text):
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub(r"[®™©℠]", "", text)
    text = text.replace("–", "-").replace("—", "-")
    return " ".join(text.split())


def split_parentheticals(name):
    """Return (name without parenthetical text, [parenthetical strings])."""
    inner = [a or b for a, b in PARENS.findall(name)]
    return " ".join(PARENS.sub(" ", name).split()), [i.strip() for i in inner if i.strip()]


def normalize_name(name):
    """Deterministic normal form used as a grouping key."""
    text, _ = split_parentheticals(_clean(name))
    text = APPOSITIVE.sub("", text).lower()
    text = DOSE.sub(" ", text)
    text = FORMS.sub(" ", text)
    text = " ".join(text.split()).strip(" ,.;:-")
    previous = None
    while previous != text:  # strip stacked salt words: "x hydrochloride monohydrate"
        previous = text
        candidate = TRAILING_SALT.sub("", text)
        if candidate.strip():
            text = candidate
    text = CODE_JOIN.sub(r"\1\2", text)
    text = " ".join(text.split()).strip(" ,.;:-")
    previous = None
    while previous != text:  # stacked labels: "part 2: treatment a, ro7033877"
        previous = text
        for pattern in (DESIGN_PREFIX, DESIGN_SUFFIX, DESIGN_WORDS):
            candidate = " ".join(pattern.sub(" ", text).split()).strip(" ,.;:-")
            if candidate:
                text = candidate
        text = CODE_TRAILING_LABEL.sub(r"\1", text)
    text = CODE_SUFFIX_LETTER.sub(r"\1", text)
    return text or _clean(name).lower()


def is_combination(name):
    """True if the name (outside parentheses, after dose removal) names
    several drugs, or a drug plus a placebo/standard-of-care term."""
    text, _ = split_parentheticals(_clean(name))
    text = DOSE.sub(" ", APPOSITIVE.sub("", text))
    return bool(COMBINATION.search(text) or NON_DRUG_ANY.search(text))


def linked_names(intervention):
    """Names the record itself says are the same drug: otherNames and
    parenthetical text, split on , ; : (evidence only, never merged)."""
    _, inner = split_parentheticals(_clean(intervention.get("name")))
    raw = list(inner) + [_clean(o) for o in intervention.get("otherNames") or []]
    out = []
    for item in raw:
        out.extend(p.strip() for p in re.split(r"[,;:]", item) if p.strip())
    return out


# --------------------------------------------------
# Ownership evidence
# --------------------------------------------------

def code_pattern(prefixes):
    """Regex matching any of the prefixes as a code name (see sponsors.json)."""
    if not prefixes:
        return None
    alts = []
    for p in sorted(prefixes, key=len, reverse=True):
        digits = 4 if len(p) == 2 else 3
        alts.append(rf"{re.escape(p)}[- ]?\d{{{digits},}}")
    no_unit = rf"(?![\d.,]*\s*{DOSE_UNIT}(?![a-z]))"
    return re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(alts) + r")" + no_unit, re.I)


# --------------------------------------------------
# Curation inputs
# --------------------------------------------------

def load_aliases(path=ALIASES_PATH):
    """{normalized name: (asset key, preferred display name)}."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    mapping = {}
    for entry in doc["aliases"]:
        key = normalize_name(entry["preferred"])
        for name in [entry["preferred"], *entry.get("names", [])]:
            n = normalize_name(name)
            if n in mapping and mapping[n][0] != key:
                raise ValueError(f"{name!r} appears in two alias entries ({mapping[n][1]!r}, {entry['preferred']!r})")
            mapping[n] = (key, entry["preferred"])
    return mapping


def load_veto(path=ALIASES_PATH):
    """Pairs never to merge automatically: drug_aliases.json "do_not_merge",
    a list of [name, name] pairs (any spelling; normalized here)."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return frozenset(frozenset(normalize_name(n) for n in pair) for pair in doc.get("do_not_merge", []))


def load_owned(path=OWNED_PATH):
    """{company: {"owned": set(normalized), "not_owned": set(normalized)}}."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return {
        company: {k: {normalize_name(n) for n in v.get(k, [])} for k in ("owned", "not_owned")}
        for company, v in doc["companies"].items()
    }


def load_code_prefixes():
    doc = json.loads((CURATION / "sponsors.json").read_text(encoding="utf-8"))["companies"]
    return {c: (list(v.get("code_prefixes", {})), list(v.get("pending_code_prefixes", {})))
            for c, v in doc.items()}


# --------------------------------------------------
# Grouping
# --------------------------------------------------

@dataclass
class Group:
    key: str
    raw_names: Counter = field(default_factory=Counter)
    linked: set = field(default_factory=set)        # raw linked names (otherNames, parentheses)
    trials: dict = field(default_factory=dict)      # nct -> trial summary
    sponsors: Counter = field(default_factory=Counter)
    code_evidence: Counter = field(default_factory=Counter)  # company codes that count
    name_code_mentions: int = 0   # mentions whose OWN name carries a company code
    safe_links: dict = field(default_factory=dict)  # normalized linked name -> NCT IDs stating it

    def add(self, raw_name, intervention, trial, codes=(), name_has_code=False, safe=()):
        self.name_code_mentions += bool(name_has_code)
        for k in safe:
            self.safe_links.setdefault(k, set()).add(trial["nct_id"])
        self.raw_names[raw_name] += 1
        self.linked.update(linked_names(intervention))
        self.trials[trial["nct_id"]] = trial
        self.sponsors.update(trial["matched_variants"])
        self.code_evidence.update(codes)


def _top(counter, n):
    """Counter.most_common with ties broken alphabetically (stable output)."""
    return sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def trial_summary(nct, record):
    p = record["study"]["protocolSection"]
    status = p.get("statusModule", {})
    phases = [PHASE_ORDER[x] for x in (p.get("designModule", {}).get("phases") or []) if x in PHASE_ORDER]
    return {
        "nct_id": nct,
        "role": record["role"],
        "matched_variants": record["matched_variants"],
        "phase": min(phases) if phases else None,   # mixed registrations -> lower phase
        "status": status.get("overallStatus"),
        "updated": (status.get("lastUpdatePostDateStruct") or {}).get("date"),
        "start": (status.get("startDateStruct") or {}).get("date"),
        "conditions": [c.strip() for c in p.get("conditionsModule", {}).get("conditions") or [] if c.strip()],
    }


def _codes(texts, pattern):
    """Normalized company codes found in texts ("LY 3298176" -> "ly3298176")."""
    if pattern is None:
        return set()
    return {normalize_name(m.group(0)) for t in texts for m in pattern.finditer(t)}


def evidence_codes(record, pattern):
    """{intervention index: set of codes that count as ownership evidence}.

    Codes in an intervention's own name always count. Codes found only in
    its otherNames/parentheses count unless another intervention in the
    same trial also carries them.
    """
    ivs = record["study"]["protocolSection"].get("armsInterventionsModule", {}).get("interventions") or []
    own = [_codes([_clean(iv.get("name"))], pattern) for iv in ivs]
    linked = [_codes(linked_names(iv), pattern) for iv in ivs]
    carried = [o | l for o, l in zip(own, linked)]
    out = {}
    for i in range(len(ivs)):
        others = set().union(*(carried[j] for j in range(len(ivs)) if j != i))
        out[i] = own[i] | (linked[i] - others)
    return out


def safe_link_keys(record):
    """{intervention index: normalized linked names that only this
    intervention carries}, the same guard as evidence_codes: a name in
    otherNames or parentheses says "same drug" only if no other
    intervention in the trial also uses it."""
    ivs = record["study"]["protocolSection"].get("armsInterventionsModule", {}).get("interventions") or []
    links = [{normalize_name(n) for n in linked_names(iv)} for iv in ivs]
    carried = [links[i] | {normalize_name(iv.get("name") or "")} for i, iv in enumerate(ivs)]
    out = {}
    for i in range(len(ivs)):
        others = set().union(*(carried[j] for j in range(len(ivs)) if j != i))
        out[i] = {k for k in links[i] - others if k}
    return out


def merge_linked(groups, veto):
    """Merge groups whose records name each other (fix of 2026-12-05).

    Two groups are joined when a trial record lists one group's name as
    another name (otherNames or parentheses) of the other group's drug, in
    an intervention no other drug in that trial shares the name with, and
    exactly one of the two names is a bare compound code.
    Pairs in ``veto`` (frozensets of normalized names, from
    drug_aliases.json "do_not_merge") are never joined. Returns
    (merged groups, [(merged key, member keys, evidence NCT IDs)]).
    """
    parent = {k: k for k in groups}

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def is_code(k):
        return bool(re.fullmatch(CODE_ONLY, k))

    evidence = defaultdict(set)
    for key in sorted(groups):
        for other, ncts in sorted(groups[key].safe_links.items()):
            if other == key or other not in groups or frozenset((key, other)) in veto:
                continue
            # Only code <-> name links: a bare compound code and another name
            # for it. Name <-> name links are left alone: regimen entries
            # ("Chemotherapy", otherNames "carboplatin, paclitaxel") would
            # chain unrelated drugs together.
            if is_code(key) == is_code(other) or len(key) < 3 or len(other) < 3:
                continue
            if "," in key or "," in other:  # comma lists name several drugs
                continue
            a, b = find(key), find(other)
            if a != b:
                parent[max(a, b)] = min(a, b)
            evidence[frozenset((key, other))] |= ncts

    clusters = defaultdict(list)
    for k in sorted(groups):
        clusters[find(k)].append(k)
    merged, report = {}, []
    for members in clusters.values():
        if len(members) == 1:
            merged[members[0]] = groups[members[0]]
            continue
        # Representative: the most-mentioned name that is not a bare code.
        def weight(k):
            return (not re.fullmatch(CODE_ONLY, k), sum(groups[k].raw_names.values()), -len(k), k)
        rep = max(members, key=weight)
        g = Group(rep)
        for k in members:
            m = groups[k]
            g.raw_names.update(m.raw_names)
            g.linked |= m.linked
            g.trials.update(m.trials)
            g.sponsors.update(m.sponsors)
            g.code_evidence.update(m.code_evidence)
            g.name_code_mentions += m.name_code_mentions
            for n, ncts in m.safe_links.items():
                g.safe_links.setdefault(n, set()).update(ncts)
        merged[rep] = g
        ncts = sorted(set().union(*(v for pair, v in evidence.items() if pair <= set(members))))
        report.append((rep, members, ncts))
    return merged, report


def drug_mentions(record):
    """Yield (index, raw_name, intervention) for drug/biological
    interventions not confined to comparator arms and not placebo or
    standard of care."""
    aim = record["study"]["protocolSection"].get("armsInterventionsModule", {})
    arm_types = {a.get("label"): a.get("type") for a in aim.get("armGroups") or []}
    for index, iv in enumerate(aim.get("interventions") or []):
        if iv.get("type") not in DRUG_TYPES:
            continue
        name = _clean(iv.get("name"))
        if not name or NON_DRUG_START.search(name):
            continue
        labels = iv.get("armGroupLabels") or []
        types = {arm_types.get(l) for l in labels}
        if labels and types and types <= COMPARATOR_ARMS:
            continue
        yield index, name, iv


def build_company(company, trials, aliases, owned, prefixes, pending, veto=frozenset()):
    """Return (assets, queue_rows, stats) for one company."""
    own_re, pending_re = code_pattern(prefixes), code_pattern(pending)
    decisions = owned.get(company, {"owned": set(), "not_owned": set()})

    groups, combos = {}, {}
    trials_with_drug = 0
    for nct, record in trials.items():
        summary = trial_summary(nct, record)
        codes = evidence_codes(record, own_re)
        safe = safe_link_keys(record)
        mentioned = False
        for index, raw, iv in drug_mentions(record):
            mentioned = True
            norm = normalize_name(raw)
            target = combos if is_combination(raw) else groups
            key = norm if target is combos else aliases.get(norm, (norm, None))[0]
            links = {aliases.get(k, (k, None))[0] for k in safe.get(index, ())}
            target.setdefault(key, Group(key)).add(
                raw, iv, summary, codes.get(index, ()), bool(_codes([raw], own_re)), links)
        trials_with_drug += mentioned

    groups, merges = merge_linked(groups, veto)

    preferred = {k: disp for _, (k, disp) in aliases.items()}

    def names_of(g):
        return list(g.raw_names) + list(g.linked)

    def evidence(g):
        if decisions["not_owned"] & {g.key, *map(normalize_name, g.raw_names)}:
            return None, "not_owned"
        if g.code_evidence:
            code, n = _top(g.code_evidence, 1)[0]
            return f"code {code.upper()} ({n} mention{'s' if n > 1 else ''})", "owned"
        if decisions["owned"] & {g.key, *map(normalize_name, names_of(g))}:
            return "owned_drugs.json", "owned"
        return None, "unowned"

    assets, queue = {}, []
    for key, g in groups.items():
        ev, status = evidence(g)
        if status == "owned":
            assets[key] = asset_record(company, g, preferred.get(key), ev)
        elif status == "unowned":
            pend = pending_re.search(" ".join(sorted(names_of(g)))) if pending_re else None
            queue.append(queue_row(company, g, "no ownership evidence",
                                   f"pending code prefix: {pend.group(0)}" if pend else ""))

    for key, g in combos.items():
        if decisions["not_owned"] & {key}:
            continue
        queue.append(queue_row(company, g, "combination or several drugs in one name",
                               f"carries company code {_top(g.code_evidence, 1)[0][0].upper()}"
                               if g.code_evidence else ""))

    # Ownership resting on a single otherNames mention: excluded, listed.
    for key, a in assets.items():
        g = groups[key]
        approved = decisions["owned"] & {g.key, *map(normalize_name, names_of(g))}
        if (g.name_code_mentions == 0 and sum(g.code_evidence.values()) == 1
                and a["ownership_evidence"].startswith("code") and not approved):
            a["status"], a["exclusion_reason"] = "excluded", "single otherNames code mention"
            queue.append(queue_row(company, g, "excluded: ownership rests on a single otherNames code",
                                   a["ownership_evidence"]))

    # Likely duplicates: owned assets whose records name each other. Link
    # both directions, then count the largest of each linked set once.
    links = defaultdict(set)
    for key, g in groups.items():
        if key not in assets:
            continue
        for n in g.linked:
            other = aliases.get(normalize_name(n), (normalize_name(n), None))[0]
            if other != key and other in assets:
                links[key].add(other)
                links[other].add(key)
    kept = set()
    for key in sorted(links, key=lambda k: (-assets[k]["trial_count"], k)):
        if assets[key]["status"] != "counted":
            continue
        partner = next((k for k in sorted(links[key], key=lambda k: (-assets[k]["trial_count"], k)) if k in kept), None)
        if partner is None:
            kept.add(key)
            continue
        assets[key]["status"] = "excluded"
        assets[key]["exclusion_reason"] = f"possible duplicate of {partner}"
        queue.append(queue_row(company, groups[key], "excluded: possible duplicate of another asset",
                               f"records name counted asset '{partner}'; add an alias to merge"))

    stats = {
        "trial_records": len(trials),
        "trials_with_drug_mentions": trials_with_drug,
        "trials_with_owned_asset": len({n for a in assets.values() if a["status"] == "counted" for n in a["nct_ids"]}),
        "assets": sum(1 for a in assets.values() if a["status"] == "counted"),
        "assets_with_possible_alias": sum(1 for r in queue if "possible duplicate" in r["reason"]),
        "queue_no_ownership": sum(1 for r in queue if r["reason"] == "no ownership evidence"),
        "queue_combinations": sum(1 for r in queue if r["reason"].startswith("combination")),
        "assets_weak_evidence": sum(1 for r in queue if "single otherNames" in r["reason"]),
    }
    stats["merged_groups"] = len(merges)
    merge_rows = [{"company": company, "asset_id": rep,
                   "status": assets[rep]["status"] if rep in assets else "not owned",
                   "merged_names": " | ".join(members), "evidence_trials": " ".join(ncts[:10]),
                   "evidence_trial_count": len(ncts)} for rep, members, ncts in merges]
    return assets, queue, stats, merge_rows


def asset_record(company, g, preferred, evidence):
    trials = list(g.trials.values())
    reached = [t["phase"] for t in trials if t["phase"] is not None and t["status"] != "WITHDRAWN"]
    highest = max(reached) if reached else None
    # Prefer a real name over a bare code ("risvutatug rezetecan" over "GSK5764227").
    by_count = sorted(g.raw_names.items(),
                      key=lambda kv: (bool(re.fullmatch(CODE_ONLY, normalize_name(kv[0]))), -kv[1], len(kv[0]), kv[0]))
    return {
        "company": company,
        "asset_id": g.key,
        "preferred_name": preferred or by_count[0][0],
        "names_seen": sorted(g.raw_names),
        "other_names_seen": sorted(set(g.linked) - set(g.raw_names)),
        "indications": sorted({c for t in trials for c in t["conditions"]}),
        "highest_phase": PHASE_LABEL.get(highest),
        "highest_phase_rank": highest,
        "trial_count": len(trials),
        "trials_as_lead": sum(1 for t in trials if t["role"] == "lead"),
        "trials_as_collaborator": sum(1 for t in trials if t["role"] == "collaborator"),
        "most_recent_update": max((t["updated"] for t in trials if t["updated"]), default=None),
        "ownership_evidence": evidence,
        "status": "counted",
        "exclusion_reason": "",
        "nct_ids": sorted(g.trials),
        "trials": [{"nct_id": t["nct_id"], "phase_rank": t["phase"], "status": t["status"],
                    "role": t["role"], "start": t["start"], "conditions": t["conditions"]}
                   for t in sorted(trials, key=lambda t: t["nct_id"])],
    }


def queue_row(company, g, reason, note):
    trials = g.trials.values()
    return {
        "company": company,
        "normalized_name": g.key,
        "example_raw_names": " | ".join(n for n, _ in _top(g.raw_names, 3)),
        "trial_count": len(g.trials),
        "trials_as_lead": sum(1 for t in trials if t["role"] == "lead"),
        "sponsors": " | ".join(s for s, _ in _top(g.sponsors, 3)),
        "reason": reason,
        "note": note,
    }


# --------------------------------------------------
# CLI
# --------------------------------------------------

QUEUE_COLUMNS = ["company", "normalized_name", "example_raw_names", "trial_count",
                 "trials_as_lead", "sponsors", "reason", "note"]
ASSET_CSV_COLUMNS = ["company", "asset_id", "preferred_name", "status", "exclusion_reason",
                     "highest_phase", "trial_count",
                     "trials_as_lead", "trials_as_collaborator", "most_recent_update",
                     "ownership_evidence", "names_seen", "indications"]


def build_all():
    sponsors = load_sponsors()
    aliases, owned, prefixes, veto = load_aliases(), load_owned(), load_code_prefixes(), load_veto()
    all_assets, all_queue, all_stats, all_merges = [], [], {}, []
    for company in sponsors:
        trials = load_trials(company, sponsors)
        own, pend = prefixes.get(company, ([], []))
        assets, queue, stats, merges = build_company(company, trials, aliases, owned, own, pend, veto)
        all_merges.extend(merges)
        all_assets.extend(sorted(assets.values(), key=lambda a: (-(a["highest_phase_rank"] or -1), -a["trial_count"])))
        all_queue.extend(queue)
        all_stats[company] = stats
    all_queue.sort(key=lambda r: (-r["trial_count"], r["company"], r["normalized_name"]))
    return all_assets, all_queue, all_stats, all_merges


def write_outputs(assets, queue, merges=()):
    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / "assets.json").write_text(json.dumps(assets, indent=2, ensure_ascii=False), encoding="utf-8")
    with open(OUTPUT / "assets.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=ASSET_CSV_COLUMNS, extrasaction="ignore")
        w.writeheader()
        for a in assets:
            w.writerow({**a, "names_seen": " | ".join(a["names_seen"]),
                        "indications": " | ".join(a["indications"])})
    with open(UNMATCHED_PATH, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=QUEUE_COLUMNS)
        w.writeheader()
        w.writerows(queue)
    with open(MERGES_PATH, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["company", "asset_id", "status", "merged_names",
                                           "evidence_trial_count", "evidence_trials"])
        w.writeheader()
        w.writerows(sorted(merges, key=lambda m: (m["company"], m["asset_id"])))


def main():
    assets, queue, stats, merges = build_all()
    write_outputs(assets, queue, merges)
    print("assets = counted assets; excl-dup / excl-weak = excluded as possible duplicate / weak evidence")
    print(f"{'company':<12} {'trials':>6} {'w/ drug':>7} {'w/ asset':>8} {'assets':>6} "
          f"{'excl-dup':>8} {'excl-weak':>9} {'queue: no-owner':>15} {'combos':>6} {'merged':>6}")
    for c, s in stats.items():
        print(f"{c:<12} {s['trial_records']:>6} {s['trials_with_drug_mentions']:>7} "
              f"{s['trials_with_owned_asset']:>8} {s['assets']:>6} {s['assets_with_possible_alias']:>8} "
              f"{s['assets_weak_evidence']:>9} "
              f"{s['queue_no_ownership']:>15} {s['queue_combinations']:>6} {s['merged_groups']:>6}")
    print(f"\nwrote output/assets.json, output/assets.csv, {UNMATCHED_PATH.relative_to(ROOT)} ({len(queue)} rows),"
          f" {MERGES_PATH.relative_to(ROOT)} ({len(merges)} merges)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
