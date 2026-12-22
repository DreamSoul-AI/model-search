"""Collect discovery-channel model listings and match them to library records."""

from collections import defaultdict
import gzip
import json
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.robotparser import RobotFileParser

from research_sources import SOURCE_FAILURES, USER_AGENT, check_robots, hosted_repo, public_endpoint

LISTING_CHANNELS = {
    'Artificial Analysis': 'artificial_analysis',
    'LMArena': 'lmarena',
    'OpenCompass': 'opencompass',
    'Music Arena': 'music_arena',
}
AA_SKIP = {
    'recommend', 'releases', 'comparisons', 'multilingual', 'caching',
    'creators', 'open-source',
}
AA_TABLE = re.compile(r'Model weights</span></th><td[^>]*>.*?href="(https://[^"]+)"')
AA_CANONICAL = re.compile(r'rel="canonical"[^>]*href="([^"]+)"|href="([^"]+)"[^>]*rel="canonical"')
AA_TITLE = re.compile(r'property="og:title" content="([^"]+)"')
AA_CREATOR = re.compile(r'/creators/([A-Za-z0-9._-]+)')
AA_SLUG = re.compile(r'https://artificialanalysis\.ai/models/([a-z0-9][a-z0-9-]*)')
ARENA_CONFIGS = (
    'text', 'vision', 'search', 'document', 'webdev',
    'text_to_image', 'image_edit', 'text_to_video', 'image_to_video', 'video_edit', 'agent',
)
OPENCOMPASS_BOARDS = (
    ('official', 'https://cdn.opencompass.org.cn/assets/lm/data-lm-ability_official.json'),
    ('benchmark', 'https://cdn.opencompass.org.cn/assets/lm/data-lm-ability_benchmark.json'),
)
MUSIC_INDEX = 'https://api.github.com/repos/gclef-cmu/music-arena/contents/components/frontend/ma_frontend/leaderboard'
ORG = {
    'alibaba': 'Alibaba Cloud',
    'alibaba cloud': 'Alibaba Cloud',
    'deepseek': 'DeepSeek',
    'moonshot': 'Moonshot AI',
    'moonshot ai': 'Moonshot AI',
    'zai': 'Z.ai',
    'zhipu': 'Z.ai',
    'zhipu ai': 'Z.ai',
    'thinky': 'Thinking Machines Lab',
    'thinking machines': 'Thinking Machines Lab',
    'thinking machines lab': 'Thinking Machines Lab',
    'meta': 'Meta',
    'mistral': 'Mistral AI',
    'mistral ai': 'Mistral AI',
    'nvidia': 'NVIDIA',
    'xiaomi': 'Xiaomi MiMo',
    'xiaomi mimo': 'Xiaomi MiMo',
    'zai-org': 'Z.ai',
    'tencent': 'Tencent',
    'minimax': 'MiniMax',
    'reflection': 'reflection',
    'stepfun': 'StepFun',
    'google': 'Google DeepMind',
    'google deepmind': 'Google DeepMind',
    'openai': 'OpenAI',
    'bytedance': 'ByteDance Seed',
    'bytedance seed': 'ByteDance Seed',
    'stability ai': 'Stability AI',
    'stabilityai': 'Stability AI',
    'ibm': 'IBM Granite',
    'ibm granite': 'IBM Granite',
    'liquid': 'Liquid AI',
    'liquid ai': 'Liquid AI',
    'cohere': 'CohereLabs',
    'coherelabs': 'CohereLabs',
    'microsoft': 'Microsoft Research',
    'microsoft research': 'Microsoft Research',
    'ai2': 'Allen Institute for AI',
    'allenai': 'Allen Institute for AI',
    'allen institute for ai': 'Allen Institute for AI',
    'openbmb': 'OpenBMB',
    'inclusionai': 'inclusionAI',
    'ant group': 'inclusionAI',
    'poolside': 'poolside',
    'black forest labs': 'Black Forest Labs',
    'bfl': 'Black Forest Labs',
    'tongyi-mai': 'Tongyi-MAI',
    'hidream': 'HiDream.ai',
    'hidream.ai': 'HiDream.ai',
}
PRECISION = re.compile(r'(?:^|-)(?:bf16|fp16|fp32|fp8|mxfp8|fp4|mxfp4|nvfp4|int8|int4)(?:-|$)', re.I)
QUANT = re.compile(r'(?:gguf|gptq|awq|exl2|mlx|onnx|bnb)', re.I)
HF_REPO = re.compile(
    r'https://(?:www\.)?(?:huggingface\.co/|modelscope\.cn/models/)([^/\s]+)/([^/\s#?]+)',
    re.I,
)
EFFORT = re.compile(r'\((?:[^)]*\b)?(?:max|high|xhigh|thinking)(?:\b[^)]*)\)', re.I)
PRECISION_PAREN = re.compile(
    r'\((?:[^)]*\b)?(?:bf16|fp16|fp32|fp8|mxfp8|fp4|mxfp4|nvfp4|int8|int4)(?:\b[^)]*)\)',
    re.I,
)


