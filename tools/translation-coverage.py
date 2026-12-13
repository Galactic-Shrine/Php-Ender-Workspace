#!/usr/bin/env python3
"""Rebuild the standalone Ender coverage report from source catalogues."""

import argparse
import importlib.util
import json
from pathlib import Path
import sys


sys.dont_write_bytecode = True
loader = importlib.util.spec_from_file_location('expansion', Path(__file__).with_name('expand-catalogues.py'))
expansion = importlib.util.module_from_spec(loader)
loader.loader.exec_module(expansion)

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('run', type=Path)
parser.add_argument('cldr_directory', type=Path)
args = parser.parse_args()
run = args.run.resolve()
cldr = args.cldr_directory.resolve()
policy = expansion.load_json(expansion.DOCS / 'I18N-LOCALES.json')
catalogues, files = expansion.inventory()
history = expansion.load_json(run / 'coverage.json')
plan = expansion.load_json(run / 'plan.json')
available = expansion.load_json(cldr / 'cldr-available-locales.json')['availableLocales']['full']
likely_data = expansion.load_json(cldr / 'cldr-likely-subtags.json')['supplemental']
likely = likely_data['likelySubtags']
scripts = expansion.load_json(cldr / 'cldr-script-metadata.json')['scriptMetadata']
rtl = {tag for tag, values in scripts.items() if values.get('rtl') in ('YES', 'Yes', True)} | {'Arab', 'Hebr'}
first = policy['release']
wave = {tag: item['name'] for item in policy['waves'] for tag in item['locales']}
complements = policy.get('localComplements', {})
present = []
index = {}
for file in files:
    path = Path(file)
    domain, locale, extension = path.name.split('.')
    if locale not in present:
        present.append(locale)
    if extension in ('json', 'xliff', 'xlf'):
        index.setdefault((str(path.parent), domain, locale), []).append(path)
new = [tag for tag in plan if tag in present and tag not in first]
targets = [tag for tag in first if tag in present] + new + sorted(set(present) - set(first) - set(new))
inventory = {}
for tag in sorted(set(available) | set(wave) | set(plan) | set(targets) | set(complements)):
    if tag == 'root':
        continue
    script = next((part for part in tag.split('-')[1:] if len(part) == 4 and part.isalpha()), None)
    if not script:
        parts = likely.get(tag, likely.get(tag.split('-')[0], '')).split('-')
        script = parts[1] if len(parts) >= 2 else ('Arab' if tag == 'arq' else '')
    sources = ', '.join(history.get(tag, {}).get('models', {}))
    if not sources and tag in plan:
        sources = 'Modèle recensé'
    if tag in ('arq', 'ar-DZ'):
        sources = 'Aucun modèle exact dans ce lot'
    if tag in complements:
        sources = complements[tag]
    inventory[tag] = {
        'script': script, 'direction': 'rtl' if script in rtl else 'ltr',
        'wave': 'Références et premier lot' if tag in first else wave.get(tag, 'Sources locales élargies' if tag in plan else 'Hors audit initial'),
        'source': sources,
    }

rows = []
exception_corpus = set()
exception_presence = {tag: set() for tag in targets}
totals = dict.fromkeys(targets, 0)
ordinary_count = 0
for identifier, entry in catalogues.items():
    package, domain = identifier.rsplit('/', 1)
    corpus = {key for key in entry['values'] if not expansion.invariant(identifier, key)}
    is_exception = domain in ('Exception', 'PublicException')
    if is_exception:
        exception_corpus.update(corpus)
    else:
        ordinary_count += len(corpus)
    row = {'package': package, 'domain': domain, 'count': len(corpus), 'formats': entry['formats'], 'values': {}}
    for locale in targets:
        candidates = sorted(index.get((entry['directory'], domain, locale), []))
        if candidates:
            path = next((path for path in candidates if path.suffix == '.json'), candidates[0])
            translated = corpus & expansion.catalogue_values(path).keys()
            row['values'][locale] = len(translated)
            if is_exception:
                exception_presence[locale].update(translated)
            else:
                totals[locale] += len(translated)
    rows.append(row)

