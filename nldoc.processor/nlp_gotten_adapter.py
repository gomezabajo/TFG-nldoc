#!/usr/bin/env python3
"""Extract independent spaCy observations for Gotten's native mrDSL oracles.

This adapter deliberately never imports the TFG implementation, computes an MR
pass/fail judgement, or performs external judge scoring. The EMF case owns the
source/follow-up/control input and reviewed judge evidence. The adapter maps
observations to comparable token/entity keys; mrDSL defines all comparisons.

Alignment follows the documented experiment's SequenceMatcher method, not a
separately imported oracle. See nldoc.gotten/docs/INTEGRATION.md.
"""
from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass
from difflib import SequenceMatcher
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import platform
import sys
import time
import unicodedata
import xml.etree.ElementTree as ET
from typing import Any

NS_URI = 'http://www.example.org/nldoc'
MODEL_BY_LANGUAGE = {
    'es': ('es_core_news_sm', 'es_core_news_md', 'es_core_news_lg', 'es_dep_news_trf'),
    'en': ('en_core_web_sm', 'en_core_web_md', 'en_core_web_lg', 'en_core_web_trf'),
}
VALID_MODELS = frozenset(m for models in MODEL_BY_LANGUAGE.values() for m in models)
MR_OPERATORS = dict([
    ('mr1a_espacios', 'SPACE_INSERTION'), ('mr1b_mayusculas', 'CASE_CHANGE'),
    ('mr2_numeros', 'NUMERIC_REPLACEMENT'), ('mr3_sinonimos', 'SYNONYM_REPLACEMENT'),
    ('mr4_antonimos', 'ANTONYM_CONTRAST'), ('mr5_polisemia', 'POLYSEMY_CONTRAST'),
    ('mr6_negacion', 'NEGATION_CONTRAST'), ('mr7_ambiguedad', 'AMBIGUITY_CONTRAST'),
    ('mr8_tildes', 'ORTHOGRAPHIC_NOISE'), ('mr9_segmentacion', 'SEGMENTATION'),
    ('mr10_infrecuente', 'RARE_SYNONYM'),
])
MR_IDS = tuple(MR_OPERATORS)
RELATIVE_MRS = frozenset(('mr4_antonimos', 'mr5_polisemia', 'mr6_negacion', 'mr7_ambiguedad'))
ENTITY_MRS = frozenset(('mr1a_espacios', 'mr1b_mayusculas', 'mr8_tildes'))
WIRE_HEADER = 'NLP_GOTTEN_V3'
FEATURE_KINDS = {
    'ComparedPosSource':'SET', 'ComparedPosFollowup':'SET',
    'ComparedDepsSource':'SET', 'ComparedDepsFollowup':'SET',
    'ComparedHeadsSource':'SET', 'ComparedHeadsFollowup':'SET',
    'SourceEntitiesProjected':'SET', 'FollowupEntitiesInTarget':'SET',
    'FollowupEntitiesProjected':'SET', 'SourceEntitiesInOrigin':'SET',
    'AlignedCount':'INT', 'UnalignedSource':'INT', 'UnalignedFollowup':'INT',
    'HasPOS':'BOOL', 'HasDependencies':'BOOL', 'HasNER':'BOOL',
    'HasDocumentVectors':'BOOL', 'SimilarityControl':'DOUBLE',
    'SimilarityContrast':'DOUBLE', 'ProcessingTimeMs':'DOUBLE',
    'SourceOOVTokens':'SET','FollowupOOVTokens':'SET',
    'SourceLemmaTokens':'SET','FollowupLemmaTokens':'SET',
    'SourceNounChunkCount':'INT','FollowupNounChunkCount':'INT',
    'SourceTokenCount':'INT','FollowupTokenCount':'INT','HasAlignedTokens':'BOOL',
}

class AdapterError(ValueError):
    """Malformed EMF input, unsupported SUT, or invalid observation."""


