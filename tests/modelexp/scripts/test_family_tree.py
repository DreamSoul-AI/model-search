from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest import mock


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'scripts'))
import family_tree


SCHEMA = Path(__file__).resolve().parents[3] / 'sql' / 'schema.sql'


class FamilyTreeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db_path = Path(self.directory.name) / 'research.db'
        self.page_path = Path(self.directory.name) / 'page.html'
        self.page_path.write_text('<p>ok</p>', encoding='utf-8')
        self.db = sqlite3.connect(self.db_path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA.read_text(encoding='utf-8'))
        self.add(1, 'Alpha', None, [], 10)
        self.add(6, 'Omega', None, [], 3)
        self.add(2, 'Beta', '微调', [1], 5)
        self.add(3, 'Gamma', '量化', [1], 1)
        self.add(4, 'DeltaLeaf', '量化', [2], 0)
        self.add(5, 'Epsilon', '合并', [1, 6], 2)
        self.add(7, 'Zeta', None, [], 0)
        self.add(8, 'Eta', '量化', [], 1)
        self.add(9, 'Theta', '微调', [8], 0)
        self.db.commit()
        self.library = family_tree.load_library(self.db)

    def tearDown(self):
        self.db.close()
        self.directory.cleanup()

    def add(self, model_id, name, variant, parents, downloads):
        self.db.execute(
            'INSERT INTO models (id, name, variant_type, downloads) VALUES (?, ?, ?, ?)',
            (model_id, name, variant, downloads),
        )
        self.db.executemany(
            'INSERT INTO model_parents (model_id, parent_model_id) VALUES (?, ?)',
            [(model_id, parent_id) for parent_id in parents],
        )

    def names(self, rows):
        return [row['name'] for row in rows]

    def test_roots_hide_singletons_and_keep_blank_upstream_with_children(self):
        sections = family_tree.root_sections(self.library, '')
        self.assertEqual([section['title'] for section in sections], ['主体', '上游还空着'])
        self.assertEqual(self.names(sections[0]['rows']), ['Alpha', 'Omega'])
        self.assertEqual(sections[0]['rows'][0]['descendant_count'], 4)
        self.assertEqual(self.names(sections[1]['rows']), ['Eta'])

    def test_children_follow_each_hop_and_name_the_other_parent(self):
        groups = {group['variant_type']: group['rows'] for group in family_tree.child_groups(self.library, 1)}
        self.assertEqual(list(groups), ['微调', '合并', '量化'])
        self.assertEqual(self.names(groups['微调']), ['Beta'])
        self.assertEqual(self.names(family_tree.child_groups(self.library, 2)[0]['rows']), ['DeltaLeaf'])
        epsilon = groups['合并'][0]
        self.assertEqual(epsilon['other_parents'], [{'name': 'Omega'}])
        self.assertIsNone(family_tree.child_groups(self.library, 99))

    def test_rows_carry_all_model_fields(self):
        self.db.execute("INSERT INTO channels (id, name) VALUES (1, 'Hugging Face')")
        self.db.execute('INSERT INTO model_channels (model_id, channel_id) VALUES (2, 1)')
        self.db.execute(
            '''UPDATE models SET task_types = '["通用","推理"]', weight_bits = '[4,8]',
               license = 'Apache-2.0', likes = 7, runtimes = 'not json' WHERE id = 2'''
        )
        library = family_tree.load_library(self.db)
        alpha = family_tree.root_sections(library, '')[0]['rows'][0]
        self.assertFalse(alpha['self_parent'])
        self.assertEqual(alpha['parents'], [])
        beta = next(row for group in family_tree.child_groups(library, 1) for row in group['rows'] if row['name'] == 'Beta')
        self.assertEqual(beta['channels'], ['Hugging Face'])
        self.assertEqual(beta['parents'], [{'name': 'Alpha'}])
        self.assertEqual(beta['task_types'], ['通用', '推理'])
        self.assertEqual(beta['weight_bits'], [4, 8])
        self.assertEqual(beta['runtimes'], ['not json'])
        self.assertEqual((beta['license'], beta['likes'], beta['inputs']), ('Apache-2.0', 7, []))

    def test_search_finds_a_root_through_its_descendant_and_a_singleton_by_name(self):
        found = family_tree.root_sections(self.library, 'deltal')
        self.assertEqual(self.names(found[0]['rows']), ['Alpha'])
        zeta = family_tree.root_sections(self.library, 'zeta')
        self.assertEqual(self.names(zeta[0]['rows']), ['Zeta'])

    def test_page_reads_roots_and_children(self):
        host, port = self.start(family_tree.Source(self.db_path, self.page_path))
        page = self.get(host, port, '/')
        self.assertEqual(page.status, 200)
        self.assertIn(b'ok', page.read())
        roots = json.loads(self.get(host, port, '/api/roots').read())
        self.assertEqual(roots['sections'][0]['rows'][0]['name'], 'Alpha')
        children = json.loads(self.get(host, port, '/api/children?id=2').read())
        self.assertEqual(children['groups'][0]['rows'][0]['name'], 'DeltaLeaf')
        missing = self.get(host, port, '/api/children?id=nope')
        self.assertEqual(missing.status, 400)

    def test_running_page_shows_database_changes_after_commit(self):
        host, port = self.start(family_tree.Source(self.db_path, self.page_path))
        self.assertEqual(self.child_names(host, port, 2), ['DeltaLeaf'])
        self.add(10, 'Iota', '量化', [2], 0)
        self.assertEqual(self.child_names(host, port, 2), ['DeltaLeaf'])
        self.db.commit()
        self.assertEqual(self.child_names(host, port, 2), ['DeltaLeaf', 'Iota'])
        self.db.execute("UPDATE models SET name = 'Iota2' WHERE id = 10")
        self.db.commit()
        self.assertEqual(self.child_names(host, port, 2), ['DeltaLeaf', 'Iota2'])

    def test_running_page_serves_edited_html(self):
        host, port = self.start(family_tree.Source(self.db_path, self.page_path))
        self.assertIn(b'ok', self.get(host, port, '/').read())
        self.page_path.write_text('<p>edited page</p>', encoding='utf-8')
        self.assertIn(b'edited page', self.get(host, port, '/').read())

    def test_failed_reload_keeps_last_library(self):
        source = family_tree.Source(self.db_path, self.page_path)
        first = source.library()
        self.add(10, 'Iota', '量化', [2], 0)
        self.db.commit()
        with mock.patch.object(family_tree, 'load_library', side_effect=sqlite3.OperationalError('locked')), \
                mock.patch('sys.stderr'):
            self.assertIs(source.library(), first)
        self.assertIn(10, source.library()['models'])

    def test_first_load_failure_is_raised(self):
        with self.assertRaises(sqlite3.Error):
            family_tree.Source(Path(self.directory.name) / 'missing.db', self.page_path).library()

    def start(self, source):
        server = family_tree.serve(source, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address

    def child_names(self, host, port, model_id):
        groups = json.loads(self.get(host, port, f'/api/children?id={model_id}').read())['groups']
        return [row['name'] for group in groups for row in group['rows']]

    def get(self, host, port, path):
        connection = HTTPConnection(host, port, timeout=5)
        self.addCleanup(connection.close)
        connection.request('GET', path)
        return connection.getresponse()
