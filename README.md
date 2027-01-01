# social-auto-pipeline

Free, automatic short-video pipeline that runs on GitHub Actions:

```
British soap headlines (publishers' RSS feeds + Google Trends GB)
  -> Gemini picks one story and writes 3-4 scenes from those headlines only
  -> checks: sources, length, then a second Gemini call looks for unsupported claims
  -> Kokoro TTS voiceover (offline, free)
  -> 1080x1920 video: drawn cards, captions, closing vote (no TV clips or cast photos)
  -> YouTube + Facebook Reel + TikTok (through Buffer)
```

Publishes at 12:00 and 18:00 UK time. Videos are made hours earlier because GitHub starts
scheduled runs late. If no story passes the checks, that slot is skipped. Stories about real
people need two sources. Topic history is in `data/history.json`; once 6 videos are at least
3 days old, their YouTube views steer the choice of new stories.

**Add your own view:** Actions -> auto-post -> Run workflow -> fill in *opinion*. It is read
out before the closing question and labelled OPINION. The story is still chosen automatically,
so keep it general, or do a dry run first to see what is in the news.

`mode: trends` in `config.yaml` brings back the old format. Tests: `pip install pytest && python -m pytest -q`.

## Long videos (every two days, fully automatic)

`long.py` + workflow **long-video** make an 8-minute 1920x1080 "Soap Catch-Up" and publish it at 17:00 UK time:

```
soap headlines from the last 60 hours
  -> Gemini lists candidate stories + what fans would search for each
  -> demand score: YouTube views on recent videos about it (UK) + number of sources + Google Trends
  -> the most wanted story LEADS the video (longest part, title, thumbnail); the next ones follow
  -> the articles behind the stories are fetched, Gemini writes chapters -> stories -> scenes with visuals
  -> fact check against the articles (unsupported claims are sent back to be fixed)
  -> Kokoro voice + generated music/sound effects (nothing to license)
  -> animated HTML/GSAP page, every frame drawn in headless Chromium (src/web), encoded with ffmpeg
  -> checks: text fits, Gemini looks at a frame of every scene + the thumbnail, no black/frozen/silent parts
  -> YouTube (chapters in the description, custom thumbnail) + Facebook Page video
```

Nothing is published if a check fails (the run is marked failed and tries again the next day).
Preview the look on your computer without any keys: `pip install playwright static-ffmpeg && python -m playwright install chromium && python long.py --sample`
(video in `work/long/long.mp4`). Settings: `long:` in `config.yaml`.
Custom thumbnails need a phone-verified YouTube channel (youtube.com/verify).

## Status of each platform (honest)

| Platform | Auto? | Notes |
|---|---|---|
| Facebook Page | Yes | Needs a Page (not a personal profile) and a Page access token |
| YouTube | Yes, but **private** until audit | Unaudited API projects get uploads locked private. Apply (free): https://support.google.com/youtube/contact/yt_api_form |
| TikTok | Manual (2 taps) | Video + caption arrive on Telegram. Public API posting needs a TikTok audit |

Monetization: YouTube does not monetize mass-produced/repetitive content. Keep
scripts original and the niche focused; review a few videos every week.

## Setup (all free)

Add each value under **Repo → Settings → Secrets and variables → Actions → New repository secret**.

1. **GEMINI_API_KEY** – https://aistudio.google.com → Get API key.
2. **PIXABAY_API_KEY** – sign up at https://pixabay.com, then open https://pixabay.com/api/docs/ (your key is shown there). Pexels paused new API keys.
3. **TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID**
   - Telegram → @BotFather → `/newbot` → copy token.
   - Send any message to your bot, then open
     `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`.
4. **YouTube**
   - https://console.cloud.google.com → new project → enable **YouTube Data API v3**.
   - Credentials → **API key** → `YOUTUBE_API_KEY` (used for trending).
   - OAuth consent screen → External → add yourself → then click **Publish app**
     (In production). If it stays in *Testing*, the refresh token expires after 7 days.
   - Credentials → OAuth client ID → **Desktop app** → download JSON.
   - On your computer: `pip install google-auth-oauthlib && python tools/youtube_token.py client_secret.json`
     → copy the 3 printed values into `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`.
   - Submit the audit form (link above) so uploads can be public.
5. **Facebook**
   - Create a Facebook Page for the channel.
   - https://developers.facebook.com → Create app (Business) → add your Page.
   - Graph API Explorer → get a User token with `pages_show_list`,
     `pages_read_engagement`, `pages_manage_posts` → exchange it for a long-lived token
     → call `/me/accounts` → copy the Page `id` → `FB_PAGE_ID` and its `access_token` → `FB_PAGE_TOKEN`.

## First test

Actions tab → **auto-post** → **Run workflow** (dry run = ticked). The finished
video appears on Telegram and as a downloadable artifact. When it looks good, run
again with dry run unticked. After that the schedule runs by itself.

## Change niche / times

- Mode, shows, feeds, length, voice: `config.yaml`
- Times: `cron` lines in `.github/workflows/pipeline.yml` (UTC)
