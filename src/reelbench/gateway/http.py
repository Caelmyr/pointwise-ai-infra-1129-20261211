"""HTTP service for the local export and listening desks."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from reelbench.pcm import api as pcm

from . import interface
from .work import Workbench


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, database):
        self.bench = Workbench(database)
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.operation()

    def do_POST(self):
        self.operation()

    def payload(self):
        size = self.headers.get('Content-Length', '')
        if not size.isascii() or not size.isdigit() or len(size) > 7:
            raise pcm.Invalid('JSON requires a valid Content-Length')
        count = int(size)
        if not 1 <= count <= pcm.MAX_DOCUMENT:
            raise pcm.Invalid('JSON body size is outside the contract')
        if self.headers.get_content_type() != 'application/json':
            raise pcm.Invalid('expected application/json for a document operation')
        raw = self.rfile.read(count)
        if len(raw) != count:
            raise pcm.Invalid('body ended before Content-Length')
        return pcm.unpack(raw)

    def operation(self):
        try:
            route, key = interface.locate(self.command, self.path)
            result = interface.execute(self.server.bench, route, key, self.payload() if route.body else None)
        except interface.WrongMethod as exc:
            self.reply(405, {'error': str(exc)}, allow=exc.allowed)
        except pcm.Conflict as exc:
            self.reply(409, {'error': str(exc)})
        except pcm.Absent as exc:
            self.reply(404, {'error': str(exc)})
        except TimeoutError:
            self.close_connection = True
            self.reply(408, {'error': 'timed out reading body'})
        except ValueError as exc:
            self.reply(400, {'error': str(exc)})
        else:
            self.reply(200, result)

    def reply(self, status, data, allow=None):
        encoded = pcm.canonical(data).encode('ascii')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(encoded)))
        if allow:
            self.send_header('Allow', allow)
        self.end_headers()
        self.wfile.write(encoded)
