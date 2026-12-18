"""Regression tests for per-language spaCy configuration and helpful diagnostics."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src/nldoc/processor/run/NldocConfig.java'

@unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'Java 21 JDK unavailable')
class LanguageConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.temp.name)
        cls.build = cls.path / 'classes'
        cls.build.mkdir()
        harness = cls.path / 'Models.java'
        harness.write_text('''
            import java.nio.file.Path;
            import nldoc.processor.run.NldocConfig;
            public class Models {
                public static void main(String[] args) throws Exception {
                    NldocConfig c = NldocConfig.fromProject(Path.of(args[0]));
                    System.out.println(c.modelForLanguage(args[1]));
                }
            }
        ''', encoding='utf-8')
        subprocess.run(['javac', '-encoding', 'UTF-8', '-d', str(cls.build),
                        str(SRC), str(harness)], check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.project = self.path / 'nldoc.processor'
        (self.project / 'data').mkdir(parents=True, exist_ok=True)
        self.config = self.project / 'data/config.txt'

    def write_conf(self, pairs):
        lines = ['python.executable=python', 'adapter.path=nlp_gotten_adapter.py',
                 'audit.directory=', 'timeout.seconds=180']
        self.config.write_text('\n'.join(lines + pairs) + '\n', encoding='utf8')

    def run_case(self, lang):
        return subprocess.run(['java', '-cp', str(self.build), 'Models', str(self.project), lang],
                              capture_output=True, text=True)

    def test_english_and_spanish_different_models(self):
        self.write_conf(['spacy.model.en=en_core_web_sm', 'spacy.model.es=es_core_news_md'])
        self.assertEqual(self.run_case('en').stdout.strip(), 'en_core_web_sm')
        self.assertEqual(self.run_case('es').stdout.strip(), 'es_core_news_md')

    def test_old_single_language_value_explains_mismatch(self):
        self.write_conf(['spacy.model=es_core_news_sm'])
        self.assertIn('es_core_news_sm', self.run_case('es').stdout)
        result = self.run_case('en')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('not compatible', result.stderr)
        self.assertIn('spacy.model.en', result.stderr)

    def test_missing_language_setting_explains_next_step(self):
        self.write_conf(['spacy.model.es=es_core_news_sm'])
        result = self.run_case('en')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('spacy.model.en', result.stderr)

    def test_unknown_language_is_rejected(self):
        self.write_conf(['spacy.model.en=en_core_web_sm', 'spacy.model.es=es_core_news_sm'])
        result = self.run_case('fr')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Unsupported', result.stderr)

if __name__ == '__main__':
    unittest.main()
