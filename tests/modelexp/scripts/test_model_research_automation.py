import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'scripts'))
import model_research_automation as automation
import model_research_sync as sync
import research_ingest
from research_sources import collect, cross_channel


class ChannelDiscoveryTests(unittest.TestCase):
    def test_legacy_discovery_skips_repository_search_and_keeps_release_collection(self):
        requested = []

        def fetch(url):
            requested.append(url)
            if url.endswith('/robots.txt'):
                return b'User-agent: *\nAllow: /\n'
            if url == 'https://github.com':
                return b'<html></html>'
            if url == 'https://api.github.com/repos/Example/Model/releases?per_page=2':
                return b'[{"tag_name":"v1","html_url":"https://github.com/Example/Model/releases/tag/v1"}]'
            self.fail(f'Unexpected request: {url}')

        config = {
            'discovery': {'github_queries': ['topic:model-zoo'], 'limit': 10},
            'sources': [{'type': 'github_releases', 'channel': 'GitHub', 'repo': 'Example/Model', 'limit': 1}],
        }
        report = collect(config, {'GitHub': 'https://github.com'}, get=fetch)

        self.assertIn('https://api.github.com/repos/Example/Model/releases?per_page=2', requested)
        self.assertEqual(report['model_leads'][0]['tag'], 'v1')
        self.assertEqual(report['errors'], [])
        self.assertTrue(report['notices'])

    def test_collect_uses_registered_targets_to_report_coverage(self):
        def fetch(url):
            if url.endswith('/robots.txt'):
                return b'User-agent: *\nAllow: /\n'
            return b'<html></html>'

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            db_path = folder / 'library.db'
            with closing(sqlite3.connect(db_path)) as db, db:
                db.executescript((sync.ROOT / 'sql/schema.sql').read_text(encoding='utf-8'))
                db.executemany('INSERT INTO channels (name, url, channel_types, collection_targets) VALUES (?, ?, ?, ?)', [
                    ('Model Hub', 'https://hub.example.org', '["聚合"]', '["原生模型","模型变体"]'),
                    ('Untagged', 'https://catalog.example.org', None, None),
                ])

            args = argparse.Namespace(action='collect', config=None)
            summary = {}
            with patch.object(automation, 'collect', side_effect=lambda config, channels, **options: collect(config, channels, get=fetch, **options)):
                self.assertEqual(automation.run(args, db_path, folder, summary), 0)
            report = json.loads((folder / 'collection.json').read_text(encoding='utf-8'))

            self.assertEqual(report['channel_target_coverage'], {
                'Benchmark': [], '原生模型': ['Model Hub'], '模型变体': ['Model Hub'],
            })
            self.assertEqual(summary['channels_by_target'], {'Benchmark': 0, '原生模型': 1, '模型变体': 1})
            coverage = {channel['channel']: channel for channel in report['channel_coverage']}
            self.assertEqual(coverage['Model Hub']['channel_types'], ['聚合'])
            self.assertEqual(coverage['Untagged']['collection_targets'], [])
            self.assertEqual(coverage['Untagged']['status'], 'scanned')

    def test_huggingface_collect_extracts_release_date_and_metrics(self):
        requested = []
        today = datetime.now(timezone.utc).date().isoformat()

        def fetch(url):
            requested.append(url)
            if url.startswith('https://huggingface.co/api/models?'):
                return json.dumps([{
                    'id': 'ExampleOrg/Demo-7B',
                    'createdAt': f'{today}T08:30:00.000Z',
                    'lastModified': f'{today}T09:00:00.000Z',
                    'downloadsAllTime': 0,
                    'likes': 12,
                    'sha': 'abc1234',
                    'cardData': {'license': 'apache-2.0'},
                    'tags': ['text-generation'],
                }]).encode('utf-8')
            if url == 'https://huggingface.co/api/models/ExampleOrg/Demo-7B/refs':
                return b'{"tags":[]}'
            self.fail(f'Unexpected request: {url}')

        config = {
            'lookback_days': 7,
            'sources': [{
                'type': 'huggingface', 'channel': 'Hugging Face', 'author': 'ExampleOrg',
                'publisher': {'name': 'ExampleOrg'}, 'accept_native': True, 'limit': 1,
            }],
        }
        report = collect(config, {'Hugging Face': 'https://huggingface.co/models'}, get=fetch)
        self.assertTrue(any('downloadsAllTime' in url and 'likes' in url for url in requested))
        model = report['batch']['models'][0]
        self.assertEqual(model['published_at'], today)
        self.assertEqual(model['downloads'], 0)
        self.assertEqual(model['likes'], 12)


