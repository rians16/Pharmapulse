"""Map free-text trial conditions to broad therapeutic areas.

Builds ``curation/conditions.json`` (condition string -> area) from the
condition strings actually present in the trial cache, most frequent first,
and writes everything it could not place to
``curation/unmapped_conditions.csv`` for review.

How a condition is placed
-------------------------
Deterministic keyword rules (``AREA_RULES`` below), no external services:

1. A condition that only names healthy volunteers maps to
   ``NO_DISEASE`` (not a therapeutic area; ignored when classifying assets).
2. Population descriptors from pharmacology studies ("Hepatic Impairment",
   "Renal Impairment") are never mapped: they describe who was dosed, not
   what the drug treats.
3. Oncology terms take precedence over organ terms ("Lung Cancer" is
   Oncology, not Respiratory); then infectious terms ("Hepatitis C" is
   Infectious disease, not Gastroenterology).
4. Otherwise the condition must match exactly one area. Boundary diseases
   whose area is a judgement call are deliberately listed under every
   candidate area (e.g. diabetes under Metabolic AND Endocrine, asthma
   under Respiratory AND Allergy), so they come out ambiguous and are left
   unmapped for review rather than forced.

The "Vaccines" area cannot be derived from condition text (conditions name
the disease, e.g. "Influenza"); it is listed in AREAS for completeness only.

Editing
-------
Entries in conditions.json are objects ``{"area": ..., "basis": ...}``.
Rule-generated entries have ``basis`` starting with ``"rule:"`` and are
regenerated on every run. Set ``basis`` to anything else (e.g. ``"manual"``)
and the entry is kept as you wrote it; this is how review decisions stick.
Set ``area`` to null with a manual basis to pin a condition as unmapped.

Usage (from the repository root, after ``python -m pipeline.fetch``)::

    python -m pipeline.conditions
"""

import csv
import json
import re
import sys
from collections import Counter, defaultdict

from pipeline.fetch import ROOT, load_sponsors, load_trials

CONDITIONS_PATH = ROOT / "curation" / "conditions.json"
UNMAPPED_PATH = ROOT / "curation" / "unmapped_conditions.csv"
ASSETS_PATH = ROOT / "output" / "assets.json"
ASSET_AREAS_PATH = ROOT / "output" / "asset_areas.json"

AREAS = [
    "Oncology", "Hematology", "Metabolic", "Endocrine", "Cardiovascular", "Renal",
    "Respiratory", "Allergy", "Autoimmune/Immunology", "Gastroenterology",
    "Infectious disease", "Vaccines", "Neurology", "Psychiatry", "Ophthalmology",
    "Urology", "Dermatology", "Musculoskeletal", "Women's health",
    "Transplant",  # added by review decision 2026-12-05
]
NO_DISEASE = "No disease (healthy volunteers)"

HEALTHY = re.compile(r"^(?:normal\s+|adult\s+)?healthy(?:\s+(?:adult\s+)?(?:volunteers?|subjects?|participants?|"
                     r"individuals?|adults?|people|men|women|males?|females?|japanese|chinese))?$")
POPULATION_ONLY = re.compile(r"\b(?:hepatic|renal|kidney|liver)\s+(?:impairment|insufficiency|function)\b|"
                             r"\bcardiac\s+impairment\b|\bhepatic\W+functional\b|"
                             r"\bdrug[- ]drug interaction|\bpharmacokinetics?\b|\bbioequivalence\b|\bbioavailability\b")

DENTAL = re.compile(r"\b(?:dentin\w*|dental|dentures?|gingiv\w*|caries|oral hygiene|plaque gingivitis|xerostomia|tooth|teeth)\b")

PRECEDENCE = ["Oncology", "Infectious disease"]

