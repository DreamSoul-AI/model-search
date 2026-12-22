"""一次性迁移：发布方按官网和渠道账号合并，模型名称改为仓库名，去掉版本列。

默认只在副本上演算并写出报告。加 --apply 才写入目标库。飞书另用 --write-feishu。
"""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model_research_sync import key_for, local_records
from research_sources import hub_account, repo_name, site_key


EXAMPLES = (
    ('Qwen', 'Alibaba Cloud'), ('DeepSeek', 'deepseek-ai'),
    ('Mistral AI', 'mistralai'), ('Google DeepMind', 'google'),
)
MODEL_COLUMNS = (
    'id', 'name', 'publisher_id', 'published_at', 'variant_type', 'input_modalities',
    'output_modalities', 'runtimes', 'scale', 'precisions', 'weight_bits', 'task_types',
    'license', 'url', 'description', 'downloads', 'likes', 'limitations',
)
KEPT_FIELDS = (
    'published_at', 'variant_type', 'input_modalities', 'output_modalities', 'runtimes',
    'scale', 'precisions', 'weight_bits', 'task_types', 'license', 'description',
)


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def records(db, sql, args=()):
    return [dict(row) for row in db.execute(sql, args)]


def normalized_name(value):
    return ''.join(character for character in value.casefold() if character.isalnum())


def account_text(entries):
    return '\n'.join(f'{channel}｜{url}' for channel, url in entries) or None


def parse_accounts(value):
    entries = []
    for line in (value or '').splitlines():
        channel, separator, url = line.partition('｜')
        if separator and channel.strip() and url.strip():
            entries.append((channel.strip(), url.strip()))
    return entries


def add_account(entries, account):
    if account and site_key(account[1]) not in {site_key(url) for _channel, url in entries}:
        entries.append(account)
    return entries


def union_urls(values):
    merged, seen = [], set()
    for value in values:
        for line in (value or '').splitlines():
            text = line.strip()
            key = site_key(text) if text.startswith('https://') else text
            if text and key not in seen:
                seen.add(key)
                merged.append(text)
    return '\n'.join(merged) or None


def feishu_id(db, table, local_id):
    row = db.execute(
        'SELECT record_id FROM feishu_sync_state WHERE local_table = ? AND local_id = ?',
        (table, local_id)).fetchone()
    return row['record_id'] if row else None


class Groups:
    def __init__(self, items):
        self.parent = {item: item for item in items}

    def find(self, item):
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, left, right):
        left, right = self.find(left), self.find(right)
        if left != right:
            self.parent[right] = left

    def members(self):
        grouped = defaultdict(list)
        for item in self.parent:
            grouped[self.find(item)].append(item)
        return list(grouped.values())


def drop_version(db):
    existing = [row['name'] for row in db.execute('PRAGMA table_info(models)')]
    if 'version' not in existing:
        return
    db.commit()
    db.execute('PRAGMA foreign_keys = OFF')
    kept = [column for column in MODEL_COLUMNS if column in existing]
    column_list = ', '.join(kept)
    db.execute('''CREATE TABLE models_next (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL CHECK (length(trim(name)) > 0),
        publisher_id INTEGER REFERENCES publishers (id),
        published_at TEXT, variant_type TEXT, input_modalities TEXT, output_modalities TEXT,
        runtimes TEXT, scale TEXT, precisions TEXT, weight_bits TEXT, task_types TEXT,
        license TEXT, url TEXT, description TEXT,
        downloads INTEGER CHECK (downloads IS NULL OR downloads >= 0),
        likes INTEGER CHECK (likes IS NULL OR likes >= 0),
        limitations TEXT)''')
    db.execute(f'INSERT INTO models_next ({column_list}) SELECT {column_list} FROM models')
    db.execute('DROP TABLE models')
    db.execute('ALTER TABLE models_next RENAME TO models')
    db.execute('CREATE UNIQUE INDEX models_by_identity ON models (IFNULL(publisher_id, 0), name COLLATE NOCASE)')
    db.execute('CREATE INDEX models_by_publisher ON models (publisher_id)')
    db.execute('PRAGMA foreign_keys = ON')
    broken = db.execute('PRAGMA foreign_key_check').fetchall()
    if broken:
        raise ValueError(f'迁移后外键不一致：{len(broken)} 处。')


