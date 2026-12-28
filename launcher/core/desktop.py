"""Per-user desktop checks and local checkout discovery."""
import os
from pathlib import Path
import subprocess as sp

HOME = Path.home()


def repositories(root):
    if not root.is_dir() or root.resolve() != root:
        return
    for parent, dirs, files in os.walk(root):
        if '.git' in dirs or '.git' in files:
            dirs.clear()
            yield parent
        else:
            dirs[:] = [n for n in dirs if not n.startswith('.') and
                       n not in ('node_modules', 'vendor', 'build', 'dist', 'target', 'venv', '__pycache__')]


def directory_index(root, seed=False):
    projects = set(repositories(root))
    result = sp.run(['zoxide', 'query', '-l'], text=True, capture_output=True, check=True)
    missing = projects.difference(result.stdout.splitlines())
    if seed and missing:
        sp.run(['zoxide', 'add', '--', *sorted(missing)], check=True)
        return directory_index(root)
    return len(projects) - len(missing), len(projects)


def shell_ready(mode):
    env = dict(HOME=str(HOME), USER=HOME.name, LOGNAME=HOME.name,
               SHELL='/bin/zsh', TERM='xterm-256color', PATH='/usr/bin:/bin:/usr/sbin:/sbin')
    test = '(( $+commands[zoxide] && $+functions[z] && $+functions[zi] && ${chpwd_functions[(Ie)__zoxide_hook]} )) && print ZOXIDE_READY'
    try:
        result = sp.run(['/bin/zsh', mode, test], cwd=HOME, env=env,
                        text=True, capture_output=True, timeout=15)
        return result.returncode == 0 and 'ZOXIDE_READY' in result.stdout.splitlines()
    except (OSError, sp.TimeoutExpired):
        return False


def checks(root=None, shells=True):
    if shells:
        for mode, name in [('-lic', 'login'), ('-ic', 'interactive non-login')]:
            yield shell_ready(mode), 'zoxide in ' + name + ' Zsh'
    if root is not None:
        try:
            indexed, total = directory_index(root)
            yield indexed == total and total > 0, f'zoxide project index {indexed}/{total}'
        except (OSError, sp.CalledProcessError):
            yield False, 'zoxide database unavailable'
    yield Path('/Applications/KeyClu.app').is_dir(), 'KeyClu installed'
    yield sp.run(['/usr/bin/pgrep','-u',str(os.getuid()),'-x','KeyClu'],
                 capture_output=True).returncode == 0, 'KeyClu running in this login'
    favorites = HOME/'.config/keyclu/favorites.keyclu'
    yield favorites.is_file() and favorites.stat().st_size > 0 and os.access(
        HOME/'.local/bin/keyclu-favorites', os.X_OK), 'KeyClu favorites and import helper available'
