"""One operation registry for paths, argument parsing and route discovery."""
from dataclasses import dataclass
from urllib.parse import urlsplit

from reelbench.pcm import api as pcm


@dataclass(frozen=True)
class Route:
    name: str
    path_key: str = ''
    body: bool = False

    @property
    def method(self):
        return 'POST' if self.body else 'GET'

    def info(self):
        suffix = f'/<{self.path_key}>' if self.path_key else ''
        return {'method': self.method, 'path': f'/{self.name}{suffix}', 'json': self.body}


ROUTES = {route.name: route for route in (
    Route('healthz'),
    Route('routes'),
    Route('calibrate', body=True),
    Route('calibrations'),
    Route('append', body=True),
    Route('inspect', 'reel'),
    Route('reels'),
    Route('dispatch', body=True),
    Route('stage', 'reel', body=True),
    Route('parcel', 'authorization'),
    Route('prepared', 'reel'),
    Route('collect', body=True),
    Route('receipt', 'reel'),
    Route('receipts'),
    Route('integrity'),
    Route('check-media', 'reel'),
)}


class WrongMethod(ValueError):
    def __init__(self, allowed):
        self.allowed = allowed
        super().__init__(f'method must be {allowed}')


def catalogue():
    return {'routes': [route.info() for route in ROUTES.values()]}


def locate(method, path):
    parsed = urlsplit(path)
    if parsed.netloc or parsed.query or parsed.fragment or not parsed.path.startswith('/'):
        raise pcm.Invalid('use a local operation path with no query or fragment')
    action, *tokens = parsed.path[1:].split('/')
    route = ROUTES.get(action)
    if route is None or len(tokens) != bool(route.path_key) or (tokens and not tokens[0]):
        raise pcm.Absent('operation path does not exist')
    if method != route.method:
        raise WrongMethod(route.method)
    return route, tokens[0] if tokens else None


def execute(workbench, route, address=None, body=None):
    if route.name == 'routes':
        return catalogue()
    return workbench.do(route.name, address, body)
