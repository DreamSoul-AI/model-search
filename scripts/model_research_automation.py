"""Collect model research, merge evidence into SQLite, and optionally sync to Feishu."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from feishu_base import FeishuBase
import model_research_sync as sync
from research_gaps import audit_model_gaps
from research_ingest import VOCABULARY, account_entries, cross_channel_batch, ingest
from research_listings import apply_listings
from research_sources import collect


def read_object(path):
    result = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(result, dict):
        raise ValueError(f'{path.name} 应包含一个 JSON 对象。')
    return result


def save(directory, filename, value):
    path = directory / filename
    draft = path.with_suffix('.pending')
    draft.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    draft.replace(path)


def local_channels(db_path):
    with closing(sync.open_database(db_path, 'ro')) as db:
        rows = db.execute('SELECT name, url, channel_types, collection_targets FROM channels ORDER BY name')
        return {
            row['name']: {
                'url': row['url'],
                'channel_types': sync.strings(json.loads(row['channel_types'] or '[]')),
                'collection_targets': sync.strings(json.loads(row['collection_targets'] or '[]')),
            }
            for row in rows
        }


def account_groups(db_path):
    with closing(sync.open_database(db_path, 'ro')) as db:
        return [[url for _channel, url in account_entries(row['accounts'])]
                for row in db.execute('SELECT accounts FROM publishers WHERE accounts IS NOT NULL')]


def collect_library(config, db_path):
    channels = local_channels(db_path)
    collection = collect(config, {name: channel['url'] for name, channel in channels.items()},
                         account_groups=account_groups(db_path))
    target_coverage = {target: [] for target in sorted(VOCABULARY['collection_targets'])}
    for coverage in collection['channel_coverage']:
        name = coverage['channel']
        channel = channels[name]
        coverage['channel_types'] = channel['channel_types']
        coverage['collection_targets'] = channel['collection_targets']
        for target in channel['collection_targets']:
            target_coverage.setdefault(target, []).append(name)
    collection['channel_target_coverage'] = target_coverage
    return collection


def publishable_keys(*batches):
    keys = {table: set() for table in sync.TABLES}
    for batch in batches:
        for channel in batch.get('channels', []):
            keys['channels'].add(sync.dump([channel['name'].strip()]))
        for model in batch.get('models', []):
            publisher = model.get('publisher')
            publisher_name = publisher['name'] if isinstance(publisher, dict) else publisher
            publisher_key = sync.dump([publisher_name.strip()]) if isinstance(publisher_name, str) and publisher_name.strip() else None
            keys['models'].add(sync.dump([publisher_key, model['name'].strip().casefold()]))
            if isinstance(publisher, dict):
                keys['publishers'].add(publisher_key)
    return keys


def sync_feishu(args, db_path, directory, allowed_keys):
    if args.publish:
        with closing(sync.open_database(db_path, 'ro')) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'feishu_sync_state'").fetchone():
                raise ValueError('自动写回前请先正式导入目标飞书 Base，建立同步基线。')
    with TemporaryDirectory(prefix='feishu-', dir=directory) as temp:
        client = FeishuBase(args.base, Path(temp))
        plan = sync.run(argparse.Namespace(action='preview'), client, db_path)
        save(directory, 'sync-preview.json', plan)
        if not args.publish:
            return 'preview_only'
        if plan['blocked']:
            raise ValueError('飞书预览有记录身份冲突，请核对 sync-preview.json。')
        if any(item['key'] not in allowed_keys[item['table']] for item in plan['create'] + plan['update']):
            raise ValueError('飞书预览包含本轮批次以外的记录，请审阅 sync-preview.json 后单独处理。')
        if not (plan['create'] or plan['update']):
            return 'no_changes'
        receipt = sync.run(argparse.Namespace(action='push', plan=plan['plan']), client, db_path)
        save(directory, 'sync-result.json', receipt)
        return 'published'


def run(args, db_path, directory, summary):
    if args.action == 'audit-gaps':
        with closing(sync.open_database(db_path, 'ro')) as db, db:
            db.execute('BEGIN')
            gaps = audit_model_gaps(db, args.limit, args.field)
        save(directory, 'model-gaps.json', gaps)
        summary.update({key: value for key, value in gaps.items() if key != 'queue'})
        summary['queued_records'] = len(gaps['queue'])
        return 0
    reviewed = read_object(args.batch) if getattr(args, 'batch', None) else {}
    if getattr(args, 'batch', None):
        save(directory, 'reviewed-batch.json', reviewed)
    automatic = {}
    if args.action in ('collect', 'run'):
        previous = getattr(args, 'collection', None)
        if previous:
            collection = read_object(previous)
        else:
            config = read_object(args.config) if args.config else {}
            collection = collect_library(config, db_path)
        save(directory, 'collection.json', collection)
        with closing(sync.open_database(db_path, 'ro')) as db:
            automatic, cross = cross_channel_batch(db, collection)
            automatic, listings = apply_listings(db, collection, automatic)
        save(directory, 'cross-channel.json', cross)
        save(directory, 'listing-matches.json', listings)
        summary['cross_channel'] = {key: len(value) for key, value in cross.items()}
        summary['listing_matches'] = {key: len(value) for key, value in listings.items()}
        summary['channel_listings'] = len(collection.get('channel_listings') or [])
        summary.update(collection_errors=collection['errors'],
                       truncated_sources=[source['id'] for source in collection['sources'] if source.get('truncated')],
                       model_leads=len(collection['model_leads']))
        if 'channel_target_coverage' in collection:
            summary['channels_by_target'] = {target: len(names) for target, names in collection['channel_target_coverage'].items()}
        if collection.get('notices'):
            summary['notices'] = collection['notices']
        if 'channel_coverage' in collection:
            summary['channels'] = dict.fromkeys(('scanned', 'partial', 'failed'), 0)
            for channel in collection['channel_coverage']:
                summary['channels'][channel['status']] += 1
        elif 'unconfigured_channels' in collection:
            summary['unconfigured_channels'] = collection['unconfigured_channels']
    if args.action in ('ingest', 'run'):
        report = ingest(db_path, reviewed, automatic, dry_run=getattr(args, 'dry_run', False))
        save(directory, 'ingestion.json', report)
        summary.update(sqlite='dry_run' if getattr(args, 'dry_run', False) else 'committed',
                       created=report['created'], updated=report['updated'], issues=len(report['issues']))
    if args.action == 'run' and args.base:
        summary['feishu'] = 'pending'
        summary['feishu'] = sync_feishu(args, db_path, directory, publishable_keys(reviewed, automatic))
    return 1 if summary.get('collection_errors') or summary.get('truncated_sources') else 0


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, required=True, help='已初始化的 SQLite 文件')
    parser.add_argument('--output-dir', type=Path, required=True, help='运行产物的父目录')
    commands = parser.add_subparsers(dest='action', required=True)
    collect_cmd = commands.add_parser('collect', help='采集模型和渠道线索，不写 SQLite')
    collect_cmd.add_argument('--config', type=Path, help='选填。给渠道补充专用采集和发现规则')
    gaps_cmd = commands.add_parser('audit-gaps', help='统计模型表空值并输出待核验队列，不写 SQLite')
    gaps_cmd.add_argument('--field', help='按模型表字段名称选取复查队列')
    gaps_cmd.add_argument('--limit', type=int, default=30, help='队列最多输出多少条记录')
    ingest_cmd = commands.add_parser('ingest', help='将已核验的 JSON 批次写入 SQLite')
    ingest_cmd.add_argument('--batch', type=Path, required=True)
    ingest_cmd.add_argument('--dry-run', action='store_true')
    run_cmd = commands.add_parser('run', help='采集、入库，再按配置预览或写回飞书')
    input_choice = run_cmd.add_mutually_exclusive_group()
    input_choice.add_argument('--config', type=Path, help='选填。给渠道补充专用采集和发现规则')
    input_choice.add_argument('--collection', type=Path, help='重用保存的 collection.json，不重新采集')
    run_cmd.add_argument('--batch', type=Path, help='合并一个已经核验的附加批次')
    run_cmd.add_argument('--base', help='目标飞书 Base 链接或 token')
    run_cmd.add_argument('--publish', action='store_true', help='按本次预览正式写回指定 Base')
    args = parser.parse_args()
    if getattr(args, 'publish', False) and not args.base:
        parser.error('--publish 需要 --base。')
    started = datetime.now(timezone.utc)
    summary = {'action': args.action, 'started_at': started.isoformat()}
    try:
        db_path = args.db.resolve(strict=True)
        directory = args.output_dir.resolve() / started.strftime('%Y%m%dT%H%M%S.%fZ')
        directory.mkdir(parents=True)
    except OSError as error:
        print(error, file=sys.stderr)
        return 1
    try:
        result = run(args, db_path, directory, summary)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, subprocess.SubprocessError) as error:
        if summary.get('feishu') == 'pending':
            summary['feishu'] = 'failed_or_incomplete'
        summary['error'] = str(error)
        result = 1
    summary.update(exit_code=result, finished_at=datetime.now(timezone.utc).isoformat())
    save(directory, 'summary.json', summary)
    print(json.dumps({'run_dir': str(directory), **summary}, ensure_ascii=False, indent=2))
    return result


if __name__ == '__main__':
    raise SystemExit(main())
