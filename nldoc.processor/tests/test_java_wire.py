"""Java 21 config and V3 wire contract integration (fake Python SUT)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import spacy
from test_adapter import SAMPLES
from nlp_gotten_adapter import NlpGottenAdapter, read_case, to_wire

ROOT=Path(__file__).resolve().parents[1]
SOURCES=[ROOT/'src/nldoc/processor/run'/f for f in ('NldocConfig.java','NlpGottenBridge.java')]

def example_config(*,python,adapter,audit=''):
    return (f'python.executable={python}\n'
        f'adapter.path={adapter}\n'
        'spacy.model=es_core_news_sm\n'
        f'audit.directory={audit}\n'
        'timeout.seconds=10\n')

@unittest.skipUnless(shutil.which('javac') and shutil.which('java'),'JDK unavailable')
class JavaWireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.folder=Path(cls.temp.name)
        cls.classes=cls.folder/'classes';cls.classes.mkdir()
        subprocess.run(['javac','-encoding','UTF-8','-d',str(cls.classes),*map(str,SOURCES)],
            check=True,capture_output=True,text=True)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def setUp(self):
        self.project=self.folder/'nldoc.processor'
        (self.project/'data').mkdir(parents=True,exist_ok=True)
        self.xmi=SAMPLES/'es_mr1a_espacios.model'
        feats=NlpGottenAdapter('es_core_news_sm',nlp=spacy.blank('es')).analyse(read_case(self.xmi))['features']
        # Validate end-to-end Base64 set and double decoding (including accents)
        feats['ComparedPosSource']=['0:Málaga','1:NOUN']
        wire=to_wire(feats)
        self.fake=self.project/'fake adapter.py'
        # The bridge must identify its input as an EMF-reserialized snapshot.
        self.fake.write_text('import sys\nassert "--emf-serialized" in sys.argv\nsys.stdout.write('+repr(wire)+')\n',encoding='utf8')
        self.config=self.project/'data/config.txt'
        self.config.write_text(example_config(python=sys.executable,adapter='fake adapter.py'),encoding='utf8')
    def launch(self,cwd=None):
        cmd=['java','-Dnlp.python=/missing/python','-Dnlp.adapter=/missing/adapter',
             '-cp',str(self.classes),'nldoc.processor.run.NlpGottenBridge',str(self.xmi),'es_core_news_sm']
        return subprocess.run(cmd,cwd=cwd or self.project,text=True,capture_output=True)
    def test_java_bridge_uses_config_txt(self):
        result=self.launch()
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('ComparedPosSource = ',result.stdout)
        self.assertIn('0:Málaga',result.stdout)
        self.assertNotIn('MRPass = ',result.stdout)
    def test_project_resolution_independent_of_cwd(self):
        result=self.launch(cwd=self.folder)
        self.assertEqual(result.returncode,0,result.stderr)
    def test_audit_path_relative_to_project(self):
        self.config.write_text(example_config(python=sys.executable,adapter='fake adapter.py',audit='data/audit reports'),encoding='utf8')
        self.assertEqual(self.launch().returncode,0)
        self.assertTrue((self.project/'data/audit reports').is_dir())
    def test_missing_config_fails(self):
        self.config.unlink();r=self.launch()
        self.assertNotEqual(r.returncode,0);self.assertIn('config.txt',r.stderr)
    def test_duplicate_config_key_fails(self):
        with self.config.open('a',encoding='utf8') as f:f.write('adapter.path=another.py\n')
        r=self.launch();self.assertNotEqual(r.returncode,0)
        self.assertIn('repeated setting',r.stderr)
    def test_obsolete_tfg_config_key_is_rejected(self):
        with self.config.open('a',encoding='utf8') as f:f.write('tfg.project.root=../tfg-main\n')
        r=self.launch();self.assertNotEqual(r.returncode,0)
        self.assertIn('unknown setting',r.stderr)
    def test_timeout_must_be_positive(self):
        self.config.write_text(self.config.read_text().replace('timeout.seconds=10','timeout.seconds=-5'))
        r=self.launch();self.assertNotEqual(r.returncode,0)
        self.assertIn('timeout.seconds must be positive',r.stderr)

if __name__=='__main__':unittest.main()