class CrossChannelTests(unittest.TestCase):
    def test_catalogs_are_scanned_and_each_repo_is_checked_on_the_other_hub(self):
        now = datetime.now(timezone.utc)
        bodies = []

        def fetch(url, body=None):
            if url.startswith('https://huggingface.co/api/models?'):
                return json.dumps([{'id': 'ExampleOrg/Demo-7B', 'createdAt': now.isoformat(),
                                    'cardData': {}, 'tags': []}]).encode('utf-8')
            if url == 'https://www.modelscope.cn/api/v1/dolphin/models':
                bodies.append(json.loads(body))
                return json.dumps({'Code': 200, 'Data': {'Model': {'Models': [{
                    'Path': 'OtherOrg', 'Name': 'Tool-1B', 'CreatedTime': int(now.timestamp()),
                    'Downloads': 5, 'Stars': 1, 'Tags': []}, {
                    'Path': 'OtherOrg', 'Name': 'Old-1B', 'CreatedTime': int(now.timestamp())}]}}}).encode('utf-8')
            if url.startswith('https://huggingface.co/api/models/OtherOrg/Tool-1B?'):
                raise HTTPError(url, 401, 'missing', None, None)
            if url.startswith('https://huggingface.co/api/models/OtherOrg/Old-1B?'):
                return b'{"id":"OtherOrg/New-1B"}'
            if url == 'https://www.modelscope.cn/api/v1/models/ExampleOrg/Demo-7B':
                return json.dumps({'Success': True, 'Data': {'Path': 'ExampleOrg', 'Name': 'Demo-7B',
                                                             'Downloads': 99, 'Stars': 3}}).encode('utf-8')
            if url == 'https://www.modelscope.cn/api/v1/organizations/ExampleOrg/detail':
                return json.dumps({'Data': {'organization': {
                    'Name': 'ExampleOrg', 'FullName': 'Example', 'GithubAddress': 'https://example.org'}}}).encode('utf-8')
            if url == 'https://www.modelscope.cn/models/ExampleOrg/Demo-7B':
                return b'<html><title>Demo-7B</title></html>'
            if url == 'https://www.modelscope.cn/api/v1/organizations/OtherOrg/detail':
                raise HTTPError(url, 400, 'not an organization', None, None)
            self.fail(f'Unexpected request: {url}')

        report = collect({}, {'Hugging Face': 'https://huggingface.co', 'ModelScope': 'https://modelscope.cn'}, get=fetch)

        self.assertEqual(report['errors'], [])
        self.assertEqual(sorted(body['SortBy'] for body in bodies), ['Default', 'GmtCreated'])
        methods = {source['method'] for source in report['sources']}
        self.assertTrue({'huggingface_trending', 'huggingface_newest', 'modelscope_trending', 'modelscope_newest'} <= methods)
        leads = {lead['url']: lead for lead in report['model_leads']}
        self.assertFalse(leads['https://www.modelscope.cn/models/OtherOrg/Tool-1B']['variant'])
        self.assertEqual(leads['https://huggingface.co/ExampleOrg/Demo-7B']['other_channels'],
                         ['https://www.modelscope.cn/models/ExampleOrg/Demo-7B'])
        entries = {entry['source_url']: entry for entry in report['cross_channel']}
        match = entries['https://huggingface.co/ExampleOrg/Demo-7B']['matches'][0]
        self.assertEqual((match['channel'], match['downloads'], match['org']['links']),
                         ('ModelScope', 99, ['https://example.org']))
        self.assertEqual(entries['https://www.modelscope.cn/models/OtherOrg/Tool-1B']['matches'], [])
        self.assertEqual(entries['https://www.modelscope.cn/models/OtherOrg/Old-1B']['matches'], [])

    def test_lookup_also_tries_the_publishers_registered_account_on_the_other_hub(self):
        def fetch(url, body=None):
            if url == 'https://www.modelscope.cn/api/v1/models/AlphaLab/Model-1':
                raise HTTPError(url, 404, 'missing', None, None)
            if url == 'https://www.modelscope.cn/api/v1/models/AlphaCN/Model-1':
                return b'{"Success": true, "Data": {"Path": "AlphaCN", "Name": "Model-1"}}'
            if url == 'https://www.modelscope.cn/models/AlphaCN/Model-1':
                return b'<html></html>'
            if url == 'https://www.modelscope.cn/api/v1/organizations/AlphaCN/detail':
                raise HTTPError(url, 400, 'not an organization', None, None)
            self.fail(f'Unexpected request: {url}')

        entries = cross_channel([{'url': 'https://huggingface.co/AlphaLab/Model-1'}],
                                {'huggingface.co': 'Hugging Face', 'modelscope.cn': 'ModelScope'}, fetch,
                                [['https://huggingface.co/AlphaLab', 'https://www.modelscope.cn/organization/AlphaCN']])

        self.assertEqual([match['url'] for match in entries[0]['matches']],
                         ['https://www.modelscope.cn/models/AlphaCN/Model-1'])

    def test_only_matches_backed_by_accounts_or_official_pages_are_merged(self):
        def lead(owner, repo):
            return {'channel': 'Hugging Face', 'url': f'https://huggingface.co/{owner}/{repo}', 'variant': False,
                    'downloads': 10, 'created_at': '2026-12-18T00:00:00+00:00'}

        def entry(owner, repo, ms_owner, org=None):
            return {'source_url': f'https://huggingface.co/{owner}/{repo}', 'channel': 'Hugging Face',
                    'account': f'https://huggingface.co/{owner}', 'errors': [], 'matches': [{
                        'channel': 'ModelScope', 'url': f'https://www.modelscope.cn/models/{ms_owner}/{repo}',
                        'account': f'https://www.modelscope.cn/organization/{ms_owner}',
                        'downloads': 50, 'likes': None, 'org': org}]}

        collection = {'batch': {'models': []}, 'model_leads': [
            lead('ExampleOrg', 'Demo-7B'), lead('ExampleOrg', 'Copy-1B'), lead('ExampleOrg', 'Lonely-1B'),
            lead('ExampleOrg', 'Clash-1B'), lead('Stranger', 'Thing-1B'),
            {'channel': 'ModelScope', 'url': 'https://www.modelscope.cn/models/exampleorg/demo-7b', 'variant': False},
        ], 'cross_channel': [
            entry('ExampleOrg', 'Demo-7B', 'ExampleOrg', {'links': ['https://www.example.org/'], 'mirror': False}),
            entry('ExampleOrg', 'Copy-1B', 'Mirrors', {'links': ['https://example.org'], 'mirror': True}),
            entry('ExampleOrg', 'Lonely-1B', 'ExampleOrg', None),
            entry('ExampleOrg', 'Clash-1B', 'Taken', None),
        ]}
        with closing(sqlite3.connect(':memory:')) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys = ON')
            db.executescript((sync.ROOT / 'sql/schema.sql').read_text(encoding='utf-8'))
            db.executemany('INSERT INTO publishers (name, url, accounts) VALUES (?, ?, ?)', [
                ('Example', 'https://example.org', 'Hugging Face｜https://huggingface.co/ExampleOrg'),
                ('Other', None, 'ModelScope｜https://www.modelscope.cn/organization/Taken'),
            ])
            db.executemany('INSERT INTO channels (name, url) VALUES (?, ?)',
                           [('Hugging Face', 'https://huggingface.co'), ('ModelScope', 'https://modelscope.cn')])
            db.execute("INSERT INTO models (publisher_id, name, url, downloads) VALUES "
                       "(1, 'Demo-7B', 'https://huggingface.co/ExampleOrg/Demo-7B', 10)")
            db.execute('INSERT INTO model_channels VALUES (1, 1)')

            batch, notes = automation.cross_channel_batch(db, collection)
            models = {model['name']: model for model in batch['models']}

            self.assertEqual(sorted(models), ['Clash-1B', 'Copy-1B', 'Demo-7B', 'Lonely-1B'])
            self.assertEqual(models['Demo-7B']['channels'], ['Hugging Face', 'ModelScope'])
            self.assertEqual(models['Demo-7B']['downloads'], 50)
            self.assertIn({'channel': 'ModelScope', 'url': 'https://www.modelscope.cn/organization/ExampleOrg'},
                          models['Demo-7B']['publisher']['accounts'])
            for name in ('Copy-1B', 'Lonely-1B', 'Clash-1B'):
                self.assertEqual(models[name]['channels'], ['Hugging Face'])
            self.assertEqual([len(notes[key]) for key in ('mirrors', 'unverified', 'other_publisher')], [1, 1, 1])

            report = research_ingest.merge_batches(db, {}, batch)
            row = db.execute("SELECT url, downloads FROM models WHERE name = 'Demo-7B'").fetchone()
            self.assertEqual(row['url'].splitlines()[1], 'https://www.modelscope.cn/models/ExampleOrg/Demo-7B')
            self.assertEqual(row['downloads'], 50)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM model_channels WHERE model_id = 1').fetchone()[0], 2)
            accounts = db.execute('SELECT accounts FROM publishers WHERE id = 1').fetchone()['accounts']
            self.assertIn('ModelScope｜https://www.modelscope.cn/organization/ExampleOrg', accounts)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM models').fetchone()[0], 1)
            self.assertEqual(len([issue for issue in report['issues'] if issue.get('fields')]), 3)


if __name__ == '__main__':
    unittest.main()