def listing_channel(name):
    return LISTING_CHANNELS.get(name)


def call(get, url, body=None, method=None):
    if body is None and method is None:
        return get(url)
    try:
        return get(url, body=body, method=method)
    except TypeError:
        if method and method != ('PUT' if body is not None else 'GET'):
            raise
        return get(url, body=body) if body is not None else get(url)


def decode_body(data):
    if isinstance(data, str):
        return data.encode('utf-8')
    if data[:2] == b'\x1f\x8b':
        return gzip.decompress(data)
    return data


def read_json(get, url):
    return json.loads(decode_body(call(get, url)).decode('utf-8'))


def allow_listing_url(url, get):
    public_endpoint(url)
    try:
        check_robots(url, get)
    except HTTPError as error:
        if error.code not in (403, 404, 410):
            raise
        # 有的数据站点不提供可读的 robots.txt，入口页本身仍按公开名单读取。
        robots = RobotFileParser()
        robots.parse([])
        if not robots.can_fetch(USER_AGENT, url):
            raise ValueError('robots.txt 限制读取登记入口。') from error


def publisher_hint(value):
    text = (value or '').strip()
    if not text:
        return None
    folded = text.casefold()
    return ORG.get(folded) or ORG.get(folded.replace('-', ' '))


def repo_key(url):
    parsed = hosted_repo(url) if isinstance(url, str) else None
    if parsed:
        return parsed[1].casefold(), parsed[2].casefold()
    match = HF_REPO.search(url or '')
    if not match:
        return None
    return match.group(1).casefold(), match.group(2).casefold()


def norm(value):
    text = (value or '').casefold()
    text = EFFORT.sub(' ', text)
    text = PRECISION_PAREN.sub(' ', text)
    text = text.replace('_', '-').replace('.', '-').replace(' ', '-')
    text = re.sub(r'[^a-z0-9+-]+', '-', text)
    text = re.sub(r'-{2,}', '-', text).strip('-')
    return re.sub(r'20(\d{6})', r'\1', text)


def strip_precision(value):
    text = value
    while True:
        nxt = PRECISION.sub('-', '-' + text + '-').strip('-')
        nxt = re.sub(r'-{2,}', '-', nxt)
        if nxt == text:
            return text
        text = nxt


def size_tokens(value):
    return set(re.findall(r'\d+(?:\.\d+)?b', norm(value)))


def sizes_conflict(left, right):
    first, second = size_tokens(left), size_tokens(right)
    return bool(first and second and first.isdisjoint(second))


def listing_precision(name):
    tokens = []
    for item in re.findall(r'\(([^)]*)\)', name or ''):
        tokens.extend(re.findall(r'\b(?:BF16|FP16|FP32|FP8|MXFP8|FP4|MXFP4|NVFP4|INT8|INT4)\b', item, re.I))
    return [token.casefold() for token in tokens]


def is_root(row):
    return row['variant_type'] in (None, '主体')


