"""Serve a read-only local page of model families from the research database."""

import argparse
from collections import defaultdict
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import sys
import threading
from urllib.parse import parse_qs, urlparse


VARIANT_ORDER = (
    '微调', '继续训练', '偏好对齐', '后训练', '蒸馏', '剪枝', '权重编辑',
    '适配器', '合并', '格式转换', '镜像', '组件组合', '组件提取', '随机初始化', '量化',
)
PAGE = Path(__file__).with_name('family_tree.html')
DEFAULT_DB = Path(__file__).resolve().parents[2] / 'modelexp-data' / 'model-research.db'


def open_readonly(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA query_only = ON')
    return db


def _values(text):
    if text is None:
        return []
    try:
        value = json.loads(text)
    except ValueError:
        return [text]
    return value if isinstance(value, list) else [value]


def load_library(db):
    models = {}
    for row in db.execute('''
            SELECT m.id, m.name, m.variant_type, m.scale, m.published_at,
                   m.downloads, m.likes, m.url, m.input_modalities, m.output_modalities,
                   m.runtimes, m.precisions, m.weight_bits, m.task_types, m.license,
                   p.name AS publisher
            FROM models m LEFT JOIN publishers p ON p.id = m.publisher_id
            '''):
        models[row['id']] = {
            'id': row['id'],
            'name': row['name'],
            'variant_type': row['variant_type'] or '未填',
            'scale': row['scale'],
            'published_at': row['published_at'],
            'downloads': row['downloads'],
            'likes': row['likes'],
            'url': row['url'],
            'publisher': row['publisher'],
            'inputs': _values(row['input_modalities']),
            'outputs': _values(row['output_modalities']),
            'runtimes': _values(row['runtimes']),
            'precisions': _values(row['precisions']),
            'weight_bits': _values(row['weight_bits']),
            'task_types': _values(row['task_types']),
            'license': row['license'],
            'channels': [],
            'self_parent': False,
        }
    for model_id, channel in db.execute('''
            SELECT mc.model_id, c.name FROM model_channels mc
            JOIN channels c ON c.id = mc.channel_id ORDER BY c.name
            '''):
        if model_id in models:
            models[model_id]['channels'].append(channel)
    children = defaultdict(list)
    parents = defaultdict(list)
    for model_id, parent_id in db.execute('SELECT model_id, parent_model_id FROM model_parents'):
        if model_id == parent_id and model_id in models:
            models[model_id]['self_parent'] = True
            continue
        if model_id not in models or parent_id not in models:
            continue
        children[parent_id].append(model_id)
        parents[model_id].append(parent_id)
    descendants = {}
    for model_id in models:
        seen = set()
        stack = list(children[model_id])
        while stack:
            node = stack.pop()
            if node in seen or node == model_id:
                continue
            seen.add(node)
            stack.extend(children[node])
        descendants[model_id] = seen
    return {
        'models': models,
        'children': children,
        'parents': parents,
        'descendants': descendants,
        'roots': [model_id for model_id in models if not parents[model_id]],
    }


def _row(library, model_id, via_parent=None):
    model = dict(library['models'][model_id])
    model['child_count'] = len(library['children'][model_id])
    model['descendant_count'] = len(library['descendants'][model_id])
    model['parents'] = [
        {'name': library['models'][parent_id]['name']}
        for parent_id in library['parents'][model_id]
    ]
    if via_parent is None:
        model['other_parents'] = []
    else:
        model['other_parents'] = [
            {'name': library['models'][parent_id]['name']}
            for parent_id in library['parents'][model_id] if parent_id != via_parent
        ]
    return model


def _sort_key(row):
    return (-row['descendant_count'], -(row['downloads'] or 0), row['name'])


def _matches(library, model_id, query):
    model = library['models'][model_id]
    if query in model['name'].casefold() or query in (model['publisher'] or '').casefold():
        return True
    return any(
        query in library['models'][child_id]['name'].casefold()
        or query in (library['models'][child_id]['publisher'] or '').casefold()
        for child_id in library['descendants'][model_id]
    )


def root_sections(library, query):
    text = query.casefold().strip()
    if text:
        rows = [_row(library, model_id) for model_id in library['roots'] if _matches(library, model_id, text)]
        rows.sort(key=_sort_key)
        return [{
            'title': f'找到 {len(rows)} 个',
            'hint': '变体的名字对上了，这里显示它最上面的那个模型。',
            'rows': rows,
        }]
    subject, blank = [], []
    for model_id in library['roots']:
        if not library['descendants'][model_id]:
            continue
        bucket = subject if library['models'][model_id]['variant_type'] in ('主体', '未填') else blank
        bucket.append(_row(library, model_id))
    subject.sort(key=_sort_key)
    blank.sort(key=_sort_key)
    return [
        {'title': '主体', 'hint': '点开看从它做出来的下一层，再点继续往下。', 'rows': subject},
        {'title': '上游还空着', 'hint': '这些还不是主体，也没填上游，但已经有变体挂在下面。', 'rows': blank},
    ]


def child_groups(library, model_id):
    if model_id not in library['models']:
        return None
    grouped = defaultdict(list)
    for child_id in library['children'][model_id]:
        row = _row(library, child_id, via_parent=model_id)
        grouped[row['variant_type']].append(row)
    order = {name: index for index, name in enumerate(VARIANT_ORDER)}
    groups = []
    for variant_type in sorted(grouped, key=lambda name: (order.get(name, len(order)), name)):
        rows = grouped[variant_type]
        rows.sort(key=_sort_key)
        groups.append({'variant_type': variant_type, 'rows': rows})
    return groups


def _file_stamp(path, head=slice(0, 0)):
    try:
        stat = path.stat()
        with path.open('rb') as file:
            data = file.read(head.stop)
    except FileNotFoundError:
        return None
    return stat.st_mtime_ns, stat.st_size, data[head]


def _db_stamp(path):
    # Bytes 24-27 of the header are SQLite's file change counter, bumped on every commit in rollback mode.
    return _file_stamp(path, slice(24, 28)), _file_stamp(path.with_name(path.name + '-wal'))


class Source:
    """Serve the latest library and page, reloading whichever file changed on disk."""

    def __init__(self, db_path, page_path=PAGE):
        self.db_path = Path(db_path)
        self.page_path = Path(page_path)
        self._lock = threading.Lock()
        self._library = self._library_stamp = None
        self._html = self._html_stamp = None

    def library(self):
        with self._lock:
            stamp = _db_stamp(self.db_path)
            if self._library is None or stamp != self._library_stamp:
                try:
                    with closing(open_readonly(self.db_path)) as db:
                        self._library = load_library(db)
                    self._library_stamp = stamp
                except sqlite3.Error as error:
                    if self._library is None:
                        raise
                    print(f'没读到更新后的库，先用上一版：{error}', file=sys.stderr)
            return self._library

    def html(self):
        with self._lock:
            stamp = _file_stamp(self.page_path)
            if self._html is None or stamp != self._html_stamp:
                try:
                    self._html = self.page_path.read_text(encoding='utf-8')
                    self._html_stamp = stamp
                except (OSError, UnicodeDecodeError) as error:
                    if self._html is None:
                        raise
                    print(f'没读到更新后的页面，先用上一版：{error}', file=sys.stderr)
            return self._html


def make_handler(source):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == '/':
                self._send(200, source.html().encode('utf-8'), 'text/html; charset=utf-8')
                return
            if parsed.path == '/api/roots':
                query = parse_qs(parsed.query).get('q', [''])[0]
                body = json.dumps({'sections': root_sections(source.library(), query)}, ensure_ascii=False).encode('utf-8')
                self._send(200, body, 'application/json; charset=utf-8')
                return
            if parsed.path == '/api/children':
                raw = parse_qs(parsed.query).get('id', [''])[0]
                if not raw.isdecimal():
                    self._send(400, b'{"error":"id"}', 'application/json; charset=utf-8')
                    return
                groups = child_groups(source.library(), int(raw))
                if groups is None:
                    self._send(404, b'{"error":"missing"}', 'application/json; charset=utf-8')
                    return
                body = json.dumps({'groups': groups}, ensure_ascii=False).encode('utf-8')
                self._send(200, body, 'application/json; charset=utf-8')
                return
            self._send(404, b'not found', 'text/plain; charset=utf-8')

        def _send(self, status, body, content_type):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            return

    return Handler


def serve(source, port):
    server = ThreadingHTTPServer(('127.0.0.1', port), make_handler(source))
    server.daemon_threads = True
    return server


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=DEFAULT_DB if DEFAULT_DB.is_file() else None)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    if args.db is None or not args.db.is_file():
        parser.error('请用 --db 指向模型库 SQLite 文件。')
    if not PAGE.is_file():
        raise SystemExit(f'缺少页面文件 {PAGE.name}')
    source = Source(args.db)
    source.library()
    source.html()
    server = serve(source, args.port)
    host, port = server.server_address
    print(f'模型家族：http://{host}:{port}/')
    print('只读页面。库或页面有更新时，刷新浏览器即可。按 Ctrl+C 停止。')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
