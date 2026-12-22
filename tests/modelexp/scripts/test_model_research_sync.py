import argparse
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'scripts'))
import model_research_sync as sync
from feishu_base import FeishuBase


class MemoryBase:
    token = 'ExampleBase'

    def __init__(self):
        self.ids = {table: f'tbl{index}' for index, table in enumerate(sync.TABLES, 1)}
        self.revisions = {table: 1 for table in sync.TABLES}
        self.rows = {
            'publishers': {'recPub': {'record_id': 'recPub', '名称': 'Publisher'}},
            'channels': {'recChan': {'record_id': 'recChan', '名称': 'Channel'}},
            'models': {'recBase': {'record_id': 'recBase', '名称': 'Base',
                                  '发布方': [{'id': 'recPub'}], '渠道': [{'id': 'recChan'}]}},
        }
        self.lose_create_response = False

    def tables(self):
        return [{'id': self.ids[table], 'name': name, 'rev': self.revisions[table],
                 'records_count': len(self.rows[table])} for table, name in sync.TABLES.items()]

    def table_for(self, table_id):
        return next(table for table, identifier in self.ids.items() if identifier == table_id)

    def fields(self, table_id):
        table = self.table_for(table_id)
        fields = []
        for column, name in sync.FIELDS[table].items():
            spec = {'id': column, 'name': name, 'type': 'text'}
            if column in sync.LINKS:
                spec.update(type='link', link_table=self.ids[sync.LINKS[column]])
            if column in sync.SINGLE | sync.MULTI:
                names = ['2.5', '4', '8', '16'] if column == 'weight_bits' else ['MIT']
                spec.update(type='select', multiple=column in sync.MULTI, options=[{'name': name} for name in names])
            if column in sync.DATES:
                spec.update(type='datetime')
            if column in sync.COUNTS:
                spec.update(type='number')
            fields.append(spec)
        return fields

    def records(self, table_id, revision, fields):
        return deepcopy(tuple(self.rows[self.table_for(table_id)].values()))

    def create(self, table_id, records):
        table = self.table_for(table_id)
        for record in records:
            identifier = f'rec{table}{len(self.rows[table])}'
            self.rows[table][identifier] = {'record_id': identifier}
            self.update(table_id, {identifier: record})
        if self.lose_create_response:
            raise ValueError('simulated network timeout after create')

    def update(self, table_id, records):
        table = self.table_for(table_id)
        for identifier, fields in records.items():
            converted = {}
            for column, value in fields.items():
                if column in sync.DATES and isinstance(value, str) and value.endswith(' 00:00'):
                    value = value[:-6] + 'T00:00:00+08:00'
                converted[sync.FIELDS[table][column]] = value
            self.rows[table][identifier].update(converted)
        self.revisions[table] += 1


