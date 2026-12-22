"""Collect public model metadata and channel leads without downloading model weights."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import partial
from html.parser import HTMLParser
import json
from ipaddress import ip_address
import re
import shutil
import socket
import ssl
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urldefrag, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

REPO_ID = re.compile(r'[\w.-]+/[\w.-]+', re.ASCII)
ATOM = '{http://www.w3.org/2005/Atom}'
USER_AGENT = 'modelexp-research/1.0'
MODEL_LINK = re.compile(r'\b(?:models?|modelzoo|releases?|announcements?|leaderboards?|benchmarks?|checkpoints?|weights)\b|模型|权重|排行榜|发布', re.I)
SOURCE_FAILURES = (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired, ElementTree.ParseError)
LICENSES = {key.lower(): key for key in (
    'Apache-2.0', 'MIT', 'BSD-2-Clause', 'BSD-3-Clause', 'CC-BY-4.0', 'CC-BY-NC-4.0',
    'CC-BY-NC-SA-4.0', 'Llama-3.1', 'Llama-3.2', 'Llama-3.3',
)}
VARIANT_HINT = re.compile(r'(?:^|[\W_])(?:gguf|gptq|awq|exl2|lora|qlora|adapter|quantized|int[248]|fp[48]|[248]-?bit)(?:$|[\W_])', re.I)


def https_url(value):
    if not isinstance(value, str):
        raise ValueError('URL 应为文本。')
    address = urlsplit(value.strip())
    if (address.scheme != 'https' or not address.hostname or address.username is not None
            or address.password is not None or any(character.isspace() for character in value.strip())):
        raise ValueError('需要不含凭据的 HTTPS 链接。')
    return value.strip()


def public_endpoint(url):
    address = urlsplit(https_url(url))
    hostname = address.hostname.lower().rstrip('.')
    try:
        public = ip_address(hostname).is_global
    except ValueError:
        public = '.' in hostname and not hostname.endswith(('.localhost', '.local', '.internal'))
    if not public:
        raise ValueError('采集入口应为公开站点。')
    return address.geturl()


def entry_url(value):
    value = (value or '').strip()
    markdown = re.fullmatch(r'\[[^\]]*\]\((https://.+)\)', value)
    return markdown[1] if markdown else value


HUB_CHANNELS = {'huggingface.co': 'Hugging Face', 'modelscope.cn': 'ModelScope', 'github.com': 'GitHub'}


def site_key(url):
    address = urlsplit(url.strip())
    host = address.netloc.lower().removeprefix('www.')
    return f'{host}{address.path.rstrip("/")}'.casefold()


def hub_account(url):
    """渠道账号主页。模型页、组织页都归结到账号本身；不是这三个渠道时返回空。"""
    if not isinstance(url, str) or not url.strip():
        return None
    address = urlsplit(url.strip())
    host = address.netloc.lower().removeprefix('www.')
    channel = HUB_CHANNELS.get(host)
    parts = [part for part in address.path.split('/') if part]
    if not channel or not parts:
        return None
    if host == 'modelscope.cn':
        if parts[0] not in ('models', 'organization', 'profile') or len(parts) < 2:
            return None
        owner = parts[1]
        home = f'https://www.modelscope.cn/organization/{owner}'
    else:
        owner = parts[0]
        home = f'https://huggingface.co/{owner}' if host == 'huggingface.co' else f'https://github.com/{owner}'
    return channel, home


def repo_name(url):
    """Hugging Face 或 ModelScope 仓库地址里的仓库名。"""
    if not isinstance(url, str) or not url.strip():
        return None
    address = urlsplit(url.strip())
    host = address.netloc.lower().removeprefix('www.')
    parts = [part for part in address.path.split('/') if part]
    if host == 'huggingface.co' and len(parts) >= 2:
        return parts[1]
    if host == 'modelscope.cn' and len(parts) >= 3 and parts[0] == 'models':
        return parts[2]
    return None


def channel_url(value):
    if not isinstance(value, str) or not value:
        return ''
    try:
        address = urlsplit(entry_url(value))
    except ValueError:
        return ''
    host, path = address.netloc.lower(), address.path.rstrip('/')
    return host + (path.lower() if host == 'github.com' else path)


class PublicRedirect(ValueError):
    def __init__(self, target):
        self.target = public_endpoint(target)
        super().__init__(f'来源重定向到 {urlsplit(self.target).netloc}。')


class SameHostRedirect(HTTPRedirectHandler):
    def __init__(self, follow_same_host):
        self.follow_same_host = follow_same_host

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = public_endpoint(newurl)
        if not self.follow_same_host or urlsplit(target).netloc != urlsplit(req.full_url).netloc:
            fp.close()
            raise PublicRedirect(target)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, *, follow_same_host=True, body=None, method=None):
    headers = {'User-Agent': USER_AGENT}
    if body is not None:
        headers['Content-Type'] = 'application/json'
    request = Request(public_endpoint(url), headers=headers,
                      method=method or ('PUT' if body is not None else 'GET'),
                      data=None if body is None else body.encode('utf-8'))
    address = urlsplit(request.full_url)
    addresses = socket.getaddrinfo(address.hostname, address.port or 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ip_address(item[4][0]).is_global for item in addresses):
        raise ValueError('采集入口解析到了非公开网络地址。')
    try:
        with build_opener(SameHostRedirect(follow_same_host)).open(request, timeout=25) as response:
            data = response.read(8_000_001)
    except URLError as error:
        curl = shutil.which('curl.exe') if sys.platform == 'win32' else None
        if not curl or not isinstance(error.reason, ssl.SSLCertVerificationError):
            raise
        # Windows curl can use its native certificate store. TLS verification still applies.
        put = [] if body is None else ['--request', method or 'PUT', '--header', 'Content-Type: application/json',
                                       '--data-binary', body]
        result = subprocess.run([curl, '--disable', '--proto', '=https', '--fail', '--silent', '--show-error',
                                 '--max-time', '25', '--max-filesize', '8000000', *put,
                                 '--user-agent', USER_AGENT, '--write-out', '\n%{http_code}\n%{redirect_url}',
                                 request.full_url],
                                capture_output=True, timeout=30, check=False)
        data, _, trailer = result.stdout.rpartition(b'\n')
        data, _, status_text = data.rpartition(b'\n')
        if result.returncode:
            message = result.stderr.decode(errors='replace').strip()
            if status_text.isdigit() and int(status_text) >= 400:
                raise HTTPError(request.full_url, int(status_text), message, None, None) from error
            raise OSError(message) from error
        if status_text.startswith(b'3') and trailer:
            raise PublicRedirect(trailer.decode('utf-8')) from error
        if not status_text.startswith(b'2'):
            raise ValueError(f'采集入口返回 HTTP {status_text.decode(errors="replace")}。')
    if len(data) > 8_000_000:
        raise ValueError('来源响应超过 8 MB。')
    return data


def utc_date(value):
    if not value:
        return None
    try:
        date = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        date = parsedate_to_datetime(value)
    return (date if date.tzinfo else date.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def recent(items, date_field, cutoff):
    return [item for item in items if not item.get(date_field) or utc_date(item[date_field]) >= cutoff]


def github_repo(value):
    if not isinstance(value, str) or not REPO_ID.fullmatch(value) or {'..', '.'} & set(value.split('/')):
        raise ValueError('仓库名应为 owner/repo。')
    return quote(value, safe='/')


def hugging_face(source, channel, limit, cutoff, get):
    author = source.get('author')
    if author is not None and not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]*', author):
        raise ValueError('Hugging Face author 格式错误。')
    if source.get('accept_native') and not author:
        raise ValueError('Hugging Face 自动入库需要指定已核验的 author。')
    sort = source.get('sort', 'createdAt')
    if sort not in ('createdAt', 'lastModified', 'trendingScore'):
        raise ValueError('Hugging Face sort 应为 createdAt、lastModified 或 trendingScore。')
    params = {'sort': sort, 'direction': -1, 'limit': limit + 1,
              'expand': ['cardData', 'createdAt', 'downloadsAllTime', 'lastModified', 'likes',
                         'disabled', 'private', 'sha', 'tags']}
    if author:
        params['author'] = author
    rows = json.loads(get('https://huggingface.co/api/models?' + urlencode(params, doseq=True)))
    if not isinstance(rows, list):
        raise ValueError('Hugging Face 返回了非列表结果。')
    if sort != 'trendingScore':
        rows = recent(rows, sort, cutoff)
    models, leads = [], []
    for row in rows[:limit]:
        repo = row['id']
        if (not REPO_ID.fullmatch(repo) or (author and repo.split('/')[0].casefold() != author.casefold())
                or row.get('private') or row.get('disabled')):
            continue
        name = repo.split('/')[1]
        url = f'https://huggingface.co/{repo}'
        card = row.get('cardData') or {}
        tags = row.get('tags') or []
        variant = (card.get('base_model') or card.get('base_model_relation')
                   or any(tag.startswith(('base_model:', 'adapter:', 'quantized:')) for tag in tags)
                   or any(VARIANT_HINT.search(tag) for tag in [name, *tags]))
        downloads = row.get('downloadsAllTime')
        likes = row.get('likes')
        downloads = downloads if type(downloads) is int and downloads >= 0 else None
        likes = likes if type(likes) is int and likes >= 0 else None
        lead = {'channel': channel, 'title': repo, 'url': url, 'created_at': row.get('createdAt'),
                'downloads': downloads, 'likes': likes, 'revision': row.get('sha'),
                'base_model': card.get('base_model'), 'variant': bool(variant),
                'license': card.get('license') if isinstance(card.get('license'), str) else None}
        if not (source.get('accept_native') is True and card and row.get('createdAt') and not variant):
            leads.append(lead | {'reason': '请核实模型身份和直接上游。'})
            continue
        publisher = source['publisher']
        if isinstance(publisher, str):
            publisher = {'name': publisher}
        else:
            publisher = dict(publisher)
        account_url = f'https://huggingface.co/{repo.split("/")[0]}'
        accounts = [dict(item) for item in publisher.get('accounts') or []]
        if not any(item.get('url') == account_url for item in accounts):
            accounts.append({'channel': channel, 'url': account_url})
        publisher['accounts'] = accounts
        model = {'name': name, 'publisher': publisher, 'channels': [channel],
                 'source_url': url, 'url': [url]}
        created = utc_date(row.get('createdAt'))
        if created is not None:
            model['published_at'] = created.date().isoformat()
        if downloads is not None:
            model['downloads'] = downloads
        if likes is not None:
            model['likes'] = likes
        gaps = ['输入、输出、运行框架、规模、精度、任务类型｜已读取模型卡结构化元数据，字段待按正文或发布配置核实。']
        license_name = card.get('license')
        if isinstance(license_name, str) and license_name.lower() in LICENSES:
            model['license'] = LICENSES[license_name.lower()]
        elif isinstance(license_name, str) and re.fullmatch(r'[a-zA-Z0-9_.-]{1,80}', license_name):
            gaps.append(f'开放与许可｜模型卡元数据标注 {license_name}，现有选项未收录该原值。')
        else:
            gaps.append('开放与许可｜模型卡结构化元数据未给出可直接匹配的许可证，发布条款待核。')
        model['limitations'] = '\n'.join(gaps)
        models.append(model)
    return models, leads, len(rows) > limit


MODELSCOPE = 'https://www.modelscope.cn'
HOSTED = ('huggingface.co', 'modelscope.cn')
HF_RESERVED = {'api', 'blog', 'collections', 'datasets', 'docs', 'models', 'organizations', 'papers', 'spaces'}


def count_value(value):
    return value if type(value) is int and value >= 0 else None


def modelscope_catalog(channel, limit, cutoff, get, sort='GmtCreated'):
    """ModelScope 全站模型。GmtCreated 按创建时间从新到旧，Default 是平台首页的推荐顺序，不按日期截断。"""
    body = json.dumps({'PageSize': limit + 1, 'PageNumber': 1, 'SortBy': sort})
    payload = json.loads(get(f'{MODELSCOPE}/api/v1/dolphin/models', body=body))
    rows = ((payload.get('Data') or {}).get('Model') or {}).get('Models')
    if payload.get('Code') not in (200, None) or not isinstance(rows, list):
        raise ValueError('ModelScope 返回了非列表结果。')
    fresh = []
    for row in rows:
        created = row.get('CreatedTime')
        created = datetime.fromtimestamp(created, timezone.utc) if type(created) is int else None
        if created is None or sort != 'GmtCreated' or created >= cutoff:
            fresh.append((row, created))
    leads = []
    for row, created in fresh[:limit]:
        owner, name = row.get('Path'), row.get('Name')
        if not isinstance(owner, str) or not isinstance(name, str) or not REPO_ID.fullmatch(f'{owner}/{name}'):
            continue
        tags = [tag for tag in row.get('Tags') or [] if isinstance(tag, str)]
        variant = bool(row.get('BaseModel') or row.get('BaseModelRelation')
                       or any(VARIANT_HINT.search(tag) for tag in [name, *tags]))
        license_name = row.get('License')
        leads.append({'channel': channel, 'title': f'{owner}/{name}', 'url': f'{MODELSCOPE}/models/{owner}/{name}',
                      'created_at': created.isoformat() if created else None,
                      'downloads': count_value(row.get('Downloads')), 'likes': count_value(row.get('Stars')),
                      'base_model': row.get('BaseModel') or None, 'variant': variant,
                      'license': license_name if isinstance(license_name, str) and license_name else None,
                      'reason': '请核实模型身份和直接上游。'})
    return leads, len(fresh) > limit


def hosted_repo(url):
    """托管渠道上的模型仓库地址拆成 (主机, 账号, 仓库名)，不是仓库页时返回空。"""
    if not isinstance(url, str) or not url.strip():
        return None
    address = urlsplit(url.strip())
    host = address.netloc.lower().removeprefix('www.')
    parts = [part for part in address.path.split('/') if part]
    if host == 'huggingface.co' and len(parts) >= 2 and parts[0] not in HF_RESERVED:
        owner, repo = parts[0], parts[1]
    elif host == 'modelscope.cn' and len(parts) >= 3 and parts[0] == 'models':
        owner, repo = parts[1], parts[2]
    else:
        return None
    return (host, owner, repo) if REPO_ID.fullmatch(f'{owner}/{repo}') else None


def repo_page(host, owner, repo):
    if host == 'huggingface.co':
        return f'https://huggingface.co/{owner}/{repo}'
    return f'{MODELSCOPE}/models/{owner}/{repo}'


def find_repo(host, owner, repo, get):
    """按「账号/仓库名」在该渠道查同一个仓库，没有时返回空。"""
    requested_owner, requested_repo = owner, repo
    try:
        if host == 'huggingface.co':
            query = urlencode({'expand': ['downloadsAllTime', 'likes']}, doseq=True)
            row = json.loads(get(f'https://huggingface.co/api/models/{quote(owner)}/{quote(repo)}?{query}'))
            repo_id = row.get('id') if isinstance(row, dict) else None
            if (not isinstance(repo_id, str) or not REPO_ID.fullmatch(repo_id)
                    or row.get('private') or row.get('disabled')):
                return None
            owner, repo = repo_id.split('/')
            downloads, likes = row.get('downloadsAllTime'), row.get('likes')
        else:
            payload = json.loads(get(f'{MODELSCOPE}/api/v1/models/{quote(owner)}/{quote(repo)}'))
            data = payload.get('Data') if isinstance(payload, dict) else None
            if not payload.get('Success') or not isinstance(data, dict) or not data:
                return None
            owner, repo = data.get('Path') or owner, data.get('Name') or repo
            downloads, likes = data.get('Downloads'), data.get('Stars')
    except HTTPError as error:
        # Hugging Face 对不存在的仓库返回 401。
        if error.code in (401, 404):
            return None
        raise
    requested = f'{requested_owner}/{requested_repo}'.casefold()
    # 改过名的仓库会跳到新名字，仓库名不同不算同一模型。
    if f'{owner}/{repo}'.casefold() != requested:
        return None
    url = repo_page(host, owner, repo)
    try:
        # ModelScope 仓库页由前端渲染，不存在的仓库也返回 200，存在与否以上面的接口为准。
        get(url)
    except HTTPError as error:
        if error.code in (401, 403, 404):
            return None
        raise
    return {'url': url, 'account': hub_account(url)[1],
            'downloads': count_value(downloads), 'likes': count_value(likes)}


def modelscope_org(owner, get):
    """ModelScope 组织页写的官网、社交账号，以及是否标明 mirror。个人账号没有组织页。"""
    try:
        payload = json.loads(get(f'{MODELSCOPE}/api/v1/organizations/{quote(owner)}/detail'))
    except HTTPError as error:
        if error.code in (400, 404):
            return None
        raise
    org = ((payload.get('Data') or {}).get('organization') or {}) if isinstance(payload, dict) else {}
    if not org:
        return None
    full_name = (org.get('FullName') or '').strip()
    social = [item.get('url') for item in org.get('SocialLinks') or [] if isinstance(item, dict)]
    links = []
    for link in (org.get('GithubAddress'), org.get('DisplayUrl'), *social):
        if isinstance(link, str) and link.strip().startswith('https://') and link.strip() not in links:
            links.append(link.strip())
    return {'name': org.get('Name') or owner, 'full_name': full_name, 'links': links,
            'mirror': bool(re.search(r'mirror|镜像', full_name, re.I))}


def account_owner(url):
    """托管渠道账号主页拆成 (主机, 账号)。"""
    account = hub_account(url)
    if not account:
        return None
    address = urlsplit(account[1])
    host = address.netloc.lower().removeprefix('www.')
    return (host, address.path.rstrip('/').rsplit('/', 1)[-1]) if host in HOSTED else None


def cross_channel(items, hosted, get, account_groups=(), workers=6):
    """到渠道表里的其他托管渠道查同一个仓库：先查同名账号，再查同一发布方在那个渠道登记的账号。
    hosted 为 {主机: 渠道名}；account_groups 每组是同一发布方登记的账号主页。"""
    aliases = {}
    for group in account_groups:
        owners = [owner for owner in map(account_owner, group) if owner]
        for host, owner in owners:
            aliases.setdefault((host, owner.casefold()), []).extend(
                item for item in owners if item[0] != host)
    entries, seen = [], set()
    for item in items:
        parsed = hosted_repo(item.get('url'))
        if not parsed or parsed[0] not in hosted:
            continue
        page = repo_page(*parsed)
        if page in seen:
            continue
        seen.add(page)
        entries.append((parsed, {'source_url': page, 'channel': hosted[parsed[0]],
                                 'account': hub_account(page)[1], 'matches': [], 'errors': []}))
    orgs = {}

    def org_of(owner):
        if owner not in orgs:
            orgs[owner] = modelscope_org(owner, get)
        return orgs[owner]

    def check(pair):
        (host, owner, repo), entry = pair
        try:
            if host == 'modelscope.cn':
                entry['org'] = org_of(owner)
            for other, channel in hosted.items():
                if other == host:
                    continue
                owners = [owner] + [name for alias_host, name in aliases.get((host, owner.casefold()), [])
                                    if alias_host == other]
                tried = set()
                for candidate in owners:
                    if candidate.casefold() in tried:
                        continue
                    tried.add(candidate.casefold())
                    found = find_repo(other, candidate, repo, get)
                    if found:
                        if other == 'modelscope.cn':
                            found['org'] = org_of(hosted_repo(found['url'])[1])
                        entry['matches'].append({'channel': channel, **found})
        except SOURCE_FAILURES as error:
            entry['errors'].append(str(error))
        return entry

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(check, entries))


def github_releases(source, channel, limit, cutoff, get):
    repo = github_repo(source['repo'])
    rows = json.loads(get(f'https://api.github.com/repos/{repo}/releases?per_page={limit + 1}'))
    if not isinstance(rows, list):
        raise ValueError('GitHub Releases 返回了非列表结果。')
    rows = recent(rows, 'published_at', cutoff)
    leads = [{'channel': channel, 'title': row.get('name') or row['tag_name'],
              'url': https_url(row['html_url']), 'tag': row['tag_name'], 'repo': source['repo'],
              'published_at': row.get('published_at'), 'reason': '请核实发布标签是否对应模型版本。'}
             for row in rows[:limit] if not (row.get('draft') or row.get('prerelease'))]
    return [], leads, len(rows) > limit


def feed_entries(content):
    root = ElementTree.fromstring(content)
    if root.tag == ATOM + 'feed':
        for item in root.findall(ATOM + 'entry'):
            url = next((link.get('href') for link in item.findall(ATOM + 'link')
                        if link.get('rel', 'alternate') == 'alternate' and link.get('href')), None)
            yield (item.findtext(ATOM + 'title'), url,
                   item.findtext(ATOM + 'published') or item.findtext(ATOM + 'updated'),
                   item.findtext(ATOM + 'summary'))
    elif root.tag == 'rss':
        for item in root.findall('channel/item'):
            yield item.findtext('title'), item.findtext('link'), item.findtext('pubDate'), item.findtext('description')
    else:
        raise ValueError('来源不是支持的 RSS 2.0 或 Atom feed。')


def feed(source, channel, limit, cutoff, get):
    if source['type'] == 'arxiv':
        params = {'search_query': source['query'], 'max_results': limit + 1,
                  'sortBy': 'submittedDate', 'sortOrder': 'descending'}
        url = 'https://export.arxiv.org/api/query?' + urlencode(params)
    else:
        url = source['url']
    keywords = source.get('keywords', [])
    if not isinstance(keywords, list) or any(not isinstance(word, str) or not word.strip() for word in keywords):
        raise ValueError('keywords 应为非空文本组成的数组。')
    keywords = [word.casefold() for word in keywords]
    leads = []
    for title, link, date, description in feed_entries(get(url)):
        if not title or not link or (date and utc_date(date) < cutoff):
            continue
        if keywords and not any(word in f'{title} {description or ""}'.casefold() for word in keywords):
            continue
        # arXiv Atom entries can still use HTTP in their public alternate links.
        if source['type'] == 'arxiv' and link.startswith('http://arxiv.org/'):
            link = 'https://' + link.removeprefix('http://')
        leads.append({'channel': channel, 'title': ' '.join(title.split()), 'url': https_url(link),
                      'published_at': date, 'reason': '请核实是否发布了可入库的模型或提供了新的发布渠道。'})
    return [], leads[:limit], len(leads) > limit


class PageLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.href = None
        self.label = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.href = dict(attrs).get('href')
            self.label = []

    def handle_data(self, data):
        if self.href:
            self.label.append(data.strip())

    def handle_endtag(self, tag):
        if tag == 'a' and self.href:
            self.links.append((self.href, ' '.join(' '.join(self.label).split())))
            self.href = None


def read_redirects(url, get, before_fetch=None):
    for _ in range(6):
        if before_fetch:
            before_fetch(url, get)
        try:
            return url, get(url)
        except PublicRedirect as redirect:
            url = redirect.target
    raise ValueError('登记入口的重定向次数超过上限。')


def check_robots(url, get):
    robots_url = urljoin(url, '/robots.txt')
    robots = RobotFileParser(robots_url)
    try:
        _, rules = read_redirects(robots_url, get)
    except HTTPError as error:
        if error.code not in (404, 410):
            raise
        rules = b''
    robots.parse(rules.decode('utf-8-sig', errors='replace').splitlines())
    if not robots.can_fetch(USER_AGENT, url):
        raise ValueError('robots.txt 限制读取登记入口。')


def registered_page(url, channel, limit, cutoff, get):
    if get is fetch:
        get = partial(fetch, follow_same_host=False)
    url, content = read_redirects(url, get, check_robots)
    if re.search(br'<(?:rss|feed)\b', content[:4096], re.I):
        _, leads, has_more = feed({'type': 'rss', 'url': url}, channel, limit, cutoff, lambda _: content)
        return leads, has_more, url
    if not re.search(br'<(?:!doctype\s+html|html|head|body|a)\b', content[:8192], re.I):
        raise ValueError('入口未返回可解析的 HTML 或 feed。')
    page = PageLinks()
    page.feed(content.decode('utf-8-sig', errors='replace'))
    leads = {}
    for href, title in page.links:
        if href.startswith('#'):
            continue
        try:
            link = urldefrag(urljoin(url, href)).url
            path = urlsplit(public_endpoint(link)).path
        except ValueError:
            continue
        if channel_url(link) == channel_url(url) or not MODEL_LINK.search(f'{title} {path}'):
            continue
        leads.setdefault(link, {'channel': channel, 'title': title[:200] or path, 'url': link,
                                'source_url': url, 'reason': '登记入口可见的模型或发布链接，日期和版本待核。'})
    return list(leads.values())[:limit], len(leads) > limit, url


COLLECTORS = {'huggingface': hugging_face, 'github_releases': github_releases, 'arxiv': feed, 'rss': feed}


def bounded_int(value, name, maximum):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError(f'{name} 应为 1 到 {maximum} 之间的整数。')
    return value


def scan_channel(channel, link, sources, now, default_days, default_limit, get, catalog_limit=50):
    models, leads, reports, errors = [], [], [], []
    for source in sources:
        source_id = source.get('id') or channel
        try:
            limit = bounded_int(source.get('limit', 25), 'limit', 99)
            days = bounded_int(source.get('lookback_days', default_days), 'lookback_days', 365)
            if source['type'] == 'rss':
                public_endpoint(source['url'])
            found, candidates, truncated = COLLECTORS[source['type']](
                source, channel, limit, now - timedelta(days=days), get)
            models.extend(found)
            leads.extend(candidates)
            reports.append({'id': source_id, 'channel': channel, 'method': source['type'], 'models': len(found),
                            'model_leads': len(candidates), 'truncated': truncated})
        except SOURCE_FAILURES as error:
            errors.append({'source': source_id, 'channel': channel, 'error': str(error)})

    source_id = f'{channel} / 渠道表'
    try:
        if not isinstance(link, str) or not link.strip():
            raise ValueError('渠道表缺少入口链接。')
        url = public_endpoint(entry_url(link))
        cutoff = now - timedelta(days=default_days)
        site = urlsplit(url)
        host = (site.hostname or '').removeprefix('www.')
        catalog = host in HOSTED and site.path.rstrip('/') in ('', '/models')
        from research_listings import listing_channel
        if catalog and host == 'huggingface.co':
            # 热门列表里的模型多数在其他渠道也有仓库；最新列表只留少量，尽早看到新发布。
            lists = [('huggingface_trending', lambda: hugging_face({'sort': 'trendingScore'}, channel, catalog_limit, cutoff, get)[1:]),
                     ('huggingface_newest', lambda: hugging_face({}, channel, default_limit, cutoff, get)[1:])]
        elif catalog:
            lists = [('modelscope_trending', lambda: modelscope_catalog(channel, catalog_limit, cutoff, get, 'Default')),
                     ('modelscope_newest', lambda: modelscope_catalog(channel, default_limit, cutoff, get))]
        elif listing_channel(channel):
            lists = []
        else:
            lists = [('registered_page', None)]
        for method, read in lists:
            if read is None:
                candidates, has_more, url = registered_page(url, channel, default_limit, cutoff, get)
            else:
                candidates, has_more = read()
            leads.extend(candidates)
            reports.append({'id': source_id if len(lists) == 1 else f'{source_id} / {method}', 'channel': channel,
                            'method': method, 'url': url, 'model_leads': len(candidates), 'has_more': has_more})
    except SOURCE_FAILURES as error:
        errors.append({'source': source_id, 'channel': channel, 'url': link, 'error': str(error)})

    model_urls = {row['source_url'].split('/tree/', 1)[0] for row in models}
    unique_leads = {}
    for lead in leads:
        if lead['url'].split('/tree/', 1)[0] not in model_urls:
            unique_leads.setdefault(lead['url'], lead)
    listings = []
    from research_listings import collect_listings, listing_channel
    listing_method = listing_channel(channel)
    if listing_method:
        source_id = f'{channel} / 渠道表'
        try:
            found, listing_errors, source, method = collect_listings(channel, get)
            listings.extend(found)
            reports.append({'id': source_id, 'channel': channel, 'method': method, 'url': source,
                            'model_leads': len(found), 'has_more': False})
            for item in listing_errors:
                errors.append({'source': source_id, 'channel': channel, 'url': item.get('url'),
                               'error': item.get('error')})
        except SOURCE_FAILURES as error:
            errors.append({'source': source_id, 'channel': channel, 'url': link, 'error': str(error)})

    status = ('partial' if reports else 'failed') if errors else 'scanned'
    coverage = {'channel': channel, 'url': link, 'status': status, 'model_leads': len(unique_leads),
                'models': len(models), 'listings': len(listings)}
    return models, unique_leads.values(), reports, errors, coverage, listings


def collect(config, channels, get=fetch, now=None, account_groups=()):
    """Scan every SQLite channel, plus any targeted collectors configured for it."""
    now = now or datetime.now(timezone.utc)
    default_days = bounded_int(config.get('lookback_days', 7), 'lookback_days', 365)
    default_limit = bounded_int(config.get('channel_lead_limit', 15), 'channel_lead_limit', 99)
    catalog_limit = bounded_int(config.get('catalog_limit', 50), 'catalog_limit', 99)
    result = {'batch': {'models': []}, 'model_leads': [], 'sources': [], 'errors': [],
              'channel_coverage': [], 'notices': [], 'cross_channel': [], 'channel_listings': []}
    grouped = {channel: [] for channel in channels}
    sources = config.get('sources', [])
    if not isinstance(sources, list) or any(not isinstance(source, dict) for source in sources):
        raise ValueError('sources 应为采集配置对象组成的数组。')
    if 'discovery' in config:
        result['notices'].append('旧 discovery 配置已停用。Agent 按渠道覆盖缺口搜索公开入口。')
    for index, source in enumerate(sources, 1):
        channel = source.get('channel')
        source_id = source.get('id') or channel or f'sources[{index}]'
        if isinstance(channel, str) and channel in grouped:
            grouped[channel].append(source | {'id': source_id})
        else:
            result['errors'].append({'source': source_id, 'error': f'采集配置在本地渠道表中找不到「{channel}」。'})
    with ThreadPoolExecutor(max_workers=4) as workers:
        pending = [workers.submit(scan_channel, name, link, grouped[name], now, default_days, default_limit, get,
                                  catalog_limit)
                   for name, link in channels.items()]
        for task in pending:
            models, leads, reports, errors, coverage, listings = task.result()
            result['batch']['models'].extend(models)
            result['model_leads'].extend(leads)
            result['sources'].extend(reports)
            result['errors'].extend(errors)
            result['channel_coverage'].append(coverage)
            result['channel_listings'].extend(listings)
    hosted = {}
    for name, link in channels.items():
        host = urlsplit(entry_url(link or '').strip()).netloc.lower().removeprefix('www.')
        if host in HOSTED:
            hosted.setdefault(host, name)
    if len(hosted) > 1:
        items = [{'url': model['source_url']} for model in result['batch']['models']] + result['model_leads']
        result['cross_channel'] = cross_channel(items, hosted, get, account_groups)
        found = {entry['source_url']: [match['url'] for match in entry['matches']] for entry in result['cross_channel']}
        for lead in result['model_leads']:
            parsed = hosted_repo(lead['url'])
            if parsed and found.get(repo_page(*parsed)):
                lead['other_channels'] = found[repo_page(*parsed)]
    return result
