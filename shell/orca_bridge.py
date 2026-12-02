#!/usr/bin/python3
"""Host-only work/tmux entry and idempotent Docker-to-Orca registration."""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import sys
import tempfile
import time


class BridgeError(RuntimeError):
    pass


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class Bridge:
    def __init__(self, home=None):
        self.home = Path(home) if home is not None else Path.home()
        self.directory = self.home / '.config/orca-headless'
        self.registry_path = self.directory / 'containers.json'
        self.state_path = self.directory / 'tmux-bridges.json'
        self.cli = self.home / '.local/bin/orca-ide'

    def registry(self):
        if self.registry_path.exists():
            return json.loads(self.registry_path.read_text())
        return {'commands': {'shell': ['/bin/bash', '-l']}, 'containers': {}}

    @contextmanager
    def locked(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        with (self.directory / 'tmux-import.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def run(self, args, check=True, timeout=30):
        result = subprocess.run([str(a) for a in args], text=True,
                                capture_output=True, timeout=timeout)
        if check and result.returncode:
            raise BridgeError(result.stderr.strip() or result.stdout.strip() or
                              'Command failed: ' + str(args[0]))
        return result

    def docker(self, config, *args, check=True):
        return self.run(['/usr/bin/docker', 'exec', '--user', config['user'],
                         '--env', 'HOME=' + config['home'],
                         '--env', 'LANG=' + config.get('locale', 'C.UTF-8'),
                         '--env', 'LC_ALL=' + config.get('locale', 'C.UTF-8'),
                         config['container'], *args], check=check)

    def inspect(self, container):
        result = self.run(['/usr/bin/docker', 'inspect', '--type', 'container',
                           '--', container])
        return json.loads(result.stdout)[0]

    def discover(self, container, registry, project=None, workdir=None):
        """Read Docker metadata; do not copy agent credentials or change containers."""
        entries = registry['containers']
        selector = container if container in entries else next(
            (key for key, value in entries.items() if value['container'] == container), None)
        existing = entries.get(selector, {})
        info = self.inspect(existing.get('container', container))
        name = info['Name'].lstrip('/')
        selector = selector or name
        docker_config = info.get('Config') or {}
        # Only these non-secret fields are used; never print the full Docker environment.
        environment = dict(item.split('=', 1) for item in docker_config.get('Env') or []
                           if '=' in item and item.split('=', 1)[0] in
                           ['HOME', 'CODEX_HOME', 'NPM_CONFIG_PREFIX'])
        user = existing.get('user', docker_config.get('User') or '0')
        running = info.get('State', {}).get('Running', False)
        uid = user.split(':', 1)[0]
        if running:
            uid = self.run(['/usr/bin/docker', 'exec', '--user', user, name,
                            'id', '-u']).stdout.strip()
        home = existing.get('home') or environment.get('HOME')
        if not home and uid == '0':
            home = '/root'
        if not home:
            raise BridgeError('Container HOME is not defined; configure its home in containers.json.')
        target = workdir or existing.get('workdir') or docker_config.get('WorkingDir')
        project_mounts = [m for m in info.get('Mounts', []) if m.get('Type') == 'bind'
                          and m['Destination'].startswith('/workspace/')]
        if (not target or target == '/') and len(project_mounts) == 1:
            target = project_mounts[0]['Destination']
        target = target or '/'
        host_path = project or existing.get('hostPath')
        if not host_path:
            matches = []
            for mount in info.get('Mounts', []):
                if mount.get('Type') != 'bind':
                    continue
                destination = PurePosixPath(mount['Destination'])
                try:
                    relative = PurePosixPath(target).relative_to(destination)
                except ValueError:
                    continue
                matches.append((len(destination.parts), str(Path(mount['Source']) / relative)))
            if matches:
                host_path = max(matches, key=lambda item: item[0])[1]
        config = {**existing, 'container': name, 'workdir': target, 'user': user,
                  'home': home, 'locale': existing.get('locale', 'C.UTF-8')}
        if host_path:
            config['hostPath'] = str(Path(host_path).expanduser().resolve())
        config['codexHome'] = existing.get('codexHome') or environment.get('CODEX_HOME') or home + '/.codex'
        if existing.get('tmuxSocket'):
            config['tmuxSocket'] = existing['tmuxSocket']
        elif uid.isdigit():
            config['tmuxSocket'] = '/tmp/tmux-' + uid + '/default'
        prefix = environment.get('NPM_CONFIG_PREFIX')
        if prefix:
            commands = {agent: [prefix + '/bin/' + agent]
                        for agent in ['claude', 'gemini', 'kimi', 'agy']}
            native_codex = config['codexHome'] + '/packages/standalone/current/bin/codex'
            native_works = running and not self.run(
                ['/usr/bin/docker', 'exec', '--user', user, name, 'test', '-x', native_codex],
                check=False).returncode
            commands['codex'] = [native_codex if native_works else prefix + '/bin/codex',
                                 '--no-daemon']
            config['commands'] = {**commands, **existing.get('commands', {})}
        return selector, config, running

    def sessions(self, config):
        present = self.docker(config, 'test', '-S', config['tmuxSocket'], check=False)
        if present.returncode:
            return []
        result = self.docker(config, 'tmux', '-S', config['tmuxSocket'], 'list-sessions',
                             '-F', '#{session_id}|#{session_name}|#{session_group}|#{session_activity}')
        rows = []
        for line in result.stdout.splitlines():
            ident, name, group, activity = line.split('|', 3)
            if not re.fullmatch(r'\$\d+', ident):
                raise BridgeError('Unexpected tmux session ID.')
            rows.append({'id': ident, 'name': name, 'group': group,
                         'activity': int(activity or 0)})
        return rows

    @staticmethod
    def select_session(rows, name):
        exact = next((row for row in rows if row['id'] == name or row['name'] == name), None)
        if exact:
            return exact
        grouped = [row for row in rows if row['group'] == name]
        return max(grouped, key=lambda row: row['activity']) if grouped else None

    def ensure_session(self, config, name):
        row = self.select_session(self.sessions(config), name)
        if row:
            return row
        # Old tmux servers can have a POSIX global environment even when the
        # attaching Docker client is UTF-8. Set the new shell's locale directly,
        # without changing the environment of other tmux sessions.
        options = {}
        for option in ['default-command', 'default-shell']:
            query = self.docker(config, 'tmux', '-S', config['tmuxSocket'],
                                'show-options', '-g', '-v', option, check=False)
            options[option] = query.stdout.strip() if not query.returncode else ''
        command = (['/bin/sh', '-c', options['default-command']]
                   if options['default-command'] else [options['default-shell'] or '/bin/bash', '-l'])
        command = shlex.join(['env', 'LANG=' + config.get('locale', 'C.UTF-8'),
                              'LC_ALL=' + config.get('locale', 'C.UTF-8')] + command)
        # Detached creation does not disconnect any existing tmux client.
        result = self.docker(config, 'tmux', '-u', '-S', config['tmuxSocket'],
                             'new-session', '-d', '-s', name, '-c', config['workdir'], command, check=False)
        row = self.select_session(self.sessions(config), name)
        if not row:
            raise BridgeError(result.stderr.strip() or 'tmux did not create the requested session.')
        return row

    def orca(self, *args, timeout=60):
        result = self.run([self.cli, '--environment', 'local', *args, '--json'],
                          check=False, timeout=timeout)
        try:
            reply = json.loads(result.stdout)
        except ValueError:
            raise BridgeError(result.stderr.strip() or 'Orca returned no valid JSON.')
        if not reply.get('ok'):
            raise BridgeError(str(reply.get('error', {}).get('message', 'Orca request failed.')))
        return reply['result']

    def ready(self, wait):
        deadline = time.monotonic() + wait
        while True:
            try:
                if self.orca('status', timeout=8).get('runtime', {}).get('state') == 'ready':
                    return True
            except (BridgeError, OSError, subprocess.SubprocessError):
                pass
            if time.monotonic() >= deadline:
                return False
            time.sleep(.25)

    def sync(self, containers=None, session=None, project=None, workdir=None, wait=0):
        reports = []
        with self.locked():
            registry = self.registry()
            selected = containers or list(registry['containers'])
            configs = []
            for container in selected:
                try:
                    selector, config, running = self.discover(container, registry, project, workdir)
                    if not config.get('hostPath') or not Path(config['hostPath']).is_dir():
                        raise BridgeError('Cannot infer a Host project bind mount; specify --project and --workdir.')
                    registry['containers'][selector] = config
                    registry.setdefault('default', selector)
                    configs.append((selector, config, running))
                except (BridgeError, OSError, ValueError, subprocess.SubprocessError) as error:
                    reports.append({'container': container, 'status': 'error', 'message': str(error)})
            atomic_json(self.registry_path, registry)
            if not configs:
                return reports
            if not self.ready(wait):
                reports.extend({'container': config['container'], 'status': 'pending',
                                'message': 'Mapping saved; Host Orca is unavailable. Run orca-sync again when ready.'}
                               for _, config, _ in configs)
                return reports
            projects = {row['path'] for row in self.orca('repo', 'list').get('repos', [])}
            state = json.loads(self.state_path.read_text()) if self.state_path.exists() else {}
            for selector, config, running in configs:
                report = {'container': config['container'], 'status': 'registered',
                          'project': config['hostPath'], 'sessionsAdded': 0, 'sessionsExisting': 0}
                try:
                    # A new container has a visible project even before its first tmux session.
                    if config['hostPath'] not in projects:
                        args = ['repo', 'add', '--path', config['hostPath']]
                        if not (Path(config['hostPath']) / '.git').exists():
                            args += ['--kind', 'folder']
                        self.orca(*args)
                        projects.add(config['hostPath'])
                    if not running:
                        report['message'] = 'Project registered; container is stopped.'
                        reports.append(report)
                        continue
                    rows = self.sessions(config)
                    if session:
                        row = self.select_session(rows, session)
                        if not row:
                            raise BridgeError('Requested tmux session does not exist: ' + session)
                        rows = [row]
                    live = {row['handle'] for row in self.orca('terminal', 'list').get('terminals', [])}
                    if rows:
                        server_pid = self.docker(config, 'tmux', '-S', config['tmuxSocket'],
                                                 'display-message', '-p', '#{pid}').stdout.strip()
                    for row in rows:
                        old_key = server_pid + ':' + row['id']
                        key = selector + ':' + old_key
                        record = state.get(key)
                        if record is None and selector == registry['default']:
                            record = state.pop(old_key, None)
                        if record and record.get('handle') in live:
                            state[key] = record
                            report['sessionsExisting'] += 1
                            continue
                        commands = self.docker(config, 'tmux', '-S', config['tmuxSocket'],
                                               'list-panes', '-s', '-t', row['id'],
                                               '-F', '#{pane_current_command}').stdout.splitlines()
                        label = commands[0] if len(commands) == 1 else str(len(commands)) + ' 窗格'
                        prefix = '' if selector == registry['default'] else selector + ' · '
                        title = prefix + '已有会话 · ' + row['name'] + ' · ' + label
                        launcher = self.home / '.local/bin/orca-agentsys'
                        command = 'exec ' + shlex.join([str(launcher), '--container', selector,
                                                        'tmux', row['id']])
                        terminal = self.orca('terminal', 'create', '--worktree',
                                             'path:' + config['hostPath'], '--title', title,
                                             '--command', command, '--keep-open')['terminal']
                        state[key] = {'handle': terminal['handle'], 'container': selector,
                                      'session': row['name'], 'title': title}
                        atomic_json(self.state_path, state)
                        live.add(terminal['handle'])
                        report['sessionsAdded'] += 1
                    atomic_json(self.state_path, state)
                    reports.append(report)
                except (BridgeError, OSError, ValueError, subprocess.SubprocessError) as error:
                    report.update(status='error', message=str(error))
                    reports.append(report)
        return reports

    def work(self, arguments):
        registry = self.registry()
        name = 'work'
        if arguments and re.fullmatch(r'[0-9]+', arguments[0]):
            name += arguments[0]
            arguments = arguments[1:]
        if len(arguments) > 1:
            raise BridgeError('用法：work [容器] | work <数字> [容器]')
        default = registry.get('containers', {}).get(registry.get('default'), {}).get('container')
        container = arguments[0] if arguments else os.environ.get('WORK_CONTAINER') or default
        if not container:
            raise BridgeError('没有默认容器，请指定：work <数字> <容器名字>')
        _, config, running = self.discover(container, registry)
        if not running:
            raise BridgeError('容器没有运行：' + config['container'])
        row = self.ensure_session(config, name)
        try:
            reports = self.sync([container], session=row['id'])
            problems = [report for report in reports if report['status'] in ['pending', 'error']]
            for report in problems:
                print('work：Orca 同步未完成：' + report['message'], file=sys.stderr, flush=True)
            if not problems:
                print('Orca 已同步：' + config['container'] + ' / ' + row['name'], flush=True)
        except (BridgeError, OSError, ValueError, subprocess.SubprocessError) as error:
            print('work：Orca 同步未完成，仍可进入 tmux：' + str(error), file=sys.stderr, flush=True)
        if not sys.stdin.isatty():
            print('会话已准备；当前没有交互终端，未附着。远端 Orca 可打开该会话。')
            return 0
        args = ['/usr/bin/docker', 'exec', '-it', '--user', config['user'],
                '--env', 'HOME=' + config['home'], '--env', 'LANG=' + config['locale'],
                '--env', 'LC_ALL=' + config['locale'],
                '--env', 'TERM=' + os.environ.get('TERM', 'xterm-256color'), config['container'],
                'env', '-u', 'TMUX', 'tmux', '-u', '-S', config['tmuxSocket'],
                'attach-session', '-E', '-t', row['id']]
        os.execv(args[0], args)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    mode = argv.pop(0) if argv else 'sync'
    bridge = Bridge()
    try:
        if mode == 'work':
            if argv in [['--help'], ['-h']]:
                print('用法：work [容器] | work <数字> [容器]\n有则进入，无则创建；进入前自动同步 Host Orca。\n无交互终端时只准备并同步，不附着。')
                return 0
            return bridge.work(argv)
        parser = argparse.ArgumentParser(description='Register Docker projects and tmux sessions with Host Orca.')
        parser.add_argument('containers', nargs='*', help='Docker container names or existing registry aliases')
        parser.add_argument('--session', help='Sync only an existing tmux session name or ID')
        parser.add_argument('--project', help='Host project path when Docker bind metadata is ambiguous')
        parser.add_argument('--workdir', help='Corresponding project directory inside the container')
        parser.add_argument('--json', action='store_true')
        args = parser.parse_args(argv)
        if (args.project or args.workdir or args.session) and len(args.containers) != 1:
            parser.error('--project, --workdir and --session require exactly one container')
        reports = bridge.sync(args.containers, args.session, args.project, args.workdir,
                              wait=30 if mode == 'legacy' else 0)
        if args.json:
            print(json.dumps({'containers': reports}, ensure_ascii=False))
        else:
            for report in reports:
                print('{}: {} (added={}, existing={}) {}'.format(
                    report['container'], report['status'], report.get('sessionsAdded', 0),
                    report.get('sessionsExisting', 0), report.get('message', '')))
        return int(any(report['status'] in ['pending', 'error'] for report in reports))
    except (BridgeError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