def boolean(raw: str, name: str) -> bool:
    if raw.lower() in ('true','1'): return True
    if raw.lower() in ('false','0'): return False
    raise AdapterError(f'Invalid Boolean {name}={raw!r}')


def stripped_accents(text: str) -> str:
    """TFG normalization keeps combining tilde (ñ) and diaeresis (ü)."""
    norm=unicodedata.normalize('NFD',text.lower())
    return unicodedata.normalize('NFC',''.join(c for c in norm if not (unicodedata.category(c)=='Mn' and c not in ('\u0303','\u0308'))))

@dataclass(frozen=True)
class CaseInput:
    path: str
    case_id: str
    family_id: str
    language: str
    mr_id: str
    operator: str
    source: str
    followup: str
    control: str
    transformation_valid: bool
    mutation_applied: bool
    judge_approved: bool
    judge_control: float
    judge_contrast: float
    judge_delta: float
    edited_spans: tuple[tuple[int,int],...]
    alignment_mode: str
    fingerprint: str


def read_case(path: str|Path, *, emf_serialized: bool = False) -> CaseInput:
    path=Path(path).expanduser().resolve(strict=True)
    raw=path.read_bytes()
    if len(raw)>5_000_000:raise AdapterError('MetamorphicCase XMI exceeds 5 MB')
    try:root=ET.fromstring(raw)
    except ET.ParseError as exc:raise AdapterError(f'Invalid XMI: {exc}') from exc
    if root.tag!=f'{{{NS_URI}}}MetamorphicCase':
        raise AdapterError(f'Expected nldoc:MetamorphicCase, got {root.tag}')
    required=('name','caseId','familyId','language','mrId','operator')
    missing=[a for a in required if not root.get(a,'').strip()]
    if missing:raise AdapterError(f'Missing case attributes: {missing}')
    language=root.attrib['language'];mr=root.attrib['mrId'];op=root.attrib['operator']
    if language not in MODEL_BY_LANGUAGE:raise AdapterError('Only es/en supported by supplied spaCy pipelines')
    if mr not in MR_OPERATORS:raise AdapterError(f'Unsupported MR ID: {mr}')
    if op!=MR_OPERATORS[mr]:raise AdapterError(f'MR {mr} requires operator {MR_OPERATORS[mr]}, got {op}')
    segments={}
    for role in ('source','followup','control'):
        element=root.find(role)
        if element is not None:
            if element.get('role')!=role.upper():raise AdapterError(f'Incorrect {role} role')
            if element.get('language',language)!=language:raise AdapterError(f'Inconsistent {role} language')
            segments[role]=element.get('text','')
    for role in ('source','followup'):
        if not segments.get(role, '').strip():raise AdapterError(f'Missing nonempty {role} text')
    if segments['source']==segments['followup']:
        raise AdapterError('Source and follow-up must differ')
    if mr in RELATIVE_MRS and (not segments.get('control','').strip() or
            len({segments['source'],segments['followup'],segments['control']})!=3):
        raise AdapterError('Relative MR requires three distinct source/control/contrast texts')
    mutation=root.find('mutation');spans=[]
    if mutation is not None:
        if mutation.get('operator',op)!=op:raise AdapterError('Inconsistent mutation operator')
        for index, edit in enumerate(mutation.findall('edits'), start=1):
            # EMF TextEdit uses *integer follow-up character offsets*, not
            # stringified arrays or source-text offsets. Diagnose the exact
            # serialized field so malformed corpus cases can be repaired safely.
            location = f'{path.name}: mutation/edits[{index}]'
            missing = [key for key in ('start', 'end') if key not in edit.attrib]
            if missing and not emf_serialized:
                raise AdapterError(f'{location}: missing {", ".join(missing)} integer attribute(s); '
                                   'run nldoc.gotten/tools/check_active_cases.py --repair-spans')
            # EMF's EInt default is zero. When the Java processor calls
            # Resource.save(), EMF omits explicitly provided start="0"/end="0"
            # from the *temporary* XMI snapshot, even if the original .model
            # on disk contains them. Only trust this default in the Java-bridge
            # serialization mode; raw corpus files remain strictly validated.
            try:
                a = int(edit.attrib.get('start', '0' if emf_serialized else ''))
                b = int(edit.attrib.get('end', '0' if emf_serialized else ''))
            except ValueError as exc:
                raise AdapterError(f'{location}: start={edit.attrib.get("start")!r}, '
                                   f'end={edit.attrib.get("end")!r} must be integers '
                                   '(follow-up character offsets); '
                                   'run check_active_cases.py --repair-spans') from exc
            if not 0 <= a <= b <= len(segments['followup']):
                raise AdapterError(f'Invalid character span in {location}: [{a},{b}); '
                                   f'follow-up length is {len(segments["followup"])}; '
                                   'run check_active_cases.py --repair-spans')
            spans.append((a,b))
    if mr not in RELATIVE_MRS and not spans:
        raise AdapterError('Structural MR requires recorded mutation spans for alignment')
    valid=boolean(root.get('transformationValid','false'),'transformationValid')
    applied=boolean(root.get('mutationApplied','false'),'mutationApplied')
    approved=boolean(root.get('judgeApproved','false'),'judgeApproved')
    try:
        jc=float(root.get('judgeControl','0'));jx=float(root.get('judgeContrast','0'));delta=float(root.get('judgeDelta','0.05'))
    except ValueError as exc:raise AdapterError('Invalid judge scores') from exc
    if not all(map(math.isfinite,(jc,jx,delta))) or delta<0:
        raise AdapterError('Judge scores must be finite; delta must be nonnegative')
    judge=root.find('judge')
    if judge is not None and (abs(float(judge.get('scoreControl','0'))-jc)>1e-8 or
                              abs(float(judge.get('scoreContrast','0'))-jx)>1e-8):
        raise AdapterError('Inconsistent top-level and nested judge scores')
    mode=root.get('alignmentMode','IDENTITY')
    expected=('CASEFOLD' if mr=='mr1b_mayusculas' else
              'STRIP_ACCENTS' if mr=='mr8_tildes' and language=='es' else 'IDENTITY')
    if mode!=expected:raise AdapterError(f'{mr}/{language} requires alignmentMode={expected}')
    return CaseInput(str(path),root.attrib['caseId'],root.attrib['familyId'],language,mr,op,
        segments['source'],segments['followup'],segments.get('control',''),valid,applied,approved,jc,jx,delta,
        tuple(spans),mode,hashlib.sha256(raw).hexdigest())