def refresh_keys(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'feishu_sync_state'").fetchone():
        return
    local = local_records(db)
    for table, rows in local.items():
        live = {record.id for record in rows.values()}
        for row in db.execute('SELECT local_id FROM feishu_sync_state WHERE local_table = ?', (table,)):
            if row['local_id'] not in live:
                db.execute('DELETE FROM feishu_sync_state WHERE local_table = ? AND local_id = ?',
                           (table, row['local_id']))
        for key, record in rows.items():
            db.execute('''UPDATE feishu_sync_state SET business_key = ? WHERE local_table = ? AND local_id = ?''',
                       (key, table, record.id))


def migrate(db):
    columns = {row['name'] for row in db.execute('PRAGMA table_info(models)')}
    if 'version' not in columns:
        raise ValueError('模型表已经没有「版本」列，不需要再迁移。')
    if 'accounts' not in {row['name'] for row in db.execute('PRAGMA table_info(publishers)')}:
        db.execute('ALTER TABLE publishers ADD COLUMN accounts TEXT')
    # 旧的「名称 + 版本」唯一约束会挡住改名。先把版本改成各自的 id，最后再删掉这一列。
    db.execute("UPDATE models SET version = 'migrate-' || id")

    publishers = records(db, 'SELECT id, name, url, accounts FROM publishers ORDER BY id')
    models = records(db, 'SELECT * FROM models ORDER BY id')
    parents = records(db, 'SELECT model_id, parent_model_id FROM model_parents')
    channels = records(db, 'SELECT model_id, channel_id FROM model_channels')
    report = {'publisher_merges': [], 'similar_publishers': [], 'renamed_models': [],
              'model_merges': [], 'field_conflicts': [], 'repo_name_conflicts': [],
              'deleted_records': {'publishers': [], 'models': []}}
    accounts = {row['id']: parse_accounts(row['accounts']) for row in publishers}
    official = {}
    for row in publishers:
        account = hub_account(row['url']) if row['url'] else None
        if account:
            add_account(accounts[row['id']], account)
        elif row['url']:
            official[row['id']] = row['url'].strip()
    for model in models:
        for line in (model['url'] or '').splitlines():
            if model['publisher_id'] is not None:
                add_account(accounts[model['publisher_id']], hub_account(line.strip()))

    groups = Groups(row['id'] for row in publishers)
    buckets = defaultdict(list)
    for row in publishers:
        for _channel, url in accounts[row['id']]:
            buckets[('account', site_key(url))].append(row['id'])
        if row['id'] in official:
            buckets[('site', site_key(official[row['id']]))].append(row['id'])
    for bucket in buckets.values():
        for other in bucket[1:]:
            groups.union(bucket[0], other)

    by_id = {row['id']: row for row in publishers}
    counts = defaultdict(int)
    for model in models:
        counts[model['publisher_id']] += 1
    survivor = {}
    for members in groups.members():
        kept = min(members, key=lambda item: (-counts[item], item))
        combined, seen = [], set()
        for member in members:
            survivor[member] = kept
            for entry in accounts[member]:
                if site_key(entry[1]) not in seen:
                    seen.add(site_key(entry[1]))
                    combined.append(entry)
            if member != kept:
                report['publisher_merges'].append({
                    'kept': by_id[kept]['name'], 'removed': by_id[member]['name'],
                    'kept_id': kept, 'removed_id': member,
                })
                record_id = feishu_id(db, 'publishers', member)
                if record_id:
                    report['deleted_records']['publishers'].append(record_id)
        accounts[kept] = combined
        if kept not in official:
            official[kept] = next((official[member] for member in members if member in official), None)
        db.execute('UPDATE publishers SET url = ?, accounts = ? WHERE id = ?',
                   (official.get(kept), account_text(combined), kept))

    kept_ids = set(survivor.values())
    names = {item: by_id[item]['name'] for item in kept_ids}
    seen_pairs = set()
    for left_id in sorted(kept_ids):
        for right_id in sorted(kept_ids):
            if right_id <= left_id:
                continue
            left, right = normalized_name(names[left_id]), normalized_name(names[right_id])
            close = left and right and (left == right or (
                min(len(left), len(right)) >= 4 and abs(len(left) - len(right)) <= 6
                and (left.startswith(right) or right.startswith(left))))
            if close:
                pair = tuple(sorted((names[left_id], names[right_id])))
                seen_pairs.add(pair)
                report['similar_publishers'].append(list(pair))
    remaining = {by_id[item]['name'].casefold() for item in kept_ids}
    for left, right in EXAMPLES:
        pair = tuple(sorted((left, right)))
        if left.casefold() in remaining and right.casefold() in remaining and pair not in seen_pairs:
            report['similar_publishers'].append(list(pair))

    for model in models:
        model['publisher_id'] = survivor.get(model['publisher_id'], model['publisher_id'])
        found = [repo for line in (model['url'] or '').splitlines() if (repo := repo_name(line.strip()))]
        distinct = {repo.casefold() for repo in found}
        if len(distinct) > 1:
            report['repo_name_conflicts'].append({'id': model['id'], 'name': model['name'], 'repos': found})
        elif len(distinct) == 1 and found[0].casefold() != model['name'].casefold():
            report['renamed_models'].append({'id': model['id'], 'from': model['name'], 'to': found[0]})
            model['name'] = found[0]

    grouped = defaultdict(list)
    for model in models:
        grouped[(model['publisher_id'], model['name'].casefold())].append(model)
    removed = {}
    for group in grouped.values():
        group.sort(key=lambda row: row['id'])
        keeper = group[0]
        if len(group) == 1:
            continue
        keeper['url'] = union_urls(row['url'] for row in group)
        downloads = [row['downloads'] for row in group if row['downloads'] is not None]
        likes = [row['likes'] for row in group if row['likes'] is not None]
        keeper['downloads'] = max(downloads) if downloads else None
        keeper['likes'] = max(likes) if likes else None
        notes = []
        for row in group:
            notes.extend(line for line in (row['limitations'] or '').splitlines() if line and line not in notes)
        keeper['limitations'] = '\n'.join(notes) or None
        for field in KEPT_FIELDS:
            values = [(row['id'], row[field]) for row in group if row[field] not in (None, '')]
            keeper[field] = values[0][1] if values else None
            if len({value for _row_id, value in values}) > 1:
                report['field_conflicts'].append({'id': keeper['id'], 'name': keeper['name'], 'field': field,
                                                   'kept': keeper[field]})
        for other in group[1:]:
            removed[other['id']] = keeper['id']
            report['model_merges'].append({'kept_id': keeper['id'], 'removed_id': other['id'],
                                            'name': keeper['name'], 'publisher_id': keeper['publisher_id']})
            record_id = feishu_id(db, 'models', other['id'])
            if record_id:
                report['deleted_records']['models'].append(record_id)
            db.execute("DELETE FROM feishu_sync_state WHERE local_table = 'models' AND local_id = ?", (other['id'],))

    def remap(model_id):
        return removed.get(model_id, model_id)

    live = {model['id'] for model in models if model['id'] not in removed}
    for model in models:
        if model['id'] not in live:
            continue
        values = [model[column] for column in MODEL_COLUMNS if column != 'id']
        assignments = ', '.join(f'{column} = ?' for column in MODEL_COLUMNS if column != 'id')
        db.execute(f'UPDATE models SET {assignments} WHERE id = ?', [*values, model['id']])
    for member, kept in survivor.items():
        if member != kept:
            db.execute("DELETE FROM feishu_sync_state WHERE local_table = 'publishers' AND local_id = ?", (member,))
            db.execute('DELETE FROM publishers WHERE id = ?', (member,))
    db.execute('DELETE FROM model_channels')
    db.executemany('INSERT OR IGNORE INTO model_channels VALUES (?, ?)',
                   {(remap(row['model_id']), row['channel_id']) for row in channels if remap(row['model_id']) in live})
    db.execute('DELETE FROM model_parents')
    db.executemany('INSERT OR IGNORE INTO model_parents VALUES (?, ?)',
                   {(remap(row['model_id']), remap(row['parent_model_id'])) for row in parents
                    if remap(row['model_id']) in live and remap(row['parent_model_id']) in live})
    for model_id in removed:
        db.execute('DELETE FROM models WHERE id = ?', (model_id,))
    refresh_keys(db)
    drop_version(db)
    report['counts'] = {
        'publishers': db.execute('SELECT COUNT(*) FROM publishers').fetchone()[0],
        'models': db.execute('SELECT COUNT(*) FROM models').fetchone()[0],
        'publisher_merges': len(report['publisher_merges']),
        'similar_publishers': len(report['similar_publishers']),
        'renamed_models': len(report['renamed_models']),
        'model_merges': len(report['model_merges']),
        'field_conflicts': len(report['field_conflicts']),
        'repo_name_conflicts': len(report['repo_name_conflicts']),
    }
    return report


def run(path, apply):
    source = Path(path).resolve()
    with TemporaryDirectory(prefix='migrate-identity-') as temp:
        target = Path(temp) / 'copy.db' if not apply else source
        if not apply:
            origin = connect(source)
            copy = connect(target)
            origin.backup(copy)
            origin.close()
            database = copy
        else:
            database = connect(target)
        try:
            database.execute('BEGIN IMMEDIATE')
            report = migrate(database)
            if apply:
                database.commit()
            else:
                database.rollback()
        finally:
            database.close()
    return report


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    report = run(args.db, args.apply)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report['counts'], ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