# Keyword rules. Terms are regex fragments matched as whole words,
# case-insensitively. A term listed under two areas is a deliberate boundary.
AREA_RULES = {
    "Oncology": [
        r"cancers?", r"\w*carcinomas?", r"tumou?rs?", r"neoplasms?", r"neoplasia",
        r"malignan\w*", r"oncolog\w*", r"\w*sarcomas?", r"lymphomas?", r"leuka?emias?", r"myelomas?",
        r"melanomas?", r"gliomas?", r"glioblastomas?", r"\w+blastomas?", r"mesotheliomas?",
        r"myelodysplastic", r"metasta\w*", r"nsclc", r"sclc", r"cll", r"aml", r"cml", r"dlbcl",
        r"hcc", r"rcc", r"crc", r"crpc", r"mcrpc", r"hodgkin\w*", r"waldenstr\w*", r"macroglobulinemia",
    ],
    "Infectious disease": [
        r"infections?", r"infectious", r"hiv", r"aids", r"hepatitis [a-e]", r"hbv", r"hcv",
        r"influenza", r"flu", r"covid(?:-?19)?", r"sars-cov-2", r"coronavirus", r"rsv",
        r"respiratory syncytial", r"malaria", r"tuberculosis", r"pneumonia", r"sepsis",
        r"bacter\w*", r"viral", r"virus\w*", r"fungal", r"candid\w*", r"aspergill\w*",
        r"herpes", r"zoster", r"shingles", r"cmv", r"cytomegalovirus", r"hpv", r"papilloma\w*",
        r"meningococcal", r"pneumococcal", r"streptococc\w*", r"staphylococc\w*", r"mrsa",
        r"gonorrh\w*", r"chlamydia", r"syphilis", r"ebola", r"dengue", r"rabies", r"pertussis",
        r"diphtheria", r"tetanus", r"measles", r"mumps", r"rubella", r"varicella", r"rotavirus",
        r"poliomyelitis", r"polio", r"cholera", r"typhoid", r"leishmania\w*", r"chagas",
        r"schistosom\w*", r"helminth\w*", r"clostridi\w*", r"difficile", r"haemophilus",
        r"hib", r"meningitis", r"onychomycosis", r"impetigo",
    ],
    "Cardiovascular": [
        r"heart", r"cardiac", r"cardiovascular", r"coronary", r"myocardial", r"angina",
        r"atrial fibrillation", r"arrhythmi\w*", r"hypertension", r"atheroscler\w*",
        r"cardiomyopath\w*", r"aortic", r"peripheral arter\w*", r"acute coronary",
        r"heart failure", r"embolism", r"thrombo(?!cyt)\w*", r"stroke", r"dyslipid\w*",
        r"hyperlipid\w*", r"hypercholesterol\w*", r"hypertriglycerid\w*",
    ],
    "Metabolic": [
        r"diabet\w*", r"obes\w*", r"overweight", r"dyslipid\w*", r"hyperlipid\w*",
        r"hypercholesterol\w*", r"hypertriglycerid\w*", r"lysosomal", r"fabry", r"gaucher",
        r"pompe", r"mucopolysaccharidos\w*", r"hypophosphatasia", r"nash", r"mash",
        r"steatohepatitis", r"nafld", r"masld", r"gout", r"hyperuric\w*", r"metabolic",
    ],
    "Endocrine": [
        r"diabet\w*", r"obes\w*", r"overweight", r"thyroid\w*", r"hypothyroid\w*", r"hyperthyroid\w*",
        r"growth hormone", r"acromegaly", r"cushing\w*", r"adrenal", r"hypogonadism",
        r"testosterone", r"pituitary", r"osteoporosis", r"polycystic ovary", r"pcos",
        r"endocrine",
    ],
    "Renal": [
        r"kidney", r"renal", r"nephr\w*", r"dialysis", r"ckd", r"glomerul\w*",
        r"end[- ]stage renal",
    ],
    "Respiratory": [
        r"asthma\w*", r"copd", r"pulmonary", r"lungs?", r"bronch\w*", r"cystic fibrosis",
        r"idiopathic pulmonary fibrosis", r"cough", r"respiratory", r"emphysema",
    ],
    "Allergy": [
        r"asthma\w*", r"allerg\w*", r"anaphyla\w*", r"rhinitis", r"urticaria",
        r"atopic", r"eosinophilic esophagitis", r"hay fever",
    ],
    "Autoimmune/Immunology": [
        r"lupus", r"sle", r"rheumatoid", r"sj[oö]gren\w*", r"vasculitis", r"autoimmun\w*",
        r"ankylosing spondylitis", r"spondyloarthritis", r"psoria\w*", r"multiple sclerosis",
        r"myasthenia", r"crohn\w*", r"ulcerative colitis", r"inflammatory bowel",
        r"graft[- ]versus[- ]host", r"gvhd", r"sarcoidosis", r"uveitis",
        r"atopic dermatitis", r"hidradenitis", r"neuromyelitis", r"immunodeficienc\w*",
    ],
    "Gastroenterology": [
        r"crohn\w*", r"colitis", r"inflammatory bowel", r"ibd", r"irritable bowel", r"ibs",
        r"gerd", r"reflux", r"gastr\w*", r"esophag\w*", r"oesophag\w*", r"hepatic", r"liver",
        r"cirrhosis", r"nash", r"mash", r"steatohepatitis", r"nafld", r"masld", r"pancreatitis",
        r"constipation", r"celiac", r"coeliac", r"biliary", r"cholang\w*", r"bowel",
        r"eosinophilic esophagitis", r"dyspepsia", r"ulcer",
    ],
    "Hematology": [
        r"an(?:a)?emi\w*", r"ha?emophilia", r"sickle cell", r"thalass?a?emi\w*",
        r"thrombocytop\w*", r"itp", r"neutropeni\w*", r"paroxysmal nocturnal", r"pnh",
        r"von willebrand", r"bleeding", r"coagul\w*", r"thrombo\w*", r"hemoglobin\w*",
        r"myelofibrosis", r"polycythemia", r"graft[- ]versus[- ]host", r"gvhd",
    ],
    "Neurology": [
        r"alzheimer\w*", r"parkinson\w*", r"epilep\w*", r"seizures?", r"migraine\w*",
        r"headache\w*", r"multiple sclerosis", r"amyotrophic", r"als", r"spinal muscular",
        r"huntington\w*", r"neuropath\w*", r"dementia", r"stroke", r"myasthenia",
        r"neuromyelitis", r"muscular dystroph\w*", r"duchenne", r"ataxia", r"narcolepsy",
        r"cognitive", r"neurodegenerat\w*", r"restless legs", r"neurolog\w*",
    ],
    "Psychiatry": [
        r"schizophreni\w*", r"schizo-?affective", r"depressi\w*", r"bipolar", r"adhd", r"attention deficit",
        r"anxiety", r"panic", r"obsessive", r"ptsd", r"post-?traumatic", r"autis\w*",
        r"psychos\w*", r"psychiatric", r"insomnia", r"substance", r"alcohol (?:use|dependence)",
        r"opioid (?:use|dependence)", r"smoking cessation", r"nicotine dependence", r"mood",
    ],
    "Ophthalmology": [
        r"macular", r"geographic atrophy", r"retina\w*", r"retinopath\w*", r"glaucoma", r"uveitis", r"ocular",
        r"eyes?", r"cataract", r"keratitis", r"conjunctivitis", r"dry eye", r"vision",
        r"visual", r"myopia",
    ],
    "Urology": [
        r"overactive bladder", r"bladder", r"prostatic hyperplasia", r"bph", r"incontinence",
        r"erectile", r"interstitial cystitis", r"lower urinary tract", r"nocturia",
    ],
    "Dermatology": [
        r"dermatitis", r"eczema", r"acne", r"psoria\w*", r"hidradenitis", r"alopecia",
        r"vitiligo", r"urticaria", r"skin", r"rosacea", r"pemphig\w*", r"prurit\w*",
        r"actinic", r"keratosis",
    ],
    "Musculoskeletal": [
        r"osteoarthritis", r"osteoporosis", r"rheumatoid", r"ankylosing spondylitis",
        r"spondyloarthritis", r"gout", r"fractures?", r"sarcopenia", r"muscular dystroph\w*",
        r"duchenne", r"fibromyalgia", r"osteogenesis", r"arthroplasty", r"tendin\w*",
        r"bone", r"musculoskeletal",
    ],
    "Women's health": [
        r"endometriosis", r"contracepti\w*", r"menopaus\w*", r"vasomotor", r"uterine fibroids?",
        r"leiomyoma", r"polycystic ovary", r"pcos", r"postpartum", r"preterm", r"infertility",
        r"pregnan\w*", r"dysmenorrh\w*", r"heavy menstrual",
    ],
    "Transplant": [
        r"transplant\w*",
    ],
}

