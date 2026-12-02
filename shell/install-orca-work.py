#!/usr/bin/python3
"""Install the Host-only work/Orca bridge, without changing containers or skills."""
import argparse
from datetime import datetime
from pathlib import Path
import os
import re
import shutil


START = '# >>> 开发容器快捷入口 (仅宿主机) >>>'
END = '# <<< 开发容器快捷入口 <<<'


def install(home, source=None):
    home = Path(home)
    source = Path(source) if source else Path(__file__).resolve().parent
    shell = home / '.bashrc'
    original = shell.read_text() if shell.exists() else ''
    fragment = (source / 'bashrc-container.sh').read_text().rstrip()
    pattern = re.compile(re.escape(START) + '.*?' + re.escape(END), re.S)
    matches = list(pattern.finditer(original))
    if len(matches) > 1:
        raise ValueError('Multiple container shortcut blocks in .bashrc; reconcile them before installing.')
    updated = pattern.sub(lambda _: fragment, original) if matches else original.rstrip() + '\n\n' + fragment + '\n'
    files = {
        source / 'orca_bridge.py': home / '.local/libexec/orca_bridge.py',
        **{source / name: home / '.local/bin' / name
           for name in ['work', 'orca-sync', 'orca-import-tmux', 'orca-agentsys']},
    }
    backup = home / '.config/orca-headless/backups' / ('work-sync-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    changed = []

    def save_old(path):
        if path.exists() or path.is_symlink():
            backup.mkdir(mode=0o700, parents=True, exist_ok=True)
            target = backup / str(path.relative_to(home)).replace('/', '__')
            shutil.copy2(path, target, follow_symlinks=True)
            target.chmod(0o600)

    for src, dst in files.items():
        content = src.read_bytes()
        if dst.exists() and dst.read_bytes() == content:
            dst.chmod(0o755)
            continue
        save_old(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        temporary = dst.with_name('.' + dst.name + '.install')
        temporary.write_bytes(content)
        temporary.chmod(0o755)
        os.replace(temporary, dst)
        changed.append(str(dst))
    if updated != original:
        save_old(shell)
        mode = shell.stat().st_mode & 0o777 if shell.exists() else 0o644
        temporary = shell.with_name('.bashrc.orca-install')
        temporary.write_text(updated)
        temporary.chmod(mode)
        os.replace(temporary, shell)
        changed.append(str(shell))
    return changed


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--home', type=Path, default=Path.home())
    args = parser.parse_args()
    changed = install(args.home)
    print('Installed Host work/Orca bridge.' if changed else 'Host work/Orca bridge is already current.')
    print('Open a new Host terminal, or run: source ~/.bashrc')
