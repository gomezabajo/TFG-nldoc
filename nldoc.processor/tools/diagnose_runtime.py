#!/usr/bin/env python3
"""Verify the exact Python runtime and spaCy pipelines used by nldoc.processor.

Read-only diagnostic: no packages are installed or modified.
Usage (from an Eclipse workspace):
    py -3.12 nldoc.processor/tools/diagnose_runtime.py
"""
from pathlib import Path
import shutil
import subprocess
import sys

PROJECT = Path(__file__).resolve().parents[1]
CONFIG = PROJECT / 'data' / 'config.txt'


def settings():
    if not CONFIG.is_file():
        raise RuntimeError(f'Missing {CONFIG}')
    values = {}
    for line_no, line in enumerate(CONFIG.read_text(encoding='utf8').splitlines(), 1):
        line = line.strip()
        if not line or line.startswith(('#', ';')):
            continue
        if '=' not in line:
            raise RuntimeError(f'{CONFIG}:{line_no}: expected key=value')
        key, value = [part.strip() for part in line.split('=', 1)]
        if key in values:
            raise RuntimeError(f'{CONFIG}:{line_no}: repeated key {key}')
        values[key] = value.strip('"\'')
    return values


def python_executable(value):
    if not value:
        raise RuntimeError('Set python.executable in data/config.txt')
    if '/' in value or '\\' in value:
        binary = (PROJECT / value).resolve() if not Path(value).is_absolute() else Path(value)
        if not binary.is_file():
            raise RuntimeError(f'Configured Python executable is missing: {binary}')
        return str(binary)
    found = shutil.which(value)
    if not found:
        raise RuntimeError(f'Python command not found on PATH: {value}')
    return found


def run(binary, script):
    try:
        result = subprocess.run([binary, '-c', script], text=True, capture_output=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f'Cannot run Python {binary}: {exc}') from exc
    return result.returncode == 0, (result.stdout.strip() if result.returncode == 0 else result.stderr.strip())


def main():
    try:
        conf = settings()
        binary = python_executable(conf.get('python.executable', ''))
        print(f'Config: {CONFIG}')
        print(f'Python: {binary}')
        ok, message = run(binary, 'import sys; print(sys.version); print(sys.executable)')
        print(message)
        if not ok:
            print('ERROR: The Python interpreter cannot start.')
            return 2
        ok, message = run(binary, 'import spacy, numpy; print("spaCy", spacy.__version__); print("NumPy", numpy.__version__)')
        if not ok:
            print('ERROR: spaCy/NumPy import failed in the interpreter configured for Gotten:')
            print(message)
            print(f'Fix: "{binary}" -m pip install -r "{PROJECT / "requirements.txt"}"')
            return 2
        print(message)
        models = {
            'es': conf.get('spacy.model.es') or conf.get('spacy.model'),
            'en': conf.get('spacy.model.en') or conf.get('spacy.model'),
        }
        failures = 0
        for language, model in models.items():
            if not model:
                print(f'{language}: NO MODEL CONFIGURED: set spacy.model.{language}')
                failures += 1
                continue
            if not model.startswith(language + '_'):
                print(f'{language}: WRONG LANGUAGE: {model}; update spacy.model.{language}')
                failures += 1
                continue
            ok, message = run(binary, f'import spacy; nlp=spacy.load({model!r}); print(nlp.lang, nlp.meta.get("version", "?"))')
            if ok:
                print(f'{language}: OK {model}: {message}')
            else:
                print(f'{language}: ERROR loading {model}: {message}')
                print(f'Fix: "{binary}" -m spacy download {model}')
                failures += 1
        return 0 if failures == 0 else 2
    except RuntimeError as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