# Added 2026-12-05 from the most frequent unmatched strings (delegated by
# the user: "map it yourself"). Dental and oral-care conditions are left
# unmapped on purpose: no area fits them.
_EXTRA_TERMS = {
    "Oncology": [r"meningiomas?", r"schwannomas?", r"gbm", r"neurofibromatosis", r"antineoplastic"],
    "Infectious disease": [r"hiv-?\d", r"neisseria", r"meningococc\w*", r"chickenpox", r"smallpox",
                           r"common cold"],
    "Psychiatry": [r"sleep (?:initiation|disorders?)", r"personality disorders?", r"alcoholism",
                   r"anorexia nervosa", r"mental disorders?", r"smoking"],
    "Metabolic": [r"hyperglyc\w*", r"hypoglyc\w*", r"insulin resistance", r"glyc(?:a)?emic control",
                  r"glycogen storage", r"glycogenosis", r"acid maltase", r"wilson disease",
                  r"sphingomyelin", r"hurler\w*", r"weight gain"],
    "Renal": [r"hyperkal(?:a)?emia", r"proteinuria"],
    "Autoimmune/Immunology": [r"systemic sclerosis", r"scleroderma", r"connective tissue disease",
                              r"giant cell arteritis", r"polyangiitis", r"immune system diseases?"],
    "Musculoskeletal": [r"juvenile idiopathic arthritis"],
    "Respiratory": [r"nasal polyps?", r"\w*sinusitis", r"ards", r"pleural effusion"],
    "Gastroenterology": [r"nausea", r"vomiting", r"heartburn", r"diarrh(?:o)?ea", r"ascites", r"ileus",
                         r"irritable colon"],
    "Neurology": [r"muscular atrophy", r"(?<!chest )pain", r"cerebrovascular accident", r"cerebral isch(?:a)?emia", r"intracerebral h(?:a)?emorrhage"],
    "Ophthalmology": [r"choroidal"],
    "Hematology": [r"hypereosinophilic", r"al amyloidosis", r"h(?:a)?emolytic uremic"],
    "Endocrine": [r"turner syndrome", r"hypopituitarism", r"hyperparathyroidism"],
    "Cardiovascular": [r"atrial flutter", r"fibrillation,? atrial", r"(?<!cerebral )isch(?:a)?emia"],
    "Women's health": [r"embryo transfer", r"labou?r,? premature", r"premature labou?r"],
    "Transplant": [r"delayed graft function", r"graft (?:vs\.?|versus) host"],
    "Allergy": [r"(?<!mechanical )hypersensitivity"],
}
for _area, _terms in _EXTRA_TERMS.items():
    AREA_RULES[_area] = AREA_RULES[_area] + _terms

