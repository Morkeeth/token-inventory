"""The local dashboard. Listens on 127.0.0.1 only. Makes no outbound request."""
import json
import os
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from . import config, scan

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web')
LOCAL_HOSTS = ('127.0.0.1', 'localhost')
_lock = threading.Lock()
_quick_lock = threading.Lock()


QUICK_DAYS = 7  # the page opens on 7 days
_quick = {'inv': None, 'thread': None, 'error': None}


def _full_scan():
    try:
        with _lock:
            if scan.load() is None:
                scan.run()
    except Exception as e:  # shown on the page; the 7-day view stays usable
        _quick['error'] = '%s: %s' % (type(e).__name__, e)


def first_view():
    """No saved inventory yet: read only the last QUICK_DAYS days and answer now, marked partial, and read the
    full history in the background. The partial result is never saved, so it cannot stand in for the full file.
    The page asks again until the full inventory exists."""
    with _quick_lock:
        t = _quick['thread']
        # Start, or restart when the saved file is gone again (deleted while serving) and the last run did not fail.
        if t is None or (not t.is_alive() and scan.load() is None and not _quick['error']):
            _quick['inv'] = None
            t = _quick['thread'] = threading.Thread(target=_full_scan, daemon=True)
            t.start()
        if _quick['inv'] is None:
            inv, _ = scan.run(QUICK_DAYS, write=False)
            _quick['inv'] = dict(inv, partial=True)
        inv = scan.load()
        if inv is not None:
            return inv
        return dict(_quick['inv'], full_error=_quick['error']) if _quick['error'] else _quick['inv']


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=WEB, **kw)

    def log_message(self, *a):
        pass

    def _local(self):
        # A page on another site cannot reach this server through a renamed host (DNS rebinding).
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0].strip('[]')
        return host in LOCAL_HOSTS

    def _json(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def end_headers(self):
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; connect-src 'self'")
        self.send_header('Referrer-Policy', 'no-referrer')
        super().end_headers()

    def do_GET(self):
        if not self._local():
            return self._json(403, {'error': 'local requests only'})
        if self.path.split('?')[0] == '/api/inventory':
            inv = scan.load() or first_view()
            inv = dict(inv, data_folder=config.tilde(config.data_dir()))
            return self._json(200, inv)
        if self.path in ('/', ''):
            self.path = '/index.html'
        return super().do_GET()

    def do_POST(self):
        if not self._local() or self.headers.get('Origin') not in (None, 'http://%s' % self.headers.get('Host')):
            return self._json(403, {'error': 'local requests only'})
        if self.path == '/api/scan':
            with _lock:
                inv, _ = scan.run()
            return self._json(200, {'ok': True, 'cells': len(inv['cells'])})
        return self._json(404, {'error': 'not found'})


def serve(port=7788, open_browser=False):
    httpd = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    url = 'http://127.0.0.1:%d/' % httpd.server_address[1]
    print('Dashboard: %s' % url)
    print('Listening on this machine only. Nothing is uploaded. Ctrl-C stops it.')
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped.')
    finally:
        httpd.server_close()
