"""Import Feishu data and preview or apply updates from the SQLite model library."""

import argparse
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from feishu_base import FeishuBase


ROOT = Path(__file__).resolve().parents[1]
TABLES = {'publishers': '发布方表', 'channels': '渠道表', 'models': '模型表'}
FIELDS = {
    'publishers': {'name': '名称', 'url': '链接', 'accounts': '渠道账号'},
    'channels': {'name': '名称', 'url': '链接', 'channel_types': '性质', 'collection_targets': '采集对象'},
    'models': {
        'name': '名称', 'publisher_id': '发布方', 'published_at': '发布时间',
        'channels': '渠道', 'parents': '主模型', 'variant_type': '变体类型', 'input_modalities': '输入',
        'output_modalities': '输出', 'runtimes': '运行框架', 'scale': '规模',
        'precisions': '精度', 'weight_bits': '位宽', 'task_types': '任务类型', 'license': '开放与许可',
        'url': '链接', 'description': '简介', 'downloads': '下载量', 'likes': '收藏数',
        'limitations': '限制或缺失',
    },
}
MULTI = {'channel_types', 'collection_targets', 'input_modalities', 'output_modalities',
         'runtimes', 'precisions', 'weight_bits', 'task_types'}
SINGLE = {'variant_type', 'license'}
DATES = {'published_at'}
COUNTS = {'downloads', 'likes'}
LINKS = {'publisher_id': 'publishers', 'channels': 'channels', 'parents': 'models'}
EXTRA_MODEL_COLUMNS = {'published_at': 'TEXT', 'downloads': 'INTEGER', 'likes': 'INTEGER'}
RELATIONS = {'channels': ('model_channels', 'channel_id'),
             'parents': ('model_parents', 'parent_model_id')}
WEIGHT_BITS_BY_PRECISION = {
    'FP32': 32, 'BF16': 16, 'FP16': 16,
    'FP8': 8, 'INT8': 8, 'Q8_0': 8, 'Q6_K': 6, 'Q5_K_M': 5,
    'FP4': 4, 'MXFP4': 4, 'NVFP4': 4, 'INT4': 4, 'NF4': 4, 'Q4_K_M': 4, 'IQ4_XS': 4,
    'Q5_1': 5, 'Q2_K_S': 2, 'IQ2_M': 2, 'IQ3_XS': 3, 'Q1_0': 1,
}


@dataclass
class Record:
    id: int | str
    values: dict


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def link_text(value):
    match = re.fullmatch(r'\[(.*)]\((.*)\)', value, re.DOTALL)
    return match[2] if match and match[1] == match[2] else value


def is_empty(value):
    return value is None or value == '' or value == []


def text_value(column, value):
    if value is None or value == '':
        return None
    if not isinstance(value, str):
        raise ValueError(f'{column} 应为文本。')
    if column == 'name':
        return value.strip() or None
    return link_text(value) if column == 'url' else value


def date_value(column, value):
    if value is None or value == '':
        return None
    if not isinstance(value, str):
        raise ValueError(f'{column} 应为 YYYY-MM-DD 日期。')
    text = value.strip()
    if not text:
        return None
    try:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', text):
            return date.fromisoformat(text).isoformat()
        if re.match(r'^\d{4}-\d{2}-\d{2}[T ]', text):
            return datetime.fromisoformat(text.replace('Z', '+00:00')).date().isoformat()
    except ValueError as error:
        raise ValueError(f'{column} 应为 YYYY-MM-DD 日期。') from error
    raise ValueError(f'{column} 应为 YYYY-MM-DD 日期。')


def count_value(column, value):
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError(f'{column} 应为非负整数。')
    return value


def strings(value):
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError('多选字段应为字符串数组。')
    return sorted(set(value))


def nominal_weight_bits(precisions, limitations=None):
    for line in (limitations or '').splitlines():
        fields, separator, _ = line.partition('｜')
        if separator and {'精度', '位宽'} & {field.strip() for field in fields.split('、')}:
            return None
    widths = {WEIGHT_BITS_BY_PRECISION.get(precision) for precision in precisions or ()}
    return next(iter(widths)) if len(widths) == 1 else None