# Review decisions for boundary diseases (made by the user, 2026-12-05).
# Each is (pattern, winning area, areas it beats; "*" = every other area).
# A decision applies when its pattern matches: the winner is added (it may
# have no keyword of its own, e.g. "Pulmonary Embolism") and the beaten
# areas are dropped. The condition is mapped
# only if exactly one area is left, so a string naming two diseases
# (e.g. "Type 2 Diabetes and Chronic Kidney Disease") stays unmapped.
# Oncology and infectious precedence still apply first.
DECISIONS = [
    (r"diabet\w*|obes\w*|overweight", "Metabolic", {"Endocrine"}),
    (r"asthma\w*", "Respiratory", {"Allergy"}),
    (r"rheumatoid", "Musculoskeletal", {"Autoimmune/Immunology"}),
    (r"osteoporosis", "Musculoskeletal", {"Endocrine", "Women's health"}),
    (r"psoria\w*|atopic dermatitis|dermatitis,? atopic", "Dermatology",
     {"Autoimmune/Immunology", "Allergy"}),
    (r"multiple sclerosis", "Neurology", {"Autoimmune/Immunology"}),
    (r"crohn\w*|ulcerative colitis|inflammatory bowel|ibd", "Gastroenterology",
     {"Autoimmune/Immunology"}),
    (r"dyslipid\w*|hyperlipid\w*|hypercholesterol\w*|hypertriglycerid\w*", "Cardiovascular",
     {"Metabolic"}),
    (r"venous thrombo\w*|thrombosis,? venous|thromboembol\w*|deep vein thrombosis|pulmonary embolism", "Hematology",
     {"Cardiovascular", "Respiratory"}),
    (r"diabetic macular (?:o)?edema", "Ophthalmology", {"Metabolic", "Endocrine"}),
    (r"transplant\w*", "Transplant", "*"),
    # User, 2026-12-05: psoriatic arthritis is Musculoskeletal (overrides psoriasis above).
    (r"psoriatic arthritis|arthritis,? psoriatic", "Musculoskeletal",
     {"Dermatology", "Autoimmune/Immunology"}),
    # Delegated by the user ("map it yourself"), 2026-12-05. Principle taken
    # from the user's calls above: the organ where the disease shows wins
    # over Autoimmune/Immunology and over the underlying metabolic disease.
    (r"diabetic retinopath\w*|retinopathy,? diabetic", "Ophthalmology", {"Metabolic", "Endocrine"}),
    (r"diabetic (?:peripheral )?neuropath\w*|neuropath\w*,? diabetic", "Neurology",
     {"Metabolic", "Endocrine"}),
    (r"pulmonary (?:arterial )?hypertension|hypertension,? pulmonary", "Cardiovascular", {"Respiratory"}),
    (r"stroke", "Neurology", {"Cardiovascular"}),
    (r"lupus nephritis|\w*nephritis|nephropath\w*|diabetic kidney disease", "Renal",
     {"Autoimmune/Immunology", "Metabolic", "Endocrine"}),
    (r"myasthenia\w*|neuromyelitis", "Neurology", {"Autoimmune/Immunology", "Ophthalmology"}),
    (r"urticaria", "Dermatology", {"Allergy"}),
    (r"eosinophilic esophagitis", "Gastroenterology", {"Allergy"}),
    (r"muscular dystroph\w*|duchenne", "Neurology", {"Musculoskeletal"}),
    (r"graft[- ](?:versus|vs\.?)[- ]host|gvhd", "Transplant", {"Autoimmune/Immunology", "Hematology"}),
    (r"hidradenitis", "Dermatology", {"Autoimmune/Immunology"}),
    (r"uveitis", "Ophthalmology", {"Autoimmune/Immunology"}),
    (r"thyroid eye disease", "Ophthalmology", {"Endocrine"}),
    (r"spondyloarthritis|ankylosing spondylitis", "Musculoskeletal", {"Autoimmune/Immunology"}),
    (r"an(?:a)?emi\w*", "Hematology", {"Autoimmune/Immunology", "Renal"}),
    (r"thrombosis|thrombotic\w*", "Hematology", {"Cardiovascular"}),
    (r"steatohepatitis|steatotic|fatty liver|nash|mash|nafld|masld", "Gastroenterology", {"Metabolic"}),
    (r"polycystic ovary|pcos", "Women's health", {"Endocrine"}),
    (r"vasomotor rhinitis|rhinitis,? vasomotor", "Allergy", {"Women's health"}),
    (r"post-?traumatic headache", "Neurology", {"Psychiatry"}),
    (r"atopic (?:hand and foot )?(?:dermatitis|eczema)|eczema,? atopic", "Dermatology", {"Allergy"}),
    (r"ocular hypertension|glaucoma", "Ophthalmology", {"Cardiovascular"}),
    (r"ocular \w+ pemphigoid", "Ophthalmology", {"Dermatology"}),
    (r"allergic conjunctivitis", "Allergy", {"Ophthalmology"}),
    (r"diabetic gastroparesis", "Gastroenterology", {"Metabolic", "Endocrine"}),
    (r"osteoarthritis", "Musculoskeletal", {"Neurology"}),
    (r"cardiac sarcoidosis", "Cardiovascular", {"Autoimmune/Immunology"}),
    (r"pulmonary sarcoidosis", "Respiratory", {"Autoimmune/Immunology"}),
]
_DECISIONS = [(re.compile(r"(?<![\w-])(?:" + pat + r")(?![\w-])", re.I), win, lose)
              for pat, win, lose in DECISIONS]

