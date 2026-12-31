# Immich Recap

A year in review for every user of your [Immich](https://immich.app) server. On New Year's morning a new memory is waiting at the top of the timeline: about 20 designed cards with the best photos and the numbers of the past year. The last card sums everything up in one picture that you can keep or send to friends. If you prefer, you get the recap as a video with music.

![Example cards](docs/cards.jpg)

<sub>Demo library made of CC0 and public domain photos.</sub>

Everything runs on your own server. No picture leaves it, unless you connect an external AI service yourself.

## What is in it

- **Numbers**: photos, videos, busiest month and day, longest streak of days with photos, favourite time of day and weekday, camera, distance travelled, comparison with the year before
- **Places**: a map, your top three countries (or towns, if you stayed at home), countries you photographed for the first time
- **Trips**: stays away from home are recognised by location: "A few impressions from your vacation in Portugal"
- **Themes**: what you photographed noticeably often: "This year you focused on sunsets"
- **People**: who you photographed on the most days, and their birthdays (if you entered them in Immich)
- **Highlights**: group photo with you in it, view and photo of the year, your favourites

Cards only appear if there is enough material for them. A small library gets a shorter recap.

### How photos are chosen

Favourites and star ratings count most, but are not required. Beyond that, the tool looks at the pictures themselves:

- sharpness and exposure, also of the individual faces
- closed eyes and smiles
- how appealing a picture is and what it shows, based on an image recognition model (SigLIP 2) that is part of the container
- group photos are preferred over selfies, good weather over bad, and landscapes are mixed in with people
- bursts and near duplicates are only used once; screenshots, documents and receipts never

These are preferences, not hard limits: if there are only mediocre photos, you get the best of those.

## Setup

Requires Immich 2.7 or newer. The container only talks to the API of Immich, so it can run anywhere: next to Immich, or on another machine that reaches it. Runs on amd64 and arm64. The image needs about 2.5 GB of disk space, and a run up to 2 GB of memory.

1. **Create an API key** in Immich: click your profile picture, then *Account Settings* > *API Keys* > *New API Key*. Select these permissions:

   | Permission | Used for |
   | --- | --- |
   | `user.read` | your name and e-mail address |
   | `asset.read` | dates, places, camera, favourites |
   | `asset.view` | previews of the pictures; originals are never downloaded |
   | `album.read` | the album `No Recap` |
   | `person.read`, `face.read` | who is on the pictures, birthdays, where faces are |
   | `asset.upload` | uploading the finished cards |
   | `asset.delete` | replacing or removing cards of an earlier recap; nothing else is ever deleted |
   | `stack.create` | showing the cards as one tile in the timeline |
   | `memory.read`, `memory.create`, `memory.delete` | the memory itself |

   A key only works for the user who created it, see [Several users](#several-users).

2. **Create a folder** with this `docker-compose.yml`:

   ```yaml
   services:
     immich-recap:
       container_name: immich_recap
       image: ghcr.io/finn-freitag/immich-recap:latest
       restart: unless-stopped
       env_file:
         - .env
       volumes:
         - recap-data:/data

   volumes:
     recap-data:
   ```

   and this `.env` next to it:

   ```ini
   IMMICH_URL=http://192.168.1.10:2283
   IMMICH_APIKEY=your-key
   RECAP_FORMAT=cards
   RECAP_LANGUAGE=en
   RECAP_RUN_AT=01-01 02:00
   RECAP_SHOW_AT=01-01 08:00
   TZ=Europe/Berlin
   ```

   `IMMICH_URL` is the address you open Immich with in the browser. `localhost` does not work, because inside the container that is the container itself.

3. **Start it** and check that the key works:

   ```bash
   docker compose up -d
   docker compose logs
   ```

   The log names your user, or the permissions that are missing, and the date of the next recap.

If the container is started within two weeks after the planned date and the recap is still missing, it is made right away.

### Several users

Immich has no key that works for all users: every key belongs to one user and only opens that user's library, even if an administrator creates it. So everybody who wants a recap creates a key in their own account, and you list them all:

```ini
IMMICH_APIKEY=key-of-anna,key-of-ben,key-of-cleo
```

Everyone gets their own recap from their own library. If one key stops working, the others are not affected.

### Commands

Recaps are made by themselves once a year. With these commands you can also make them whenever you like. Run them in the folder of your `docker-compose.yml`.

**Look at a recap first**, without changing anything in Immich. The pictures end up in the folder `preview`:

```bash
docker compose exec immich-recap recap generate --year 2026 --preview /data/preview
docker compose cp immich-recap:/data/preview ./preview
```

**Create the recap in Immich** right away. It appears at the top of the timeline as soon as it is finished:

```bash
docker compose exec immich-recap recap generate --year 2026
```

**Make it again and replace it**, for example after changing a setting (run `docker compose up -d` first, so that the container knows the new setting):

```bash
docker compose exec immich-recap recap generate --year 2026 --force
```

A recap you have made yourself counts: the yearly run does not make another one for the same year. If you make this year's recap before the year is over, use `--force` in January to include the last days.

**Delete it from Immich:**

```bash
docker compose exec immich-recap recap remove --year 2026
```

| Option | Meaning |
| --- | --- |
| `--year` | Any year. Without it, `generate` makes the recap of this year in November and December, and of the previous year in all other months. |
| `--user you@example.com` | Only this user, if there are several keys |
| `-e RECAP_FORMAT=video` | Right after `exec`: a setting for this one time, here a video instead of cards |

### Recaps of earlier years, and an album with all of them

One command makes several years in a row, here without a notification for each of them:

```bash
for year in 2022 2023 2024 2025; do
  docker compose exec -e NTFY_URL= immich-recap recap generate --year $year
done
```

Each recap is dated 31 December of its year, so it does not get in the way of your newer photos. Years with fewer than 25 photos are skipped.

For the next 7 days (`RECAP_SHOW_DAYS`) all of them are at the top of the timeline, after that under Memories. To collect them in an album:

1. In the web version of Immich, click into the search field, choose *File name* and search for `immich-recap`. This finds the cards of all years, or with `immich-recap-2025` those of one year.
2. Scroll down until all cards are loaded, tick one of them and click *Select all* at the top.
3. Click the plus sign, *Add to album*, *New Album*.

In the album, set the order to *Oldest first*, and the years and cards are in the right order. If you replace a recap with `--force`, add its new cards to the album again.

## Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `IMMICH_URL` | required | Address of Immich |
| `IMMICH_APIKEY` | required | API key, or several separated by commas |
| `RECAP_FORMAT` | `cards` | `cards`: about 20 pictures to swipe through. `video`: one film of them with music, followed by the summary as a picture to share. |
| `RECAP_CARD_SECONDS` | `5.7` | For videos: how many seconds each card is visible, from 1 to 60. Cards change on the beat, so it can be a little more or less. The cover is shown a bit shorter, collages and the summary longer. |
| `RECAP_MUSIC` | bundled | For videos: path of your own music file inside the container, e.g. `/data/song.mp3`. By default, the bundled tracks take turns from year to year. |
| `RECAP_RUN_AT` | `01-01 02:00` | When processing starts, as `month-day hour:minute`. A date in November or December gives the recap of that same year, a date in any other month the recap of the previous year. With an early date, pictures taken after it are in no recap. |
| `RECAP_SHOW_AT` | when finished | When the recap appears in Immich. The finished recap is kept until then. Allow some time for processing. |
| `RECAP_SHOW_DAYS` | `7` | How many days the recap stays at the top of the timeline. Afterwards it can still be found under Memories. |
| `TZ` | `UTC` | Time zone for the two times above |
| `RECAP_LANGUAGE` | `en` | `en` or `de` |
| `RECAP_USER_LANGUAGES` | | Exceptions: `max@example.com:de,anna@example.com:en` |
| `NTFY_URL` | | Push notification when the recap is there, see [below](#notification-on-your-phone) |
| `NTFY_TOKEN` | | Access token, if the ntfy topic is protected |
| `RECAP_EXCLUDE_ALBUM` | `No Recap` | Pictures in an album with this name are ignored. Every user can create one. |
| `RECAP_MIN_PHOTOS` | `25` | Users with fewer photos in the year get no recap |
| `RECAP_MAX_ANALYZE` | `600` | How many pictures per user are examined closely for sharpness and faces. More takes longer. |
| `RECAP_CATCH_UP_DAYS` | `14` | How long after the planned date a missed recap is made up for |

### Notification on your phone

As soon as the recap appears in Immich, you can get a push notification, in the language of your recap. Tapping it opens the recap in the Immich app. This uses [ntfy](https://ntfy.sh), because Immich itself can only send notifications about albums.

1. Install the ntfy app ([Android](https://play.google.com/store/apps/details?id=io.heckel.ntfy), [iOS](https://apps.apple.com/app/ntfy/id1625396347)) and subscribe to a topic, on ntfy.sh or your own server. On ntfy.sh, everyone who knows the name of a topic can read it, so pick one that nobody can guess.
2. Put its address into `.env`:

   ```ini
   NTFY_URL=https://ntfy.sh/pick-a-name-nobody-can-guess
   ```

   With several users, everyone can have their own topic. An address without an e-mail address in front is for everybody else:

   ```ini
   NTFY_URL=anna@example.com=https://ntfy.sh/topic-of-anna,ben@example.com=https://ntfy.sh/topic-of-ben
   ```

3. Try it: `docker compose up -d`, then `docker compose exec immich-recap recap test-notification`

The notification contains the first name and the year, no pictures or numbers.

### How long it takes

The slowest part is recognising what is on the pictures: about 10 pictures per second on 6 CPU cores, for the year and the year before. After that, a user takes one to two minutes, plus one for a video. So 5000 photos a year mean roughly a quarter of an hour, and much longer on a Raspberry Pi. The results are kept in the volume, which makes the next run much faster. A preview a few days earlier therefore does most of the work in advance.

### Vision model (optional)

The recap works without this, and all texts on the cards come from templates. A vision model only helps to **choose the photos**: once the built-in checks have picked the best candidates for a card, each of them is sent to the model, which looks at it like a person would and answers with a score from 0 to 10 for composition, light, mood and how memorable the moment is. It also reports closed eyes, unflattering expressions, blur, dull weather, and anything embarrassing or not a real photo. That score is then mixed with the other criteria. Expect somewhat better picks of people and moments, not a different recap.

Any server with an OpenAI-compatible API works, for example Ollama, LM Studio or vLLM.

| Variable | Default | Meaning |
| --- | --- | --- |
| `AI_BASE_URL` | | e.g. `http://192.168.1.10:11434/v1`. The candidates are sent to this server, so use one you trust. |
| `AI_MODEL` | | Name of a model that understands images |
| `AI_API_KEY` | | If the server needs one |
| `AI_MAX_IMAGES` | `80` | Pictures per user |
| `AI_TIMEOUT` | `300` | Seconds per picture |
| `AI_EXTRA_BODY` | | JSON added to every request, e.g. `{"reasoning_effort":"none"}` to stop a model from thinking for minutes |

If the server does not answer, the recap is made without it.

## Good to know

- Memories in Immich consist of pictures in the timeline. The cards are therefore uploaded as pictures dated 31 December and stacked, so that they take up a single tile. If you delete or archive them, they disappear from the memory as well.
- Immich cannot play music in the background of pictures. That is why music is only available in the video.
- The colours of the months, in the bar chart and in the strip at the bottom of the cards, come from the photos: each month has the colour that stands out most in its pictures. On the strip, the months a card is about are raised.
- The title above the memory ("1 year ago" or the date) comes from Immich and cannot be changed.
- Pictures that are archived, locked or show hidden people are never used. To leave somebody out, hide the person in Immich or use the album `No Recap`.
- The group photo of the year always has you in it. For this, your face needs a name under *People* in Immich: the name of your account, your first name, or `Me`. Otherwise this card is left out.
- The last card shows no names and, if possible, no people, so it can be shared without a second thought.
- Face recognition also finds the faces on the cards.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt pytest ruff
.venv/bin/pytest
```

`master` is tested against Immich 2.7, 3.4 and the latest release. Pushing to `release` publishes `:latest`, pushing a tag `vX.Y.Z` publishes `:X.Y.Z`.

## License

[MIT](LICENSE). Bundled fonts, flags, maps, models and music: [THIRD_PARTY.md](THIRD_PARTY.md). This project is not affiliated with Immich.
