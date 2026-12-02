#!/usr/bin/python3
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('orca_bridge', SOURCE / 'orca_bridge.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
spec = importlib.util.spec_from_file_location('installer', SOURCE / 'install-orca-work.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.project = self.home / 'project'
        self.project.mkdir()
        self.bridge = module.Bridge(self.home)
        self.config = {'container': 'Project_dev', 'hostPath': str(self.project),
                       'workdir': '/workspace/Project', 'user': '0:1000',
                       'home': '/home/dev', 'locale': 'C.UTF-8',
                       'codexHome': '/home/dev/.codex', 'tmuxSocket': '/tmp/tmux-0/default'}
        self.row = {'id': '$2', 'name': 'work12', 'group': '', 'activity': 5}
        self.registry = {'default': 'project', 'commands': {},
                         'containers': {'project': self.config}}
        module.atomic_json(self.bridge.registry_path, self.registry)

    def metadata(self):
        return {'Name': '/New_dev', 'Config': {'User': '0:1000', 'WorkingDir': '/workspace/New/src',
                'Env': ['HOME=/home/dev', 'NPM_CONFIG_PREFIX=/cache/npm', 'PRIVATE_TOKEN=not-to-be-saved']},
                'State': {'Running': True}, 'Mounts': [
                    {'Type': 'bind', 'Source': str(self.project), 'Destination': '/workspace/New'},
                    {'Type': 'bind', 'Source': '/not-the-project', 'Destination': '/home/dev'}]}

    def test_discover_new_container_and_nested_bind(self):
        self.bridge.inspect = Mock(return_value=self.metadata())
        self.bridge.run = Mock(return_value=subprocess.CompletedProcess([], 0, '0\n', ''))
        key, config, running = self.bridge.discover('New_dev', self.registry)
        self.assertEqual(key, 'New_dev')
        self.assertEqual(config['hostPath'], str(self.project / 'src'))
        self.assertEqual(config['workdir'], '/workspace/New/src')
        self.assertEqual(config['commands']['claude'], ['/cache/npm/bin/claude'])
        self.assertNotIn('PRIVATE_TOKEN', json.dumps(config))
        self.assertTrue(running)

    def test_preserve_manual_mapping_and_command(self):
        self.registry['containers']['project']['commands'] = {'claude': ['custom-claude']}
        self.bridge.inspect = Mock(return_value=self.metadata())
        self.bridge.run = Mock(return_value=subprocess.CompletedProcess([], 0, '0\n', ''))
        key, config, _ = self.bridge.discover('Project_dev', self.registry)
        self.assertEqual(key, 'project')
        self.assertEqual(config['hostPath'], str(self.project))
        self.assertEqual(config['commands']['claude'], ['custom-claude'])

    def test_new_container_falls_back_to_project_codex_install(self):
        self.bridge.inspect = Mock(return_value=self.metadata())

        def run(args, **kwargs):
            if 'test' in args:
                return subprocess.CompletedProcess(args, 1, '', '')
            return subprocess.CompletedProcess(args, 0, '0\n', '')

        self.bridge.run = Mock(side_effect=run)
        _, config, _ = self.bridge.discover('New_dev', self.registry)
        self.assertEqual(config['commands']['codex'], ['/cache/npm/bin/codex', '--no-daemon'])

    def test_existing_session_wins_over_group(self):
        rows = [self.row, {'id': '$3', 'name': 'other', 'group': 'work12', 'activity': 100}]
        self.assertEqual(self.bridge.select_session(rows, 'work12')['id'], '$2')

    def test_group_fallback_preserves_old_work_behavior(self):
        rows = [{'id': '$3', 'name': 'a', 'group': 'work12', 'activity': 10},
                {'id': '$4', 'name': 'b', 'group': 'work12', 'activity': 20}]
        self.assertEqual(self.bridge.select_session(rows, 'work12')['id'], '$4')

    def test_creation_race_reuses_winner_without_detaching_clients(self):
        self.bridge.sessions = Mock(side_effect=[[], [self.row]])
        self.bridge.docker = Mock(return_value=subprocess.CompletedProcess([], 1, '', 'duplicate session'))
        self.assertEqual(self.bridge.ensure_session(self.config, 'work12'), self.row)
        arguments = self.bridge.docker.call_args.args
        self.assertIn('-d', arguments)
        self.assertNotIn('attach-session', arguments)
        self.assertIn('LANG=C.UTF-8', arguments[-1])
        self.assertIn('LC_ALL=C.UTF-8', arguments[-1])

    def sync_mocks(self, rows):
        self.bridge.discover = Mock(return_value=('project', self.config, True))
        self.bridge.ready = Mock(return_value=True)
        self.bridge.sessions = Mock(return_value=rows)
        terminals = []
        calls = []

        def orca(*args, **kwargs):
            calls.append(args)
            if args[:2] == ('repo', 'list'):
                return {'repos': []}
            if args[:2] == ('repo', 'add'):
                return {'repo': {'path': self.config['hostPath']}}
            if args[:2] == ('terminal', 'list'):
                return {'terminals': terminals[:]}
            if args[:2] == ('terminal', 'create'):
                terminal = {'handle': 'term_' + str(len(terminals))}
                terminals.append(terminal)
                return {'terminal': terminal}
            raise AssertionError(args)

        self.bridge.orca = Mock(side_effect=orca)
        self.bridge.docker = Mock(side_effect=lambda config, *args, **kw:
            subprocess.CompletedProcess([], 0, '123\n' if 'display-message' in args else 'bash\n', ''))
        return calls, terminals

    def test_project_registered_without_tmux(self):
        calls, terminals = self.sync_mocks([])
        reports = self.bridge.sync(['Project_dev'])
        self.assertEqual(reports[0]['status'], 'registered')
        self.assertTrue(any(call[:2] == ('repo', 'add') for call in calls))
        self.assertEqual(terminals, [])

    def test_sync_idempotent_and_accepts_session_id(self):
        calls, terminals = self.sync_mocks([self.row])
        first = self.bridge.sync(['Project_dev'], session='$2')[0]
        second = self.bridge.sync(['Project_dev'], session='work12')[0]
        self.assertEqual(first['sessionsAdded'], 1)
        self.assertEqual(second['sessionsAdded'], 0)
        self.assertEqual(second['sessionsExisting'], 1)
        self.assertEqual(len(terminals), 1)

    def test_offline_orca_keeps_mapping_and_reports_pending(self):
        self.bridge.discover = Mock(return_value=('project', self.config, True))
        self.bridge.ready = Mock(return_value=False)
        report = self.bridge.sync(['Project_dev'])[0]
        self.assertEqual(report['status'], 'pending')
        self.assertIn('project', self.bridge.registry()['containers'])

    def test_work_syncs_before_attach_and_preserves_utf8(self):
        events = []
        self.bridge.discover = Mock(return_value=('project', self.config, True))
        self.bridge.ensure_session = Mock(side_effect=lambda *args: (events.append('ensure') or self.row))
        self.bridge.sync = Mock(side_effect=lambda *args, **kw: (events.append('sync') or []))
        with patch('sys.stdin.isatty', return_value=True), patch('os.execv') as execute, contextlib.redirect_stdout(io.StringIO()):
            self.bridge.work(['12', 'Project_dev'])
            events.append('attach')
        self.assertEqual(events, ['ensure', 'sync', 'attach'])
        self.bridge.ensure_session.assert_called_once_with(self.config, 'work12')
        self.bridge.sync.assert_called_once_with(['Project_dev'], session='$2')
        args = execute.call_args.args[1]
        self.assertIn('LC_ALL=C.UTF-8', args)
        self.assertIn('-u', args)
        self.assertNotIn('-d', args)
        self.assertEqual(args[-1], '$2')

    def test_work_default_and_orca_failure_do_not_block_attach(self):
        self.bridge.discover = Mock(return_value=('project', self.config, True))
        self.bridge.ensure_session = Mock(return_value=self.row)
        self.bridge.sync = Mock(return_value=[{'status': 'pending', 'message': 'offline'}])
        with patch.dict('os.environ', {}, clear=True), patch('sys.stdin.isatty', return_value=True), patch('os.execv') as execute, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as error:
            self.bridge.work([])
        self.bridge.discover.assert_called_with('Project_dev', self.registry)
        self.bridge.ensure_session.assert_called_with(self.config, 'work')
        execute.assert_called_once()
        self.assertIn('offline', error.getvalue())

    def test_noninteractive_work_prepares_without_attaching(self):
        self.bridge.discover = Mock(return_value=('project', self.config, True))
        self.bridge.ensure_session = Mock(return_value=self.row)
        self.bridge.sync = Mock(return_value=[])
        with patch('sys.stdin.isatty', return_value=False), patch('os.execv') as execute, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.bridge.work(['12', 'Project_dev']), 0)
        execute.assert_not_called()

    def test_install_preserves_other_shell_sections_and_is_idempotent(self):
        shell = self.home / '.bashrc'
        shell.write_text('export KEEP_THIS=yes\n' + installer.START + '\nold work block\n' + installer.END + '\n# keep tail\n')
        changed = installer.install(self.home, SOURCE)
        self.assertTrue(changed)
        self.assertTrue(shell.read_text().startswith('export KEEP_THIS=yes\n'))
        self.assertTrue(shell.read_text().endswith('\n# keep tail\n'))
        self.assertEqual(installer.install(self.home, SOURCE), [])
        self.assertEqual((self.home / '.local/bin/orca-import-tmux').read_bytes(), (SOURCE / 'orca-import-tmux').read_bytes())


if __name__ == '__main__':
    unittest.main()