_COMPILED = {area: re.compile(r"(?<![\w-])(?:" + "|".join(terms) + r")(?![\w-])", re.I)
             for area, terms in AREA_RULES.items()}


def condition_key(text):
    """Grouping key: case- and whitespace-insensitive."""
    return " ".join((text or "").casefold().split()).strip(" .,;:")


def classify(condition):
    """Return (area or None, basis, candidate_areas)."""
    key = condition_key(condition)
    if HEALTHY.match(key):
        return NO_DISEASE, "rule: healthy volunteers", []
    if POPULATION_ONLY.search(key):
        return None, "population descriptor (pharmacology study), not a disease", []
    if DENTAL.search(key):
        return None, "dental / oral care: no therapeutic area fits", []
    matched = {}
    for area, pattern in _COMPILED.items():
        m = pattern.search(key)
        if m:
            matched[area] = m.group(0)
    for area in PRECEDENCE:
        if area in matched:
            return area, f"rule: {area} term '{matched[area]}' (takes precedence)", sorted(matched)
    remaining, applied = dict(matched), []
    for pattern, winner, losers in _DECISIONS:
        m = pattern.search(key)
        if m:
            remaining = {a: t for a, t in remaining.items()
                         if losers != "*" and a not in losers and a != winner}
            remaining[winner] = m.group(0)
            applied.append(f"'{m.group(0)}' -> {winner}")
    if applied and len(remaining) == 1:
        (area,) = remaining
        return area, f"rule: review decision {'; '.join(applied)}", sorted(matched)
    if len(matched) == 1:
        (area, term), = matched.items()
        return area, f"rule: keyword '{term}'", [area]
    if not matched:
        return None, "no rule matched", []
    return None, "matched several areas", sorted(matched)


