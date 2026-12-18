# nldoc.gotten — independent EMF + mrDSL metamorphic NLP model (21 November 2026)

This project is a **standalone Gotten/mrDSL specification** of the metamorphic properties investigated in `tfg-main-21-11-2026.zip`. It **does not import the TFG Python metamorphic oracles**, and there are **no `MRPass` or `MRApplicable` output features**. `nldoc.processor` uses spaCy only to obtain observable annotations, map aligned token/entity evidence and calculate raw document similarities. **The actual MR assertions are written in `src/nldoc.gotten`** and serialised in `model/nldoc.model`.

This is an independently reconstructed model of the *documented* MR semantics. It is **not yet established to be operationally or scientifically equivalent** to the TFG implementation until Eclipse/Gotten evaluation and a differential study on the same approved cases are completed.

## Where to look

| File | Purpose |
|---|---|
| `model/nldoc.ecore` | EMF metamodel: `MetamorphicCase`, source/follow-up/control, mutation edits, lexical and semantic evidence, provenance, optional reference structure and output traces |
| `src/nldoc.gotten` | 11 **real mrDSL** input conditions and output assertions |
| `model/nldoc.model` | Corresponding EMF/XMI serialisation of the Gotten environment |
| `model/illustrative_unreviewed/` | 22 self-contained example cases: 11 MRs × 2 languages; **unreviewed**, deliberately ineligible |
| `model/mrcases/` | Active Gotten repository, deliberately empty until cases are scientifically approved |
| `tools/import_cases.py` | Load curated transformed examples from any ES/EN text corpus (no TFG imports) |
| `tools/score_judge.py` | Optional *independent* multilingual semantic judge, pinned model/revision, score-only |
| `tools/mr_contract.json` | Named input/output feature/relationship contract shared with the bridge |
| `validate_assets.py` | Static Ecore, EMF model, mrDSL and source/negative-case expression consistency checks |
| `docs/CASE_SCHEMA.md` | Input JSONL and XMI schemas, examples, validation contract |
| `docs/INTEGRATION.md` | Full execution and oracle architecture, compatibility and known limitations |
| `model/paired_examples_2026/` | Archived **old** source/follow-up pairs, incompatible with new root; excluded from Gotten discovery |

## Metamorphic semantics

`MetamorphicCase` is **one complete experiment**, not one text. It contains `source`, `followup`, and optional `control` (for MR4–MR7). A registered input mutation contains zero or more character-edit spans, lexical provenance, intensity and seed. An independent judge may provide control/contrast scores and review status. Both language models and corpus contents are separate inputs, with no hardcoded sample text in the EMF classes.

For **MR1a, MR1b, MR2, MR3, MR8, MR9, MR10**, the extraction layer aligns tokens on spaCy-observed surface strings, normalising appropriately and ignoring whitespace-only tokens. It exposes **paired sets** keyed by source token index. In mrDSL, Gotten compares:

- `ComparedPosSource == ComparedPosFollowup` for *every aligned token*, including substitutions.
- `ComparedDepsSource == ComparedDepsFollowup` for equal/perturbed tokens, **not substituted** tokens.
- `ComparedHeadsSource == ComparedHeadsFollowup` for equal/perturbed tokens whose heads are aligned, translating head indices across alignments.
- Two **bidirectional** entity-projection comparisons, with matching span boundaries and NER labels, for MR1a, MR1b and MR8 only.

An antecedent additionally requires curator-approved applicability, successful mutation, a POS/dependency capable spaCy pipeline and at least one aligned token. Entity MRs require NER. The extracted `AlignedCount`, `UnalignedSource`, `UnalignedFollowup`, lemma, OOV, noun-chunk and token counts are additional diagnostics, not alternative pass/fail oracles.

For **MR4–MR7**, the case stores all three texts and independent judge evidence. The **mrDSL antecedent** requires `JudgeApproved`, judge margin `(JudgeControl - JudgeContrast) >= JudgeDelta` (default δ=0.05), and available document vectors. Its **mrDSL assertion** is `SimilarityControl > SimilarityContrast` (strict). The extractor calculates cosine similarities of spaCy `Doc.vector`; no external judge is invoked inside the SUT adapter and the judge never compares spaCy outputs to establish validity.