def weight_bits_values(value):
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    widths = set()
    for width in values:
        if isinstance(width, str) and re.fullmatch(r'(?:0|[1-9][0-9]*)(?:\.[0-9]+)?', width):
            width = float(width) if '.' in width else int(width)
        if isinstance(width, float) and width.is_integer():
            width = int(width)
        if type(width) not in (int, float) or not 0 < width < 2**63:
            raise ValueError('位宽的每个值应为正数。')
        widths.add(width)
    return sorted(widths)


def stored_weight_bits(value):
    return weight_bits_values(json.loads(value) if isinstance(value, str) else value)


def previous_baseline(previous):
    baseline = json.loads(previous['baseline']) if previous else {}
    if 'weight_bits' in baseline:
        baseline['weight_bits'] = weight_bits_values(baseline['weight_bits'])
    return baseline


def ensure_model_columns(db):
    publisher_columns = {row['name'] for row in db.execute('PRAGMA table_info(publishers)')}
    if 'accounts' not in publisher_columns:
        db.execute('ALTER TABLE publishers ADD COLUMN accounts TEXT')
    columns = {row['name']: row['type'].upper() for row in db.execute('PRAGMA table_info(models)')}
    if 'version' in columns:
        raise ValueError('模型表仍有「版本」列，请先运行 python scripts/migrate_model_identity.py。')
    column_type = columns.get('weight_bits')
    if column_type is None:
        db.execute('ALTER TABLE models ADD COLUMN weight_bits TEXT')
    elif column_type == 'INTEGER':
        db.execute('ALTER TABLE models RENAME COLUMN weight_bits TO previous_weight_bits')
        db.execute('ALTER TABLE models ADD COLUMN weight_bits TEXT')
        existing = db.execute('SELECT id, previous_weight_bits FROM models WHERE previous_weight_bits IS NOT NULL').fetchall()
        db.executemany('UPDATE models SET weight_bits = ? WHERE id = ?',
                       ((dump(weight_bits_values(row['previous_weight_bits'])), row['id']) for row in existing))
        db.execute('ALTER TABLE models DROP COLUMN previous_weight_bits')
    elif column_type != 'TEXT':
        raise ValueError('SQLite 位宽字段类型无法识别。')
    for column, expected_type in EXTRA_MODEL_COLUMNS.items():
        actual_type = columns.get(column)
        if actual_type is None:
            db.execute(f'ALTER TABLE models ADD COLUMN {column} {expected_type}')
        elif actual_type != expected_type:
            raise ValueError(f'SQLite「{FIELDS["models"][column]}」字段类型无法识别。')


ensure_weight_bits_column = ensure_model_columns


def key_for(table, values):
    name = values['name']
    if not name:
        raise ValueError(f'{TABLES[table]} 存在缺少名称的记录。')
    if table != 'models':
        return dump([name])
    publishers = values.get('publisher_id') or []
    if len(publishers) > 1:
        raise ValueError(f'模型「{name}」关联了多个发布方。')
    return dump([publishers[0] if publishers else None, name.casefold()])


def store_record(records, table, record):
    key = key_for(table, record.values)
    if key in records[table]:
        raise ValueError(f'{TABLES[table]} 存在重复记录 {key}。')
    records[table][key] = record
    return key


@dataclass
class Snapshot:
    tables: dict
    fields: dict
    records: dict


def find_tables(client):
    listed = client.tables()
    result = {}
    for table, name in TABLES.items():
        matches = [item for item in listed if item['name'] == name]
        if len(matches) != 1:
            raise ValueError(f'飞书中应有且只有一张{name}。')
        result[table] = matches[0]
    return result


def verify_revisions(client, tables):
    last = find_tables(client)
    if any((info['id'], info['rev']) != (last[table]['id'], last[table]['rev'])
           for table, info in tables.items()):
        raise ValueError('三张飞书表在读取期间发生变更，请重新运行。')


