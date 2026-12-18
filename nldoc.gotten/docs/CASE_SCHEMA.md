# JSONL case schema for any curated Spanish/English natural-language corpus

A case is one JSON object on one line. Import with:

```bash
python nldoc.gotten/tools/import_cases.py --jsonl cases.jsonl --out nldoc.gotten/model/mrcases
```

Each record must define `language` (`es` or `en`), `mrId` (one of the 11 IDs), `sourceText`, `followupText`, and `edits` for structural MRs. An optional `controlText` is **required for MR4–MR7**. Text and edits are independent of particular corpus or spaCy model.

Example MR2 input (illustrative, not automatically validated):

```json
{"caseId":"mycorpus-021-mr2","familyId":"mycorpus-021","dataset":"mycorpus","documentId":"doc021","language":"es","mrId":"mr2_numeros","sourceText":"La entrada cuesta 15 euros.","followupText":"La entrada cuesta 25 euros.","edits":[[18,20]],"mutationApplied":true,"transformationValid":false,"notes":"Check grammatical context before approval"}
```

`edits` are **zero-based, half-open character offsets in the FOLLOW-UP text**, not byte offsets or spaCy token indices. Insertions can have zero-width spans `[k,k]`. `TextEdit` and `MutationEvidence` can also hold lexical replacement/synset, Zipf values, type, intensity, seed, generation algorithm and review provenance.

Example semantic MR4 input:

```json
{"caseId":"mycorpus-022-mr4","language":"en","mrId":"mr4_antonimos","sourceText":"The room is bright.","controlText":"The space is bright.","followupText":"The room is dark.","mutationApplied":true,"transformationValid":false,"judgeControl":0.0,"judgeContrast":0.0,"judgeDelta":0.05,"judgeApproved":false,"judgeModel":"sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"}
```

The example judge scores of zero mean *not scored*. Use `tools/score_judge.py` (separate optional install of sentence-transformers and torch) to generate independently pinned scores; then review context, approve the mutation, verify margin and explicitly set `judgeApproved=true` and `transformationValid=true` in the XMI. **Do not approve an unknown judge outcome.** The importer never infers human review from a plausible MR name.

Optional metadata: `caseId`, `familyId`, `corpusId`, `documentId`, `dataset`, `datasetVersion`, `sampleId`, `licence`, `sourceURI`, `split`, `generator`, `generatorVersion`, `reviewer`, `reviewDate`, `lexicalChanges`, `intensity`, `seed`, `judgeModel` and `notes`.

Each file exports one `nldoc:MetamorphicCase` with two/three contained `TextVariant` objects, a structured `MutationEvidence` and optional `JudgeEvidence`. The active `model/mrcases` directory is empty until cases are approved; the 22 *unreviewed* examples are in `model/illustrative_unreviewed`; do not infer experimental scores or correctness from their presence.