| ID | Natural-language mutation | Output property |
|---|---|---|
| MR1a | Insert spaces, k=1,2,4,8 | Token POS/DEP/head + aligned NER invariant |
| MR1b | Case change, k=1,2,4,all | Case-folded token alignment + NER invariant |
| MR2 | Same-digit-length number replacement | Aligned token POS; structure unchanged where not substituted |
| MR3 | Contextual synonym substitution, k=1,2,3 | Substituted POS + unchanged aligned context structure |
| MR4 | Synonym control vs antonym contrast | Relative semantic similarity |
| MR5 | Same-sense vs other-sense polysemy triplet | Relative semantic similarity |
| MR6 | Synonym control vs negated contrast | Relative semantic similarity |
| MR7 | Technical vs literal-sense ambiguity triplet | Relative semantic similarity |
| MR8 | Spanish removed accents / English adjacent-character typo, 25/50/75/100% | Normalised token alignment + aligned NER invariant |
| MR9 | Spanish al/del expansion; English contraction expansion | POS and contextual structure for comparable tokens |
| MR10 | Lower-frequency synonym, Zipf difference ≥1.5 | POS and contextual structure; Zipf/OOV are diagnostics |

**Important:** the input schema can represent the specific mutation details, but a user-supplied `operator` label does not *prove* that the transformed text satisfies the linguistic preconditions. Contextual validity must be reviewed (or independently validated by a future domain-specific generator) before `transformationValid=true`.

## Run and validate

Import `nldoc.gotten` and `nldoc.processor` into the **same** Eclipse workspace. Enable Gotten, EMF and mrDSL tooling. The Gotten file declares `/nldoc.gotten/model/mrcases`; place **only approved cases** there. The illustrative cases are kept separately in `/nldoc.gotten/model/illustrative_unreviewed` to prevent vacuous reported passes. Use a supported Java 21 Eclipse runtime for `nldoc.processor` and set `nldoc.processor/data/config.txt` (no `-D` properties).

```bash
python nldoc.gotten/validate_assets.py
python -m unittest discover -s nldoc.processor/tests -v
python nldoc.gotten/tools/import_cases.py --jsonl approved_cases.jsonl --out nldoc.gotten/model/mrcases
```

For MR4–MR7, optionally compute independent judge scores before approval:

```bash
python nldoc.gotten/tools/score_judge.py --cases nldoc.gotten/model/illustrative_unreviewed
```

The scorer does **not** automatically approve the cases. A source/contrast/control triple with a judge margin below δ must be treated as **inapplicable**, never as a passed MR. Filter failed antecedents from coverage statistics: by the semantics of logical implication, a false antecedent produces a vacuously true relation, not an executed test.

## Scope and limitations

- **Corpus-agnostic schema:** no fixed sentences or corpora, with provenance, document IDs and optional annotations. The provided executable spaCy pipelines are the ES/EN models from the TFG; extension to other languages requires configuring a language-compatible pipeline and adapting MR8/MR9 transformations.
- The structural alignment, equality checks and relative similarity formulas were reconstructed from `tfg-main/docs/catalogo_mr.md`. They are not calls to any `tfgmt` function.
- MR10's frequency/OOV **metadata** is present but the importer **does not independently calculate or certify** its Zipf reduction. That is an input-generation precondition, not a test output oracle.
- Full Gotten IDE parsing/code generation and execution against downloaded production spaCy models were not performed in this headless environment; static XML verification, synthetic behavioural tests and a Java 21 bridge smoke test were performed.
- `tools/legacy_tfg_compat/` contains archived legacy TFG-based exporters **only to preserve provenance**, not as part of this runtime architecture; their outputs use the old case schema and require migration before import.

See `docs/INTEGRATION.md` for exact transformation coverage and review requirements.

## Migration advisory: `Unexpected root EClass ... Corpus` (2026-11-21)

This project retains legacy `Corpus` models for reproducibility, but the active
`model/mrcases` repository must contain **only** `MetamorphicCase` roots. If
Eclipse reports `Unexpected root EClass: Corpus`, run:

```bash
python nldoc.gotten/tools/check_active_cases.py
python nldoc.gotten/tools/check_active_cases.py --quarantine
python nldoc.gotten/tools/migrate_legacy_cases.py
```

The check identifies old files; `--quarantine` *moves* them outside the
Gotten source model directory; migration writes 22 **unreviewed** reconstructed
cases to `model/migrated_unreviewed` and never directly enables them. Recheck
source/follow-up spans, applicability and (for MR4-7) judge data before
promoting any case. Updating the project does not automatically remove files
already present in the user's workspace. See `ROOT_CLASS_MIGRATION_FIX.md` in
the complete download for Eclipse-specific recovery instructions.