def field_map(client, table, tables):
    by_name = {field['name']: field for field in client.fields(tables[table]['id'])}
    result = {}
    for column, name in FIELDS[table].items():
        field = by_name.get(name)
        select = column in MULTI or column in SINGLE
        expected_type = ('link' if column in LINKS
                         else 'select' if select
                         else 'datetime' if column in DATES
                         else 'number' if column in COUNTS
                         else 'text')
        if not field or field['type'] != expected_type:
            raise ValueError(f'{TABLES[table]} 的「{name}」缺失或类型变化。')
        if select and field['multiple'] != (column in MULTI):
            raise ValueError(f'{TABLES[table]} 的「{name}」单选或多选设定变化。')
        if column in LINKS and field['link_table'] != tables[LINKS[column]]['id']:
            raise ValueError(f'{TABLES[table]} 的「{name}」指向了其他表。')
        result[column] = field
    return result


def remote_values(table, row):
    values = {}
    for column, field in FIELDS[table].items():
        value = row.get(field)
        if column in LINKS:
            values[column] = sorted({link['id'] for link in (value or [])})
        elif column == 'weight_bits':
            values[column] = weight_bits_values(value)
        elif column in MULTI:
            values[column] = strings(value or [])
        elif column in SINGLE:
            options = strings(value or [])
            if len(options) > 1:
                raise ValueError(f'「{field}」含有多个单选值。')
            values[column] = options[0] if options else None
        elif column in DATES:
            values[column] = date_value(column, value)
        elif column in COUNTS:
            values[column] = count_value(column, value)
        else:
            values[column] = text_value(column, value)
    return values


def remote_snapshot(client):
    tables = find_tables(client)
    fields = {table: field_map(client, table, tables) for table in TABLES}
    records = {table: {} for table in TABLES}
    keys_by_id = {table: {} for table in TABLES}
    models = []
    for table, info in tables.items():
        count = 0
        for row in client.records(info['id'], info['rev'], fields[table].values()):
            record_id = row['record_id']
            if record_id in keys_by_id[table]:
                raise ValueError(f'{TABLES[table]} 分页产生了重复记录 ID。')
            record = Record(record_id, remote_values(table, row))
            count += 1
            if table == 'models':
                models.append(record)
            else:
                keys_by_id[table][record_id] = store_record(records, table, record)
        if count != info['records_count']:
            raise ValueError(f'{TABLES[table]} 的读取数量与飞书表信息不符。')
    verify_revisions(client, tables)
    for record in models:
        targets = record.values['publisher_id']
        if len(targets) > 1:
            raise ValueError(f'飞书模型 {record.id} 关联了多个发布方。')
        try:
            record.values['publisher_id'] = sorted(keys_by_id['publishers'][target] for target in targets)
        except KeyError as error:
            raise ValueError(f'飞书模型 {record.id} 有无法解析的「发布方」。') from error
        keys_by_id['models'][record.id] = store_record(records, 'models', record)
    for record in records['models'].values():
        for column in RELATIONS:
            try:
                record.values[column] = sorted(
                    keys_by_id[LINKS[column]][target] for target in record.values[column])
            except KeyError as error:
                raise ValueError(f'飞书模型 {record.id} 有无法解析的「{FIELDS["models"][column]}」。') from error
    return Snapshot(tables, fields, records)


def local_records(db):
    results = {table: {} for table in TABLES}
    ids = {table: {} for table in TABLES}
    for table in TABLES:
        for row in db.execute(f'SELECT * FROM {table}'):
            values = {}
            for column in FIELDS[table]:
                if column in LINKS:
                    continue
                if column == 'weight_bits':
                    values[column] = stored_weight_bits(row[column]) if column in row.keys() else []
                elif column in MULTI:
                    values[column] = strings(json.loads(row[column])) if row[column] else []
                elif column in DATES:
                    values[column] = date_value(column, row[column]) if column in row.keys() else None
                elif column in COUNTS:
                    values[column] = count_value(column, row[column]) if column in row.keys() else None
                else:
                    values[column] = text_value(column, row[column])
            if table == 'models':
                publisher_id = row['publisher_id']
                values['publisher_id'] = [ids['publishers'][publisher_id]] if publisher_id is not None else []
                values.update({column: [] for column in RELATIONS})
            ids[table][row['id']] = store_record(results, table, Record(row['id'], values))
    for column, (relation, target_id) in RELATIONS.items():
        for model_id, target in db.execute(f'SELECT model_id, {target_id} FROM {relation}'):
            model = results['models'][ids['models'][model_id]]
            model.values[column].append(ids[LINKS[column]][target])
        for model in results['models'].values():
            model.values[column].sort()
    return results