class ModelResearchSyncTests(unittest.TestCase):
    def test_lark_fields_expand_a_truncated_option_list_without_changing_order(self):
        table_id = 'tblTest'
        field_id = 'fldPrecision'
        options = [{'name': str(i), 'hue': 'Gray', 'lightness': 'Lighter'} for i in range(203)]
        field = {'id': field_id, 'name': '精度', 'type': 'select', 'multiple': True}
        preview = field | {'options': options[:50], 'truncated': True,
                           'truncated_options_count': 153, 'remaining_options_count': 153}
        with patch('feishu_base.lark_executable', return_value='lark-cli'):
            base = FeishuBase('ExampleBase', Path('.'))
        with patch.object(base, '_run', side_effect=[
            {'fields': [preview]},
            {'field_id': field_id, 'total': 203, 'options': options[:200]},
            {'field_id': field_id, 'total': 203, 'options': options[200:]},
        ]) as cli:
            self.assertEqual(base.fields(table_id), [field | {'options': options}])
            self.assertEqual(cli.call_args.args[-4:], ('--offset', '200', '--limit', '200'))

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'research.db'
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript((sync.ROOT / 'sql/schema.sql').read_text(encoding='utf-8'))
        self.remote = MemoryBase()

    def command(self, action, **options):
        return sync.run(argparse.Namespace(action=action, **options), self.remote, self.path)

    def edit(self, statement):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(statement)

    def test_import_dry_run_and_repeated_import(self):
        expected = {'added': 1, 'different': 0}
        self.assertEqual(self.command('import', dry_run=True)['counts']['models'], expected)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM models').fetchone(), (0,))
        self.assertEqual(self.command('import', dry_run=False)['counts']['models'], expected)
        self.assertEqual(self.command('import', dry_run=False)['counts']['models']['added'], 0)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM model_channels').fetchone(), (1,))

    def test_both_edited_field_is_skipped_and_uncontested_edit_is_pushed(self):
        self.command('import', dry_run=False)
        self.edit("UPDATE models SET description='local', scale='9B'")
        self.remote.update('tbl3', {'recBase': {'description': 'remote'}})
        preview = self.command('preview')
        self.assertEqual(preview['conflicts'][0]['field'], 'description')
        self.assertEqual(preview['update'][0]['values'], {'scale': '9B'})
        self.command('push', plan=preview['plan'])
        self.assertEqual(self.remote.rows['models']['recBase']['简介'], 'remote')
        self.assertEqual(self.remote.rows['models']['recBase']['规模'], '9B')

    def test_multiple_widths_round_trip_with_numeric_database_and_baseline(self):
        self.edit('ALTER TABLE models DROP COLUMN weight_bits; '
                  'ALTER TABLE models ADD COLUMN weight_bits INTEGER; '
                  "INSERT INTO models(name,weight_bits) VALUES ('Legacy',4)")
        self.remote.update('tbl3', {'recBase': {'weight_bits': ['4']}})
        self.command('import', dry_run=True)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT weight_bits,typeof(weight_bits) FROM models WHERE name='Legacy'").fetchone(),
                             (4, 'integer'))
        self.command('import', dry_run=False)
        with closing(sqlite3.connect(self.path)) as db:
            widths = db.execute('SELECT weight_bits, typeof(weight_bits) FROM models ORDER BY name').fetchall()
            self.assertEqual(widths, [('[4]', 'text'), ('[4]', 'text')])
        self.edit("""UPDATE feishu_sync_state SET baseline = '{"weight_bits":4}'
                     WHERE local_table = 'models'; UPDATE models SET weight_bits = '[2.5,4,8]' WHERE name = 'Base';
                     DELETE FROM models WHERE name = 'Legacy';""")
        preview = self.command('preview')
        self.assertEqual(preview['update'][0]['values'], {'weight_bits': [2.5, 4, 8]})
        self.command('push', plan=preview['plan'])
        self.assertEqual(self.remote.rows['models']['recBase']['位宽'], ['2.5', '4', '8'])
        self.assertEqual(self.command('preview')['update'], [])

    def test_nominal_width_requires_one_verified_value(self):
        self.assertEqual(sync.nominal_weight_bits(['BF16', 'FP16']), 16)
        self.assertEqual(sync.nominal_weight_bits(['Q4_K_M', 'NF4']), 4)
        self.assertIsNone(sync.nominal_weight_bits(['Q4_K_M', 'Q8_0']))
        self.assertIsNone(sync.nominal_weight_bits(['Q4_K_M', 'TF32']))
        self.assertIsNone(sync.nominal_weight_bits(['Q4_K_M'], '精度｜旧制品包含未收录规格。'))

    def test_new_preview_must_be_reviewed_after_remote_edit(self):
        self.command('import', dry_run=False)
        self.edit("UPDATE models SET scale='9B'")
        preview = self.command('preview')
        self.remote.update('tbl3', {'recBase': {'scale': '8B'}})
        with self.assertRaisesRegex(ValueError, '重新预览'):
            self.command('push', plan=preview['plan'])
        self.assertEqual(self.remote.rows['models']['recBase']['规模'], '8B')

    def test_lost_create_response_does_not_duplicate_and_can_complete_links(self):
        self.command('import', dry_run=False)
        self.edit("INSERT INTO models (id,name,publisher_id) VALUES (2,'Variant',1);"
                  "INSERT INTO model_parents VALUES (2,1);")
        preview = self.command('preview')
        self.remote.lose_create_response = True
        with self.assertRaisesRegex(ValueError, 'simulated network timeout'):
            self.command('push', plan=preview['plan'])
        refreshed = self.command('preview')
        self.assertEqual(refreshed['create'], [])
        self.assertEqual(len(refreshed['update']), 1)
        self.command('push', plan=refreshed['plan'])
        self.assertEqual(len(self.remote.rows['models']), 2)
        written = self.remote.rows['models']['recmodels1']
        self.assertEqual(written['发布方'], [{'id': 'recPub'}])
        self.assertEqual(written['主模型'], [{'id': 'recBase'}])

    def test_new_models_can_link_to_other_new_records_in_the_same_push(self):
        self.edit("INSERT INTO channels (id,name) VALUES (2,'New Channel');"
                  "INSERT INTO models (id,name) VALUES (4,'New Base'),(5,'New Variant');"
                  "INSERT INTO model_channels VALUES (5,2); INSERT INTO model_parents VALUES (5,4);")
        preview = self.command('preview')
        self.assertEqual(self.command('push', plan=preview['plan'])['created'], 3)
        remote = sync.remote_snapshot(self.remote).records
        record = remote['models']['[null,"new variant"]']
        self.assertEqual(record.values['parents'], ['[null,"new base"]'])
        self.assertEqual(record.values['channels'], ['["New Channel"]'])

    def test_release_date_and_metrics_round_trip_and_preserve_zero(self):
        self.remote.update('tbl3', {'recBase': {
            'published_at': '2025-04-28T00:00:00+08:00', 'downloads': 0.0, 'likes': 148.0,
        }})
        self.command('import', dry_run=False)
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT published_at, downloads, likes FROM models WHERE name = 'Base'").fetchone()
            self.assertEqual(row, ('2025-04-28', 0, 148))
        self.edit("UPDATE models SET published_at = '2025-05-01', downloads = 1234, likes = 0 WHERE name = 'Base';"
                  "INSERT INTO models (name, published_at, downloads, likes) "
                  "VALUES ('Fresh', '2026-12-13', 0, 0);")
        preview = self.command('preview')
        self.assertEqual(preview['update'][0]['values'], {'published_at': '2025-05-01', 'downloads': 1234, 'likes': 0})
        self.command('push', plan=preview['plan'])
        self.assertEqual(self.remote.rows['models']['recBase']['发布时间'], '2025-05-01T00:00:00+08:00')
        self.assertEqual(self.remote.rows['models']['recBase']['下载量'], 1234)
        self.assertEqual(self.remote.rows['models']['recBase']['收藏数'], 0)
        self.assertEqual(self.remote.rows['models']['recmodels1']['下载量'], 0)
        self.assertEqual(self.remote.rows['models']['recmodels1']['收藏数'], 0)
        self.assertEqual(self.command('preview')['update'], [])

    def test_untracked_remote_zero_causes_conflict_instead_of_overwrite(self):
        self.remote.update('tbl3', {'recBase': {'downloads': 0}})
        self.edit("INSERT INTO publishers (name) VALUES ('Publisher');"
                  "INSERT INTO models (name, publisher_id, downloads) VALUES ('Base', 1, 5)")
        preview = self.command('preview')
        self.assertEqual(preview['update'], [])
        self.assertEqual(preview['conflicts'][0]['field'], 'downloads')
        self.assertEqual(preview['conflicts'][0]['feishu'], 0)
        self.assertEqual(preview['conflicts'][0]['local'], 5)

    def test_legacy_database_without_metrics_columns_can_preview_and_migrate(self):
        self.edit('ALTER TABLE models DROP COLUMN published_at; '
                  'ALTER TABLE models DROP COLUMN downloads; '
                  'ALTER TABLE models DROP COLUMN likes;')
        self.remote.update('tbl3', {'recBase': {'published_at': '2025-04-28T00:00:00+08:00', 'downloads': 10, 'likes': 2}})
        self.assertEqual(self.command('preview')['update'], [])
        self.command('import', dry_run=False)
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT published_at, downloads, likes FROM models WHERE name = 'Base'").fetchone()
            self.assertEqual(row, ('2025-04-28', 10, 2))

    def test_date_and_count_validators_reject_invalid_values(self):
        self.assertEqual(sync.date_value('published_at', '2025-04-28T05:03:58.000Z'), '2025-04-28')
        self.assertEqual(sync.count_value('downloads', 0), 0)
        self.assertEqual(sync.count_value('likes', 12.0), 12)
        for bad_date in ('2025-02-30', '2025-04', 20250428):
            with self.assertRaises(ValueError):
                sync.date_value('published_at', bad_date)
        for bad_count in (-1, True, 1.5, '10'):
            with self.assertRaises(ValueError):
                sync.count_value('downloads', bad_count)


if __name__ == '__main__':
    unittest.main()