def touches_span(start: int,end: int,spans: tuple[tuple[int,int],...]) -> bool:
    for a,b in spans:
        if a==b:
            if start<a<end:return True
        elif a<end and start<b:return True
    return False


def aligned_tokens(doc_source:Any,doc_followup:Any,case:CaseInput):
    so=[i for i,t in enumerate(doc_source) if not t.text.isspace()]
    fu=[i for i,t in enumerate(doc_followup) if not t.text.isspace()]
    norm=(str.lower if case.alignment_mode=='CASEFOLD' else stripped_accents if case.alignment_mode=='STRIP_ACCENTS' else lambda s:s)
    left=[norm(doc_source[i].text) for i in so]
    right=[norm(doc_followup[j].text) for j in fu]
    matches=[];un_s=un_f=0
    for action,a,b,c,d in SequenceMatcher(None,left,right,autojunk=False).get_opcodes():
        if action=='equal':
            for k in range(b-a):
                i,j=so[a+k],fu[c+k];token=doc_followup[j]
                kind='perturbed' if touches_span(token.idx,token.idx+len(token.text),case.edited_spans) else 'equal'
                matches.append((i,j,kind))
        elif action=='replace' and b-a==d-c:
            matches.extend((so[a+k],fu[c+k],'substituted') for k in range(b-a))
        else:
            un_s+=b-a;un_f+=d-c
    return matches,un_s,un_f


