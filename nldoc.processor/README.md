# nldoc.processor — standalone spaCy observation bridge for Gotten (v3)

This Eclipse project is the execution adapter for `nldoc.gotten`. It **no longer imports** `tfgmt.pipeline`, `tfgmt.oraculos`, `tfgmt.juez` or any other TFG Python modules. It **does not compute relation truth, pass/fail or applicability**. Gotten evaluates the 11 properties declared in `nldoc.gotten/src/nldoc.gotten`.

## Architecture

- `nlp_gotten_adapter.py` loads a self-contained `nldoc:MetamorphicCase` XMI resource and processes its source/follow-up and optional control through one configured spaCy pipeline.
- It performs **token alignment and evidence projection** to expose comparable POS/DEP/head/NER **observation sets** on which mrDSL can operate. Token alignment and projection are data preparation, not the MR assertions. `--output` additionally records full raw token/NER/chunk/alignment traces for audit.
- For semantic triplets it exposes two raw `Doc.vector` cosine scores. The separate judge scores and approvals reside in the EMF *input case*, never inside the SUT oracle.
- `NlpGottenBridge.java` marshals 29 typed features through Base64 and wire format `NLP_GOTTEN_V3`.
- `NldocProcessor.java` implements the Gotten processor API, snapshots live EMF resources, runs the Python bridge, retains a digest/config-aware cache, and passes feature values to Gotten.
- `NldocConfig.java` reads `data/config.txt`; no Java system properties or TFG location are required.

## Configuration (edit in this project)

```ini
# nldoc.processor/data/config.txt
python.executable=python
adapter.path=nlp_gotten_adapter.py
spacy.model=es_core_news_sm
audit.directory=
timeout.seconds=180
```

Path values may be absolute or relative to `nldoc.processor`, including Windows paths. The configured Python interpreter must have `spacy` and `numpy` installed, together with the chosen **downloaded** spaCy language model, e.g.:

```bash
python -m pip install -r nldoc.processor/requirements.txt
python -m spacy download es_core_news_sm
python nldoc.processor/nlp_gotten_adapter.py --xmi nldoc.gotten/model/illustrative_unreviewed/es_mr1a_espacios.model --model es_core_news_sm --output audit.json
```

Java 21 (Eclipse plugin execution):

```bash
mkdir -p out
javac -d out nldoc.processor/src/nldoc/processor/run/NldocConfig.java nldoc.processor/src/nldoc/processor/run/NlpGottenBridge.java
java -cp out nldoc.processor.run.NlpGottenBridge nldoc.gotten/model/illustrative_unreviewed/es_mr1a_espacios.model es_core_news_sm
```

Run these commands from the workspace root. The `NldocProcessor.java` class also needs the installed Gotten and Eclipse EMF runtime bundles to compile and execute fully.

## Feature contract

The 29 output features are specified in `nldoc.gotten/tools/mr_contract.json` and exactly reflected in the generated Gotten model, mrDSL, bridge and adapter. The primary comparable sets are:

- `ComparedPosSource`, `ComparedPosFollowup`
- `ComparedDepsSource`, `ComparedDepsFollowup`
- `ComparedHeadsSource`, `ComparedHeadsFollowup`
- `SourceEntitiesProjected`, `FollowupEntitiesInTarget`
- `FollowupEntitiesProjected`, `SourceEntitiesInOrigin`

The remaining features are guards (`HasPOS`, `HasDependencies`, `HasNER`, `HasDocumentVectors`, `HasAlignedTokens`), two raw semantic similarities, alignment counts, latency, lemma/OOV/noun chunk diagnostics and token counts. Sets are always `Set<String>` (not ordered lists), integers use `Integer`, doubles use finite `Double`, and flags use `Boolean`.

**No `MRPass`, `MRApplicable`, `MRReason` or `MRDetail`:** such features would delegate the metamorphic oracle outside Gotten and violate the purpose of the new mrDSL specification.

## Verification

```bash
python -m unittest discover -s nldoc.processor/tests -v
python nldoc.gotten/validate_assets.py
```

Validation covers malformed/missing metadata, example XMI, 11 serialized Gotten formulas, incorrect POS, dependencies, head and NER, semantic ranking, transport types and Java configuration. The smoke tests use `spacy.blank()` and synthetic documents: **they do not establish performance, coverage or scientific agreement with the TFG on real models**.

