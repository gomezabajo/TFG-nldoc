#!/usr/bin/env python3
"""Migrate legacy nldoc:Corpus follow-up models to unreviewed MetamorphicCase XMI.

Each legacy follow-up must contain sourceText plus text (or there must be a paired
ORIGINAL Corpus). Never treat copied legacy transformationValid/judge evidence as
independent approval. Source files remain unchanged. The result must be reviewed
before being placed in model/mrcases, the active Gotten repository.
"""
from __future__ import annotations

import argparse
from difflib import SequenceMatcher
import re
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_cases import convert

NS = 'http://www.example.org/nldoc'
ACTIVE = PROJECT / 'model' / 'mrcases'
DEFAULT_INPUT = PROJECT / 'model' / 'paired_examples_2026'
DEFAULT_OUTPUT = PROJECT / 'model' / 'migrated_unreviewed'


def read_legacy(path: Path) -> ET.Element:
    root = ET.parse(path).getroot()
    if root.tag != f'{{{NS}}}Corpus':
        raise ValueError(f'{path}: expected legacy nldoc:Corpus, got {root.tag}')
    return root


def changed_spans(source: str, followup: str) -> list[list[int]]:
    """Compute follow-up character spans from token/whitespace edits.

    Original modifiedSpans is not trusted: early examples contain spans that
    do not cover the substitutions. These inferred spans are *unreviewed*.
    """
    token_re = re.compile(r'\S+|\s+')
    src = [(m.group(), m.start(), m.end()) for m in token_re.finditer(source)]
    dst = [(m.group(), m.start(), m.end()) for m in token_re.finditer(followup)]
    spans = []
    for opcode, _s1, _s2, t1, t2 in SequenceMatcher(
            a=[x[0] for x in src], b=[x[0] for x in dst], autojunk=False).get_opcodes():
        if opcode == 'equal':
            continue
        if t1 < t2:
            spans.append([dst[t1][1], dst[t2 - 1][2]])
        else:  # deletion: zero-width follow-up range
            pos = dst[t1][1] if t1 < len(dst) else len(followup)
            spans.append([pos, pos])
    return spans


def make_record(followup_path: Path, originals: dict[str, ET.Element] | None = None) -> dict:
    legacy = read_legacy(followup_path)
    if legacy.get('variantKind') != 'FOLLOWUP':
        raise ValueError(f'{followup_path}: expected variantKind=FOLLOWUP; '
                         'a single source Corpus cannot establish a metamorphic relation')
    source = legacy.get('sourceText', '')
    if not source and originals:
        original = originals.get(legacy.get('familyId', ''))
        if original is not None:
            source = original.get('text', '')
    followup = legacy.get('text', '')
    if not source.strip() or not followup.strip():
        raise ValueError(f'{followup_path}: missing original or follow-up text')

    notes = legacy.get('transformationNotes', '')
    original_spans = legacy.get('modifiedSpans', '')
    record = {
        'name': legacy.get('name') or followup_path.stem,
        'caseId': legacy.get('caseId') or followup_path.stem,
        'familyId': legacy.get('familyId') or followup_path.stem,
        'corpusId': 'legacy-corpus-migration',
        'language': legacy.get('language', ''),
        'mrId': legacy.get('mrId', ''),
        'sourceText': source,
        'followupText': followup,
        'controlText': legacy.get('controlText') or legacy.get('referenceText', ''),
        'edits': changed_spans(source, followup),
        'mutationApplied': legacy.get('mutationApplied', '').lower() == 'true',
        'transformationValid': False,  # ALWAYS reset: no verified provenance
        'judgeApproved': False,       # ALWAYS reset: no independently verified scores
        'judgeControl': 0.0,
        'judgeContrast': 0.0,
        'dataset': 'Legacy nldoc Corpus fixtures',
        'sampleId': legacy.get('caseId', ''),
        'generator': 'migrate_legacy_cases.py (migration only; no oracle)',
        'notes': (f'MIGRATED UNREVIEWED from {followup_path.name}. '
                  f'Original modifiedSpans={original_spans!r}; recomputed from text. '
                  f'Original notes={notes!r}. Review transformation, offsets, '
                  'semantics and judge evidence before use.'),
    }
    return record


def migrate(source: Path, output: Path) -> list[Path]:
    source = source.resolve()
    output = output.resolve()
    if output == ACTIVE.resolve() or ACTIVE.resolve() in output.parents:
        raise ValueError('Refusing to populate active model/mrcases with unreviewed migrations; '
                         'choose model/migrated_unreviewed, review each case, then copy approved ones')
    inputs = sorted(source.glob('*.model')) if source.is_dir() else [source]
    if not inputs:
        raise ValueError(f'No .model files found in {source}')
    originals: dict[str, ET.Element] = {}
    for p in inputs:
        root = read_legacy(p)
        if root.get('variantKind') == 'ORIGINAL':
            originals[root.get('familyId', p.stem)] = root
    followups = [p for p in inputs if read_legacy(p).get('variantKind') == 'FOLLOWUP']
    if not followups:
        raise ValueError('No FOLLOWUP Corpus models found; select the follow-up file or its directory')
    output.mkdir(parents=True, exist_ok=True)
    written = []
    for p in followups:
        record = make_record(p, originals)
        _id, doc = convert(record, 1)
        target = output / (re.sub('[^A-Za-z0-9_-]', '_', p.stem) + '.model')
        if target.exists():
            raise FileExistsError(f'Refusing to overwrite {target}; choose a clean output folder')
        doc.write(target, encoding='utf-8', xml_declaration=True)
        written.append(target)
    return written


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=DEFAULT_INPUT,
                        help='legacy FOLLOWUP .model file or directory of Corpus source/follow-up files')
    parser.add_argument('--out', type=Path, default=DEFAULT_OUTPUT,
                        help='unreviewed output folder; active model/mrcases is forbidden')
    args = parser.parse_args(argv)
    try:
        converted = migrate(args.input, args.out)
    except (ValueError, FileNotFoundError, FileExistsError, ET.ParseError, KeyError) as exc:
        parser.error(str(exc))
    print(f'Migrated {len(converted)} unreviewed cases to {args.out}. '
          'They have not been approved and are NOT active Gotten cases.')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