def _entity_sets(source:Any,followup:Any,source_to_follow:dict[int,int]):
    follow_to_source={j:i for i,j in source_to_follow.items()}
    def project(entity,toks,mapping):
        indexes=[i for i in range(entity.start,entity.end) if not toks[i].text.isspace()]
        if not indexes or any(i not in mapping for i in indexes):return None
        mapped=[mapping[i] for i in indexes]
        return min(mapped),max(mapped)+1
    # Both projections and native endpoint spans are aligned-only, exactly as
    # the experiment's bidirectional entity comparison demands.
    src_proj=set();follow_native=set();follow_proj=set();src_native=set()
    for ent in source.ents:
        dest=project(ent,source,source_to_follow)
        if dest is not None:
            src_proj.add(f'{dest[0]}:{dest[1]}:{ent.label_}')
            src_native.add(f'{ent.start}:{ent.end}:{ent.label_}')
    for ent in followup.ents:
        dest=project(ent,followup,follow_to_source)
        if dest is not None:
            follow_proj.add(f'{dest[0]}:{dest[1]}:{ent.label_}')
            follow_native.add(f'{ent.start}:{ent.end}:{ent.label_}')
    return src_proj,follow_native,follow_proj,src_native


def _similarity(a: Any,b: Any)->float:
    """Raw cosine of spaCy Doc.vector observations; never an MR verdict."""
    import numpy as np
    av=np.asarray(a.vector,dtype=np.float64);bv=np.asarray(b.vector,dtype=np.float64)
    if av.shape!=bv.shape:raise AdapterError('Incompatible spaCy vector dimensions')
    norm=float(np.linalg.norm(av)*np.linalg.norm(bv))
    return float(np.dot(av,bv)/norm) if norm>0 else 0.0


def observations(source:Any,followup:Any,control:Any,case:CaseInput,latency_ms:float)->dict[str,Any]:
    matches,un_s,un_f=aligned_tokens(source,followup,case)
    pos_s,pos_f,dep_s,dep_f,head_s,head_f=(set() for _ in range(6))
    mapping={i:j for i,j,_ in matches}
    for i,j,cat in matches:
        a,b=source[i],followup[j]
        pos_s.add(f'{i}:{a.pos_}');pos_f.add(f'{i}:{b.pos_}')
        if cat!='substituted':
            dep_s.add(f'{i}:{a.dep_}');dep_f.add(f'{i}:{b.dep_}')
            if a.head.i in mapping:
                head_s.add(f'{i}:{mapping[a.head.i]}')
                head_f.add(f'{i}:{b.head.i}')
    es,ef,fs,ff=_entity_sets(source,followup,mapping)
    vectors=bool(control is not None and all(len(doc.vector)>0 for doc in (source,followup,control)))
    sc=sx=0.0
    if vectors:
        sc=_similarity(source,control)
        sx=_similarity(source,followup)
    def ann(doc:Any,key:str)->bool:
        return bool(doc.has_annotation(key)) if hasattr(doc,'has_annotation') else False
    f={
        'ComparedPosSource':pos_s,'ComparedPosFollowup':pos_f,
        'ComparedDepsSource':dep_s,'ComparedDepsFollowup':dep_f,
        'ComparedHeadsSource':head_s,'ComparedHeadsFollowup':head_f,
        'SourceEntitiesProjected':es,'FollowupEntitiesInTarget':ef,
        'FollowupEntitiesProjected':fs,'SourceEntitiesInOrigin':ff,
        'AlignedCount':len(matches),'UnalignedSource':un_s,'UnalignedFollowup':un_f,
        'HasPOS':ann(source,'POS') and ann(followup,'POS'),
        'HasDependencies':ann(source,'DEP') and ann(followup,'DEP'),
        'HasNER':ann(source,'ENT_IOB') and ann(followup,'ENT_IOB'),
        'HasDocumentVectors':vectors,
        'SimilarityControl':sc,'SimilarityContrast':sx,
        'ProcessingTimeMs':latency_ms,
        'SourceOOVTokens':{f'{i}:{t.text}' for i,t in enumerate(source) if getattr(t,'is_oov',False)},
        'FollowupOOVTokens':{f'{i}:{t.text}' for i,t in enumerate(followup) if getattr(t,'is_oov',False)},
        'SourceLemmaTokens':{f'{i}:{getattr(t,"lemma_","")}' for i,t in enumerate(source)},
        'FollowupLemmaTokens':{f'{i}:{getattr(t,"lemma_","")}' for i,t in enumerate(followup)},
        'SourceNounChunkCount':len(list(source.noun_chunks)) if ann(source,'DEP') else 0,
        'FollowupNounChunkCount':len(list(followup.noun_chunks)) if ann(followup,'DEP') else 0,
        'SourceTokenCount':len(source),'FollowupTokenCount':len(followup),
        'HasAlignedTokens':bool(matches),
    }
    validate_features(f)
    return f


