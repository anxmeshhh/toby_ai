"""Google: where its sign-in is. Everything else is in company.py."""

from .company import Company

GOOGLE = Company(
    "google", "Google", "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token",
    manage="https://myaccount.google.com/connections", revoke_url="https://oauth2.googleapis.com/revoke",
    id_looks=r"\S+\.apps\.googleusercontent\.com", id_hint="it ends with .apps.googleusercontent.com",
    secret="google-client-secret", extra={"access_type": "offline", "prompt": "consent"},  # offline: so it lasts longer than an hour
    why_over=" (for apps in testing that's after 7 days)")
api = GOOGLE.api