def collect_conditions():
    """Count each condition (case/space-folded) over distinct cached trials.

    Returns (counts, display, companies): counts[key] = trials, display[key]
    = most common original spelling, companies[key] = Counter of companies.
    """
    sponsors = load_sponsors()
    seen, counts = set(), Counter()
    spellings, companies = defaultdict(Counter), defaultdict(Counter)
    for company in sponsors:
        for nct, record in load_trials(company, sponsors).items():
            conds = record["study"]["protocolSection"].get("conditionsModule", {}).get("conditions") or []
            for cond in conds:
                key = condition_key(cond)
                if not key:
                    continue
                companies[key][company] += 1
                if nct not in seen:
                    counts[key] += 1
                    spellings[key][cond.strip()] += 1
            seen.add(nct)
    display = {k: v.most_common(1)[0][0] for k, v in spellings.items()}
    return counts, display, companies


def load_conditions(path=CONDITIONS_PATH):
    """{condition key: area or None} from conditions.json (for downstream use)."""
    if not path.exists():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    return {condition_key(k): v.get("area") for k, v in doc["conditions"].items()}


def asset_area(asset, mapping):
    """One therapeutic area per asset: the area of its most advanced trial.

    User decision 2026-12-05. Trials are those listed on the asset, minus
    withdrawn ones (as for highest_phase). Starting at the highest phase,
    count the trials at that phase per mapped area (a trial naming several
    areas counts for each). The area with the most trials wins; a tie is
    broken by the number of the asset's trials in that area across all
    phases; a tie that remains leaves the asset without an area. If no trial
    at the highest phase has a mapped condition, the next phase down is
    used and the basis says so. Trials without a phase are used only when
    no phased trial has a mapped condition.

    Returns (area or None, basis, {area: trials across all phases}).
    """
    trials = [t for t in asset.get("trials", []) if t["status"] != "WITHDRAWN"]
    areas_of = {}
    overall = Counter()
    for t in trials:
        areas = {mapping.get(condition_key(c)) for c in t["conditions"]} - {None, NO_DISEASE}
        areas_of[t["nct_id"]] = areas
        overall.update(areas)
    if not overall:
        return None, "no trial condition mapped to an area", {}
    top = asset.get("highest_phase_rank")
    ranks = sorted({t["phase_rank"] for t in trials if t["phase_rank"] is not None}, reverse=True)
    for rank in ranks + [None]:
        at_rank = Counter()
        for t in trials:
            if t["phase_rank"] == rank:
                at_rank.update(areas_of[t["nct_id"]])
        if not at_rank:
            continue
        level = "trials without a phase" if rank is None else f"phase rank {rank} trials"
        if rank != top:
            level += f" (fallback: no mapped condition at highest phase rank {top})"
        best = max(at_rank.values())
        tied = sorted(a for a, n in at_rank.items() if n == best)
        if len(tied) == 1:
            return tied[0], f"most {level}", dict(overall)
        best_overall = max(overall[a] for a in tied)
        tied2 = [a for a in tied if overall[a] == best_overall]
        if len(tied2) == 1:
            return tied2[0], f"tie among {level}, broken by trials across all phases", dict(overall)
        return None, f"unresolved tie among {level}: {' | '.join(tied2)}", dict(overall)
    return None, "no trial condition mapped to an area", dict(overall)


def assign_asset_areas(mapping=None):
    """Area per counted asset in output/assets.json -> output/asset_areas.json."""
    mapping = load_conditions() if mapping is None else mapping
    assets = [a for a in json.loads(ASSETS_PATH.read_text(encoding="utf-8")) if a["status"] == "counted"]
    rows = []
    for a in assets:
        area, basis, overall = asset_area(a, mapping)
        rows.append({"company": a["company"], "asset_id": a["asset_id"],
                     "preferred_name": a["preferred_name"], "highest_phase": a["highest_phase"],
                     "area": area, "area_basis": basis, "areas_seen": overall})
    ASSET_AREAS_PATH.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return rows


