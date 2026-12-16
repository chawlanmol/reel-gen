# Instagram API access for the weekly scout

The scout (`reel-scout/scripts/scout.py`) uses Instagram's official Graph API: hashtag search, top posts, and a
direct video link to analyse each reel. It needs two values: `IG_ACCESS_TOKEN` and `IG_USER_ID`.
One-time setup, about 30 minutes:

1. **Professional account**: Instagram app → Settings → Account type and tools → Switch to professional
   account (Creator or Business).
2. **Facebook Page**: Instagram → Edit profile → Page → connect an existing Page or create one.
3. **Meta app**: developers.facebook.com → My Apps → Create app → type *Business*. In the app, add the
   *Instagram* product (API setup with Facebook login). Under App Review → Permissions and features,
   make sure *Instagram Public Content Access* is available (hashtag search needs it; in development
   mode it works for the app's own admins).
4. **Token**: Tools → Graph API Explorer → choose the app → User token with `instagram_basic`,
   `pages_show_list`, `pages_read_engagement`, `business_management` → Generate.
5. **Make it last**: exchange it for a long-lived user token
   `GET /oauth/access_token?grant_type=fb_exchange_token&client_id=APP_ID&client_secret=APP_SECRET&fb_exchange_token=TOKEN`,
   then `GET /me/accounts` with that token: the Page's `access_token` there does not expire. Use it as
   `IG_ACCESS_TOKEN`. (A long-lived user token also works but expires after 60 days.)
6. **Account id**: `GET /PAGE_ID?fields=instagram_business_account` → its `id` is `IG_USER_ID`.

Limits: 30 different hashtags per 7 days per account (reel-scout/scout.json stays under that); no view counts
for other people's posts (ranking uses likes and comments); no song names (the scout reads tempo and
drops from the audio itself, and the weekly agent finds trending songs from public trend lists).
Keep the token out of the repo and out of prompts: store it as an environment variable.
