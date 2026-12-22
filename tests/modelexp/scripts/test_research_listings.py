from contextlib import closing
from pathlib import Path
import json
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'scripts'))
import model_research_sync as sync
import research_ingest
from research_listings import apply_listings, extract_aa, match_listing, load_index
from research_sources import collect


AA_HTML = '''
<html>
<link rel="canonical" href="https://artificialanalysis.ai/models/demo-7b"/>
<meta property="og:title" content="Demo 7B Models - Intelligence"/>
<a href="/creators/example">Example</a>
<table><tr><th><span>Model weights</span></th><td><a href="https://huggingface.co/ExampleOrg/Demo-7B">weights</a></td></tr></table>
</html>
'''


class ListingCollectTests(unittest.TestCase):
    def test_artificial_analysis_opens_model_pages_instead_of_the_homepage(self):
        requested = []

        def fetch(url):
            requested.append(url)
            if url.endswith('/robots.txt'):
                return b'User-agent: *\nAllow: /\n'
            if url == 'https://artificialanalysis.ai/sitemap.xml':
                return b'''<?xml version="1.0"?><urlset>
                <url><loc>https://artificialanalysis.ai/models/recommend</loc></url>
                <url><loc>https://artificialanalysis.ai/models/demo-7b</loc></url>
                </urlset>'''
            if url == 'https://artificialanalysis.ai/models/demo-7b':
                return AA_HTML.encode('utf-8')
            self.fail(f'Unexpected request: {url}')

        report = collect({}, {'Artificial Analysis': 'https://artificialanalysis.ai'}, get=fetch)

        self.assertEqual(report['errors'], [])
        self.assertNotIn('https://artificialanalysis.ai', requested)
        self.assertEqual(report['sources'][0]['method'], 'artificial_analysis')
        listing = report['channel_listings'][0]
        self.assertEqual(listing['weights_url'], 'https://huggingface.co/ExampleOrg/Demo-7B')
        self.assertTrue(listing['page_matches'])
        self.assertEqual(report['channel_coverage'][0]['listings'], 1)

    def test_opencompass_reads_the_current_board_json(self):
        def fetch(url):
            if url.endswith('/robots.txt'):
                return b'User-agent: *\nAllow: /\n'
            if url.endswith('data-lm-ability_official.json'):
                return json.dumps({'modelBase': {'demo': {
                    'model': 'Demo 7B (max)', 'org': 'Example',
                    'model_link': 'https://huggingface.co/ExampleOrg/Demo-7B'}}}).encode('utf-8')
            if url.endswith('data-lm-ability_benchmark.json'):
                return json.dumps({'modelBase': {}}).encode('utf-8')
            self.fail(f'Unexpected request: {url}')

        report = collect({}, {'OpenCompass': 'https://opencompass.org.cn'}, get=fetch)
        listing = report['channel_listings'][0]
        self.assertEqual(listing['name'], 'Demo 7B (max)')
        self.assertEqual(listing['weights_url'], 'https://huggingface.co/ExampleOrg/Demo-7B')

    def test_lmarena_reads_overall_rows_from_the_filter_endpoint(self):
        requested = []

        def fetch(url):
            requested.append(url)
            if url.endswith('/robots.txt'):
                return b'User-agent: *\nAllow: /\n'
            if 'datasets-server.huggingface.co/filter?' in url and 'config=text&' in url:
                return json.dumps({'rows': [{'row': {
                    'model_name': 'Demo 7B', 'organization': 'ExampleOrg', 'category': 'overall'}}],
                    'num_rows_total': 1}).encode('utf-8')
            if 'datasets-server.huggingface.co/filter?' in url:
                return json.dumps({'rows': [], 'num_rows_total': 0}).encode('utf-8')
            if 'datasets-server.huggingface.co/rows?' in url:
                return json.dumps({'rows': [], 'num_rows_total': 0}).encode('utf-8')
            self.fail(f'Unexpected request: {url}')

        report = collect({}, {'LMArena': 'https://lmarena.ai'}, get=fetch)
        self.assertEqual(report['errors'], [])
        self.assertTrue(any('filter?' in url and 'overall' in url for url in requested))
        self.assertEqual(report['channel_listings'][0]['name'], 'Demo 7B')


class ListingMatchTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.db.executescript((sync.ROOT / 'sql/schema.sql').read_text(encoding='utf-8'))
        self.db.execute("INSERT INTO publishers (name) VALUES ('ExampleOrg')")
        self.db.execute("INSERT INTO channels (name, url) VALUES ('Hugging Face', 'https://huggingface.co')")
        self.db.execute("INSERT INTO channels (name, url) VALUES ('Artificial Analysis', 'https://artificialanalysis.ai')")
        self.db.execute("INSERT INTO channels (name, url) VALUES ('LMArena', 'https://lmarena.ai')")
        self.db.execute(
            "INSERT INTO models (publisher_id, name, url, variant_type) VALUES (1, 'Demo-7B', ?, NULL)",
            ('https://huggingface.co/ExampleOrg/Demo-7B',))
        self.db.execute('INSERT INTO model_channels VALUES (1, 1)')
        self.db.execute(
            "INSERT INTO models (publisher_id, name, url, variant_type) VALUES (1, 'Other-7B', ?, NULL)",
            ('https://huggingface.co/ExampleOrg/Other-7B',))

    def tearDown(self):
        self.db.close()

    def test_aa_matches_by_weights_repo_and_does_not_fall_back_to_another_name(self):
        page = extract_aa(AA_HTML, 'demo-7b')
        page['status'] = 200
        index = load_index(self.db)
        model, reason, url = match_listing(index, page)
        self.assertEqual((model['name'], reason, url),
                         ('Demo-7B', 'weights-unique-root', 'https://artificialanalysis.ai/models/demo-7b'))

        missing = dict(page, slug='other-7b', name='Other 7B',
                       weights_url='https://huggingface.co/ExampleOrg/Missing-7B',
                       url='https://artificialanalysis.ai/models/other-7b',
                       source_url='https://artificialanalysis.ai/models/other-7b')
        model, reason, _url = match_listing(index, missing)
        self.assertIsNone(model)
        self.assertEqual(reason, 'weights-not-in-library')

    def test_leaderboard_match_requires_the_same_normalized_name(self):
        index = load_index(self.db)
        model, reason, url = match_listing(index, {
            'channel': 'LMArena', 'name': 'Demo 7B (max)', 'organization': 'ExampleOrg'})
        self.assertEqual((model['name'], reason, url), ('Demo-7B', 'unique-root', None))
        model, reason, _url = match_listing(index, {
            'channel': 'LMArena', 'name': 'Demo 7B Flash', 'organization': 'ExampleOrg'})
        self.assertIsNone(model)
        self.assertEqual(reason, 'none')

    def test_apply_listings_tags_existing_models_and_does_not_create_closed_ones(self):
        collection = {'channel_listings': [
            extract_aa(AA_HTML, 'demo-7b') | {'status': 200},
            {'channel': 'LMArena', 'name': 'Closed Chat', 'organization': 'OtherLab',
             'source_url': 'https://lmarena.ai'},
        ]}
        batch, notes = apply_listings(self.db, collection, {'models': []})
        self.assertEqual(len(notes['matched']), 1)
        self.assertEqual(notes['unmatched'][0]['source_name'], 'Closed Chat')
        report = research_ingest.merge_batches(self.db, {}, batch)
        channels = [row['name'] for row in self.db.execute(
            '''SELECT channels.name FROM model_channels
               JOIN channels ON channels.id = model_channels.channel_id
               WHERE model_id = 1 ORDER BY channels.name''')]
        url = self.db.execute('SELECT url FROM models WHERE id = 1').fetchone()['url']
        self.assertEqual(channels, ['Artificial Analysis', 'Hugging Face'])
        self.assertIn('https://artificialanalysis.ai/models/demo-7b', url.splitlines())
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM models').fetchone()[0], 2)
        self.assertEqual(report['created']['models'], 0)


if __name__ == '__main__':
    unittest.main()
