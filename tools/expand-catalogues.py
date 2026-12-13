#!/usr/bin/env python3
"""Generate Ender catalogue drafts with local models and auditable inputs."""

import argparse
import ast
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile


WORKSPACE = Path(__file__).resolve().parents[1]
DOCS = WORKSPACE.parent / 'Php-Ender-Documentation'
CONTROL = re.compile(r'[\x00-\x08\x0B-\x1F\u202A-\u202E\u2066-\u2069\uFFFD]')
PROTECTED = re.compile(
    r"\{[a-zA-Z][a-zA-Z0-9_]*\}|%(?:[1-9][0-9]*\$)?[sdif]|%%|</?[a-zA-Z][^<>]*>"
)
CATALOGUE = re.compile(r'([A-Za-z][A-Za-z0-9-]*)\.([A-Za-z0-9-]+)\.(json|xml|ya?ml|xlf|xliff)\Z')
MODEL_MEMBER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]*/(?:sentencepiece\.model|bpe\.model|metadata\.json|README\.md|model/[A-Za-z0-9][A-Za-z0-9_.-]*)\Z')


def load_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write_json(path, value):
    atomic_write(path, (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode())


def atomic_write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_bytes(value)
    temporary.replace(path)


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def catalogue_values(path):
    if path.suffix == '.json':
        return load_json(path)
    root = ET.parse(path).getroot()
    if root.attrib.get('version') == '2.0':
        return {unit.attrib['id']: unit.find('.//{*}target').text for unit in root.iterfind('.//{*}unit')}
    return {unit.attrib['id']: unit.find('{*}target').text for unit in root.iterfind('.//{*}trans-unit')}


def inventory():
    catalogues = {}
    existing = {}
    considered = load_json(WORKSPACE / 'projects.json')['projects']
    for package in considered:
        if not package['name'].startswith('ender/'):
            continue
        directory = (WORKSPACE.parent / package['directory'] / 'Translate').resolve()
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            match = CATALOGUE.fullmatch(path.name)
            if not match:
                continue
            domain, locale, extension = match.groups()
            identifier = package['name'] + '/' + domain
            existing[str(path)] = checksum(path)
            if locale != 'en':
                continue
            entry = catalogues.setdefault(identifier, {'directory': str(directory), 'domain': domain, 'formats': []})
            entry['formats'].append(extension)
            if extension in ('json', 'xlf', 'xliff') and ('values' not in entry or extension == 'json'):
                entry['values'] = catalogue_values(path)
    if not catalogues or any('values' not in entry for entry in catalogues.values()):
        raise ValueError('Missing canonical English catalogue')
    return catalogues, existing


def model_plan(work, policy):
    old_locales = set(policy['release'])
    sources = policy['modelSources']
    declared = [locale for wave in policy['waves'] for locale in wave['locales']]
    priority = {locale: index for index, locale in enumerate(declared)}
    argos = {}
    for record in load_json(work / 'argos-index.json'):
        if record['from_code'] != 'en':
            continue
        code = record['to_code']
        locale = sources['argos']['localeAliases'].get(code, code)
        if locale in old_locales:
            continue
        url = next((url for url in record['links'] if urllib.parse.urlsplit(url).scheme == 'https'), None)
        if url:
            argos[locale] = {'code': code, 'url': url, 'version': record['package_version'], 'name': record['to_name']}
    options = sources['m2m100']
    text = (work / 'm2m100-language-codes.txt').read_text(encoding='utf-8')
    codes = ast.literal_eval(re.search(r'"m2m100": (\[[^\r\n]+?\])', text)[1])
    m2m = {}
    for code in codes:
        locale = options['localeAliases'].get(code, code)
        if locale not in old_locales and code not in options['ambiguousCodes']:
            m2m[locale] = {'code': code}
    order = sorted(set(argos) | set(m2m), key=lambda tag: (priority.get(tag, len(priority)), tag))
    return {tag: {**({'argos': argos[tag]} if tag in argos else {}),
                  **({'m2m100': m2m[tag]} if tag in m2m else {})} for tag in order}


def fetch_asset(path, url, expected=None):
    if urllib.parse.urlsplit(url).scheme != 'https':
        raise ValueError('Model resources require HTTPS')
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(path.suffix + '.download')
        subprocess.run(['curl', '--fail', '--silent', '--show-error', '--location', '--retry', '2',
                        '--max-time', '240', '--output', str(part), url], check=True)
        if path.suffix == '.argosmodel' and not zipfile.is_zipfile(part):
            raise ValueError('Resource is not an Argos model archive')
        if expected and checksum(part) != expected:
            raise ValueError('Unexpected weight digest')
        part.replace(path)
    digest = checksum(path)
    if expected and digest != expected:
        raise ValueError('Unexpected cached weight digest')
    return digest


def fetch_models(args, policy):
    sources = policy['modelSources']
    fetch_asset(args.work_dir / 'argos-index.json', sources['argos']['index'])
    fetch_asset(args.work_dir / 'm2m100-language-codes.txt', sources['m2m100']['tokenizerSource'])
    plan = model_plan(args.work_dir, policy)
    engine = args.engine
    files = []
    if engine == 'argos':
        for resource in (models['argos'] for models in plan.values() if 'argos' in models):
            files.append((resource['code'] + '.argosmodel', resource['url'], None))
    else:
        model = sources['m2m100']
        base = f"https://huggingface.co/{model['model']}/resolve/{model['revision']}/"
        for name in ('config.json', 'shared_vocabulary.json', 'sentencepiece.bpe.model', 'model.bin'):
            files.append(('m2m100/' + name, base + name + '?download=true',
                          model['weightsSha256'] if name == 'model.bin' else None))

    def fetch(item):
        relative, url, expected = item
        try:
            digest = fetch_asset(args.work_dir / 'models' / relative, url, expected)
            print(relative, 'OK', flush=True)
            return {'file': relative, 'url': url, 'sha256': digest}
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            print(relative, str(exc), flush=True)
            return {'file': relative, 'url': url, 'unavailable': str(exc)}

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        write_json(args.work_dir / f'download-{engine}.json', list(pool.map(fetch, files)))


def literal(value):
    return ''.join(char.casefold() for char in unicodedata.normalize('NFC', value) if char.isalnum())


def invariant(identifier, key):
    return key == 'app.title' and identifier in ('ender/demo-mysql/message', 'ender/demo-sqlite/message')


def protected_source(text, mode):
    tokens = list(dict.fromkeys(PROTECTED.findall(text)))
    if set('{}<>').intersection(PROTECTED.sub('', text)):
        return None
    result = text
    markers = {}
    for index, token in enumerate(tokens):
        marker = str(76180319 + 62849 * index) if mode == 'digits' else token
        if marker != token and marker in result:
            raise ValueError('Marker collision in reference catalogue')
        result = result.replace(token, marker)
        markers[marker] = token
    return result, markers


def restore_translation(translation, original, markers):
    result = unicodedata.normalize('NFC', translation.replace('▁', ' ').strip())
    for marker, token in markers.items():
        if marker.isascii() and marker.isdecimal() and not token.isdecimal():
            pattern = ''.join(re.escape(digit) + r'[\s\u066C\u202F.,]?' for digit in marker[:-1]) + marker[-1]
            translated_digits = ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in result)
            result = re.sub(pattern, token, translated_digits)
    if Counter(PROTECTED.findall(original)) != Counter(PROTECTED.findall(result)):
        return None
    ordered_directives = r'</?[^<>]+>|%(?:[sdif]|%)'
    if re.findall(ordered_directives, original) != re.findall(ordered_directives, result):
        return None
    visible = PROTECTED.sub('', result)
    if not visible or set('{}<>').intersection(visible) or CONTROL.search(result) or '⁇' in result:
        return None
    if literal(visible) == literal(PROTECTED.sub('', original)) or '\n' in result:
        return None
    # A model must preserve line and tag boundaries, especially before embedding the text.
    return result if literal(visible) else None