def get_state(db, token, snapshot):
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE name = 'feishu_sync_state'").fetchone()
    state = {table: {} for table in TABLES}
    if exists:
        for row in db.execute('SELECT * FROM feishu_sync_state'):
            table = row['local_table']
            if row['base_token'] != token or row['table_id'] != snapshot.tables[table]['id']:
                raise ValueError('本地库的飞书同步记录属于其他 Base 或旧表。请核对数据库和目标。')
            state[table][row['local_id']] = row
    return state


def save_state(db, token, snapshot, local, state):
    db.execute('''CREATE TABLE IF NOT EXISTS feishu_sync_state (
        local_table TEXT NOT NULL, local_id INTEGER NOT NULL, business_key TEXT NOT NULL,
        base_token TEXT NOT NULL, table_id TEXT NOT NULL, record_id TEXT NOT NULL,
        baseline TEXT NOT NULL, PRIMARY KEY (local_table, local_id),
        UNIQUE (table_id, record_id)
    )''')
    for table, records in local.items():
        for key, record in records.items():
            remote = snapshot.records[table].get(key)
            previous = state[table].get(record.id)
            if not remote or (previous and not same_identity(previous, key, remote)):
                continue
            baseline = previous_baseline(previous)
            baseline.update({field: value for field, value in record.values.items()
                             if value == remote.values[field]})
            db.execute('''INSERT INTO feishu_sync_state VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (local_table, local_id) DO UPDATE SET baseline = excluded.baseline''',
                       (table, record.id, key, token, snapshot.tables[table]['id'], remote.id, dump(baseline)))


def same_identity(previous, key, remote):
    return previous['business_key'] == key and remote and previous['record_id'] == remote.id


def import_records(db, client, snapshot):
    ensure_model_columns(db)
    before = local_records(db)
    state = get_state(db, client.token, snapshot)
    detached = identity_conflicts(before, state, snapshot)
    if detached:
        raise ValueError(f'导入已停止，请先核对这些变更的记录标识。{dump(detached)}')
    counts = {table: {'added': 0, 'different': 0} for table in TABLES}
    ids = {table: {key: row.id for key, row in before[table].items()} for table in TABLES}
    differing = []
    for table in TABLES:
        for key, remote in snapshot.records[table].items():
            existing = before[table].get(key)
            if existing:
                if existing.values != remote.values:
                    counts[table]['different'] += 1
                    changed = [col for col in existing.values if existing.values[col] != remote.values[col]]
                    differing.append({'table': table, 'key': json.loads(key), 'fields': changed})
                continue
            data = {col: (dump(value) if value else None) if col in MULTI else value
                    for col, value in remote.values.items() if col not in LINKS}
            if table == 'models' and remote.values['publisher_id']:
                data['publisher_id'] = ids['publishers'][remote.values['publisher_id'][0]]
            placeholders = ', '.join('?' for _ in data)
            sql = f'INSERT INTO {table} ({", ".join(data)}) VALUES ({placeholders})'
            ids[table][key] = db.execute(sql, list(data.values())).lastrowid
            counts[table]['added'] += 1
    for key, remote in snapshot.records['models'].items():
        if key in before['models']:
            continue
        for column, (relation, _) in RELATIONS.items():
            db.executemany(f'INSERT INTO {relation} VALUES (?, ?)',
                           ((ids['models'][key], ids[LINKS[column]][target])
                            for target in remote.values[column]))
    save_state(db, client.token, snapshot, local_records(db), state)
    return {'counts': counts, 'different_records': differing}


