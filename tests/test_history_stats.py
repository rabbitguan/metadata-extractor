import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import metadata_store


class HistoryStatsTest(unittest.TestCase):
    def test_stats_are_independent_of_page_and_user(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            metadata_store, 'DB_PATH', Path(folder) / 'history.sqlite3'
        ):
            metadata_store.initialize_metadata_store()
            from backend import app
            client = app.test_client()
            headers = {'X-User-Id': 'alice'}
            with sqlite3.connect(metadata_store.DB_PATH) as db:
                db.executemany(
                    "INSERT INTO conversion_logs(user_id, source, result_json) VALUES ('alice', ?, '{}')",
                    [('url',)] * 600 + [('identifier',)] * 300 + [('upload',)] * 100,
                )
                db.execute("UPDATE conversion_logs SET created_at = datetime('now', '-15 days') WHERE id = 1")
            client.post('/history', headers={'X-User-Id': 'bob'}, json={'source': 'url', 'payload': {}})
            summary = client.get('/history?stats_only=1', headers=headers).get_json()
            self.assertNotIn('records', summary)
            stats = summary['stats']
            self.assertEqual([stats[k] for k in ('total', 'url', 'identifier', 'upload')], [1000, 600, 300, 100])
            self.assertEqual(sum(stats['daily'].values()), 999)
            ids = []
            for offset in range(0, 1000, 50):
                page = client.get(f'/history?limit=50&offset={offset}', headers=headers).get_json()
                self.assertEqual(page['stats'], stats)
                ids.extend(row['id'] for row in page['records'])
            self.assertEqual(ids, list(range(1000, 0, -1)))
            self.assertEqual(client.delete('/history', headers=headers).get_json()['deleted'], 1000)
            self.assertEqual(client.get('/history', headers=headers).get_json()['stats']['total'], 0)
            self.assertEqual(client.get('/history', headers={'X-User-Id': 'bob'}).get_json()['stats']['total'], 1)

            for count in range(1, 52):
                response = client.post('/history', headers=headers, json={'source': 'url', 'payload': {}})
                self.assertEqual(response.status_code, 200)
                if count >= 50:
                    page = client.get('/history?limit=50', headers=headers).get_json()
                    self.assertEqual(len(page['records']), 50)
                    self.assertEqual(page['stats']['total'], count)
                    self.assertEqual(page['stats']['url'], count)
                    dashboard = client.get('/history?stats_only=1', headers=headers).get_json()
                    self.assertEqual(dashboard['stats'], page['stats'])
