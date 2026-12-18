"""Illustrative source/follow-up XMI cases; prefer source's own mutations where available."""
from pathlib import Path
import json, sys, xml.etree.ElementTree as ET
from difflib import SequenceMatcher
import argparse
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--tfg-root',type=Path, help='Path to extracted tfg-main (default: workspace sibling)')
args=parser.parse_args()
project=Path(__file__).resolve().parents[1]
repo=(args.tfg_root or project.parent/'tfg-main').resolve()
dest=project/'model/nldocmodels'
dest.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(repo/'src'))
from tfgmt.modelo import Caso
from tfgmt.mutadores.base import semilla_caso
from tfgmt.mutadores.formato import espacios, mayusculas, ortografia
from tfgmt.mutadores.gramaticales import numeros, segmentacion
ns='http://www.example.org/nldoc'
ET.register_namespace('nldoc',ns)
ET.register_namespace('xmi','http://www.omg.org/XMI')
ids=['mr1a_espacios','mr1b_mayusculas','mr2_numeros','mr3_sinonimos','mr4_antonimos','mr5_polisemia','mr6_negacion','mr7_ambiguedad','mr8_tildes','mr9_segmentacion','mr10_infrecuente']
mutators={'mr1a_espacios':espacios,'mr1b_mayusculas':mayusculas,'mr2_numeros':numeros,'mr8_tildes':ortografia,'mr9_segmentacion':segmentacion}
manual={
'es':{
 'mr3_sinonimos':('El profesor explica la lección a los alumnos.','El docente explica la lección a los alumnos.','',False),
 'mr4_antonimos':('La habitación es grande y luminosa.','La habitación es pequeña y luminosa.','La sala es grande y luminosa.',False),
 'mr6_negacion':('El equipo puede terminar el informe hoy.','El equipo no puede terminar el informe hoy.','El grupo puede terminar el informe hoy.',False),
 'mr10_infrecuente':('El profesor explica la lección a los alumnos.','El docente explica la lección a los alumnos.','',False),
},
'en':{
 'mr3_sinonimos':('The professor explains the lesson to students.','The teacher explains the lesson to students.','',False),
 'mr4_antonimos':('The room is large and bright.','The room is small and bright.','The chamber is large and bright.',False),
 'mr6_negacion':('The team can finish the report today.','The team cannot finish the report today.','The group can finish the report today.',False),
 'mr10_infrecuente':('The professor explains the lesson to students.','The instructor explains the lesson to students.','',False),
}}

def write(name,attrs):
 x=ET.Element(f'{{{ns}}}Corpus',{'{http://www.omg.org/XMI}version':'2.0',**attrs})
 ET.ElementTree(x).write(dest/name,encoding='UTF-8',xml_declaration=True)

def spans(a,b):
 # Demo-only spans; actual exports use exact tfgmt.Mutacion.spans_modificados.
 sm=SequenceMatcher(None,a,b,autojunk=False)
 return [[j1,j2] for op,_,_,j1,j2 in sm.get_opcodes() if op!='equal']

for lang in ('es','en'):
 corpus=[json.loads(line) for line in (repo/f'datos/corpus_{lang}.jsonl').read_text(encoding='utf8').splitlines() if line.strip()]
 triplets=[json.loads(line) for line in (repo/f'datos/tripletes_{lang}.jsonl').read_text(encoding='utf8').splitlines() if line.strip()]
 for mr in ids:
  origin=follow=control=None; seed=None; inten=None; sp=[]; valid=False; provenance='Illustrative only; review before counting in the experiment.'
  if mr in mutators:
   fun=mutators[mr]
   for c in corpus:
    caso=Caso(c['id'],c['texto'],lang,c['fuente']); inten=25 if mr=='mr8_tildes' else 1
    seed=semilla_caso(caso.id,inten)
    mutation=fun(caso,inten,seed)
    if mutation.aplicada:
     origin=caso.texto;follow=mutation.texto;sp=[list(x) for x in mutation.spans_modificados]
     provenance=f'Exact tfgmt.{fun.__module__}.{fun.__name__} output for {caso.id}, intensity={inten}, seed={seed}; applicability still requires review.'
     break
   if origin is None: raise RuntimeError('no demo candidate '+lang+mr)
  elif mr in ('mr5_polisemia','mr7_ambiguedad'):
   t=next(t for t in triplets if t['mr']==('mr5' if mr=='mr5_polisemia' else 'mr7'))
   origin=t['origen'];follow=t['otro_sentido'];control=t['mismo_sentido']
   provenance=f'Sourced directly from the TFG controlled triplet {t["id"]}; judge margin checked at runtime.'
   sp=spans(origin,follow)
  else:
   origin,follow,control,valid=manual[lang][mr]
   sp=spans(origin,follow)
  key=f'{lang}_{mr}'
  common={'name':key,'language':lang,'familyId':key, 'transformationValid':'true' if valid else 'false'}
  write(f'{key}_original.model',{**common,'caseId':key+'_original','variantKind':'ORIGINAL','text':origin})
  attrs={**common,'caseId':key+'_followup','variantKind':'FOLLOWUP','mrId':mr,
       'sourceText':origin,'text':follow,'modifiedSpans':json.dumps(sp,separators=(',',':')),
       'mutationApplied':'true','transformationNotes':provenance}
  if control:attrs['controlText']=control
  if inten is not None:attrs['intensity']=str(inten)
  if seed is not None:attrs['seed']=str(seed)
  write(f'{key}_followup.model',attrs)
print('Generated:', len(list(dest.glob('*.model'))),'model files in',dest)
