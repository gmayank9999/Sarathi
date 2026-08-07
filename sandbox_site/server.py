"""
server.py — Tiny static file server for the sandbox demo site.
Run with: python sandbox_site/server.py
Serves files from the sandbox_site/ directory on port 8080.
"""
import http.server
import socketserver
import os
import sys

PORT = int(os.getenv("SANDBOX_SITE_PORT", "8080"))

# Serve from the sandbox_site directory, regardless of where the script is run from
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


class SilentHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=SCRIPT_DIR, **kwargs)

    def log_message(self, format, *args):
        # Only log non-200 responses to reduce noise
        if args[1] != "200":
            super().log_message(format, *args)


def run():
    with socketserver.TCPServer(("", PORT), SilentHandler) as httpd:
        print(f"[Sandbox] EduPortal running at http://localhost:{PORT}")
        print(f"[Sandbox] Press Ctrl+C to stop")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n[Sandbox] Stopped.")


if __name__ == "__main__":
    run()