def script_matcher(locale, cldr, regex):
    script = next((x for x in locale.split('-')[1:] if len(x) == 4 and x.isalpha()), None)
    likely = cldr.get(locale, cldr.get(locale.split('-')[0], 'und-Latn')).split('-')
    script = script or likely[1]
    alternatives = {'Jpan': ['Kana', 'Hira', 'Hani'], 'Kore': ['Hang', 'Hani'],
                    'Hans': ['Hani'], 'Hant': ['Hani']}.get(script, [script])
    target = regex.compile('|'.join(r'\p{Script=' + code + '}' for code in alternatives))
    letters = regex.compile(r'\p{Letter}')
    return lambda text: any(target.fullmatch(letter) for letter in letters.findall(PROTECTED.sub('', text)))


def translate(catalogues, infer, supports_script, fill=None):
    result = {identifier: dict(values) for identifier, values in (fill or {}).items()}
    pending = {}
    for identifier, entry in catalogues.items():
        selected = result.setdefault(identifier, {})
        for key, source in entry['values'].items():
            if key in selected or invariant(identifier, key):
                continue
            pending.setdefault(source, []).append((identifier, key))
    for mode in ('digits', 'original'):
        # Split natural text by line and keep the original newline positions intact.
        groups = {}
        for source in pending:
            lines = source.split('\n')
            pieces = [protected_source(line, mode) if literal(line) else (line, {}) for line in lines]
            if all(piece is not None for piece in pieces):
                if mode == 'original' and not any(markers for _, markers in pieces):
                    continue
                groups[source] = (lines, pieces)
        prompts = list(dict.fromkeys(prompt for _, pieces in groups.values() for prompt, _ in pieces if literal(prompt)))
        if not prompts:
            continue
        translations = dict(zip(prompts, infer(prompts), strict=True))
        for source, (lines, pieces) in groups.items():
            candidate = []
            for original, (prompt, markers) in zip(lines, pieces, strict=True):
                if not literal(original):
                    candidate.append(original)
                    continue
                rendered = restore_translation(translations[prompt], original, markers)
                if rendered is None or not supports_script(rendered):
                    break
                candidate.append(rendered)
            if len(candidate) == len(lines):
                for identifier, key in pending.pop(source):
                    result[identifier][key] = '\n'.join(candidate)
    return result


