"""把已经迁移的 SQLite 身份写回飞书：渠道账号、仓库名、合并后的关联，并删除被并掉的记录和版本列。"""

import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from feishu_base import FeishuBase


BASE = 'https://dreamsoul.feishu.cn/base/L47LbtaVWabz1qs7pz8c6jYunbb'
DB = Path(__file__).resolve().parents[2] / 'modelexp-data' / 'model-research.db'
REPORT = Path(__file__).resolve().parents[1] / '.tmp' / 'migrate-identity' / 'report.json'


def chunks(items, size=100):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    return db


def record_map(db, table):
    return {row['local_id']: row['record_id'] for row in db.execute(
        'SELECT local_id, record_id FROM feishu_sync_state WHERE local_table = ?', (table,))}


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    report = json.loads(REPORT.read_text(encoding='utf-8'))
    db = connect()
    publishers = record_map(db, 'publishers')
    models = record_map(db, 'models')
    channels = record_map(db, 'channels')
    with TemporaryDirectory(prefix='feishu-identity-') as temp:
        client = FeishuBase(BASE, Path(temp))
        tables = {item['name']: item['id'] for item in client.tables()}
        publisher_table, model_table = tables['发布方表'], tables['模型表']
        publisher_fields = {field['name']: field for field in client.fields(publisher_table)}
        model_fields = {field['name']: field for field in client.fields(model_table)}
        if '渠道账号' not in publisher_fields:
            client._run('+field-create', '--base-token', client.token, '--table-id', publisher_table,
                        '--json', json.dumps({'name': '渠道账号', 'type': 'text'}, ensure_ascii=False))
            publisher_fields = {field['name']: field for field in client.fields(publisher_table)}
        account_field = publisher_fields['渠道账号']['id']
        publisher_url = publisher_fields['链接']['id']
        model_name = model_fields['名称']['id']
        model_url = model_fields['链接']['id']
        downloads_field = model_fields['下载量']['id']
        likes_field = model_fields['收藏数']['id']
        publisher_link = model_fields['发布方']['id']
        channel_link = model_fields['渠道']['id']
        parent_link = model_fields['主模型']['id']

        publisher_rows = []
        for row in db.execute('SELECT id, url, accounts FROM publishers'):
            record_id = publishers.get(row['id'])
            if not record_id:
                continue
            publisher_rows.append((record_id, {
                publisher_url: row['url'], account_field: row['accounts'],
            }))
        for index, batch in enumerate(chunks(publisher_rows), 1):
            client.update(publisher_table, dict(batch))
            print(f'发布方 {index}', flush=True)

        links = {}
        for row in db.execute('SELECT model_id, channel_id FROM model_channels'):
            record_id = channels.get(row['channel_id'])
            if record_id:
                links.setdefault(row['model_id'], []).append({'id': record_id})
        parents = {}
        for row in db.execute('SELECT model_id, parent_model_id FROM model_parents'):
            record_id = models.get(row['parent_model_id'])
            if record_id:
                parents.setdefault(row['model_id'], []).append({'id': record_id})
        model_rows = []
        missing = 0
        for row in db.execute('SELECT id, name, url, downloads, likes, publisher_id FROM models'):
            record_id = models.get(row['id'])
            if not record_id:
                missing += 1
                continue
            values = {
                model_name: row['name'], model_url: row['url'],
                publisher_link: [{'id': publishers[row['publisher_id']]}] if publishers.get(row['publisher_id']) else [],
                channel_link: links.get(row['id'], []),
                parent_link: parents.get(row['id'], []),
            }
            if row['downloads'] is not None:
                values[downloads_field] = row['downloads']
            if row['likes'] is not None:
                values[likes_field] = row['likes']
            model_rows.append((record_id, values))
        for index, batch in enumerate(chunks(model_rows), 1):
            client.update(model_table, dict(batch))
            print(f'模型 {index}/{len(model_rows) // 100 + 1}', flush=True)

        deleted_models = [record_id for record_id in report['deleted_records']['models'] if record_id not in set(models.values())]
        deleted_publishers = [record_id for record_id in report['deleted_records']['publishers']
                              if record_id not in set(publishers.values())]
        for batch in chunks(deleted_models, 200):
            client._run('+record-delete', '--base-token', client.token, '--table-id', model_table, '--yes',
                        *(arg for record_id in batch for arg in ('--record-id', record_id)))
        for batch in chunks(deleted_publishers, 200):
            client._run('+record-delete', '--base-token', client.token, '--table-id', publisher_table, '--yes',
                        *(arg for record_id in batch for arg in ('--record-id', record_id)))
        if '版本' in model_fields:
            client._run('+field-delete', '--base-token', client.token, '--table-id', model_table,
                        '--field-id', '版本', '--yes')
        print(json.dumps({
            'publishers': len(publisher_rows), 'models': len(model_rows), 'missing_models': missing,
            'deleted_models': len(deleted_models), 'deleted_publishers': len(deleted_publishers),
        }, ensure_ascii=False))
    db.close()


if __name__ == '__main__':
    raise SystemExit(main())
