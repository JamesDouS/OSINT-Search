import os
import re
import socket
import subprocess
import threading
from pathlib import Path

GUARD = Path(__file__).resolve().parent / 'guardia'
NO_WINDOW = subprocess.CREATE_NO_WINDOW


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Tor:
    def __init__(self, command, folder):
        self.command, self.folder = command, folder
        self.hidden, self.process, self.progress, self.problem = False, None, 0, ''
        self.socks = self.tunnel = 0

    @property
    def ready(self):
        return self.hidden and self.progress == 100 and self.process is not None and self.process.poll() is None

    def start(self, patience=20):
        if self.process and self.process.poll() is None:
            return
        self.hidden, self.progress, self.problem = True, 0, ''
        self.socks, self.tunnel = free_port(), free_port()
        self.folder.mkdir(parents=True, exist_ok=True)
        command = [
            *self.command, '--ignore-missing-torrc', '-f', self.folder / 'torrc',
            '--DataDirectory', self.folder, '--ClientOnly', '1', '--SocksPort', f'127.0.0.1:{self.socks}',
            '--HTTPTunnelPort', f'127.0.0.1:{self.tunnel}',
            '--__OwningControllerProcess', os.getpid()]
        try:
            self.process = subprocess.Popen([str(c) for c in command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, encoding='utf-8', errors='replace', creationflags=NO_WINDOW)
        except OSError as e:
            self.problem = f'Tor no pudo arrancar: {e.strerror}'
            return
        threading.Thread(target=self._follow, args=(self.process, patience), daemon=True).start()

    def _follow(self, process, patience):
        last, stuck = '', threading.Event()
        late = threading.Timer(patience, lambda: (stuck.set(), process.kill()))
        late.daemon = True
        late.start()
        with process.stdout as lines:
            for line in lines:
                if process is not self.process:
                    break
                if m := re.search(r'Bootstrapped (\d+)%', line):
                    self.progress = int(m[1])
                    if self.progress == 100:
                        late.cancel()
                elif '[err]' in line or '[warn]' in line:
                    last = line.split('] ', 1)[-1].strip()
        process.wait()
        late.cancel()
        if process is not self.process:
            return
        if stuck.is_set():
            self.start(patience * 2)
        else:
            self.progress, self.problem = 0, f'Tor se cerró. {last}'.strip()

    def stop(self):
        process, self.process = self.process, None
        self.hidden, self.progress, self.problem = False, 0, ''
        if process:
            process.kill()
            process.wait()

    def env(self, who):
        socks = f'{who}:x@127.0.0.1:{self.socks}'
        return {'HTTPS_PROXY': f'http://{who}:x@127.0.0.1:{self.tunnel}', 'HTTP_PROXY': f'socks5h://{socks}', 'ALL_PROXY': '',
                'NO_PROXY': 'localhost,127.0.0.1', 'SOCKS': socks, 'PYTHONPATH': str(GUARD)}

    def browser_flags(self, profile):
        settings = profile / 'Default/Preferences'
        if not settings.exists():
            settings.parent.mkdir(parents=True, exist_ok=True)
            settings.write_text('{"webrtc": {"ip_handling_policy": "disable_non_proxied_udp"}}')
        return [f'--proxy-server=socks5://127.0.0.1:{self.socks}', '--webrtc-ip-handling-policy=disable_non_proxied_udp', '--incognito']