For experiment setup, supported spaCy pipelines in the current Python adapter are `es_core_news_sm/md/lg`, `en_core_web_sm/md/lg`, `es_dep_news_trf` and `en_core_web_trf`. Some trf models have no NER or document vector; the relevant mrDSL guards make these cases ineligible. Restrict experimental comparisons to the supported model/MR combinations and record exclusions explicitly.

## Legacy instance compatibility (2026-11-21)

`NldocProcessor.requireCase()` rejects `nldoc:Corpus` roots by design; mrDSL
now evaluates a self-contained `nldoc:MetamorphicCase` and cannot pair old
source/follow-up `Corpus` files at runtime. The error now points to
`nldoc.gotten/tools/migrate_legacy_cases.py` and
`nldoc.gotten/tools/check_active_cases.py`. Do not loosen the Java root check:
that would conceal incompatible input semantics. In the Eclipse workspace,
move any legacy `Corpus` files out of `nldoc.gotten/model/mrcases`, refresh
both projects and rebuild. See `ROOT_CLASS_MIGRATION_FIX.md` in the complete
package.

## Windows Eclipse runtime setup and language-specific models (2026-11-21)

An Eclipse `NLP adapter failed: No module named 'spacy'` error means the exact
Python executable selected in `data/config.txt` does not have spaCy available.
This is a local runtime dependency failure, **not a failed metamorphic relation**.
If you have Python 3.12 installed, from your Eclipse workspace in PowerShell:

```powershell
py -0p
py -3.12 -m venv .\nldoc.processor\.venv
.\nldoc.processor\.venv\Scripts\python.exe -m pip install -r .\nldoc.processor\requirements.txt
.\nldoc.processor\.venv\Scripts\python.exe -m spacy download es_core_news_sm
.\nldoc.processor\.venv\Scripts\python.exe -m spacy download en_core_web_sm
```

Edit `nldoc.processor/data/config.txt` (no Java `-D` flags):

```ini
python.executable=.venv/Scripts/python.exe
adapter.path=nlp_gotten_adapter.py
spacy.model.es=es_core_news_sm
spacy.model.en=en_core_web_sm
audit.directory=
timeout.seconds=180
```

Set the required pipelines for your experiment; install any additional `md`,
`lg` or `trf` models explicitly. Each `MetamorphicCase.language` selects the
corresponding `spacy.model.es` or `spacy.model.en` value. The old single
`spacy.model=` configuration is accepted only for compatibility, and will
produce a **clear error** if applied to the wrong language. The Python adapter
continues to reject inconsistent model/language combinations.

Before rebuilding in Eclipse, run the read-only diagnostic:

```powershell
py -3.12 .\nldoc.processor\tools\diagnose_runtime.py
```

It verifies the configured interpreter, import of spaCy/NumPy, and availability
of both configured pipelines. After it succeeds, refresh/rebuild the Eclipse
projects. Ensure `nldoc.gotten/model/mrcases` contains only approved
`MetamorphicCase` instances. The README's legacy migration instructions still
apply to any older `Corpus` instances.

**Technical caveat:** the requirements file pins NumPy 1.26.4, so prefer
Python 3.12 rather than Python 3.13+ for this specific reproducible setup.
The old Java bridge can still be used directly with an explicit model name;
for automatic language selection use `NldocProcessor` through Gotten.

## Malformed edit span (21 November 2026)

The adapter now identifies the exact `<mutation><edits>` entry and missing,
non-integer or out-of-range offsets instead of reporting only `Malformed edit
span`. Values must be **character offsets in the follow-up text**, not a JSON
span array. Diagnose/repair using `nldoc.gotten/tools/check_active_cases.py`
(`--repair-spans` creates backups and revokes unverified approvals). See
`EDIT_SPAN_ERROR_FIX.md` in the complete package.

## EMF zero-valued edit offsets (2026-11-21)

`TextEdit.start` and `TextEdit.end` are Ecore `EInt` features with default value `0`.
Java `Resource.save()` can omit those fields when an edit starts at character 0.
The Java bridge now identifies the temporary XMI via `--emf-serialized`; the
Python adapter restores the Ecore default **only for this temporary snapshot**.
Direct `.model` imports and `check_active_cases.py` remain strict about missing
attributes. No existing edit spans are rewritten, and no reviewer flags change.

If the checker says that 11 cases are valid and `--repair-spans` repairs 0, that
is expected. Do not run a span repair for this EMF serialization bug.
