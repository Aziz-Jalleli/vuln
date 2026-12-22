"""Forward verified Vulnexus GitHub events to the local Jenkins webhook endpoint."""
import argparse
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import http.client
import json
from pathlib import Path
import secrets
import sys

SECRET = Path(__file__).resolve().parent.parent / '.env.webhook.local'
REPOSITORY = 'aziz-jalleli/vuln'
MAX_BODY = 10 * 1024 * 1024


def valid_signature(secret, body, signature):
    expected = 'sha256=' + hmac.new(secret, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or '')


class Relay(BaseHTTPRequestHandler):
    def reply(self, status):
        self.send_response(status)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_POST(self):
        if self.path != '/github':
            return self.reply(404)
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            return self.reply(400)
        if not 0 < length <= MAX_BODY:
            return self.reply(413)
        self.connection.settimeout(15)
        try:
            body = self.rfile.read(length)
        except OSError:
            return self.reply(408)
        if len(body) != length or not valid_signature(self.server.secret, body, self.headers.get('X-Hub-Signature-256')):
            return self.reply(403)
        event = self.headers.get('X-GitHub-Event', '')
        if event not in ('ping', 'push', 'pull_request'):
            return self.reply(204)
        try:
            payload = json.loads(body)
            repo = payload['repository']['full_name'].lower()
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.reply(400)
        if repo != REPOSITORY:
            return self.reply(403)
        if event == 'ping':
            return self.reply(200)
        headers = {'Content-Type': 'application/json', 'User-Agent': 'GitHub-Hookshot/Vulnexus-Relay'}
        for key in ('X-GitHub-Event', 'X-GitHub-Delivery', 'X-Hub-Signature', 'X-Hub-Signature-256'):
            if self.headers.get(key):
                headers[key] = self.headers[key]
        conn = http.client.HTTPConnection('127.0.0.1', 8083, timeout=20)
        try:
            conn.request('POST', '/github-webhook/', body=body, headers=headers)
            response = conn.getresponse()
            status = response.status
            response.read(65536)
        except (OSError, http.client.HTTPException):
            status = 502
        finally:
            conn.close()
        print(f'Forwarded {event} to Jenkins, HTTP {status}', flush=True)
        return self.reply(202 if 200 <= status < 300 else 502)

    def log_message(self, format, *args):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['init', 'serve'])
    args = parser.parse_args()
    if args.action == 'init':
        with SECRET.open('x', encoding='ascii') as f:
            f.write(secrets.token_urlsafe(32))
        print('Created local webhook secret file. Keep it private.')
        return
    secret = SECRET.read_text(encoding='ascii').strip().encode('ascii')
    if len(secret) < 32:
        raise ValueError('Webhook secret must be at least 32 characters')
    with HTTPServer(('127.0.0.1', 8787), Relay) as server:
        server.secret = secret
        print('Webhook relay listening on 127.0.0.1:8787/github', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as exc:
        print(f'Webhook relay: {exc}', file=sys.stderr)
        sys.exit(1)
