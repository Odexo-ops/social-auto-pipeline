"""Run ONCE on your own computer to get YOUTUBE_REFRESH_TOKEN.

    pip install google-auth-oauthlib
    python tools/youtube_token.py path/to/client_secret.json

A browser opens; log in with the Google account that owns the channel.
Copy the printed refresh token into the GitHub Secret YOUTUBE_REFRESH_TOKEN.
"""
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

flow = InstalledAppFlow.from_client_secrets_file(
    sys.argv[1], scopes=["https://www.googleapis.com/auth/youtube.upload"]
)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
print("\nYOUTUBE_CLIENT_ID     =", creds.client_id)
print("YOUTUBE_CLIENT_SECRET =", creds.client_secret)
print("YOUTUBE_REFRESH_TOKEN =", creds.refresh_token)
