"""One-time minting of a Gmail API refresh token for the e-mail sender.

Same approach as visa_crm (Gmail API, OAuth2), but for a single system
sender: scope is `gmail.send` only (no inbox reading), one account.

Run it once, locally, on a machine with a browser:

    PY=/opt/homebrew/opt/python@3.14/bin/python3.14
    PYTHONPATH=.venv/lib/python3.14/site-packages $PY -m app.tools.gmail_oauth \
        --client-id   XXXX.apps.googleusercontent.com \
        --client-secret GOCSPX-xxxx

It opens Google's consent screen, you sign in with the SENDER Gmail, and it
prints the refresh_token. Put the three values into the platform settings
(panel) or straight into the `credentials` row:

    gmail_client_id, gmail_client_secret, gmail_refresh_token, gmail_from

Google Cloud setup:
  * OAuth client of type **Desktop app** is simplest — it allows the
    http://localhost loopback redirect automatically. (A Web client works too,
    but then add `http://localhost:<port>/` to its authorized redirect URIs.)
  * Enable the Gmail API for the project.
  * 7-day trap: while the OAuth consent screen is in **Testing**, refresh
    tokens expire after 7 days. Publish the app to production (gmail.send is a
    sensitive scope → the sender account may see an "unverified app" screen,
    which is fine for your own account), or use a Google Workspace account and
    mark the app Internal. SMTP + App Password avoids this trap entirely.
"""

import argparse
import http.server
import json
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN_URL = "https://oauth2.googleapis.com/token"
_SCOPE = "https://www.googleapis.com/auth/gmail.send"


class _CodeHandler(http.server.BaseHTTPRequestHandler):
    code: str | None = None

    def do_GET(self):  # noqa: N802
        params = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        _CodeHandler.code = (params.get("code") or [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        ok = _CodeHandler.code is not None
        msg = "Authorization received. You can close this tab." if ok else \
              "No code in the callback."
        self.wfile.write(f"<html><body><h3>{msg}</h3></body></html>".encode())

    def log_message(self, *_args):  # silence the default stderr logging
        pass


def main() -> None:
    ap = argparse.ArgumentParser(description="Mint a Gmail API refresh token.")
    ap.add_argument("--client-id", required=True)
    ap.add_argument("--client-secret", required=True)
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    redirect_uri = f"http://localhost:{args.port}/"
    auth_url = _AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": args.client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": _SCOPE,
        "access_type": "offline",
        "prompt": "consent",  # forces a refresh_token every time, not just the first
    })

    server = http.server.HTTPServer(("localhost", args.port), _CodeHandler)
    threading.Thread(target=server.handle_request, daemon=True).start()

    print("\nOpen this URL and sign in with the SENDER Gmail:\n")
    print(auth_url + "\n")
    try:
        webbrowser.open(auth_url)
    except Exception:
        pass

    # handle_request serves exactly one callback, then the thread ends.
    while _CodeHandler.code is None:
        time.sleep(0.3)
    code = _CodeHandler.code

    data = urllib.parse.urlencode({
        "code": code,
        "client_id": args.client_id,
        "client_secret": args.client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }).encode()
    with urllib.request.urlopen(urllib.request.Request(_TOKEN_URL, data=data)) as r:
        tok = json.load(r)

    refresh = tok.get("refresh_token")
    if not refresh:
        print("\nNo refresh_token returned. Re-run; ensure prompt=consent and "
              "that you have not already granted the app without offline access.")
        print("Raw response:", tok)
        return

    print("\n=== SUCCESS ===")
    print("gmail_client_id     =", args.client_id)
    print("gmail_client_secret =", args.client_secret)
    print("gmail_refresh_token =", refresh)
    print("\nAccess token works (expires in", tok.get("expires_in"), "s).")
    print("Put these into the platform settings; set gmail_from to the sender "
          "address. E-mail then goes through the Gmail API.")


if __name__ == "__main__":
    main()