def configure_models(args):
    if args.python_dir:
        sys.path.insert(0, str(args.python_dir))
    if args.cuda_dll_dir and os.name == 'nt':
        handles = [os.add_dll_directory(str(directory)) for directory in args.cuda_dll_dir]
    else:
        handles = []
    import ctranslate2
    import regex
    import sentencepiece
    return ctranslate2, regex, sentencepiece, handles


def translators(args, engine, library, sentencepiece):
    models = args.work_dir / 'models'

    def open_model(directory):
        return library.Translator(str(directory), device=args.device,
                                  compute_type='int8_float16' if args.device == 'cuda' else 'int8',
                                  intra_threads=args.threads)

    if engine == 'm2m100':
        folder = models / 'm2m100'
        translator = open_model(folder)
        tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(folder / 'sentencepiece.bpe.model'))

        def inference(code):
            def infer(texts):
                encoded = [['__en__', *tokens, '</s>'] for tokens in tokenizer.encode(texts, out_type=str)]
                target = [['__' + code + '__']] * len(texts)
                output = translator.translate_batch(encoded, target_prefix=target, return_end_token=False,
                                                    beam_size=3, batch_type='tokens', max_batch_size=800,
                                                    max_decoding_length=128)
                return tokenizer.decode([row.hypotheses[0][1:] for row in output])
            return infer
        return inference

    def inference(code):
        archive = models / (code + '.argosmodel')
        scratch = models / 'argos' / code
        with zipfile.ZipFile(archive) as zip_file:
            selected = [member for member in zip_file.namelist() if MODEL_MEMBER.fullmatch(member)]
            if not selected or len({member.split('/')[0] for member in selected}) != 1:
                raise ValueError('Unexpected Argos model layout for ' + code)
            zip_file.extractall(scratch, members=selected)
        folder = scratch / selected[0].split('/')[0]
        metadata = load_json(folder / 'metadata.json')
        if metadata['from_code'] != 'en' or metadata['to_code'] != code:
            raise ValueError('Unexpected translation direction for ' + code)
        translator = open_model(folder / 'model')
        if (folder / 'sentencepiece.model').is_file():
            tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(folder / 'sentencepiece.model'))

            def encode(texts):
                return tokenizer.encode(texts, out_type=str)
        else:
            from argostranslate.tokenizer import BPETokenizer
            tokenizer = BPETokenizer(folder / 'bpe.model', 'en', code)

            def encode(texts):
                return [tokenizer.encode(text) for text in texts]

        def infer(texts):
            output = translator.translate_batch(encode(texts),
                                                beam_size=3, repetition_penalty=1.12,
                                                batch_type='tokens', max_batch_size=720,
                                                max_decoding_length=128)
            return [tokenizer.decode(row.hypotheses[0]) for row in output]
        return infer
    return inference


