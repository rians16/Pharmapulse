# Stage 7: GSK investor-relations pipeline vs PharmaPulse output

Compared on 2026-12-05. No fixes applied; this report only describes the
differences and their causes.

**Sources**

- GSK: the "3Q2026 pipeline list" spreadsheet linked from
  <https://www.gsk.com/en-gb/innovation/pipeline/>. It has 101 rows (one per
  drug and indication), covering **61 distinct drugs** by compound code.
  The same file also has a 2Q 2026 tab, used once below.
- PharmaPulse: `output/assets.json`, `output/pipeline_assets.csv` and
  `curation/unmatched_drugs.csv`. These were built from the trial cache
  fetched on 2026-12-05 (interventional trials with a site in the US,
  Canada or Mexico, filed under GSK's curated sponsor names).
- For GSK drugs with no trial in the cache, the ClinicalTrials.gov API was
  searched by compound code (and generic name where there is one), with
  no country filter.

**How drugs were matched:** by compound code with spaces and hyphens
removed (e.g. `GSK3511294`, `VH4524184`), by any code GSK gives in
brackets (`TSR-042`, `AL101`), and by generic name. The tool's own names
were searched across all its name fields.

## Headline

| | Drugs |
|---|---|
| On GSK's list | 61 |
| Also in the tool's GSK pipeline | **22** |
| On GSK's list but not in the tool's pipeline | 39 |
| In the tool's GSK pipeline (34 entries) but not on GSK's list | 10 |
| Extra pipeline entries caused by double counting | 2 |
| Matched drugs whose phase disagrees | 2 |
| GSK drugs also counted for another company | 0 |

The tool finds about a third of GSK's published pipeline.

The two biggest causes of the gap:
- **Drugs with no trial in the cache (23 of the 39).** For 16 of these,
  the registry has no trial under the compound code at all. These are
  mostly vaccines and new Phase 1 drugs.
- **The "ongoing trial" rule (8).** The drug's North American trials are
  finished, even though GSK still lists the program as active.

## 1. GSK drugs the tool does not have in its pipeline (39)

### 1a. Found, but the tool says "no ongoing trial" (8)

The drug is in the cache and counted as GSK's, but none of its North
American trials is currently recruiting or active. Either the program
continues outside North America, or the next trial isn't registered yet,
or the drug's trials are split across several name fragments and the
fragment with the live trial isn't the one counted.

| GSK code | Drug | GSK phase | What the tool has |
|---|---|---|---|
| GSK5464714 | camlipixant | Phase II (IBS) | Fragment `gsk5464714- camlipixant` counted, 1 trial, Phase 1, no ongoing trial. The 4 trials under the generic name `camlipixant` are in the review queue (no ownership evidence). |
| GSK1265744 | cabotegravir | Phase III | Split into 10+ entries (`gsk1265744`, `gsk1265744 na salt`, `… nanomilled`, `… new 1` …), none with an ongoing trial. 16 trials under `cabotegravir` are in the queue (no ownership evidence). |
| GSK3228836 | bepirovirsen | Registration | `gsk3228836` counted, 4 trials, Phase 2, no ongoing trial. 8 trials under `bepirovirsen` are in the queue (no ownership evidence). |
| GSK1437173 | Shingrix (new use: cardiovascular events) | Phase III | Three zoster-vaccine names counted at Phase 3, none with an ongoing trial. The new cardiovascular-events trial isn't in the cache. |
| GSK4382276 | mRNA seasonal flu | Phase III | `flu mrna` counted at Phase 2, no ongoing trial. Ten `gsk4382276a level N` dose arms excluded as possible duplicates. |
| GSK3772701 | malaria | Phase I | Counted, 1 completed trial |
| GSK3882347 | urinary tract infection | Phase I | Counted, 1 completed trial |
| GSK3965193 | hepatitis B | Phase I | Counted, 1 completed trial |

**Cause:** the ongoing-trial rule (your Stage 5 choice). It is made worse
by name fragmentation: the generic name and the code name aren't joined,
so the trials that would keep the drug active sit in the review queue.

### 1b. Marketed (1)

| GSK code | Drug | GSK phase | Tool |
|---|---|---|---|
| GSK1550188 | belimumab (Benlysta), new lung-disease uses | Phase III | Highest phase is Phase 4, so the tool treats it as marketed and leaves it out of the pipeline (your Stage 5 choice). |

**Cause:** by design, the tool counts one entry per drug, not per
indication, so new uses of a marketed drug drop out. GSK lists those new
uses as pipeline.

### 1c. In the review queue for lack of ownership evidence (4)

| GSK code | Drug | GSK phase | Tool |
|---|---|---|---|
| GSK6519754 | efimosfermin alfa (in-licensed) | Phase III | 6 trials, queue: no ownership evidence. The trial records don't carry a GSK code. |
| GSK5733584 | mocertatug rezetecan (in-licensed) | Phase III | 6 trials, queue: no ownership evidence |
| AH3365 | salbutamol, low-carbon inhaler | Registration | Queue as `albuterol/salbutamol` (a combination name, 11 trials) and `salbutamol as needed` (no ownership evidence). The code AH3365 isn't an accepted prefix. |
| GSK3536829 | Men B vaccine (Bexsero) | Phase III | `bexsero` in the queue (no ownership evidence); other Men B names in the queue as combinations |

**Cause:** ownership needs a company code prefix, an alias or your
approval. In-licensed drugs are usually registered under their generic
name or the partner's code, so they never pick up a GSK code.

### 1d. Excluded as weak evidence (2)

| GSK code | Drug | GSK phase | Tool |
|---|---|---|---|
| GSK3985771 | niraparib (Zejula), glioblastoma | Phase III | 56 trials, excluded because ownership rests on one GSK code mentioned once in another field. Its highest phase is Phase 4, so it would count as marketed anyway. |
| GSK2857914 | belantamab (the antibody without the drug payload) | Phase I | One trial (NCT05714839). The `belantamab` entry is excluded on the same weak-evidence rule. |

**Cause:** the weak-evidence exclusion from Stage 3 ("if you can't place
it, exclude it").

### 1e. Combination name (1)

| GSK code | Drug | GSK phase | Tool |
|---|---|---|---|
| GSK5637608 | daplusiran + tomligisiran | Phase II | In the queue as `daplusiran/tomligisiran level 1/2` (combination names are never split; Stage 3 rule) |

### 1f. Registered, but with no North American site (5)

| GSK code | Drug | GSK phase | Registry (all countries) |
|---|---|---|---|
| GSK4347859 | lupus | Phase I | 1 trial, United Kingdom only |
| GSK4528287 | inflammatory bowel disease | Phase I | 1 trial, United Kingdom only |
| GSK4024484 | malaria | Phase I | 1 trial, United Kingdom only |
| GSK3036656 | ganfeborole, tuberculosis | Phase II | 8 trials, Africa and Europe, none in North America |
| BVL-GSK3729098 | alpibectir, tuberculosis | Phase II | 3 trials, Africa; lead sponsors include BioVersys and academic groups |

**Cause:** the North America filter (your Stage 1 choice).

### 1g. Registered under a sponsor name that isn't in `sponsors.json` (2)

| GSK code | Drug | GSK phase | Registry |
|---|---|---|---|
| GSK6739059 | zidesamtinib | Registration | 2 trials, lead sponsor Nuvalent Inc., with North American sites |
| GSK6739060 | neladalkib | Registration | 4 trials, lead sponsor Nuvalent Inc. (one with TRIANA Biomedicines), with North American sites |

**Cause:** GSK lists these as its own, but the registry still files them
under Nuvalent, which isn't one of GSK's curated sponsor names. This is
the "acquired company under its old name" case.

### 1h. No trial in the registry under the compound code (16)

GSK6582701, GSK6759821, GSK6792070, GSK6792538, GSK6855547 (Phase I
drugs); GSK4424989, GSK4425689, GSK6015384, GSK5459248 (pneumococcal,
adults and children), GSK5475152, GSK5893818 (Phase I, mostly vaccines);
GSK4077164, GSK4396687, GSK5102188 (Phase II vaccines); GSK4178116,
GSK4406371 (Phase III varicella and MMRV vaccines).

**Cause:** the API returns nothing for these codes. Possible reasons:
- Trials not yet registered (likely for the newest Phase I codes).
- Vaccine trials registered under descriptive names ("Varicella vaccine
  new seed") rather than codes. These can't be matched by code; some may
  be in the review queue under such names.
- Trials registered only outside ClinicalTrials.gov.

This wasn't investigated further.

## 2. Entries in the tool's GSK pipeline that GSK doesn't list (10)

| Tool entry | Tool phase | Ongoing trial that keeps it in | Cause |
|---|---|---|---|
| Ofatumumab | Phase 3 | NCT01361711: academic leukaemia trial started 2011, still "active, not recruiting"; GSK is a collaborator | Old registry entry still open; collaborator role counts |
| Feladilimab | Phase 3 | NCT04126200 (belantamab mafodotin platform study, started 2019) and one other | Drug is one arm of a still-open platform or umbrella trial |
| Belrestotug | Phase 3 | NCT04446351, NCT05277051, NCT05565378 | Same: arms in open multi-drug trials |
| Cobolimab | Phase 2 | NCT04446351, NCT04655976, NCT06238635 | Same |
| GSK6097608 | Phase 2 | NCT04446351 (started 2020, active, not recruiting) | Same |
| GSK3174998 | Phase 1 | NCT04126200 | Same |
| TSR-033 | Phase 1 | NCT02817633 (AMBER, started 2016, active, not recruiting) | Same |
| GSK4418959 | Phase 1 | NCT06710847 (started Dec 2024, active, not recruiting) | Registry still shows a trial running; GSK's Q3 list doesn't include the drug |
| GSK2256098 (FAK inhibitor) | Phase 2 | NCT02523014: academic meningioma trial started 2015, recruiting; GSK only a collaborator | Collaborator role counts; drug isn't in GSK's own pipeline |
| GSK4527226 (AL101) | Phase 2 | NCT07105709 (Alzheimer's open-label extension, recruiting) | On GSK's **2Q 2026** list as nivisnebart but gone from 3Q. The extension trial keeps it alive in the registry. |

**Causes:**
1. "Active, not recruiting" status lingers for years on long-running
   platform and umbrella trials. It keeps every drug in them counted as
   ongoing, even after GSK has dropped the drug.
2. Collaborator-only trials (academic studies GSK supports) count the
   same as GSK-led ones. You chose to fetch collaborator trials in Stage 1.
3. The registry lags GSK's own announcements.

## 3. Double counting inside the tool

| Drug | Tool entries | Cause |
|---|---|---|
| VH4524184 | `VH4524184` (Phase 2), `VH4524184 Formulation A SC` and `… Formulation B SC` (Phase 1) | Formulation labels aren't stripped by name clean-up, so each formulation is a separate drug. Adds **2** extra pipeline entries. |
| risvutatug rezetecan / GSK5764227 | Code entry counted (3 trials); generic-name entry (5 trials, including the Phase 3s) excluded as weak evidence | Not double counted, but split, so the counted entry shows the wrong phase (see section 4) |
| cabotegravir, VH4011499, RSV vaccine, mRNA flu, Shingrix | Several entries each (formulations, salts, dose levels) | Same fragmentation; none of these are in the pipeline today, so the totals aren't inflated |

**Partners:** none of GSK's 61 drugs is counted for another company.
Some appear in other companies' review queues because those companies
collaborate on trials (belantamab mafodotin for Sanofi and Lilly,
dostarlimab and niraparib for Lilly and Roche). They aren't counted
because there's no ownership evidence for those companies, so no drug is
attributed to both partners.

## 4. Phase disagreements among the 22 matched drugs

The registry has no "Registration" phase, so a drug GSK lists at
Registration shows as Phase 3 in the tool. That's expected and not
counted as a disagreement (dostarlimab, belantamab mafodotin,
depemokimab, the RSV vaccine).

| Drug | GSK phase (highest) | Tool phase | Cause |
|---|---|---|---|
| GSK5764227 (risvutatug rezetecan) | Phase III | Phase 2 | The Phase 3 trials name the drug by its generic name, and that entry is excluded as weak evidence. The counted code-name entry only has Phase 1/2 trials. |
| momelotinib (Ojjaara) | Phase II (new uses only) | Phase 3 | The drug is already approved, but it has no Phase 4 trial in the cache, so the tool sees its old Phase 3 approval trials (two still active) and counts it as a Phase 3 pipeline drug. GSK lists only the new Phase II uses. |

The other 20 agree, taking Registration as Phase 3.

**Area note:** RPT904 (GSK's ozureprubart, food allergy, Phase II) is
matched but has no therapeutic area. Its conditions split evenly between
Allergy ("Ig-E Mediated Food Allergy") and Autoimmune/Immunology
("Immune System Diseases"), and the tie leaves it unassigned. So it's
pipeline but outside the totals.

## 5. What this means for the numbers

The tool's GSK pipeline count is 34. Of those:
- 22 are real current GSK drugs.
- 2 are duplicate VH4524184 formulations.
- 10 are drugs GSK no longer lists.

Meanwhile 39 of GSK's 61 listed drugs are missing. Any risk-weighted
figure for GSK would therefore rest on a set that overlaps only about
two-thirds with GSK's own and misses most of its vaccines and in-licensed
late-stage drugs.

The causes, roughly by how many drugs each affects:

| Cause | Drugs affected | Where it comes from |
|---|---|---|
| Not registered under the compound code / registered elsewhere | 16 | Registry coverage |
| Ongoing-trial rule plus name fragmentation | 8 (missing) | Stage 5 choice, Stage 3 matching |
| Stale "active" platform trials and collaborator-only trials | 10 (extra) | Registry status, Stage 1 choice |
| No ownership evidence (in-licensed, generic-name-only) | 4 | Stage 3 ownership rule |
| North America filter | 5 | Stage 1 choice |
| Acquired company's sponsor name not curated (Nuvalent) | 2 | `sponsors.json` |
| Weak-evidence exclusion | 2 | Stage 3 rule |
| Marketed drug with new uses | 1 | Stage 5 choice |
| Combination name not split | 1 | Stage 3 rule |
| Formulation labels not stripped | 2 (extra) | Stage 3 name clean-up |

## 6. After the fixes (2026-12-05, later the same day)

Five fixes were applied after this comparison:

1. **Name merging.** A bare compound code and another name are joined
   when a trial record lists one as another name of the other, in an
   intervention no other drug in the trial shares the name with. All 213
   merges are listed in `curation/auto_merges.csv`, and pairs can be vetoed
   with `do_not_merge` in `drug_aliases.json` (three wrong pairs are
   already vetoed). GSK's own list also supplied 22 code-to-generic aliases
   and six ownership approvals in `owned_drugs.json`: efimosfermin alfa,
   mocertatug rezetecan, camlipixant, salbutamol, niraparib and belantamab.
2. **Design labels stripped** from names: "Formulation A", "Part B",
   "cohort 3", "ISA", salt and form letters on codes ("GSK3862995B").
3. **Nuvalent added** as a GSK sponsor name, with the NVL code prefix.
4. **Stricter "ongoing" rule.** Only trials led by the company count, and
   an "active, not recruiting" trial that started more than 5 years ago
   doesn't.
5. **Unweighted ranking** added to the dashboard's Pipeline page.

Rerunning the same comparison:

| | Before | After |
|---|---|---|
| GSK drugs in the tool's GSK pipeline | 22 of 61 | **28 of 61** |
| Tool pipeline entries not on GSK's list | 10 | **7** |
| Duplicate pipeline entries | 2 | 0 |
| Tool's GSK pipeline size | 34 | 35 |

**Still missing (33):**
- 21 have no trial in the cache: not registered under their code, or no
  North American site (sections 1f and 1h). The fixes can't reach these.
- 4 are now recognised as **marketed**, so they fall out of the pipeline
  by design: belimumab, niraparib, cabotegravir (now joined to its 30
  trials) and salbutamol. GSK lists new uses of these.
- 5 have no ongoing company-led trial in North America: the RSV and
  shingles vaccines, and three Phase I drugs.
- 3 are counted but not in the pipeline for other reasons (no current
  trial matched), as in section 1a.

**Still extra (7):**
- Gepotidacin: approved, but no Phase 4 trial, so it reads as Phase 3.
- Belrestotug, cobolimab, nelistotug: arms in GSK-led trials that started
  after 2021, so the 5-year cutoff doesn't remove them.
- GSK4527226: dropped from GSK's Q3 list, extension trial recruiting.
- GSK4418959: active trial, not on GSK's list.
- NVL-330: Nuvalent's HER2 drug. Probably GSK's GSK6855547 (GSK's list
  describes a brain-penetrant HER2 inhibitor), but no record links the
  two names, so it isn't merged.

**New phase disagreement:** zidesamtinib reads as Phase 1 while GSK lists
it at Registration. Its only North American trial is registered as Phase
1/Phase 2, which counts as the lower phase (the Stage 3 rule).