def pick(hits, publisher, listing_name):
    if publisher:
        same = [row for row in hits if row['publisher'] == publisher]
        if same:
            hits = same
        elif hits:
            return None, 'other-publisher'
    if QUANT.search(listing_name or '') is None:
        hits = [row for row in hits if not QUANT.search(row['name'] or '')]
    precisions = listing_precision(listing_name)
    if precisions:
        named = [row for row in hits if any(token in row['norm'] for token in precisions)]
        if not named:
            return None, 'precision-mismatch'
        hits = named
    roots = [row for row in hits if is_root(row)]
    if len(roots) == 1:
        return roots[0], 'unique-root'
    if len(hits) == 1:
        return hits[0], 'unique'
    publishers = {row['publisher'] for row in (roots or hits)}
    if len(publishers) == 1 and len(roots) == 1:
        return roots[0], 'unique-root'
    return None, 'ambiguous' if hits else 'none'


def match_name(index, name, publisher=None):
    target = norm(name)
    hits = list(index['by_norm'].get(target) or [])
    chosen, reason = pick(hits, publisher, name)
    if chosen:
        return chosen, reason
    if hits:
        return None, reason if reason != 'none' else 'ambiguous'
    stripped = [row for row in index['models'] if strip_precision(row['norm']) == target]
    chosen, reason = pick(stripped, publisher, name)
    if chosen:
        return chosen, 'precision-' + reason
    return None, 'ambiguous' if stripped else 'none'


def match_repo(index, url, listing_name):
    key = repo_key(url)
    if not key:
        return None, 'no-repo'
    hits, seen = [], set()
    for row in index['by_repo'].get(key) or []:
        if row['id'] not in seen:
            hits.append(row)
            seen.add(row['id'])
    if not hits:
        owners = index['accounts'].get(key[0]) or set()
        name_hits = [row for row in index['models'] if row['name'].casefold() == key[1]]
        if owners:
            name_hits = [row for row in name_hits if row['publisher'] in owners]
        hits = name_hits
    chosen, reason = pick(hits, None, listing_name)
    if chosen:
        if sizes_conflict(listing_name, chosen['name']) or sizes_conflict(url, chosen['name']):
            return None, 'weights-size-conflict'
        page_text = (listing_name or '').casefold()
        repo_text = f"{chosen['name']} {url}".casefold()
        if 'instruct' in page_text and 'instruct' not in repo_text and '-it' not in repo_text:
            return None, 'weights-instruct-mismatch'
        return chosen, 'weights-' + reason
    if hits:
        return None, 'weights-ambiguous'
    return None, 'weights-not-in-library'


def extract_aa(html, slug):
    text = html.replace('\\"', '"')
    title = AA_TITLE.search(html)
    canonical = AA_CANONICAL.search(html)
    creator = AA_CREATOR.search(html)
    table = AA_TABLE.search(html)
    href = None
    if canonical:
        href = canonical.group(1) or canonical.group(2)
    weights = table.group(1) if table else None
    names = []
    needle = f'"release":{{"slug":"{slug}"'
    pos = 0
    while True:
        index = text.find(needle, pos)
        if index < 0:
            break
        window = text[index:index + 1800]
        name = re.search(r'"name":"([^"]+)"', text[max(0, index - 180):index])
        found = re.search(r'"modelWeightsSourceUrl":(null|"https://[^"]+")', window)
        if name:
            names.append(name.group(1))
        if not weights and found and found.group(1) != 'null':
            weights = found.group(1).strip('"')
        pos = index + len(needle)
    display = None
    if title:
        display = title.group(1).split(' Models - ')[0].split(' - Intelligence')[0]
    page_url = f'https://artificialanalysis.ai/models/{slug}'
    return {
        'channel': 'Artificial Analysis',
        'name': display or slug,
        'slug': slug,
        'organization': creator.group(1) if creator else None,
        'url': page_url if href and href.rstrip('/').endswith('/models/' + slug) else None,
        'weights_url': weights,
        'variant_names': names,
        'source_url': page_url,
        'page_matches': bool(href and href.rstrip('/').endswith('/models/' + slug)),
    }