def run_engine(args, plan, catalogues):
    engine = args.engine
    ctranslate2, regex, sentencepiece, dll_handles = configure_models(args)
    cldr = load_json(args.cldr)['supplemental']['likelySubtags']
    models = args.work_dir / 'models'
    chosen = set(args.locales.split(',')) if args.locales else plan.keys()
    selected = [(locale, sources[engine]) for locale, sources in plan.items() if engine in sources and locale in chosen]
    if engine == 'm2m100':
        folder = models / 'm2m100'
        expected = load_json(DOCS / 'I18N-LOCALES.json')['modelSources']['m2m100']['weightsSha256']
        if checksum(folder / 'model.bin') != expected:
            raise ValueError('Unexpected M2M100 weights')
        evidence = {p.name: checksum(p) for p in sorted(folder.iterdir()) if p.is_file()}
    else:
        evidence = None
    inference = translators(args, engine, ctranslate2, sentencepiece)

    def generate(item):
        locale, resource = item
        path = args.work_dir / 'drafts' / engine / (locale + '.json')
        code = resource['code']
        if engine == 'argos':
            archive = models / (code + '.argosmodel')
            if not archive.exists():
                print(engine, locale, 'model archive unavailable', flush=True)
                return
            model = {archive.name: checksum(archive)}
        else:
            model = evidence
        direct = args.work_dir / 'drafts' / 'argos' / (locale + '.json')
        direct_digest = checksum(direct) if engine == 'm2m100' and direct.exists() else None
        fill = load_json(direct)['values'] if direct_digest else None
        cache_key = {
            'engine': engine, 'source': args.input_digest, 'model': model, 'version': ctranslate2.__version__,
            'algorithm': args.algorithm, 'cldr': args.cldr_digest, 'device': args.device, 'direct': direct_digest,
        }
        if path.exists() and load_json(path)['fingerprint'] == cache_key:
            return
        try:
            values = translate(catalogues, inference(code), script_matcher(locale, cldr, regex), fill)
        except (RuntimeError, ValueError, OSError) as exc:
            print(engine, locale, str(exc), flush=True)
            return
        write_json(path, {'fingerprint': cache_key, 'values': values})
        print(engine, locale, sum(map(len, values.values())), flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(generate, selected))


def catalogue_bytes(extension, domain, locale, values):
    if extension == 'json':
        return (json.dumps(values, ensure_ascii=False, indent=2) + '\n').encode()
    if extension in ('yaml', 'yml'):
        return ''.join(f'{key}: {json.dumps(value, ensure_ascii=False)}\n' for key, value in values.items()).encode()
    if extension == 'xml':
        root = ET.Element('translations')
        for key, value in values.items():
            ET.SubElement(root, 'text', {'key': key}).text = value
    else:
        root = ET.Element('xliff', {'xmlns': 'urn:oasis:names:tc:xliff:document:1.2', 'version': '1.2'})
        file = ET.SubElement(root, 'file', {
            'source-language': 'en', 'target-language': locale, 'datatype': 'plaintext', 'original': domain,
        })
        body = ET.SubElement(file, 'body')
        for key, value in values.items():
            unit = ET.SubElement(body, 'trans-unit', {'id': key})
            ET.SubElement(unit, 'source').text = key
            ET.SubElement(unit, 'target').text = value
    ET.indent(root, space='  ')
    return ET.tostring(root, encoding='utf-8', xml_declaration=True) + b'\n'