def validate_features(features:dict[str,Any]):
    if features.keys()!=FEATURE_KINDS.keys():raise AdapterError(f'Feature contract mismatch {set(features)^set(FEATURE_KINDS)}')
    for name,kind in FEATURE_KINDS.items():
        v=features[name]
        if kind=='SET' and (not isinstance(v,set) or any(not isinstance(s,str) or '\0' in s for s in v)):
            raise AdapterError(f'Invalid SET {name}')
        if kind=='INT' and (type(v)!=int or v<0):raise AdapterError(f'Invalid INT {name}')
        if kind=='DOUBLE' and (type(v) not in (int,float) or not math.isfinite(v)):
            raise AdapterError(f'Invalid DOUBLE {name}')
        if kind=='BOOL' and type(v)!=bool:raise AdapterError(f'Invalid BOOL {name}')



def raw_trace(doc: Any, role: str) -> dict[str, Any]:
    """Lossless-for-relevant-annotations JSON audit (never a MR verdict)."""
    tokens=[]
    for i,t in enumerate(doc):
        tokens.append({
            'index': i, 'surface':t.text, 'start':t.idx,
            'end':t.idx+len(t.text), 'lemma':getattr(t,'lemma_',''),
            'pos':getattr(t,'pos_',''), 'tag':getattr(t,'tag_',''),
            'morph':str(getattr(t,'morph','')), 'dependency':getattr(t,'dep_',''),
            'head':t.head.i, 'oov':bool(getattr(t,'is_oov',False)),
            'like_num':bool(getattr(t,'like_num',False)),
            'is_stop':bool(getattr(t,'is_stop',False)),
            'is_space':bool(getattr(t,'is_space',False)),
            'is_punct':bool(getattr(t,'is_punct',False)),
            'entity_iob':getattr(t,'ent_iob_',''),
            'entity_type':getattr(t,'ent_type_',''),
        })
    ents=[{'text':e.text, 'label':e.label_, 'start':e.start, 'end':e.end,
            'start_char':getattr(e,'start_char',None),'end_char':getattr(e,'end_char',None)}
          for e in doc.ents]
    has_dep=bool(doc.has_annotation('DEP'))
    chunks=[{'text':c.text,'start':c.start,'end':c.end} for c in doc.noun_chunks] if has_dep else []
    vector=getattr(doc,'vector',())
    import numpy as np
    return {'role':role,'tokens':tokens,'entities':ents,'noun_chunks':chunks,
        'has_pos':bool(doc.has_annotation('POS')),
        'has_dep':has_dep,'has_ner':bool(doc.has_annotation('ENT_IOB')),
        'vector_dim':len(vector),'vector_norm':float(np.linalg.norm(vector)) if len(vector) else 0.0}