for tag in targets:
    totals[tag] += len(exception_presence[tag])
total = ordinary_count + len(exception_corpus)
payload = json.dumps({
    'locales': inventory, 'targets': targets, 'new': new, 'rows': rows, 'waves': policy['waves'],
    'total': total, 'totals': totals,
}, ensure_ascii=False, separators=(',', ':')).replace('<', '\u003c')

document = r'''<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Couverture des catalogues Ender</title>
<style>
:root{color-scheme:dark;--base:#111622;--panel:#1b2233;--line:#3a465e;--text:#f2f5fc;--muted:#c0ccdf;--accent:#b9d1ff;--tab:#242f44;--good:#a1e2d0}
*{box-sizing:border-box}body{margin:0;background:var(--base);color:var(--text);font:1rem/1.55 system-ui,sans-serif}
main{width:min(86rem,100% - 2.5rem);margin:auto;padding:2.5rem 0 4rem}h1{font-size:clamp(2rem,4vw,3.8rem);line-height:1.04;margin:.5rem 0 1rem}
h2{font-size:1.45rem;margin:0 0 .75rem}h3{margin:0 0 .25rem;font-size:1.1rem}p{margin:.5rem 0 .75rem;max-width:76ch}p,small{color:var(--muted)}
a{color:var(--accent);text-underline-offset:.18em}a:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
section{padding:1.4rem;margin:1.6rem 0;border:1px solid var(--line);border-radius:.7rem;background:var(--panel)}header{padding-bottom:.65rem}
.facts{display:flex;flex-wrap:wrap;gap:1rem 2rem;margin:1.4rem 0}.facts strong{display:block;font-size:1.65rem;line-height:1.2}.facts span{color:var(--muted)}
.scroll{overflow:auto}table{width:100%;border-collapse:collapse;min-width:45rem}th,td{border-bottom:1px solid var(--line);padding:.6rem .5rem;text-align:start}thead th{color:var(--accent)}
tbody tr:last-child>*{border-bottom:0}progress{width:5.4rem;height:.62rem;accent-color:var(--good);vertical-align:middle;margin-inline-end:.4rem}code{color:var(--accent)}
.toolbar{display:flex;flex-wrap:wrap;gap:1rem;margin:.75rem 0}label{display:grid;gap:.3rem;min-width:min(100%,14rem)}input,select{background:var(--tab);color:var(--text);border:1px solid var(--line);border-radius:.35rem;padding:.45rem;font:inherit}
.wave{padding:.75rem 0;border-bottom:1px solid var(--line)}.wave:last-child{border-bottom:0}.samples{display:flex;flex-wrap:wrap;gap:.6rem}.samples span{padding:.35rem .7rem;border:1px solid var(--line);border-radius:.35rem}
</style>
</head>
<body><main>
<header>
<h1>Couverture des catalogues Ender</h1>
<p>Inventaire des sources locales d’Ender. Le corpus comprend les textes des packages et des applications d’exemple qui fournissent des catalogues.</p>
<div class="facts">
<div><strong>@@CATALOGUES@@</strong><span>couples package–domaine</span></div>
<div><strong>@@CORPUS@@</strong><span>clés traduisibles</span></div>
<div><strong>@@DELIVERED@@</strong><span>locales avec des fichiers</span></div>
<div><strong>@@NEW@@</strong><span>locales du lot élargi antérieur</span></div>
<div><strong>@@FILES@@</strong><span>fichiers tous formats</span></div>
</div>
<p>Le français et l’anglais servent de références validées. Toute autre valeur livrée est « traduit, à relire ». La colonne « Manquant » compte les clés absentes du catalogue demandé, indépendamment de ce que le repli affiche. Les deux titres invariants des démonstrations SQL et les copies entre formats sont exclus des statistiques de traductions. Le total global compte chaque clé d’exception une fois. Le détail par package présente aussi les variantes historiques conservées.</p>
</header>
<section>
<h2>Couverture par locale</h2>
<div class="toolbar"><label>Filtrer les locales livrées<input id="find-release" type="search" autocomplete="off"></label></div>
<div class="scroll"><table><thead><tr><th>Locale</th><th>Écriture et sens</th><th>Couverture livrée</th><th>Validé</th><th>À relire</th><th>Manquant</th><th>État</th></tr></thead><tbody id="release"></tbody></table></div>
<div class="samples" aria-label="Messages génériques en arabe, hébreu et chinois">
<span lang="ar" dir="rtl">حدث خطأ غير متوقع.</span><span lang="he" dir="rtl">אירעה שגיאה בלתי צפויה.</span>
<span lang="zh-Hans">发生意外错误。</span><span lang="zh-Hant">發生未預期的錯誤。</span>
</div>
</section>
<section>
<h2>Détail par package et domaine</h2>
<div class="toolbar"><label>Locale<select id="locale"></select></label><label>Package<select id="package"></select></label></div>
<div class="scroll"><table><thead><tr><th>Package</th><th>Domaine</th><th>Formats</th><th>Couverture livrée</th><th>Validé</th><th>À relire</th><th>Manquant</th></tr></thead><tbody id="matrix"></tbody></table></div>
</section>
<section>
<h2>Vagues et sources</h2><div id="waves"></div>
<p>Les modèles directs Argos et le modèle multilingue M2M100 tournent localement. Les paramètres sont contrôlés après génération et les textes identiques à la référence anglaise sont écartés. Le rapport recense les valeurs écrites et les lacunes du corpus, sans évaluer la qualité linguistique.</p>
<p><code>arq</code> identifie une cible arabe algérienne distincte. <code>ar-DZ</code> identifie un contexte régional de l’arabe. Le lot ne dispose d’aucun modèle exact exploité pour ces deux cibles.</p>
</section>
<section>
<h2>Inventaire des locales</h2>
<p>@@INVENTORY@@ balises issues notamment d’Unicode CLDR @@CLDR@@. « Hors audit initial » indique une locale à examiner. La présence d’une balise dans l’inventaire témoigne de son identification, indépendamment de sa couverture dans Ender.</p>
<div class="toolbar"><label>Rechercher un nom, une balise ou une vague<input type="search" id="search" autocomplete="off"></label></div>
<p id="count" aria-live="polite"></p>
<div class="scroll"><table><thead><tr><th>Balise</th><th>Locale</th><th>Écriture et sens</th><th>Vague</th><th>Ressource</th><th>État</th></tr></thead><tbody id="inventory"></tbody></table></div>
</section>
<footer><p>Ce bilan porte sur les textes livrés dans les catalogues Ender. Les textes métier des applications relèvent de leurs propres catalogues.</p>
<p><a href="I18N.md">Convention Ender</a> · <a href="https://www.unicode.org/cldr/charts/49/">Données CLDR</a> · <a href="https://www.rfc-editor.org/rfc/rfc5646">RFC 5646</a> · <a href="https://github.com/argosopentech/argospm-index">Index des modèles Argos</a> · <a href="https://huggingface.co/facebook/m2m100_418M">M2M100</a> · <a href="https://aclanthology.org/2020.eamt-1.61/">Attribution OPUS-MT</a></p></footer>
</main>
<script type="application/json" id="source">@@DATA@@</script>
<script>
const data=JSON.parse(document.querySelector('#source').textContent);
const byId=id=>document.getElementById(id);
const names=new Intl.DisplayNames(['fr'],{type:'language',fallback:'none'});
function element(tag,text){const node=document.createElement(tag);if(text!==undefined) node.textContent=text;return node;}
function record(parent,cells){const row=element('tr');for(const value of cells){const cell=element('td');cell.append(value instanceof Node?value:document.createTextNode(value));row.append(cell);}parent.append(row);}
function name(tag){if(tag==='arq')return 'Arabe algérien';try{return names.of(tag)||tag;}catch{return tag;}}
function label(tag){const text=name(tag);return text===tag?tag:text+' ('+tag+')';}
function reading(tag){const entry=data.locales[tag];return entry.script?entry.script+' · '+(entry.direction==='rtl'?'droite à gauche':'gauche à droite'):'À vérifier';}
function progress(count,total){const node=element('span'), bar=element('progress');bar.max=total;bar.value=count;bar.setAttribute('aria-label',count+' sur '+total);node.append(bar,document.createTextNode(count+' / '+total+' · '+(100*count/total).toLocaleString('fr',{maximumFractionDigits:1})+' %'));return node;}
function reference(tag){return tag==='en'||tag==='fr';}
function counts(tag,present,total){return [reference(tag)?present:0,reference(tag)?0:present,total-present];}
function state(tag,present){
 if(present===0)return data.locales[tag].wave==='Hors audit initial'?'Non audité':'Manquant';
 if(reference(tag))return 'Référence validée';
 return present===data.total?'Complet, à relire':'Partiel, traduit, à relire';
}
const totals=data.totals;
function release(){
 const query=byId('find-release').value.toLowerCase(),body=byId('release');body.replaceChildren();
 for(const tag of data.targets){const present=totals[tag];if(!label(tag).toLowerCase().includes(query))continue;
 record(body,[label(tag),reading(tag),progress(present,data.total),...counts(tag,present,data.total),state(tag,present)]);}
}
function option(value,text){const node=element('option',text);node.value=value;return node;}
const locales=byId('locale'), packages=byId('package');
for(const tag of [...data.targets,...Object.keys(data.locales).filter(tag=>!data.targets.includes(tag))]) locales.append(option(tag,label(tag)));
locales.value='fr';packages.append(option('','Tous les packages'));
for(const name of new Set(data.rows.map(row=>row.package))) packages.append(option(name,name));
function detail(){
 const tag=locales.value,body=byId('matrix');body.replaceChildren();
 for(const row of data.rows){if(packages.value&&row.package!==packages.value)continue;const present=row.values[tag]||0;
 record(body,[row.package,row.domain,row.formats.join(', '),progress(present,row.count),...counts(tag,present,row.count)]);}
}
function inventory(){
 const query=byId('search').value.toLowerCase(),body=byId('inventory');body.replaceChildren();let visible=0;
 for(const [tag,entry] of Object.entries(data.locales)){const status=state(tag,totals[tag]||0);
 if(![tag,label(tag),entry.script,entry.wave,entry.source,status].join(' ').toLowerCase().includes(query))continue;
 record(body,[tag,name(tag),reading(tag),entry.wave,entry.source||'À inventorier',status]);visible++;}
 byId('count').textContent=visible+' locale(s) affichée(s)';
}
for(const wave of data.waves){const block=element('div');block.className='wave';
 block.append(element('h3',wave.name),element('p',wave.locales.join(', ')),element('p',wave.criterion));byId('waves').append(block);}
locales.addEventListener('change',detail);packages.addEventListener('change',detail);
byId('find-release').addEventListener('input',release);byId('search').addEventListener('input',inventory);release();detail();inventory();
</script>
</body>
</html>'''
for key, value in {
    'CATALOGUES': len(rows), 'CORPUS': total, 'DELIVERED': len(targets),
    'NEW': len(new), 'FILES': len(files), 'INVENTORY': len(inventory),
    'CLDR': likely_data['version']['_cldrVersion'], 'DATA': payload,
}.items():
    document = document.replace(f'@@{key}@@', str(value))
expansion.atomic_write(expansion.DOCS / 'I18N-COUVERTURE.html', (document + '\n').encode())
print(len(new), 'locales du lot élargi antérieur,', len(targets), 'avec fichiers,', len(files), 'fichiers')
