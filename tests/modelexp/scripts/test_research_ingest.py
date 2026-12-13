from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'scripts'))
import model_research_sync as sync
import research_ingest as ingest


class RootModelTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = sqlite3.connect(Path(directory.name) / 'research.db')
        self.db.row_factory = sqlite3.Row
        self.db.executescript((sync.ROOT / 'sql/schema.sql').read_text(encoding='utf-8'))
        self.report = {'updated': {'models': 0}, 'links': {'parents': 0}}

    def tearDown(self):
        self.db.close()

    def add_model(self, name, variant=None, limitations=None):
        self.db.execute(
            'INSERT INTO models (name, version, variant_type, limitations) VALUES (?, ?, ?, ?)',
            (name, 'default', variant, limitations))
        return self.db.execute('SELECT id FROM models WHERE name = ?', (name,)).fetchone()['id']

    def test_native_model_links_to_itself(self):
        model_id = self.add_model('Native')
        ingest.mark_self_as_root(self.db, model_id, self.report)
        row = self.db.execute('SELECT variant_type FROM models WHERE id = ?', (model_id,)).fetchone()
        parent = self.db.execute(
            'SELECT parent_model_id FROM model_parents WHERE model_id = ?', (model_id,)).fetchone()
        self.assertEqual(row['variant_type'], '主体')
        self.assertEqual(parent['parent_model_id'], model_id)

    def test_unknown_upstream_and_real_variant_stay_unchanged(self):
        unknown = self.add_model('Unknown', limitations='主模型｜模型卡未标明直接上游。')
        quant = self.add_model('Quant', variant='量化')
        child = self.add_model('Child')
        parent = self.add_model('Parent')
        self.db.execute('INSERT INTO model_parents VALUES (?, ?)', (child, parent))
        for model_id in (unknown, quant, child):
            ingest.mark_self_as_root(self.db, model_id, self.report)
        self.assertIsNone(self.db.execute(
            'SELECT variant_type FROM models WHERE id = ?', (unknown,)).fetchone()['variant_type'])
        self.assertEqual(self.db.execute(
            'SELECT variant_type FROM models WHERE id = ?', (quant,)).fetchone()['variant_type'], '量化')
        self.assertEqual(self.db.execute(
            'SELECT parent_model_id FROM model_parents WHERE model_id = ?', (child,)).fetchone()[0], parent)
        self.assertEqual(self.report['links']['parents'], 0)

    def test_reviewed_widths_can_extend_a_record_without_replacing_its_precisions(self):
        self.db.execute("INSERT INTO models(name,version,precisions,weight_bits) VALUES (?,?,?,?)",
                        ('Quantized', 'default', '["INT4"]', '[4]'))
        self.report['issues'] = []
        ingest.merge_row(self.db, 'models', ('Quantized', 'default'),
                         {'precisions': ['INT4', 'INT8'], 'weight_bits': [4, 8]},
                         'https://example.org/weights', self.report)
        row = self.db.execute("SELECT precisions,weight_bits FROM models WHERE name='Quantized'").fetchone()
        self.assertEqual(tuple(row), ('["INT4"]', '[4,8]'))
        self.assertEqual([issue['field'] for issue in self.report['issues']], ['precisions'])

    def test_partial_automatic_model_is_deferred_and_modalities_repair_keeps_unknown_lineage(self):
        self.add_model('Existing')
        self.db.execute("INSERT INTO channels(name) VALUES ('Catalog')")
        source = 'https://example.org/release'
        reviewed = {'models': [{'name': 'Existing', 'version': 'default', 'channel': 'Catalog',
                                'source_url': source, 'input_modalities': ['文本']}]}
        automatic = {'models': [{'name': 'Draft', 'version': 'default', 'channel': 'Catalog',
                                 'source_url': source, 'publisher': {'name': 'Example Publisher'}}]}
        report = ingest.merge_batches(self.db, reviewed, automatic)
        row = self.db.execute("SELECT input_modalities, variant_type FROM models WHERE name='Existing'").fetchone()
        self.assertEqual(tuple(row), ('["文本"]', None))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM model_parents').fetchone()[0], 0)
        self.assertEqual(report['created']['models'], 0)
        self.assertEqual(report['created']['publishers'], 0)
        self.assertIn('输出', report['issues'][0]['fields'])


if __name__ == '__main__':
    unittest.main()