class NlpGottenAdapter:
    def __init__(self,model_name:str,*,nlp:Any=None):
        if model_name not in VALID_MODELS:raise AdapterError(f'Unknown spaCy model: {model_name}')
        self.model_name=model_name
        if nlp is None:
            import spacy
            try:nlp=spacy.load(model_name)
            except OSError as exc:raise AdapterError(f'Install spaCy model: python -m spacy download {model_name}') from exc
        self.nlp=nlp
        self.nlp('Texto de calentamiento para el modelo.')

    def analyse(self,case:CaseInput)->dict[str,Any]:
        if self.model_name not in MODEL_BY_LANGUAGE[case.language]:raise AdapterError('spaCy model/language mismatch')
        source=self.nlp(case.source)
        control=self.nlp(case.control) if case.control else None
        start=time.perf_counter_ns()
        followup=self.nlp(case.followup)
        elapsed=(time.perf_counter_ns()-start)/1e6
        features=observations(source,followup,control,case,elapsed)
        try:version=importlib.metadata.version('spacy')
        except importlib.metadata.PackageNotFoundError:version='unavailable'
        matches, unmatched_source, unmatched_followup = aligned_tokens(source, followup, case)
        result = {'features':{k:sorted(v) if isinstance(v,set) else v for k,v in features.items()},'metadata':{
            'schema':'nldoc-mr-v3','case_id':case.case_id,'family_id':case.family_id,
            'mr_id':case.mr_id,'model':self.model_name,'spacy_version':version,
            'python_version':platform.python_version(),'fingerprint':case.fingerprint,
            'transformation_valid':case.transformation_valid,
            'mutation_applied':case.mutation_applied,
            'judge_approved':case.judge_approved,'judge_delta':case.judge_delta,
            'comparison_decision':'mrDSL-only',
            'note':'No relation-level applicable/pass/fail verdict is calculated by Python.',
        }, 'evidence': {
            'source':raw_trace(source,'SOURCE'),
            'followup':raw_trace(followup,'FOLLOWUP'),
            'control':raw_trace(control,'CONTROL') if control is not None else None,
            'alignment':[{'source':i,'followup':j,'category':kind} for i,j,kind in matches],
            'unaligned_source':unmatched_source,'unaligned_followup':unmatched_followup,
        }}
        return result


def to_wire(features:dict[str,Any])->str:
    raw_values={k:set(v) if kind=='SET' else v for k,v in features.items() for kind in [FEATURE_KINDS[k]]}
    validate_features(raw_values)
    lines=[WIRE_HEADER]
    for name,kind in FEATURE_KINDS.items():
        v=raw_values[name]
        value=('\0'.join(sorted(v)) if kind=='SET' else ('true' if v else 'false') if kind=='BOOL' else str(v))
        lines.append(f'{name}\t{kind}\t{base64.b64encode(value.encode("utf8")).decode("ascii")}')
    return '\n'.join(lines)+'\n'


def main(argv:list[str]|None=None)->int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--xmi',required=True)
    parser.add_argument('--model',required=True,choices=sorted(VALID_MODELS))
    parser.add_argument('--output',type=Path)
    parser.add_argument('--wire',action='store_true')
    parser.add_argument('--emf-serialized',action='store_true',
                        help='accept omitted zero-valued EInt start/end in Java Resource.save() snapshots')
    args=parser.parse_args(argv)
    try:
        case=read_case(args.xmi, emf_serialized=args.emf_serialized)
        result=NlpGottenAdapter(args.model).analyse(case)
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')
        print(to_wire(result['features']) if args.wire else json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
        return 0
    except (AdapterError,OSError,ValueError,ImportError) as exc:
        print(f'NLP adapter failed: {exc}',file=sys.stderr)
        return 2

if __name__=='__main__':sys.exit(main())
