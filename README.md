# Immich Recap

A year in review for every user of your [Immich](https://immich.app) server. On New Year's morning a new memory is waiting at the top of the timeline: about 20 designed cards with the best photos and the numbers of the past year. The last card sums everything up in one picture that you can keep or send to friends.

![Example cards](docs/cards.jpg)

<sub>Demo library made of CC0 and public domain photos.</sub>

Everything runs on your own server. No picture leaves it, unless you connect an external AI service yourself.

## What is in it

- **Numbers**: photos, videos, busiest month and day, longest streak of days with photos, favourite time of day and weekday, camera, distance travelled, comparison with the year before
- **Places**: a map, your top three countries (or towns, if you stayed at home), countries you photographed for the first time
- **Trips**: stays away from home are recognised by location: "A few impressions from your vacation in Portugal"
- **Themes**: what you photographed noticeably often: "This year you focused on sunsets"
- **People**: who you photographed on the most days, and their birthdays (if you entered them in Immich)
- **Highlights**: group photo, view and photo of the year, your favourites

Cards only appear if there is enough material for them. A small library gets a shorter recap.

### How photos are chosen

Favourites and star ratings count most, but are not required. Beyond that, the tool looks at the pictures themselves:

- sharpness and exposure, also of the individual faces
- closed eyes and smiles
- how appealing a picture is and what it shows, based on the search vectors (CLIP) Immich has already calculated
- group photos are preferred over selfies, good weather over bad, and landscapes are mixed in with people
- bursts and near duplicates are only used once; screenshots, documents and receipts never

These are preferences, not hard limits: if there are only mediocre photos, you get the best of those.

## Setup

Requires Immich 2.7 or newer. Runs on amd64 and arm64. The image needs about 2 GB of disk space, and a run up to 1.5 GB of memory.

1. Add the service to the `docker-compose.yml` of Immich:

   ```yaml
   services:
     # ... the services of Immich ...

     immich-recap:
       container_name: immich_recap
       image: ghcr.io/finn-freitag/immich-recap:latest
       restart: unless-stopped
       env_file:
         - .env
       volumes:
         - recap-data:/data
       depends_on:
         - immich-server
         - database

   volumes:
     # ... the volumes of Immich ...
     recap-data:
   ```

2. Add your settings to the `.env` of Immich. All of them are optional:

   ```ini
   TZ=Europe/Berlin
   RECAP_LANGUAGE=en
   RECAP_RUN_AT=01-01 02:00
   RECAP_SHOW_AT=01-01 08:00
   ```

3. Start it:

   ```bash
   docker compose up -d immich-recap
   ```

If the container is started within two weeks after the planned date and the recap is still missing, it is made right away.

### Try it now

Write the cards of one user into a folder without changing anything in Immich:

```bash
docker compose exec immich-recap recap generate --year 2025 --user you@example.com --preview /data/preview
docker compose cp immich-recap:/data/preview ./preview
```

Create the recap in Immich right away, replace it, or delete it again:

```bash
docker compose exec immich-recap recap generate --year 2025
docker compose exec immich-recap recap generate --year 2025 --force
docker compose exec immich-recap recap remove --year 2025
```

## Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `RECAP_RUN_AT` | `01-01 02:00` | When processing starts, as `month-day hour:minute`. A date in November or December gives the recap of that same year, a date in any other month the recap of the previous year. With an early date, pictures taken after it are in no recap. |
| `RECAP_SHOW_AT` | when finished | When the recap appears in Immich. The finished cards are kept until then. Allow some time for processing. |
| `RECAP_SHOW_DAYS` | `7` | How many days the recap stays at the top of the timeline. Afterwards it can still be found under Memories. |
| `TZ` | `UTC` | Time zone for the two times above |
| `RECAP_LANGUAGE` | `en` | `en` or `de` |
| `RECAP_USER_LANGUAGES` | | Exceptions: `max@example.com:de,anna@example.com:en` |
| `RECAP_USERS` | everyone | Only these users (e-mail addresses, comma-separated) |
| `RECAP_EXCLUDE_USERS` | | Everyone except these users |
| `RECAP_EXCLUDE_ALBUM` | `No Recap` | Pictures in an album with this name are ignored. Every user can create one. |
| `RECAP_MIN_PHOTOS` | `25` | Users with fewer photos in the year get no recap |
| `RECAP_MAX_ANALYZE` | `600` | How many pictures per user are examined closely. More takes longer. |
| `RECAP_CATCH_UP_DAYS` | `14` | How long after the planned date a missed recap is made up for |
| `IMMICH_URL` | `http://immich-server:2283` | |
| `IMMICH_ML_URL` | `http://immich-machine-learning:3003` | Used to compare pictures with words such as "sunset" |
| `RECAP_CLIP_MODEL` | detected | Only needed if Immich is configured with a config file and a different search model |
| `DB_HOSTNAME`, `DB_PORT`, `DB_USERNAME`, `DB_PASSWORD`, `DB_DATABASE_NAME` | as in Immich | |
| `IMMICH_API_KEYS` | | Alternative to database access, see below |

### Better selection with a vision model (optional)

A vision model can additionally rate the front runners for every card. This helps most with judging moments and expressions. Any server with an OpenAI-compatible API works, for example Ollama, LM Studio or vLLM.

| Variable | Default | Meaning |
| --- | --- | --- |
| `AI_BASE_URL` | | e.g. `http://ollama:11434/v1`. The chosen pictures are sent to this server, so use one you trust. |
| `AI_MODEL` | | Name of a model that understands images |
| `AI_API_KEY` | | If the server needs one |
| `AI_MAX_IMAGES` | `80` | Pictures per user |
| `AI_TIMEOUT` | `300` | Seconds per picture |
| `AI_EXTRA_BODY` | | JSON added to every request, e.g. `{"reasoning_effort":"none"}` to stop a model from thinking for minutes |

If the server does not answer, the recap is made without it.

## Access to Immich

Immich has no way for an administrator to act for other users. There are two options:

- **Database (default)**: with `DB_PASSWORD` set, every user gets a recap, including those added later. For each user, the container creates an API key directly in the database and deletes it again after the run. That is the only thing it writes there; pictures and memories go through the regular API. Search vectors are read from the database as well.
- **API keys**: if you do not want to give the container access to the database, set `IMMICH_API_KEYS` to a comma-separated list with one key per user and remove `DB_PASSWORD` and the `env_file`. Permissions needed: `user.read`, `asset.read`, `asset.view`, `asset.upload`, `asset.update`, `asset.delete`, `album.read`, `person.read`, `face.read`, `memory.read`, `memory.create`, `memory.delete`, `stack.create`. The search vectors are then calculated again for up to 1500 pictures, which takes a few minutes.

## Good to know

- Memories in Immich consist of pictures in the timeline. The cards are therefore uploaded as pictures dated 31 December and stacked, so that they take up a single tile. If you delete or archive them, they disappear from the memory as well.
- The title above the memory ("1 year ago" or the date) comes from Immich and cannot be changed.
- Pictures that are archived, locked or show hidden people are never used. To leave somebody out, hide the person in Immich or use the album `No Recap`.
- The last card shows no names and, if possible, no people, so it can be shared without a second thought.
- Face recognition also finds the faces on the cards.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt pytest ruff
.venv/bin/pytest
```

`master` is tested against Immich 2.7, 3.4 and the latest release. Pushing to `release` publishes `:latest`, pushing a tag `vX.Y.Z` publishes `:X.Y.Z`.

## License

[MIT](LICENSE). Bundled fonts, flags, maps and models: [THIRD_PARTY.md](THIRD_PARTY.md). This project is not affiliated with Immich.