def open_aa_page(get, slug, pause=0.35):
    url = f'https://artificialanalysis.ai/models/{slug}'
    last_error = None
    for attempt in range(4):
        try:
            html = decode_body(call(get, url)).decode('utf-8', 'replace')
            row = extract_aa(html, slug)
            row['status'] = 200
            if pause:
                time.sleep(pause)
            return row
        except HTTPError as error:
            last_error = error
            if error.code == 429 and attempt < 3:
                time.sleep(8 * (attempt + 1))
                continue
            break
        except SOURCE_FAILURES as error:
            last_error = error
            if attempt < 3:
                time.sleep(4 * (attempt + 1))
                continue
            break
    if pause:
        time.sleep(pause)
    return {
        'channel': 'Artificial Analysis', 'name': slug, 'slug': slug, 'organization': None,
        'url': None, 'weights_url': None, 'variant_names': [], 'source_url': url,
        'page_matches': False, 'status': getattr(last_error, 'code', None),
        'error': str(last_error) if last_error else '打开失败',
    }


def collect_artificial_analysis(get, pause=0.35):
    sitemap = 'https://artificialanalysis.ai/sitemap.xml'
    allow_listing_url(sitemap, get)
    text = decode_body(call(get, sitemap)).decode('utf-8', 'replace')
    slugs, seen = [], set()
    for slug in AA_SLUG.findall(text):
        if slug in AA_SKIP or slug in seen:
            continue
        seen.add(slug)
        slugs.append(slug)
    listings = []
    errors = []
    for slug in slugs:
        row = open_aa_page(get, slug, pause=pause)
        if row.get('status') in (404, 410):
            continue
        if row.get('status') != 200:
            errors.append({'url': row['source_url'], 'error': row.get('error') or f"HTTP {row.get('status')}"})
            continue
        listings.append(row)
    return listings, errors, sitemap


def arena_page(get, url):
    last_error = None
    for attempt in range(5):
        try:
            return read_json(get, url)
        except HTTPError as error:
            last_error = error
            if error.code == 429 and attempt < 4:
                time.sleep(8 * (attempt + 1))
                continue
            raise
    raise last_error


def collect_lmarena(get, pause=0.2):
    listings, errors, seen = [], [], set()
    source = 'https://datasets-server.huggingface.co/filter'
    allow_listing_url(source, get)
    for config in ARENA_CONFIGS:
        offset = 0
        filtered = True
        while True:
            query = {
                'dataset': 'lmarena-ai/leaderboard-dataset',
                'config': config,
                'split': 'latest',
                'offset': offset,
                'length': 100,
            }
            if filtered:
                query['where'] = '"category"=\'overall\''
                url = source + '?' + urlencode(query)
            else:
                url = 'https://datasets-server.huggingface.co/rows?' + urlencode(query)
            try:
                payload = arena_page(get, url)
                batch = payload.get('rows') or []
            except SOURCE_FAILURES as error:
                if filtered and offset == 0:
                    filtered = False
                    continue
                errors.append({'url': url, 'error': str(error)})
                break
            if filtered and offset == 0 and not batch:
                filtered = False
                continue
            for item in batch:
                row = item.get('row') or {}
                if row.get('category') not in (None, 'overall'):
                    continue
                name = row.get('model_name')
                organization = row.get('organization')
                key = (name, organization)
                if not name or key in seen:
                    continue
                seen.add(key)
                listings.append({
                    'channel': 'LMArena',
                    'name': name,
                    'organization': organization,
                    'url': None,
                    'weights_url': None,
                    'source_url': 'https://lmarena.ai',
                    'board': config,
                })
            total = payload.get('num_rows_total') or 0
            offset += len(batch)
            if not batch or offset >= total:
                break
            if pause:
                time.sleep(pause)
        if pause:
            time.sleep(pause)
    return listings, errors, source


