"""Genera data.js para el visor de ejecuciones a partir de los resultados reales."""
import csv, json, pathlib
R = pathlib.Path(__file__).resolve().parent.parent
raw = [json.loads(l) for l in open(R/'02_raw_results/experiments_raw.jsonl', encoding='utf8')]
met = {r['run_id']: r for r in csv.DictReader(open(R/'03_metrics/rag_metrics.csv', encoding='utf8'))}
err = {r['run_id']: r for r in csv.DictReader(open(R/'03_metrics/error_analysis_detail.csv', encoding='utf8'))}
qs = {r['query_id']: r for r in csv.DictReader(open(R/'01_queries/queries.csv', encoding='utf8'))}
ERR = ['cita_incorrecta','recuperacion_incorrecta','abstencion_incorrecta','error_tool','timeout','error_orquestador',
       'contexto_insuficiente','mezcla_entidades','informacion_desactualizada','fuente_no_confiable','recomendacion_sin_evidencia','alucinacion']
def f(x):
    try: return round(float(x), 3)
    except: return None
runs = []
for r in sorted(raw, key=lambda r: r['timestamp']):
    m = met.get(r['run_id'], {}); e = err.get(r['run_id'], {})
    docs = json.loads(r['documentos_recuperados'] or '[]')
    runs.append(dict(
        id=r['run_id'][:8], q=r['query_id'], t=r['tipo'], c=r['configuracion'], rep=r['repeticion'], ts=r['timestamp'],
        rd=r['router_decision'], rms=round(r['router_latency_ms'],2), ret=r['recuperacion_ejecutada'],
        docs=[dict(n=d['n'], id=d['doc_id'], ti=d['titulo'], cl=d['clase'], s=d.get('score')) for d in docs],
        ctx=r['contexto_enviado'][:2400], ctxn=r['contexto_chars'],
        ans=r['respuesta'], cit=r['citas'], pr=r['prioridad_generada'],
        lt=round(r['latencia_total_ms'],2), lr=round(r['latencia_recuperacion_ms'],2), lg=round(r['latencia_generacion_ms'],2),
        ti=r['input_tokens'], tc=r['cached_input_tokens'], to=r['output_tokens'], cost=r['costo_usd'],
        ab=r['abstencion'], er=r['error'],
        fa=f(m.get('faithfulness')), ar=f(m.get('answer_relevancy')), cp=f(m.get('context_precision')), cr=f(m.get('context_recall')),
        rf=f(m.get('recall_fuentes_gold')), me=m.get('error_metrica',''),
        fails=[k for k in ERR if e.get(k) == 'True'], judge=e.get('justificacion_juez','')))
queries = {k: dict(p=v['pregunta'], t=v['tipo'], ent=v['entidad'], gold=v['fuentes_esperadas'], min=v['respuesta_minima']) for k, v in qs.items()}
# Parámetros de recuperación desde una corrida RAG: las de LLM los registran en 0.
ref = next(r for r in raw if r['configuracion'] == 'RAG')
cfg = {k: ref[k] for k in ['modelo_version','temperatura','max_tokens','seed','embedding_modelo','embedding_dim','top_k','min_score','max_per_document','corpus_version']}
out = R/'08_dashboard/data.js'
out.write_text('window.EXP=' + json.dumps(dict(runs=runs, queries=queries, cfg=cfg), ensure_ascii=False, separators=(',',':')) + ';', encoding='utf8')
print(len(runs), out.stat().st_size, runs[0]['ts'], runs[-1]['ts'])
tpl = (R/'08_dashboard/template.html').read_text(encoding='utf8')
(R/'08_dashboard/visor_ejecuciones.html').write_text(tpl.replace('/*DATA*/', out.read_text(encoding='utf8')), encoding='utf8')
print('visor_ejecuciones.html listo')
# Copia servida por Angular en /validacion (requiere reconstruir la imagen del frontend).
app_copy = R.parent/'frontend/public/visor-rag/visor_ejecuciones.html'
app_copy.parent.mkdir(parents=True, exist_ok=True)
app_copy.write_bytes((R/'08_dashboard/visor_ejecuciones.html').read_bytes())
print('copiado a', app_copy)
