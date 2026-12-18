#!/usr/bin/env python3
"""Validate ALL active MetamorphicCase metadata before Eclipse's Gotten build.

Read-only by default. --repair-spans rewrites ONLY models with malformed or
missing edit offsets, derives follow-up character spans from the paired texts,
creates a backup and REVOKES unverified transformation/judge approval.
--quarantine moves invalid models (no deletion); use it for other errors.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
from pathlib import Path
import os
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

PROJECT = Path(__file__).resolve().parents[1]
WORKSPACE = PROJECT.parent
sys.path.insert(0, str(WORKSPACE / 'nldoc.processor'))
from nlp_gotten_adapter import AdapterError, read_case

NS = 'http://www.example.org/nldoc'
ACTIVE = PROJECT / 'model/mrcases'
QUARANTINE = PROJECT / 'model/quarantined_legacy'
BACKUPS = PROJECT / 'model/span_repair_backups'


def inspect(directory: Path) -> tuple[list[tuple[Path, str]], int]:
    invalid = []
    valid_count = 0
    for path in sorted(directory.rglob('*.model')):
        try:
            root = ET.parse(path).getroot()
            if root.tag != f'{{{NS}}}MetamorphicCase':
                invalid.append((path, f'root is {root.tag.split("}")[-1]}, expected MetamorphicCase'))
                continue
            read_case(path)  # deep validation: operations, texts, edits, judges, alignment
            valid_count += 1
        except (ET.ParseError, AdapterError, OSError, ValueError) as exc:
            invalid.append((path, str(exc)))
    return invalid, valid_count


def _bad_edit(root: ET.Element, source: str, followup: str, mr: str) -> bool:
    mutation = root.find('mutation')
    if mutation is None:
        return mr not in {'mr4_antonimos', 'mr5_polisemia',
                          'mr6_negacion', 'mr7_ambiguedad'}
    edits = mutation.findall('edits')
    if not edits and mr not in {'mr4_antonimos', 'mr5_polisemia',
                               'mr6_negacion', 'mr7_ambiguedad'}:
        return True
    for edit in edits:
        try:
            a, b = int(edit.attrib['start']), int(edit.attrib['end'])
        except (ValueError, KeyError):
            return True
        if not 0 <= a <= b <= len(followup):
            return True
    return False


def repair_invalid_spans(directory: Path, backup_root: Path) -> tuple[int, list[str]]:
    """Correct only invalid/missing spans; preserve original in a unique backup.

    All repaired models become UNREVIEWED. Never invent or retain reviewer
    approval when the edit region has been reconstructed algorithmically.
    """
    # Import lazily: the migration's edit-span derivation is also independently
    # used for verified corpus conversions and does not import the TFG oracle.
    from migrate_legacy_cases import changed_spans
    changed = 0
    problems = []
    for path in sorted(directory.rglob('*.model')):
        try:
            tree = ET.parse(path)
            root = tree.getroot()
            if root.tag != f'{{{NS}}}MetamorphicCase':
                problems.append(f'{path}: incompatible root; use --quarantine')
                continue
            source_node, followup_node = root.find('source'), root.find('followup')
            if source_node is None or followup_node is None:
                problems.append(f'{path}: missing source or followup; cannot infer edits')
                continue
            source, followup = source_node.get('text', ''), followup_node.get('text', '')
            mr = root.get('mrId', '')
            if not source.strip() or not followup.strip() or source == followup:
                problems.append(f'{path}: missing/deduplicated text; cannot infer edits')
                continue
            if not _bad_edit(root, source, followup, mr):
                continue
            mutation = root.find('mutation')
            if mutation is None:
                mutation = ET.SubElement(root, 'mutation', {'operator': root.get('operator', '')})
            spans = changed_spans(source, followup)
            if not spans:
                problems.append(f'{path}: no changes detected; cannot repair edits')
                continue
            for element in list(mutation.findall('edits')):
                mutation.remove(element)
            for start, end in spans:
                ET.SubElement(mutation, 'edits', {
                    'start': str(start), 'end': str(end),
                    'operation': root.get('operator', ''),
                })
            root.set('transformationValid', 'false')
            root.set('judgeApproved', 'false')
            mutation.set('validInContext', 'false')
            judge = root.find('judge')
            if judge is not None:
                judge.set('approved', 'false')
            note = 'AUTOMATIC EDIT-SPAN RECONSTRUCTION: UNREVIEWED; offsets require manual verification.'
            if note not in root.get('notes', ''):
                root.set('notes', (root.get('notes', '') + ' ' + note).strip())
            ET.indent(tree, space='  ')
            tmp_path = None
            try:
                with tempfile.NamedTemporaryFile('wb', dir=path.parent, suffix='.model',
                                                 prefix='.nldoc-span-check-', delete=False) as temp:
                    tmp_path = Path(temp.name)
                    tree.write(temp, encoding='utf-8', xml_declaration=True)
                read_case(tmp_path)  # Validate FULL resource before altering original.
                backup = backup_root / path.relative_to(directory)
                backup.parent.mkdir(parents=True, exist_ok=True)
                if backup.exists():
                    raise FileExistsError(f'backup exists, refusing overwrite: {backup}')
                shutil.copy2(path, backup)
                os.replace(tmp_path, path)
                changed += 1
                print(f'REPAIRED (UNREVIEWED): {path} ; original backed up at {backup}')
            except (OSError, ValueError, AdapterError) as exc:
                problems.append(f'{path}: repair not applied: {exc}')
            finally:
                if tmp_path is not None and tmp_path.exists():
                    tmp_path.unlink()
        except (OSError, ET.ParseError) as exc:
            problems.append(f'{path}: {exc}')
    return changed, problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=ACTIVE)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--quarantine', action='store_true',
                       help='move invalid models to model/quarantined_legacy')
    modes.add_argument('--repair-spans', action='store_true',
                       help='backup and reconstruct malformed edit spans, revoking approvals')
    args = parser.parse_args(argv)
    if not args.directory.is_dir():
        parser.error(f'No such active models directory: {args.directory}')
    if args.repair_spans:
        timestamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup_root = BACKUPS / timestamp
        n, errors = repair_invalid_spans(args.directory, backup_root)
        print(f'Repaired {n} model(s); newly derived offsets are NOT reviewer-approved.')
        for msg in errors:
            print(f'NOT REPAIRED: {msg}')
    else:
        errors = []
    invalid, valid = inspect(args.directory)
    print(f'{valid} valid MetamorphicCase models found in {args.directory}')
    for path, reason in invalid:
        print(f'INCOMPATIBLE: {path}: {reason}')
    if invalid and args.quarantine:
        destinations = [QUARANTINE / path.relative_to(args.directory) for path, _ in invalid]
        if len(destinations) != len(set(destinations)) or any(dst.exists() for dst in destinations):
            parser.error('quarantine destinations conflict; resolve without overwriting existing files')
        for (path, _), dst in zip(invalid, destinations):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(dst))
            print(f'Moved {path} -> {dst}')
        return 0
    if invalid or errors:
        print('Review the reported models. For malformed edits use --repair-spans; '
              'for other invalid inputs use --quarantine after backing up your workspace.')
        return 1
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