def identity_conflicts(local, state, snapshot):
    conflicts = []
    for table, records in local.items():
        known_ids = {row['record_id']: local_id for local_id, row in state[table].items()}
        for key, record in records.items():
            remote = snapshot.records[table].get(key)
            previous = state[table].get(record.id)
            if (previous and not same_identity(previous, key, remote)) or (
                    remote and known_ids.get(remote.id, record.id) != record.id):
                conflicts.append({'table': table, 'key': json.loads(key), 'reason': '记录身份或业务主键变化'})
    return conflicts


def build_plan(local, state, snapshot, token):
    creates, updates, conflicts = [], [], []
    detached = identity_conflicts(local, state, snapshot)
    detached_keys = {(item['table'], dump(item['key'])) for item in detached}
    for table, records in local.items():
        for key, record in sorted(records.items()):
            if (table, key) in detached_keys:
                continue
            remote = snapshot.records[table].get(key)
            if not remote:
                creates.append({'table': table, 'key': key, 'values': record.values})
                continue
            previous = state[table].get(record.id)
            baseline = previous_baseline(previous)
            before, after = {}, {}
            for field, value in record.values.items():
                current = remote.values[field]
                if value == current or (field in baseline and value == baseline[field]):
                    continue
                if (field in baseline and current == baseline[field]) or (field not in baseline and is_empty(current)):
                    before[field], after[field] = current, value
                elif field in baseline or not is_empty(value):
                    conflicts.append({'table': table, 'key': key, 'field': field,
                                      'local': value, 'feishu': current})
            if after:
                updates.append({'table': table, 'key': key, 'id': remote.id, 'before': before, 'values': after})
    report = {
        'base': token,
        'tables': {table: {'id': info['id'], 'revision': info['rev']}
                   for table, info in snapshot.tables.items()},
        'create': creates, 'update': updates, 'conflicts': conflicts, 'blocked': detached,
    }
    report['plan'] = hashlib.sha256(dump(report).encode()).hexdigest()
    return report


def validate_changes(plan, snapshot):
    possible_keys = {table: set(rows) for table, rows in snapshot.records.items()}
    for change in plan['create']:
        possible_keys[change['table']].add(change['key'])
    for change in plan['create'] + plan['update']:
        table = change['table']
        for column, value in change['values'].items():
            if column in LINKS and not set(value) <= possible_keys[LINKS[column]]:
                raise ValueError(f'{change["key"]} 的「{FIELDS[table][column]}」找不到飞书目标。')
            if value and (column in MULTI or column in SINGLE):
                choices = {option['name'] for option in snapshot.fields[table][column]['options']}
                values = {value} if column in SINGLE else set(value)
                if column == 'weight_bits':
                    values = {str(width) for width in value}
                if not values <= choices:
                    raise ValueError(f'{change["key"]} 的「{FIELDS[table][column]}」有未知选项。')


def write_values(snapshot, table, values):
    result = {}
    for column, value in values.items():
        if column in LINKS:
            target_table = snapshot.records[LINKS[column]]
            value = [{'id': target_table[key].id} for key in value]
        elif column == 'weight_bits':
            value = [str(width) for width in value]
        elif column in SINGLE:
            value = [value] if value else []
        elif column in DATES:
            value = f'{value} 00:00' if value else None
        result[snapshot.fields[table][column]['id']] = value
    return result


def chunks(items):
    for start in range(0, len(items), 100):
        yield items[start:start + 100]


def check_record(snapshot, change, expected):
    row = snapshot.records[change['table']].get(change['key'])
    if (not row or row.id != change.get('id', row.id)
            or any(row.values[column] != value for column, value in expected.items())):
        raise ValueError(f'飞书记录 {change["key"]} 与预期不同，请重新预览后处理。')
    return row


def verify_fields(before, after):
    if before.fields != after.fields or any(before.tables[table]['id'] != after.tables[table]['id']
                                             for table in TABLES):
        raise ValueError('飞书表或字段在写回期间有变更，请重新预览。')