def collect_opencompass(get):
    listings, errors, seen = [], [], set()
    source = 'https://rank.opencompass.org.cn/leaderboard/llm'
    for board, url in OPENCOMPASS_BOARDS:
        try:
            allow_listing_url(url, get)
            payload = read_json(get, url)
            models = payload.get('modelBase') if isinstance(payload, dict) else None
            if not isinstance(models, dict):
                raise ValueError('OpenCompass 榜单未返回模型名单。')
        except SOURCE_FAILURES as error:
            errors.append({'url': url, 'error': str(error)})
            continue
        for row in models.values():
            name = row.get('model')
            organization = row.get('org')
            key = (name, organization, board)
            if not name or key in seen:
                continue
            seen.add(key)
            link = row.get('model_link')
            listings.append({
                'channel': 'OpenCompass',
                'name': name,
                'organization': organization,
                'url': None,
                'weights_url': link if repo_key(link) else None,
                'source_url': source,
                'board': board,
            })
    return listings, errors, source


def collect_music_arena(get):
    listings, errors, seen = [], [], set()
    allow_listing_url(MUSIC_INDEX, get)
    folders = read_json(get, MUSIC_INDEX)
    dates = sorted(row['name'] for row in folders if isinstance(row, dict) and row.get('type') == 'dir'
                   and re.fullmatch(r'\d{8}', row.get('name') or ''))
    if not dates:
        raise ValueError('Music Arena 仓库里没有榜单目录。')
    latest = dates[-1]
    files = read_json(get, f'{MUSIC_INDEX}/{latest}')
    urls = [row.get('download_url') for row in files
            if isinstance(row, dict) and str(row.get('name') or '').endswith('.tsv')
            and 'leaderboard' in str(row.get('name') or '')]
    if not urls:
        raise ValueError('Music Arena 最新目录里没有榜单表。')
    for url in urls:
        try:
            allow_listing_url(url, get)
            text = decode_body(call(get, url)).decode('utf-8', 'replace')
        except SOURCE_FAILURES as error:
            errors.append({'url': url, 'error': str(error)})
            continue
        lines = [line for line in text.splitlines() if line.strip()]
        if not lines:
            continue
        header = lines[0].split('\t')
        for line in lines[1:]:
            item = dict(zip(header, line.split('\t')))
            name = item.get('Model')
            if not name or name in seen:
                continue
            seen.add(name)
            listings.append({
                'channel': 'Music Arena',
                'name': name,
                'organization': item.get('organization'),
                'url': None,
                'weights_url': None,
                'source_url': url,
            })
    return listings, errors, urls[0]


COLLECTORS = {
    'artificial_analysis': collect_artificial_analysis,
    'lmarena': collect_lmarena,
    'opencompass': collect_opencompass,
    'music_arena': collect_music_arena,
}


def collect_listings(channel, get, pause=None):
    method = listing_channel(channel)
    if not method:
        return [], [], None, None
    collector = COLLECTORS[method]
    if method == 'artificial_analysis':
        listings, errors, source = collector(get, pause=0.35 if pause is None else pause)
    elif method == 'lmarena':
        listings, errors, source = collector(get, pause=0.2 if pause is None else pause)
    else:
        listings, errors, source = collector(get)
    return listings, errors, source, method


def load_index(db, extra_models=()):
    publishers = {row['id']: row['name'] for row in db.execute('SELECT id, name FROM publishers')}
    accounts = defaultdict(set)
    for row in db.execute('SELECT name, accounts FROM publishers'):
        for line in (row['accounts'] or '').splitlines():
            if '｜' not in line:
                continue
            _, href = line.split('｜', 1)
            path = [part for part in urlsplit(href.strip()).path.split('/') if part]
            if path:
                accounts[path[-1].casefold()].add(row['name'])
                if path[0] in ('models', 'organization', 'profile') and len(path) >= 2:
                    accounts[path[1].casefold()].add(row['name'])
    models, by_norm, by_repo = [], defaultdict(list), defaultdict(list)

    def add(item):
        models.append(item)
        by_norm[item['norm']].append(item)
        for line in (item.get('url') or '').splitlines() if isinstance(item.get('url'), str) else item.get('url') or []:
            key = repo_key(line)
            if key and item not in by_repo[key]:
                by_repo[key].append(item)

    for row in db.execute('SELECT id, name, publisher_id, url, variant_type FROM models'):
        add({
            'id': row['id'],
            'name': row['name'],
            'publisher': publishers.get(row['publisher_id']),
            'url': row['url'] or '',
            'variant_type': row['variant_type'],
            'norm': norm(row['name']),
            'pending': False,
        })
    known = {(item['publisher'], item['name'].casefold()) for item in models}
    for offset, model in enumerate(extra_models, 1):
        publisher = model.get('publisher')
        publisher_name = publisher['name'] if isinstance(publisher, dict) else publisher
        if (publisher_name, model['name'].casefold()) in known:
            continue
        urls = model.get('url') or []
        if isinstance(urls, str):
            urls = urls.splitlines()
        add({
            'id': f'pending-{offset}',
            'name': model['name'],
            'publisher': publisher_name,
            'url': '\n'.join(urls),
            'variant_type': model.get('variant_type'),
            'norm': norm(model['name']),
            'pending': True,
            'pending_model': model,
        })
    return {'models': models, 'by_norm': by_norm, 'by_repo': by_repo, 'accounts': accounts}


