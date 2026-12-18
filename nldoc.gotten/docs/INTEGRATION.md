# Independent nldoc metamorphic testing: technical integration

## Why the architecture changed

The previous bridge evaluated `tfgmt.oraculos` and sent Gotten `MRPass(c2)` — this was a Python-oracle proxy. The new architecture has one model instance `c1` per **complete MR test case**. `nldoc.processor` extracts SUT results and alignment evidence but cannot declare a metamorphic failure. `nldoc.gotten` declares the oracle in mrDSL and serialises it in `model/nldoc.model`.

**Data flow:** curator/importer JSONL → `MetamorphicCase` XMI → spaCy extraction (29 raw/comparable features) → Java Gotten processor → mrDSL input preconditions and output constraints → Gotten report. Optional independent semantic judge writes *input evidence*, before MR execution, never a Python verdict.

## Source/follow-up alignment

Following `tfg-main/docs/catalogo_mr.md`, the adapter:

1. Processes source and follow-up through the **same** spaCy model; preserves token order, character offsets, POS, dependency, head, NER spans/labels, lemmas, OOV and entity annotations in JSON audit.
2. Ignores whitespace-only tokens for alignment. Runs `difflib.SequenceMatcher(autojunk=False)` on normalized surfaces. Casefold (`str.lower`) for MR1b; accent-stripping that preserves ñ/ü for MR8 Spanish; identity for all other MRs, including MR8 English.
3. Assigns `equal`/`perturbed` alignment categories on equal keys (depending on overlap with recorded follow-up mutation spans). A same-length `replace` block is categorised as `substituted`; other nonmatching blocks have no paired tokens.
4. Builds **two sets of labelled observations** for every compared token category. Every aligned token contributes `sourceTokenIndex:POS`. Only equal/perturbed tokens contribute `sourceTokenIndex:DEP` and aligned-head entries, using translated source head indices.
5. Builds bidirectional comparable entity-span projections. Source entity `(start,end,label)` must exist at corresponding follow-up token positions and vice versa. Entities crossing unaligned tokens are not evaluated.
6. Leaves **all truth comparisons** to the mrDSL predicates over those sets. The Python code merely emits comparable data. Empty alignment, missing POS/DEP/NER, missing vectors and unreviewed cases fail their respective mrDSL input guards.

The Set presentation is deliberately *not* a naïve entity-name set: it includes **token-aligned exact spans and labels**. The Java wire protocol transmits Set<String> as null-delimited strings encoded in Base64; maps to Java `LinkedHashSet<String>`.

## Semantic triplets

MR4–MR7 require source, meaning-preserving control and meaning-changing contrast. A separate, approved judge records the two scores and independent model/revision. The original experiment's pinned multilingual judge revision is `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`, using margin δ=0.05. An optional scorer is provided and never approves cases automatically. Gotten's antecedent checks its margin, while the assertion compares **spaCy's** raw cosine similarities:

```text
input: ValidTransformation ∧ MutationApplied ∧ JudgeApproved ∧
       (JudgeControl − JudgeContrast >= JudgeDelta) ∧ HasDocumentVectors
output: SimilarityControl > SimilarityContrast
```

There is no arbitrary absolute SUT similarity threshold. `sm` models may have contextual tensors even without static vectors. `trf` models without `Doc.vector` do not run these MRs.

## Scope of EMF metamodel

`MetamorphicCase` links `TextVariant` source/follow-up/control, `MutationEvidence` (including zero-width `TextEdit`s, `LexicalChange` Zipf/source/target and `AlignmentOverride` audit records), external `JudgeEvidence`, `CorpusProvenance`, optional independent reference tokens/entities, and optional retained `NLPAnalysis`/`ObservedToken`/`ObservedEntity`/`ObservedChunk`/`AlignedToken` details. The Ecore also preserves the earlier `Corpus`→`Document`→`Section`→`Paragraph`→`Sentence`→`Token` hierarchy for migration, not Gotten execution.

The interpreter only accepts a `MetamorphicCase` root. The XMI `source.text` and `followup.text` are the literal texts sent to spaCy; Ecore reference tokens are not populated from SUT outputs. The runtime does not mutate the input case. The `--output` audit JSON records extracted observations and model provenance; optional `NLPAnalysis` EMF nodes are reserved to archive such traces in later tooling.

## Corpus and linguistic limitations

The **metamodel** can represent arbitrary natural language corpora and provenance. The supplied **adapter** currently supports only the ES/EN pipelines of this TFG. New languages need an appropriate spaCy model, a legitimate transformation set, and review of the language-dependent MR8 and MR9 strategies. The importer can accept any *curated* ES/EN JSONL records; it does not fabricate synonym/antonym/polysemy/ambiguity transformations.

Scientific comparability requires the same underlying corpus cases, intensities, seeds, contextual lexical applicability, model releases, missing-entity-pipeline exclusions and judge approval decisions as the TFG. The fixtures in `model/illustrative_unreviewed` are deliberately `transformationValid=false`; false antecedents must not be treated as successful executions. MR10 Zipf reduction is supplied as mutation evidence and should be checked independently; there is no Zipf calculation in the runtime.

**Outstanding validation:** open `src/nldoc.gotten` in Gotten's Xtext editor and regenerate or refresh `model/nldoc.model`; verify that the serialized expression AST is accepted by your exact Gotten build; check EMF/XMI loading, generated evaluator, CWD path resolution and the real downloadable spaCy pipelines. The included checks statically interpret the serialized Gotten rules and exercise positive/negative comparisons; they cannot substitute for that step.