def push(client, snapshot, plan):
    validate_changes(plan, snapshot)
    if plan['blocked']:
        raise ValueError('预览含有记录身份冲突，请先处理 blocked 项。')
    if plan['create']:
        verify_revisions(client, snapshot.tables)

    def create_records(table, extra_links=()):
        rows = [write_values(snapshot, table, {
            column: value for column, value in item['values'].items()
            if value is not None and (column not in LINKS or column in extra_links)})
                for item in plan['create'] if item['table'] == table]
        for batch in chunks(rows):
            client.create(snapshot.tables[table]['id'], batch)

    create_records('publishers')
    create_records('channels')
    if any(item['table'] in ('publishers', 'channels') for item in plan['create']):
        refreshed = remote_snapshot(client)
        verify_fields(snapshot, refreshed)
        snapshot = refreshed
    # 发布方属于模型的身份，创建时一并写入，避免中断后按「发布方 + 名称」对不上。
    create_records('models', {'publisher_id'})
    if plan['create']:
        refreshed = remote_snapshot(client)
        verify_fields(snapshot, refreshed)
        snapshot = refreshed
    updates = list(plan['update'])
    for item in plan['create']:
        written = {'publisher_id'} if item['table'] == 'models' else set()
        initial = {column: value for column, value in item['values'].items()
                   if value is not None and (column not in LINKS or column in written)}
        links = {column: value for column, value in item['values'].items()
                 if column in LINKS and column not in written and value}
        row = check_record(snapshot, item, initial | {column: [] for column in links})
        if links:
            updates.append(item | {'id': row.id, 'before': {column: [] for column in links}, 'values': links})

    for item in updates:
        check_record(snapshot, item, item['before'])
    if updates:
        verify_revisions(client, snapshot.tables)
    for table in TABLES:
        patches = [(item['id'], write_values(snapshot, table, item['values']))
                   for item in updates if item['table'] == table]
        for batch in chunks(patches):
            client.update(snapshot.tables[table]['id'], dict(batch))
    if updates:
        refreshed = remote_snapshot(client)
        verify_fields(snapshot, refreshed)
        snapshot = refreshed
        for item in updates:
            check_record(snapshot, item, item['values'])
    return snapshot


def open_database(path, mode):
    db = sqlite3.connect(path.as_uri() + '?mode=' + mode, uri=True)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def run(args, client, db_path):
    snapshot = remote_snapshot(client)
    if args.action == 'import' and args.dry_run:
        with closing(open_database(db_path, 'ro')) as source, closing(sqlite3.connect(':memory:')) as copy:
            source.backup(copy)
            copy.row_factory = sqlite3.Row
            copy.execute('PRAGMA foreign_keys = ON')
            return import_records(copy, client, snapshot)

    mode = 'ro' if args.action == 'preview' else 'rw'
    with closing(open_database(db_path, mode)) as db, db:
        db.execute('BEGIN' if mode == 'ro' else 'BEGIN IMMEDIATE')
        if args.action == 'import':
            return import_records(db, client, snapshot)
        if args.action == 'push':
            ensure_model_columns(db)
        local = local_records(db)
        state = get_state(db, client.token, snapshot)
        plan = build_plan(local, state, snapshot, client.token)
        if args.action == 'preview':
            validate_changes(plan, snapshot)
            return plan
        if args.plan != plan['plan']:
            raise ValueError('SQLite 或飞书数据已变更，请重新预览并核对计划。')
        snapshot = push(client, snapshot, plan)
        save_state(db, client.token, snapshot, local, state)
        return {'applied': True, 'created': len(plan['create']), 'updated': len(plan['update']),
                'skipped_conflicts': plan['conflicts']}


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, required=True, help='现有 SQLite 数据库文件')
    parser.add_argument('--base', required=True, help='飞书多维表格链接或 Base token')
    commands = parser.add_subparsers(dest='action', required=True)
    import_cmd = commands.add_parser('import', help='导入飞书已有记录')
    import_cmd.add_argument('--dry-run', action='store_true', help='在内存副本中试导入')
    commands.add_parser('preview', help='预览 SQLite 到飞书的变更')
    commands.add_parser('push', help='执行已审阅的写回计划').add_argument('--plan', required=True)
    args = parser.parse_args()
    try:
        path = args.db.resolve(strict=True)
        work_root = ROOT / '.tmp'
        work_root.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix='model-sync-', dir=work_root) as temp:
            client = FeishuBase(args.base, Path(temp))
            result = run(args, client, path)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
