"""Microsoft: where its sign-in is, and calling Microsoft Graph. Everything else is in company.py.

One app that you register once (docs/connect/microsoft.md), and a sign-in of its own for Outlook, OneDrive and Teams,
each with only the permissions it needs. A program on a PC can't keep a secret, so Microsoft gives this kind of app none.
"""

from urllib.parse import quote, urlencode

from .company import Company

GRAPH = "https://graph.microsoft.com/v1.0/"
_LOGIN = "https://login.microsoftonline.com/common/oauth2/v2.0/"
MICROSOFT = Company(
    "microsoft", "Microsoft", f"{_LOGIN}authorize", f"{_LOGIN}token", manage="https://account.live.com/consent/Manage "
    "(a work or school account: https://myapps.microsoft.com)", id_looks=r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",
    id_hint="on the app's Overview page it's called Application (client) ID", always=("offline_access",),  # so it lasts longer than an hour
    extra={"prompt": "select_account"}, back="http://localhost:{}")  # any port is fine there only for this name, written like this


def api(name: str, method: str, path: str, params: dict | None = None, body: dict | None = None, **more):
    if params:
        path += "?" + urlencode(params, quote_via=quote, safe="$")  # %20 for a space, as Microsoft wants it
    return MICROSOFT.api(name, method, GRAPH + path, body=body, **more)
