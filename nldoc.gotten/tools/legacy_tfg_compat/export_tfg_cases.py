#!/usr/bin/env python3
"""Export *actual* TFG Caso/Mutacion records as nldoc source/follow-up XMI pairs.

The script DOES NOT approve transformations or calculate the external judge:
transformationValid defaults to false. Approval must follow contextual review.
For the full study run use source TFG's own tests/mt and record eligibility/skip
reasons separately. This exporter is intended to build a comparable Gotten set.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

NAMESPACE='http://www.example.org/nldoc'
ET.register_namespace('nldoc',NAMESPACE)
ET.register_namespace('xmi','http://www.omg.org/XMI')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tfg-root',type=Path,default=Path(__file__).resolve().parents[2]/'tfg-main')
    parser.add_argument('--idioma',required=True,choices=('es','en'))
    parser.add_argument('--mr',action='append',help='MR key, repeatable; default all')
    parser.add_argument('--limite',type=int,default=10,help='maximum generated followups per MR; 0 = no limit')
    parser.add_argument('--destino',type=Path,required=True,help='output folder, separate from packaged examples')
    parser.add_argument('--revisados',type=Path,help='optional UTF-8 file of explicitly approved familyIds, one per line')
    args=parser.parse_args()
    if args.limite < 0:parser.error('--limite cannot be negative')
    src=(args.tfg_root.resolve()/'src')
    if not (src/'tfgmt/mutadores/base.py').is_file():parser.error('invalid --tfg-root (missing src/tfgmt)')
    sys.path.insert(0,str(src))
    from tfgmt.modelo import Caso
    from tfgmt.mutadores.base import semilla_caso
    from tfgmt.datos import cargar_corpus, cargar_tripletes
    from tfgmt.mutadores import envolver_mutacion
    from tfgmt.mutadores.formato import (espacios,mayusculas,ortografia,
                                        INTENSIDADES_ESPACIOS,INTENSIDADES_MAYUSCULAS,INTENSIDADES_TILDES)
    from tfgmt.mutadores.gramaticales import numeros,segmentacion,negacion,VERBOS_NEGABLES
    from nldoc_names import MR_IDS  # small standalone lookup alongside this script
    chosen=args.mr or list(MR_IDS)
    if any(m not in MR_IDS for m in chosen):parser.error('unknown MR in '+str(chosen))
    args.destino.mkdir(parents=True,exist_ok=True)
    approved=set(args.revisados.read_text(encoding='utf8').splitlines()) if args.revisados else set()
    # Import lexical machinery only if needed. It requires all TFG-pinned
    # WordNet, wordfreq, and reference-annotation dependencies to be installed.
    lexical=any(m in chosen for m in ('mr3_sinonimos','mr4_antonimos','mr6_negacion','mr10_infrecuente'))
    if lexical:
        from tfgmt.mutadores.lexicos import INTENSIDADES_LEXICAS,sinonimos,sinonimos_y_antonimos,infrecuente

    def emit(name, data):
        ET.ElementTree(ET.Element(f'{{{NAMESPACE}}}Corpus',
            {'{http://www.omg.org/XMI}version':'2.0',**data})).write(args.destino/name,encoding='utf8',xml_declaration=True)

    counts={}
    for mr in chosen:
        count=0
        if mr in ('mr5_polisemia','mr7_ambiguedad'):
            triplets=cargar_tripletes(args.idioma,'mr5' if mr=='mr5_polisemia' else 'mr7')
            work=[]
            for t in triplets:
                caso=Caso(t.id,t.origen,args.idioma,f'tripletes_{args.idioma}')
                control=envolver_mutacion(caso,'mismo_sentido',t.mismo_sentido)
                contrast=envolver_mutacion(caso,'otro_sentido',t.otro_sentido)
                work.append((caso,None,None,control,contrast))
        else:
            work=[]
            for caso in cargar_corpus(args.idioma):
                if mr=='mr1a_espacios': f,levels=espacios,INTENSIDADES_ESPACIOS
                elif mr=='mr1b_mayusculas': f,levels=mayusculas,INTENSIDADES_MAYUSCULAS
                elif mr=='mr2_numeros': f,levels=numeros,(1,)
                elif mr=='mr3_sinonimos': f,levels=sinonimos,INTENSIDADES_LEXICAS
                elif mr=='mr4_antonimos': f,levels=sinonimos_y_antonimos,INTENSIDADES_LEXICAS
                elif mr=='mr6_negacion': f,levels=negacion,(1,)
                elif mr=='mr8_tildes': f,levels=ortografia,INTENSIDADES_TILDES
                elif mr=='mr9_segmentacion': f,levels=segmentacion,(1,)
                elif mr=='mr10_infrecuente': f,levels=infrecuente,(1,)
                for level in levels:
                    seed=semilla_caso(caso.id,level)
                    if mr=='mr4_antonimos':control,contrast=f(caso,level,seed)
                    elif mr=='mr6_negacion':
                        control=sinonimos(caso,1,seed,excluir=VERBOS_NEGABLES[caso.idioma])
                        contrast=f(caso,level,seed)
                    else:control,contrast=None,f(caso,level,seed)
                    work.append((caso,level,seed,control,contrast))
        for caso,level,seed,control,contrast in work:
            if not contrast.aplicada or (control is not None and not control.aplicada):continue
            if args.limite and count>=args.limite:break
            level_name='none' if level is None else 'all' if isinstance(level,float) and math.isinf(level) else str(level)
            family=re.sub(r'[^a-zA-Z0-9_]', '_',f'{args.idioma}_{mr}_{caso.id}_{level_name}')
            attrs={'name':family,'language':args.idioma,'familyId':family,
                   'transformationValid':'true' if family in approved else 'false'}
            emit(f'{family}_original.model',{**attrs,'caseId':family+'_original','variantKind':'ORIGINAL','text':caso.texto})
            pair={**attrs,'caseId':family+'_followup','variantKind':'FOLLOWUP','text':contrast.texto,
                  'sourceText':caso.texto,'mrId':mr,'mutationApplied':'true',
                  'modifiedSpans':json.dumps(contrast.spans_modificados,separators=(',',':')),
                  'transformationNotes':f'tfgmt generated: source={caso.id}; operator={contrast.operador}; review before use'}
            if control is not None:pair['controlText']=control.texto
            if level is not None:pair['intensity']='Infinity' if math.isinf(level) else str(level)
            if seed is not None:pair['seed']=str(seed)
            emit(f'{family}_followup.model',pair)
            count+=1
        counts[mr]=count
        print(f'{mr}: {count} pairs')
    print('Total source/follow-up pairs:',sum(counts.values()))
    print('Approved transformations:',len(approved),'(explicit curated family IDs only)')
    print('No execution/judge verification performed by this exporter.')

if __name__=='__main__':main()