def match_listing(index, listing):
    channel = listing['channel']
    name = listing.get('name')
    publisher = publisher_hint(listing.get('organization'))
    weights = listing.get('weights_url')
    page_url = listing.get('url') if listing.get('page_matches') else None
    if channel == 'Artificial Analysis':
        if listing.get('status') not in (None, 200) or not listing.get('page_matches'):
            return None, 'page-unverified', page_url
        if weights:
            model, reason = match_repo(index, weights, f"{listing.get('slug') or ''} {name}")
            return model, reason, page_url
        for candidate in [listing.get('slug'), name, *(listing.get('variant_names') or [])]:
            if not candidate:
                continue
            model, reason = match_name(index, candidate, publisher)
            if model:
                return model, reason, page_url
        return None, 'none', page_url
    if weights:
        model, reason = match_repo(index, weights, name)
        if model or reason != 'weights-not-in-library':
            return model, reason, None
        return None, reason, None
    model, reason = match_name(index, name, publisher)
    return model, reason, None


def apply_listings(db, collection, batch):
    listings = collection.get('channel_listings') or []
    notes = {'matched': [], 'unmatched': [], 'skipped': []}
    matched_seen = set()
    if not listings:
        batch = dict(batch or {})
        batch.setdefault('models', [])
        return batch, notes
    models = [dict(model) for model in (batch or {}).get('models') or []]
    index = load_index(db, models)
    pending = {(
        ((model.get('publisher') or {}).get('name') if isinstance(model.get('publisher'), dict)
         else model.get('publisher')),
        model['name'].casefold(),
    ): model for model in models}
    for listing in listings:
        model, reason, page_url = match_listing(index, listing)
        record = {
            'channel': listing['channel'],
            'source_name': listing.get('name'),
            'reason': reason,
            'url': page_url,
        }
        if not model:
            notes['unmatched'].append(record)
            continue
        record.update({'publisher': model['publisher'], 'name': model['name']})
        matched_key = (listing['channel'], model['publisher'], model['name'])
        if matched_key not in matched_seen:
            notes['matched'].append(record)
            matched_seen.add(matched_key)
        if not model['publisher']:
            notes['skipped'].append(record | {'reason': 'missing-publisher'})
            continue
        key = (model['publisher'], model['name'].casefold())
        current = pending.get(key)
        if current is None:
            current = {
                'name': model['name'],
                'publisher': model['publisher'],
                'channels': [listing['channel']],
                'source_url': listing.get('source_url') or page_url or listing['channel'],
            }
            if page_url:
                current['url'] = [page_url]
            pending[key] = current
            models.append(current)
            continue
        channels = current.get('channels') or ([current['channel']] if current.get('channel') else [])
        if listing['channel'] not in channels:
            channels.append(listing['channel'])
        current.pop('channel', None)
        current['channels'] = channels
        if page_url:
            urls = current.get('url') or []
            if isinstance(urls, str):
                urls = urls.splitlines()
            if page_url not in urls:
                urls.append(page_url)
            current['url'] = urls
        current.setdefault('source_url', listing.get('source_url') or page_url)
    result = dict(batch or {})
    result['models'] = models
    return result, notes
