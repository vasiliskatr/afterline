import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'store.py'
spec = importlib.util.spec_from_file_location('essence_store', SCRIPT)
store = importlib.util.module_from_spec(spec)
spec.loader.exec_module(store)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def call(self, action, data=None):
        return store.run(self.root, action, data or {})

    def interaction(self, eid='e1', source='independently_typed', text='Run performance checks', **extra):
        return self.call('append', dict(type='interaction', id=eid, session='s1', project='/repo',
            source=source, eligible=source in store.SOURCES, text=text, **extra))

    def learn(self, eid='e1', pid=None, relation='support', explicit=False, **extra):
        return self.call('learn', {'evidence_id': eid, 'observations': [dict(evidence_id=eid,
            pattern_id=pid, relation=relation, explicit=explicit, scope='project',
            trigger='after feature implementation', preference='Run local performance checks',
            tags=['performance'], **extra)]})

    def test_candidate_promoted_only_by_separate_evidence_and_conflict_removes_active(self):
        self.interaction()
        first = self.learn()['profile']['patterns'][0]
        self.assertEqual(first['status'], 'candidate')
        self.assertTrue(self.learn()['duplicate'])
        self.interaction('e2', text='Measure latency locally too')
        second = self.learn('e2', first['id'])['profile']['patterns'][0]
        self.assertEqual(second['support_count'], 2)
        self.assertEqual(second['status'], 'active')
        self.interaction('e3', text='For this prototype skip local performance checks')
        third = self.learn('e3', first['id'], relation='contradict')['profile']['patterns'][0]
        self.assertEqual(third['status'], 'mixed')
        self.assertEqual(third['contradictions'], ['e3'])

    def test_explicit_preference_and_forgotten_projection_survive_restart(self):
        self.interaction(text='Always discuss architecture before coding')
        p = self.learn(explicit=True)['profile']['patterns'][0]
        self.assertEqual(p['status'], 'active')
        self.call('forget', {'pattern_id': p['id']})
        self.assertEqual(self.call('load')['profile']['patterns'], [])
        self.assertIn(p['id'], self.call('load')['profile']['forgotten_pattern_ids'])

    def test_assisted_messages_cannot_be_learned_or_laundered(self):
        for i, source in enumerate(['excluded', 'plugin', 'unknown']):
            self.interaction(f'e{i}', source, text=f'Assisted {i}', message_uuid=f'm{i}', assisted=True)
            with self.assertRaises(ValueError):
                self.learn(f'e{i}')
            result = self.interaction(f'import{i}', 'user_attested_independent', text=f'Assisted {i}', message_uuid=f'm{i}')
            self.assertIn('rejected', result)
        self.assertEqual(self.call('load')['profile']['patterns'], [])

    def test_ambiguous_keyboard_burst_requires_explicit_attestation(self):
        self.interaction('burst', 'excluded', text='Typed quickly', exclusion='paste_or_unattributed_key_burst')
        with self.assertRaises(ValueError):
            self.learn('burst')
        result = self.interaction('reviewed', 'user_attested_independent', text='Typed quickly')
        self.assertEqual(result['pending_count'], 1)
        self.assertEqual(result['pending'][0]['source'], 'user_attested_independent')

    def test_history_import_is_idempotent_and_cannot_double_count_live_evidence(self):
        self.interaction(message_uuid='m1')
        self.assertTrue(self.interaction('history-m1', 'user_attested_independent', message_uuid='m1')['duplicate'])
        self.assertEqual(self.call('load')['profile']['stats']['eligible_interactions'], 1)

    def test_bad_model_ids_and_wrong_project_cannot_write_preferences(self):
        self.interaction()
        result = self.call('learn', {'evidence_id': 'e1', 'observations': [{'evidence_id': 'made-up'}]})
        self.assertEqual(result['profile']['patterns'], [])
        self.interaction('e2')
        p = self.learn('e2')['profile']['patterns'][0]
        self.call('append', dict(type='interaction', id='other', session='s2', project='/other',
            source='independently_typed', eligible=True, text='different context'))
        result = self.learn('other', p['id'])
        self.assertEqual(result['profile']['patterns'][0]['support_count'], 1)

    def test_profile_rebuild_after_atomic_replace_failure(self):
        self.interaction()
        with patch.object(store.os, 'replace', side_effect=OSError('simulated crash')):
            with self.assertRaises(OSError):
                self.learn(explicit=True)
        self.assertEqual(self.call('load')['profile']['patterns'][0]['status'], 'active')
        self.assertEqual(len(list(self.root.iterdir())), 2)

    def test_torn_log_fails_without_erasing_data(self):
        self.interaction()
        path = self.root / 'evidence.jsonl'
        with path.open('a') as stream:
            stream.write('{"partial":')
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            self.call('load')
        self.assertEqual(path.read_bytes(), before)

    def test_wipe_erases_evidence_and_preferences_but_keeps_settings(self):
        self.interaction(text='Always discuss architecture before coding')
        self.learn(explicit=True)
        self.call('settings', {'paused': True})
        result = self.call('wipe')
        self.assertTrue(result['wiped'])
        self.assertEqual(result['profile']['patterns'], [])
        self.assertEqual(result['profile']['stats']['eligible_interactions'], 0)
        self.assertTrue(result['profile']['settings']['paused'])
        log = (self.root / 'evidence.jsonl').read_text().splitlines()
        self.assertEqual([json.loads(line)['type'] for line in log], ['settings'])
        self.call('settings', {'paused': False})
        self.call('wipe')
        self.assertEqual((self.root / 'evidence.jsonl').read_bytes(), b'')

    def test_pause_rejects_memory_writes_under_the_store_lock(self):
        self.interaction()
        self.call('settings', {'paused': True})
        self.assertTrue(self.interaction('later')['paused'])
        self.assertTrue(self.learn()['paused'])
        self.assertTrue(self.call('consolidate', {'groups': []})['paused'])
        self.assertEqual(self.call('load')['pending_count'], 1)

    def test_parallel_sessions_keep_every_record_and_private_permissions(self):
        processes = []
        for i in range(12):
            p = subprocess.Popen(['python3', str(SCRIPT), 'append', '--directory', str(self.root)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            p.stdin.write(json.dumps(dict(type='interaction', id=f'e{i}', session=f's{i}', project='/repo',
                source='independently_typed', eligible=True, text=f'Check {i}')))
            p.stdin.close(); p.stdin = None
            processes.append(p)
        for p in processes:
            out, err = p.communicate(timeout=15)
            self.assertEqual(p.returncode, 0, err)
        result = self.call('load')
        self.assertEqual(result['profile']['stats']['eligible_interactions'], 12)
        for name in ['evidence.jsonl', 'profile.json']:
            self.assertEqual((self.root / name).stat().st_mode & 0o777, 0o600)

    def age(self, days):
        """Move every record in the log `days` into the past."""
        path = self.root / 'evidence.jsonl'
        events = [json.loads(line) for line in path.read_text().splitlines()]
        for event in events:
            event['at'] = (store.parse_time(event['at']) - store.timedelta(days=days)).isoformat()
        path.write_text(''.join(json.dumps(e) + '\n' for e in events))

    def pattern(self, pid):
        return next(p for p in self.call('load')['profile']['patterns'] if p['id'] == pid)

    def test_store_holds_only_pause_and_checks_the_retention_it_is_given(self):
        self.assertTrue(self.call('settings', {'paused': True})['profile']['settings']['paused'])
        # The other settings are /config values now; the store refuses them.
        for bad in ({'suggestion_count': 5}, {'guide': False}, {'paused': 'yes'}, {'unknown': 1}):
            with self.assertRaises(ValueError):
                self.call('settings', bad)
        for bad in (6, 3651, True, '90'):
            with self.assertRaises(ValueError):
                self.call('compact', {'retention_days': bad})
        self.assertIn('compacted', self.call('compact', {'retention_days': 7}))

    def test_newer_evidence_resolves_a_mixed_preference(self):
        self.interaction()
        pid = self.learn()['profile']['patterns'][0]['id']
        self.interaction('e2', text='Skip the checks')
        self.learn('e2', pid, relation='contradict')
        self.assertEqual(self.pattern(pid)['status'], 'mixed')
        self.interaction('e3', text='Skip them again')
        self.learn('e3', pid, relation='contradict')
        self.assertEqual(self.pattern(pid)['status'], 'retired')
        for eid in ('e4', 'e5'):
            self.interaction(eid, text=f'Run the checks {eid}')
            self.learn(eid, pid)
        self.assertEqual(self.pattern(pid)['status'], 'active')

    def test_old_preferences_stay_active_and_settings_moved_to_config_are_ignored(self):
        self.interaction(text='Always run performance checks')
        pid = self.learn(explicit=True)['profile']['patterns'][0]['id']
        with (self.root / 'evidence.jsonl').open('a') as log:
            log.write(json.dumps({'type': 'settings', 'at': store.stamp(),
                                  'values': {'stale_days': 60, 'suggestion_count': 4}}) + '\n')
        self.age(365)
        before = self.pattern(pid)
        self.assertEqual(before['status'], 'active')
        result = self.call('compact')['profile']
        self.assertEqual(result['patterns'], [before])
        self.assertNotIn('stale_days', result['settings'])
        self.assertEqual(result['settings'], {'paused': False})

    def two_candidates(self, sessions=('s1', 's1')):
        ids = []
        for i, session in enumerate(sessions):
            self.call('append', dict(type='interaction', id=f'c{i}', session=session, project='/repo',
                source='independently_typed', eligible=True, text=f'Check usage before removing path {i}'))
            ids.append(self.call('learn', {'evidence_id': f'c{i}', 'observations': [dict(evidence_id=f'c{i}',
                pattern_id=None, relation='support', explicit=False, scope='project', trigger=f'removing code path {i}',
                preference=f'wants usage evidence {i}', tags=['planning'])]})['profile']['patterns'][-1]['id'])
        return ids

    def group(self, ids, **extra):
        return self.call('consolidate', {'groups': [dict(child_ids=ids, trigger='before removing code',
            preference='wants evidence of real usage first', **extra)]})

    def test_consolidation_needs_two_sittings_and_routes_new_evidence_to_the_group(self):
        ids = self.two_candidates()
        result = self.group(ids)
        self.assertEqual(result['consolidated'], 1)
        parent = next(p for p in result['profile']['patterns'] if p['id'].startswith('g_'))
        self.assertEqual(parent['support_count'], 2)
        self.assertEqual(parent['status'], 'candidate')  # both from one session
        self.assertEqual({self.pattern(i)['status'] for i in ids}, {'merged'})
        self.call('append', dict(type='interaction', id='later', session='s2', project='/repo',
            source='independently_typed', eligible=True, text='Show me who calls it first'))
        self.call('learn', {'evidence_id': 'later', 'observations': [dict(evidence_id='later', pattern_id=ids[0],
            relation='support', explicit=False)]})
        parent = self.pattern(parent['id'])
        self.assertEqual(parent['support_count'], 3)
        self.assertEqual(parent['status'], 'active')
        self.call('forget', {'pattern_id': parent['id']})
        self.assertEqual(self.pattern(ids[0])['support'], ['c0', 'later'])

    def test_consolidation_is_validated_and_forgetting_the_group_undoes_it(self):
        ids = self.two_candidates(('s1', 's2'))
        for bad in ([ids[0]], [ids[0], 'p_made_up']):
            self.assertEqual(self.group(bad)['consolidated'], 0)
        self.assertEqual(self.call('consolidate', {'groups': [dict(child_ids=ids, trigger='', preference='x')]})['consolidated'], 0)
        parent = next(p for p in self.group(ids)['profile']['patterns'] if p['id'].startswith('g_'))
        self.assertEqual(parent['status'], 'active')  # two sessions
        self.assertEqual(self.group(ids)['consolidated'], 0)  # already grouped
        self.call('forget', {'pattern_id': parent['id']})
        self.assertEqual({self.pattern(i)['status'] for i in ids}, {'candidate'})
        self.assertEqual(self.group(ids)['consolidated'], 0)  # the same group stays forgotten

    def test_groups_keep_original_evidence_dates_without_expiring(self):
        ids = self.two_candidates(('s1', 's2'))
        self.age(61)
        parent = next(p for p in self.group(ids)['profile']['patterns'] if p['id'].startswith('g_'))
        self.assertEqual(parent['status'], 'active')
        self.assertLess(parent['last_seen'], parent['consolidated_at'])

    def test_an_explicit_child_does_not_activate_a_group_from_one_session(self):
        self.interaction()
        self.interaction('e2', text='Always look at call sites before removal')
        first = self.learn()['profile']['patterns'][0]['id']
        obs = dict(evidence_id='e2', pattern_id=None, relation='support', explicit=True, scope='project',
            trigger='before removing a path', preference='inspect callers first')
        second = self.call('learn', {'evidence_id': 'e2', 'observations': [obs]})['profile']['patterns'][-1]['id']
        parent = next(p for p in self.group([first, second])['profile']['patterns'] if p['id'].startswith('g_'))
        self.assertEqual(parent['status'], 'candidate')

    def test_empty_review_clears_only_its_scope_and_snapshot(self):
        self.two_candidates()
        through = self.call('load')['profile']['updated_at']
        self.interaction('new')
        self.learn('new')
        self.call('append', dict(type='interaction', id='other', session='s2', project='/other',
            source='independently_typed', eligible=True, text='Always verify local metrics'))
        self.learn('other', explicit=True)
        result = self.call('consolidate', {'groups': [], 'project': '/repo', 'through': through})
        self.assertEqual(result['consolidated'], 0)
        expected = {'global': 0, 'projects': {'/repo': 1, '/other': 1}}
        self.assertEqual(result['profile']['stats']['unreviewed_patterns'], expected)
        self.assertEqual(self.call('compact')['profile']['stats']['unreviewed_patterns'], expected)

    def test_compaction_keeps_the_profile_and_strips_or_drops_what_it_no_longer_needs(self):
        self.interaction(text='Always run performance checks')
        pid = self.learn(explicit=True)['profile']['patterns'][0]['id']
        self.interaction('noise', 'excluded', text='unattributed input', message_uuid='m9')
        self.call('append', dict(type='suggestions', id='sg', session='s1', project='/repo', suggestions=[]))
        self.age(100)
        self.interaction('fresh', text='Not learned yet')
        self.call('settings', {'paused': True})
        before = self.pattern(pid)
        result = self.call('compact')
        self.assertEqual(result['compacted']['dropped'], 2)  # the old excluded reply and the old suggestions
        self.assertEqual(self.pattern(pid), before)
        self.assertEqual(result['pending_count'], 1)
        log = [json.loads(l) for l in (self.root / 'evidence.jsonl').read_text().splitlines()]
        by_id = {e.get('id'): e for e in log}
        self.assertNotIn('text', by_id['e1'])
        self.assertEqual(by_id['fresh']['text'], 'Not learned yet')
        self.assertNotIn('noise', by_id)
        self.assertEqual([e['type'] for e in log].count('settings'), 1)
        self.assertTrue(self.call('load')['profile']['settings']['paused'])
        self.assertNotIn('compacted', self.call('compact', {'auto': True}))  # once a day at most

    def test_old_assisted_reply_keeps_its_import_exclusion_without_text(self):
        self.interaction('assisted', 'excluded', text='Run the checks', message_uuid='m1', assisted=True)
        self.age(100)
        self.call('compact')
        event = json.loads((self.root / 'evidence.jsonl').read_text().splitlines()[0])
        self.assertNotIn('text', event)
        self.assertIn('rejected', self.interaction('import', 'user_attested_independent', text='Run the checks'))

    def test_a_compaction_interrupted_after_staging_is_completed_on_next_load(self):
        self.interaction()
        self.learn(explicit=True)
        staged, _ = store.staging(self.root)
        real, calls = store.write_lines, []

        def crash_on_rewrite(stream, events):
            calls.append(1)
            if len(calls) == 2:  # the staged copy is written; the in-place rewrite crashes
                stream.write('{"torn":')
                raise OSError('crash mid-rewrite')
            real(stream, events)
        with patch.object(store, 'write_lines', side_effect=crash_on_rewrite):
            with self.assertRaises(OSError):
                self.call('compact')
        self.assertTrue(staged.exists())
        self.assertEqual(self.call('load')['profile']['patterns'][0]['status'], 'active')
        self.assertFalse(staged.exists())

    def test_store_refuses_cloud_synced_folders(self):
        synced = self.root / 'Library' / 'CloudStorage' / 'Dropbox'
        with self.assertRaises(ValueError):
            store.run(synced, 'load', {})
        with patch.dict(store.os.environ, {'AFTERLINE_ALLOW_SYNCED': '1'}):
            self.assertEqual(store.run(synced, 'load', {})['profile']['patterns'], [])

    def test_pre_rename_store_moves_to_the_new_default_once(self):
        old = self.root / '.claude' / 'user-essence'
        old.mkdir(parents=True)
        with patch.dict(store.os.environ, {'HOME': str(self.root)}):
            self.assertIsNone(store.run(old, 'append', dict(type='interaction', id='e1', session='s1',
                project='/repo', source='independently_typed', eligible=True, text='Run checks')).get('error'))
            store.migrate_default_dir()
            new = self.root / '.claude' / 'afterline'
            self.assertFalse(old.exists())
            result = store.run(new, 'load', {})
            self.assertEqual(result['profile']['stats']['eligible_interactions'], 1)
            self.assertFalse((new / 'user_essence.json').exists())
            self.assertTrue((new / 'profile.json').exists())
            # A later legacy folder never overwrites the store already in place.
            old.mkdir()
            store.migrate_default_dir()
            self.assertTrue(old.exists())

    def test_store_has_no_network_code_and_reports_private_local_files(self):
        import ast
        tree = ast.parse(SCRIPT.read_text())
        imported = {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertFalse(imported & {'socket', 'http', 'urllib', 'requests', 'ssl', 'ftplib', 'smtplib', 'asyncio', 'subprocess'})
        files = self.interaction()['files']
        self.assertEqual({f['mode'] for f in files}, {'0o600'})
        self.assertTrue(all(f['path'].startswith(str(self.root)) for f in files))


if __name__ == '__main__':
    unittest.main()
