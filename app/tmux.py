import shlex
import subprocess
from dataclasses import dataclass


class TmuxError(RuntimeError):
    pass


@dataclass
class Tmux:
    bin_path: str = 'tmux'

    def _run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        cmd = [self.bin_path, *args]
        proc = subprocess.run(cmd, text=True, capture_output=True)
        if check and proc.returncode != 0:
            raise TmuxError(f"tmux command failed: {' '.join(shlex.quote(c) for c in cmd)}\n{proc.stderr.strip()}")
        return proc

    def has_session(self, session: str) -> bool:
        proc = self._run('has-session', '-t', session, check=False)
        return proc.returncode == 0

    def ensure_session(self, session: str, window_name: str) -> None:
        if self.has_session(session):
            return
        self._run('new-session', '-d', '-s', session, '-n', window_name)

    def list_windows(self, session: str) -> list[tuple[int, str]]:
        proc = self._run('list-windows', '-t', session, '-F', '#I\t#W')
        rows: list[tuple[int, str]] = []
        for line in proc.stdout.splitlines():
            if not line.strip():
                continue
            idx_str, name = line.split('\t', 1)
            rows.append((int(idx_str), name))
        return rows

    def has_window(self, session: str, window_name: str) -> bool:
        for _, name in self.list_windows(session):
            if name == window_name:
                return True
        return False

    def new_window(self, session: str, window_name: str) -> None:
        self._run('new-window', '-t', session, '-n', window_name)

    def send_line(self, session: str, window_name: str, line: str) -> None:
        target = f'{session}:{window_name}'
        self._run('send-keys', '-t', target, '-l', line)
        self._run('send-keys', '-t', target, 'Enter')

    def interrupt(self, session: str, window_name: str) -> None:
        target = f'{session}:{window_name}'
        self._run('send-keys', '-t', target, 'C-c')

    def send_key(self, session: str, window_name: str, key: str) -> None:
        target = f'{session}:{window_name}'
        self._run('send-keys', '-t', target, key)

    def capture_tail(self, session: str, window_name: str, lines: int) -> str:
        target = f'{session}:{window_name}'
        # Capture alternate screen too (used by full-screen TUIs like codex),
        # then fall back to normal pane capture for regular shells.
        proc = self._run('capture-pane', '-p', '-a', '-t', target, '-S', f'-{lines}', check=False)
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout.rstrip('\n')

        proc = self._run('capture-pane', '-p', '-t', target, '-S', f'-{lines}')
        return proc.stdout.rstrip('\n')
