"""
Serve the local Metropol simulator (crb.simulators.metropol) over HTTP, so a
workspace can connect "Metropol" and run checks with no Metropol keys.

    python manage.py metropol_sim                 # http://0.0.0.0:8765/v2_1
    python manage.py metropol_sim --port 9000

Then, in backend/env/.env.dev:
    METROPOL_SANDBOX_URL=http://localhost:8765/v2_1
and connect Metropol on Sandbox with the simulator's keys:
    public  SIM-METROPOL-PUBLIC
    private SIM-METROPOL-PRIVATE

Test IDs: 880000088 clean, 770000077 negative, 660000066 past NPA,
550000055 no accounts, 990000099 not found. Anything else gets E018.

Dev only: refuses to run unless DEBUG is on.
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from crb.simulators import metropol as sim


class _Handler(BaseHTTPRequestHandler):
    server_version = "MetropolSim/1.0"

    def _answer(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        status, data = sim.respond(method, self.path, dict(self.headers.items()), body)
        out = json.dumps(data, indent=4).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)
        self.log_message("%s %s → %s", method, self.path, data.get("api_code") or "ok")

    def do_GET(self):
        self._answer("GET")

    def do_POST(self):
        self._answer("POST")

    def log_message(self, fmt, *args):
        print("[metropol-sim] " + fmt % args, flush=True)


class Command(BaseCommand):
    help = "Run a local Metropol API simulator for keyless development."

    def add_arguments(self, parser):
        parser.add_argument("--host", default="0.0.0.0")
        parser.add_argument("--port", type=int, default=8765)

    def handle(self, *args, host, port, **opts):
        if not settings.DEBUG:
            raise CommandError("The Metropol simulator is for development only (DEBUG is off).")
        self.stdout.write(f"Metropol simulator on http://{host}:{port}/v2_1  "
                          f"(keys {sim.SIM_PUBLIC_KEY} / {sim.SIM_PRIVATE_KEY})")
        ThreadingHTTPServer((host, port), _Handler).serve_forever()