def build():
    counts, display, companies = collect_conditions()

    manual = {}
    if CONDITIONS_PATH.exists():
        old = json.loads(CONDITIONS_PATH.read_text(encoding="utf-8"))["conditions"]
        manual = {condition_key(k): (k, v) for k, v in old.items()
                  if not str(v.get("basis", "")).startswith("rule:")}

    entries, unmapped = {}, []
    for key, n in counts.most_common():
        if key in manual:
            name, value = manual[key]
            entries[name] = {**value, "trials": n}
            if value.get("area") is None:
                unmapped.append((key, n, "pinned unmapped (manual)", []))
            continue
        area, basis, candidates = classify(display[key])
        if area is None:
            unmapped.append((key, n, basis, candidates))
        else:
            entries[display[key]] = {"area": area, "basis": basis, "trials": n}
    for key, (name, value) in manual.items():  # manual entries not (or no longer) in the cache
        entries.setdefault(name, value)

    doc = {
        "_format": [
            "Condition string (as written in trial records) -> therapeutic area.",
            "Matching is case- and whitespace-insensitive. 'trials' = distinct cached trials listing the condition (informational).",
            f"Areas: {', '.join(AREAS)}. '{NO_DISEASE}' marks healthy-volunteer conditions (not an area).",
            "basis 'rule: ...' entries are regenerated by `python -m pipeline.conditions`; any other basis (e.g. 'manual') is preserved. Use area null + basis 'manual' to pin a condition as unmapped.",
            "Rules: see pipeline/conditions.py. Oncology terms take precedence over organ terms, then infectious terms; boundary diseases are left unmapped for review.",
            "Ordered by trial count, most frequent first.",
        ],
        "areas": AREAS,
        "conditions": entries,
    }
    CONDITIONS_PATH.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    with open(UNMAPPED_PATH, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["condition", "trial_count", "companies", "reason", "candidate_areas"])
        for key, n, reason, candidates in unmapped:
            comp = " | ".join(f"{c} ({k})" for c, k in companies[key].most_common())
            w.writerow([display.get(key, key), n, comp, reason, " | ".join(candidates)])
    return counts, entries, unmapped


def main():
    counts, entries, unmapped = build()
    total = sum(counts.values())
    mapped = {k: v for k, v in entries.items() if v.get("area")}
    mapped_mentions = sum(v["trials"] for v in mapped.values() if "trials" in v)
    by_area = Counter()
    for v in mapped.values():
        by_area[v["area"]] += v.get("trials", 0)
    print(f"distinct conditions: {len(counts)}; mapped: {len(mapped)}; unmapped: {len(unmapped)}")
    print(f"condition mentions covered: {mapped_mentions}/{total} ({mapped_mentions / total:.0%})")
    print("mentions by area:")
    for area, n in by_area.most_common():
        print(f"  {n:>6}  {area}")
    reasons = Counter(r for _, _, r, _ in unmapped)
    print("unmapped by reason:", dict(reasons))
    print(f"wrote {CONDITIONS_PATH.relative_to(ROOT)} and {UNMAPPED_PATH.relative_to(ROOT)}")
    if not ASSETS_PATH.exists():
        print("no output/assets.json; run `python -m pipeline.assets` to assign asset areas")
        return 0
    rows = assign_asset_areas()
    print(f"\nasset areas (counted assets; area of the most advanced trial):")
    print(f"{'company':<12} {'assets':>6} {'w/ area':>7} {'multi-area':>10} {'fallback':>8} {'tie':>4} {'none':>5}")
    for company in dict.fromkeys(r["company"] for r in rows):
        rs = [r for r in rows if r["company"] == company]
        print(f"{company:<12} {len(rs):>6} {sum(1 for r in rs if r['area']):>7} "
              f"{sum(1 for r in rs if len(r['areas_seen']) > 1):>10} "
              f"{sum(1 for r in rs if r['area'] and 'fallback' in r['area_basis']):>8} "
              f"{sum(1 for r in rs if r['area_basis'].startswith('unresolved')):>4} "
              f"{sum(1 for r in rs if r['area_basis'].startswith('no trial')):>5}")
    print(f"wrote {ASSET_AREAS_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