def apply(args, plan, catalogues, existing):
    baseline = load_json(args.work_dir / 'before.json')
    if any(existing.get(path) != digest for path, digest in baseline.items()):
        raise ValueError('An existing catalogue changed during generation')
    records = {}
    pending = {}
    for locale, sources in plan.items():
        values = {identifier: {} for identifier in catalogues}
        models = {}
        for engine in ('m2m100', 'argos'):
            draft = args.work_dir / 'drafts' / engine / (locale + '.json')
            if draft.exists():
                bundle = load_json(draft)
                if bundle['fingerprint']['source'] != args.input_digest:
                    raise ValueError('Draft corpus drift for ' + locale)
                models[engine] = bundle['fingerprint']['model']
                for identifier, messages in bundle['values'].items():
                    values[identifier].update(messages)
        if not any(values.values()):
            records[locale] = {'models': models, 'counts': {}, 'status': 'aucune valeur admissible'}
            continue
        counts = {}
        for identifier, entry in catalogues.items():
            language = values[identifier]
            localized = {key: language[key] for key in entry['values'] if key in language}
            counts[identifier] = len(localized)
            if not localized:
                continue
            for key, text in entry['values'].items():
                if invariant(identifier, key):
                    localized[key] = text
            for extension in entry['formats']:
                target = Path(entry['directory']) / f"{entry['domain']}.{locale}.{extension}"
                payload = catalogue_bytes(extension, entry['domain'], locale, localized)
                if target.exists() and target.read_bytes() != payload:
                    raise ValueError('Refusing to overwrite an existing catalogue: ' + str(target))
                if not target.exists():
                    pending[target] = payload
        records[locale] = {'models': models, 'counts': counts, 'status': 'traduit, à relire'}
    for path, payload in pending.items():
        atomic_write(path, payload)
    write_json(args.work_dir / 'coverage.json', records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('fetch', 'plan', 'generate', 'apply'))
    parser.add_argument('work_dir', type=Path)
    parser.add_argument('--cldr', type=Path)
    parser.add_argument('--python-dir', type=Path)
    parser.add_argument('--cuda-dll-dir', type=Path, action='append')
    parser.add_argument('--engine', choices=('argos', 'm2m100'), default='argos')
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cpu')
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--locales', help='Comma-separated tags for an individual generation wave')
    args = parser.parse_args()
    args.work_dir = args.work_dir.resolve()
    policy = load_json(DOCS / 'I18N-LOCALES.json')
    if args.action == 'fetch':
        fetch_models(args, policy)
        return
    catalogues, existing = inventory()
    plan = model_plan(args.work_dir, policy)
    canonical = {identifier: entry['values'] for identifier, entry in catalogues.items()}
    args.input_digest = hashlib.sha256(json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if args.action == 'plan':
        if not (args.work_dir / 'before.json').exists():
            write_json(args.work_dir / 'before.json', existing)
        write_json(args.work_dir / 'plan.json', plan)
        write_json(args.work_dir / 'corpus.json', canonical)
        print(len(plan), 'locale(s) with a candidate model for', len(canonical), 'catalogue(s)')
    elif args.action == 'generate':
        if not args.cldr:
            parser.error('--cldr must point to the CLDR likelySubtags data')
        args.algorithm = checksum(Path(__file__))
        args.cldr_digest = checksum(args.cldr)
        run_engine(args, plan, catalogues)
    else:
        apply(args, plan, catalogues, existing)


if __name__ == '__main__':
    main()
