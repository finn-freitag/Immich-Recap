import io
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import cv2
import httpx
import numpy as np
import pytest
from PIL import Image

from recap import film, job, notify
from recap.__main__ import Pending, State, next_run, recap_year, show_time
from recap.ai import parse
from recap.clip import Clip, all_texts
from recap.config import Config
from recap.i18n import Texts
from recap.immich import User, parse_seconds, to_asset, unique
from recap.layout import collage, photo_height, world
from recap.model import Face, Look, Person
from recap.people import birthday_in, is_self, myself
from recap.places import code_of, find_homes, find_trips
from recap.quality import analyse, dominant, oklab
from recap.render import card_day
from recap.select import Selector, score
from recap.stats import camera_name, compute, longest_streak
from recap.story import Story
from tests.helpers import BERLIN, LISBON, MUNICH, PARIS, home_year, shot, stay, without


def trips_of(items):
    away = {a.day for a in items if a.country not in ("Germany", "") or a.city == "Berlin"}
    items = sorted((a for a in items if not (a.city == "Munich" and a.day in away)), key=lambda a: a.local)
    return find_trips(items, find_homes(items))


def test_vacation_is_found_and_described():
    trips = trips_of(home_year() + stay(datetime(2026, 6, 3, 10), 9, LISBON))
    assert len(trips) == 1
    assert trips[0].abroad and trips[0].countries == ["Portugal"] and trips[0].days == 9
    assert 1900 < trips[0].km_from_home < 2100


def test_long_vacation_with_many_photos_is_not_home():
    items = home_year() + stay(datetime(2026, 7, 1, 10), 21, LISBON, per_day=12)
    assert find_homes(items)[0].country == "Germany"


def test_second_home_is_not_a_vacation():
    # lives in Munich, every other weekend in Berlin
    items = home_year() + [shot(datetime.fromordinal(date(2026, 1, 3).toordinal() + 14 * i + d), BERLIN) for i in range(25) for d in (0, 1) for _ in range(3)]
    assert trips_of(items) == []


def test_trip_within_the_country_uses_the_city():
    trip = trips_of(home_year() + stay(datetime(2026, 10, 9, 10), 3, BERLIN))[0]
    assert not trip.abroad and trip.region == "Berlin"


def test_camera_without_gps_joins_the_trip():
    away = stay(datetime(2026, 6, 3, 10), 5, LISBON) + stay(datetime(2026, 6, 3, 10, 30), 5, None, model="ILCE-7M4", make="SONY")
    assert len(trips_of(home_year() + away)[0].assets) == 50


def test_two_countries_in_one_trip():
    trip = trips_of(home_year() + stay(datetime(2026, 6, 3, 10), 4, PARIS) + stay(datetime(2026, 6, 7, 10), 4, LISBON))[0]
    assert set(trip.countries) == {"France", "Portugal"}


def test_no_gps_at_all():
    items = [shot(a.local) for a in home_year()]
    s = compute(2026, items, items)
    assert s.homes == [] and s.trips == [] and s.countries == [] and s.photos == 72


def test_streak():
    days = [date(2026, 1, 1), date(2026, 2, 27), date(2026, 2, 28), date(2026, 3, 1), date(2026, 5, 5)]
    assert longest_streak(days) == (date(2026, 2, 27), date(2026, 3, 1), 3)
    assert longest_streak([]) is None


@pytest.mark.parametrize(
    ("make", "model", "name"),
    [
        ("NIKON CORPORATION", "NIKON D750", "Nikon D750"), ("samsung", "SM-S918B", "Samsung Galaxy S23 Ultra"), ("Apple", "iPhone 15", "iPhone 15"),
        ("SONY", "ILCE-7M4", "Sony α7 IV"), ("Canon", "Canon EOS R6", "Canon EOS R6"), ("", "", ""), ("Google", "Pixel 9", "Google Pixel 9"),
    ],
)  # fmt: skip
def test_camera_names(make, model, name):
    assert camera_name(make, model) == name


def test_received_pictures_and_screenshots_are_not_own_photos():
    when = datetime(2026, 1, 1)
    assert not shot(when, make="", model="", name="IMG-20260101-WA0001.jpg").own
    assert not shot(when, name="Screenshot_2026.png").own
    assert shot(when, make="", model="", name="DSC_1.jpg").own


def test_asset_mapping_of_old_and_new_immich():
    raw = {"id": "1", "type": "VIDEO", "originalFileName": "a.mp4", "localDateTime": "2026-12-31T23:59:00.000Z", "duration": 61500,
           "exifInfo": {"exifImageWidth": 4000, "exifImageHeight": 3000, "orientation": "6", "latitude": 0, "longitude": 0}}  # fmt: skip
    a = to_asset(raw)
    assert (a.seconds, a.width, a.height, a.geo, a.day) == (61.5, 3000, 4000, False, date(2026, 12, 31))
    assert parse_seconds("0:01:01.500") == 61.5 and parse_seconds(None) == 0


def test_score_prefers_groups_over_selfies_and_open_eyes():
    def face(size, blink=0.1):
        return Face(0.3, 0.3, size, size, blink=blink, smile=0.5)

    when = datetime(2026, 1, 1)
    group = shot(when, look=Look(faces=[face(0.12), face(0.12), face(0.11)]))
    selfie = shot(when, look=Look(faces=[face(0.45)]))
    blink = shot(when, look=Look(faces=[face(0.12), face(0.12, 0.8), face(0.11)]))
    blurry = shot(when, look=Look(sharp=0.02))
    plain = shot(when, look=Look())
    assert score(group) > score(selfie) and score(group) > score(blink)
    assert score(plain) > score(blurry)
    assert score(shot(when, look=Look(), favorite=True)) > score(plain)


def picture(seed, blur=False):
    import cv2

    rng = np.random.default_rng(seed)
    img = cv2.resize(rng.integers(0, 255, (12, 16, 3), dtype=np.uint8), (1200, 900), interpolation=cv2.INTER_NEAREST)
    if blur:
        img = cv2.GaussianBlur(img, (0, 0), 25)
    return cv2.imencode(".jpg", img)[1].tobytes()


def test_selection_skips_bursts_and_duplicates(tmp_path):
    burst = [shot(datetime(2026, 5, 1, 12, 0, i)) for i in range(20)]
    others = [shot(datetime(2026, 6, i + 1, 12)) for i in range(5)]
    data = {a.id: picture(1) for a in burst} | {a.id: picture(i + 5) for i, a in enumerate(others)}
    sel = Selector(burst + others, {}, data.__getitem__, tmp_path, 100)
    chosen = sel.pick(burst + others, 5)
    assert len(chosen) == 5 and sum(a in burst for a in chosen) <= 1


def test_selection_uses_what_there_is(tmp_path):
    bad = [shot(datetime(2026, m, 1), width=640, height=480) for m in range(1, 5)]
    sel = Selector(bad, {}, lambda i: picture(int(i[1:]), blur=True), tmp_path, 100)
    assert len(sel.pick(bad, 3)) == 3


def test_unreadable_picture_is_ignored(tmp_path):
    items = [shot(datetime(2026, m, 1)) for m in range(1, 5)]
    sel = Selector(items, {}, lambda i: b"nope" if i == items[0].id else picture(int(i[1:])), tmp_path, 100)
    assert items[0] not in sel.pick(items, 4)


def test_sharpness_and_colour():
    assert analyse(picture(1)).sharp > analyse(picture(1, blur=True)).sharp
    red = np.full((20, 20, 3), (30, 30, 220), np.uint8)
    assert 20 < dominant(oklab(red))[2] < 35


def test_collage_fills_the_area_without_overlap():
    for shapes in ([(3, 4)] * 5, [(4, 3)] * 4, [(4, 3), (3, 4), (16, 9)], [(1, 1)]):
        photos = [shot(datetime(2026, 1, 1), width=w * 1000, height=h * 1000) for w, h in shapes]
        tiles = collage(photos, 900, 1000, 10)
        gaps = 1 - sum(t.w * t.h for t in tiles) / 900_000
        assert len(tiles) == len(photos) and 0 <= gaps < 0.05
        assert max(t.y + t.h for t in tiles) == pytest.approx(1000) and max(t.x + t.w for t in tiles) == pytest.approx(900)


def test_map_marks_the_visited_countries():
    m = world([(*MUNICH, 10), (*LISBON, 5)], ["DE", "PT"], 1080, 900)
    assert m.visited.count("M") >= 2 and m.land and all(0 < x < 1080 and 0 < y < 900 for x, y, _ in m.dots)


def test_country_names():
    assert code_of("United States of America") == "US" and code_of("Germany") == "DE" and code_of("Atlantis") == ""
    de, en = Texts("de"), Texts("en")
    assert de("trip_short", **de.where(["Switzerland"], True)) == "Ein paar Eindrücke aus der Schweiz"
    assert de("trip_vacation", **de.where(["Portugal", "Spain"], True)).endswith("Urlaub in Portugal und Spanien")
    assert en("trip_short", **en.where(["Netherlands"], True)).endswith("from the Netherlands")
    assert de.num(12345) == "12.345" and en.num(12345) == "12,345"


def test_languages_have_the_same_texts():
    from recap.i18n import DE, EN

    assert set(EN) - {"countries_1"} == set(DE) - {"countries_1"}


def test_birthdays_and_self():
    assert birthday_in(date(2000, 2, 29), 2026) == date(2026, 2, 28)
    assert is_self(Person("1", "Anna"), "Anna Muster") and not is_self(Person("1", "Anna Meier"), "Anna Muster")


def test_analysis_of_other_years_is_kept(tmp_path):
    looked = []

    class Fake:
        def image(self, data):
            looked.append(data)
            return np.ones(768, dtype=np.float32)

    api = SimpleNamespace(user=User("u", "a@x", "Anna"), image=lambda i, size: i)
    cfg = Config(data_dir=tmp_path)
    old, middle, new = (shot(datetime(y, 5, 1)) for y in (2024, 2025, 2026))
    (tmp_path / "vectors").mkdir()
    with (tmp_path / "vectors" / "u.npz").open("wb") as f:  # as version 1.1 left it
        np.savez(f, ids=np.array([new.id]), vectors=np.ones((1, 768), dtype=np.float16))
    assert set(job._vectors(cfg, api, 2026, [new, middle], Fake())) == {new.id, middle.id} and looked == [middle.id]
    assert set(job._vectors(cfg, api, 2025, [middle, old], Fake())) == {middle.id, old.id} and looked == [middle.id, old.id]
    (tmp_path / "vectors" / "u.npz").unlink()
    assert set(job._vectors(cfg, api, 2026, [new, middle], Fake())) == {new.id, middle.id} and len(looked) == 2


def test_which_person_is_the_user():
    people = {i: Person(i, n) for i, n in (("1", "Anna"), ("2", "Anna Muster"), ("3", "Anna Meier"), ("4", "Ben"), ("5", ""))}
    photos = [shot(datetime(2026, 1, 1), people=["3", "4"]), shot(datetime(2026, 1, 2), people=["3"]), shot(datetime(2026, 1, 3), people=["2"])]
    assert myself(photos, people, "Anna Muster") == {"2"}  # not the other Anna
    assert myself(photos, people, "Anna") == {"1"}
    assert myself(photos, {k: people[k] for k in "145"}, "Anna Muster") == {"1"}
    assert myself(photos, {k: people[k] for k in "234"}, "Anna") == {"3"}  # in most pictures
    assert myself(photos, people, "Admin") == set() == myself(photos, people, "")
    assert myself(photos, {**people, "6": Person("6", "Ich")}, "Admin") == {"6"}


def test_group_photo_shows_the_user():
    faces = Look(sharp=0.6, exposure=1, faces=[Face(0.1 + 0.2 * i, 0.4, 0.12, 0.12, sharp=0.6, blink=0.1, smile=0.8) for i in range(4)])
    others = shot(datetime(2026, 5, 1), people=["ben", "cleo", "dora"], look=faces, favorite=True, rating=5, beauty=0.9)
    unknown = shot(datetime(2026, 5, 9), group=0.9, look=faces, favorite=True, rating=5, beauty=0.9)
    mine = shot(datetime(2026, 6, 1), people=["anna", "ben", "cleo"], look=faces, beauty=0.6)
    people = {n: Person(n, n.title()) for n in ("anna", "ben", "cleo", "dora")}

    def photo(photos, user="Anna Muster"):
        story = Story(SimpleNamespace(user=User("u", "a@x", user)), None, None, photos, [], people, Selector(photos, {}, None, Path(), 0), Texts("en"), [])
        card = story._together()
        return card and card.data["photo"]

    assert photo([others, unknown, mine]) is mine
    assert photo([others, unknown]) is None
    assert photo([others, unknown, mine], "Admin") is None


def test_ai_answers():
    assert parse('<think>hm {"score": 1}</think>```json\n{"score": 8, "eyes_closed": false}\n```') == 0.8
    assert parse('{"score": 9, "unsuitable": true}') == 0
    with pytest.raises(ValueError):
        parse("nice picture")


def test_schedule():
    cfg = Config()
    assert next_run(cfg, datetime(2026, 12, 30, 17)) == datetime(2027, 1, 1, 2)
    assert next_run(cfg, datetime(2027, 1, 1, 1, 59)) == datetime(2027, 1, 1, 2)
    assert next_run(cfg, datetime(2027, 1, 1, 2)) == datetime(2028, 1, 1, 2)


@pytest.mark.parametrize("month", range(1, 13))
def test_november_and_december_are_about_their_own_year(month):
    assert recap_year(datetime(2026, month, 1, 2)) == (2026 if month in (11, 12) else 2025)


def test_cards_are_dated_before_they_are_shown():
    assert card_day(2026, date(2027, 1, 1)) == date(2026, 12, 31)
    assert card_day(2026, date(2027, 1, 9)) == date(2026, 12, 31)
    assert card_day(2026, date(2026, 11, 20)) == date(2026, 11, 19)
    assert card_day(2026, date(2026, 12, 31)) == date(2026, 12, 30)


def test_unfinished_year():
    items = [shot(datetime(2026, 11, 2, 12))]
    assert compute(2026, items, items, date(2026, 11, 20)).days == 324
    assert compute(2026, items, items, date(2026, 12, 31)).days == 365 and compute(2024, [], []).days == 366


@pytest.mark.parametrize(
    ("run", "show", "expected"),
    [
        (datetime(2027, 1, 1, 2), None, datetime(2027, 1, 1, 2)),
        (datetime(2027, 1, 1, 2), (1, 1, 8, 30), datetime(2027, 1, 1, 8, 30)),
        (datetime(2026, 12, 27, 2), (1, 1, 0, 0), datetime(2027, 1, 1, 0, 0)),
        (datetime(2026, 12, 27, 2), (12, 31, 18, 0), datetime(2026, 12, 31, 18, 0)),
        (datetime(2027, 1, 1, 2), (1, 1, 0, 0), datetime(2027, 1, 1, 2)),  # earlier than the run: right after it
    ],
)
def test_show_time(run, show, expected):
    assert show_time(Config(show_at=show), run) == expected


def test_state_and_pending_cards_survive_a_restart(tmp_path):
    cfg = Config(data_dir=tmp_path)
    State(cfg).add(2026, "u")
    assert State(cfg).has(2026, "u") and not State(cfg).has(2025, "u")
    (Pending(cfg, 2026).start("u") / "immich-recap-2026-01-cover.jpg").touch()
    assert Pending(cfg, 2026).cards("u") == []  # interrupted while drawing
    Pending(cfg, 2026).finish("u")
    assert len(Pending(cfg, 2026).cards("u")) == 1


def test_config(monkeypatch):
    monkeypatch.setenv("IMMICH_URL", "http://immich:2283/api/")
    monkeypatch.setenv("IMMICH_APIKEY", "a, b")
    monkeypatch.setenv("RECAP_USER_LANGUAGES", "Max@example.com:de")
    c = Config.from_env()
    assert c.immich_url == "http://immich:2283" and c.language_for("max@example.com") == "de" and c.language_for("a@b.c") == "en"
    assert c.api_keys == ["a", "b"] and not c.video
    assert c.run_at == (1, 1, 2, 0) and c.show_at is None
    monkeypatch.setenv("RECAP_SHOW_AT", "01-01 08:30")
    monkeypatch.setenv("RECAP_FORMAT", "Video")
    assert Config.from_env().show_at == (1, 1, 8, 30) and Config.from_env().video


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("RECAP_RUN_AT", "2 Uhr"),
        ("RECAP_FORMAT", "gif"),
        ("IMMICH_URL", ""),
        ("IMMICH_URL", "immich:2283"),
        ("IMMICH_APIKEY", ""),
        ("RECAP_MUSIC", "/no.mp3"),
        ("NTFY_URL", "https://ntfy.sh"),
    ],
)
def test_wrong_settings_are_explained(monkeypatch, name, value):
    monkeypatch.setenv("IMMICH_URL", "http://immich:2283")
    monkeypatch.setenv("IMMICH_APIKEY", "a")
    monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit, match=name):
        Config.from_env()


def test_one_broken_key_does_not_affect_the_others(monkeypatch):
    import recap.job as job
    from recap.__main__ import each_user

    class Fake:
        def __init__(self, cfg, key):
            if key == "bad":
                raise RuntimeError("the API key lacks these permissions: asset.read")
            self.user = SimpleNamespace(id=key, email=f"{key}@x", name=key)

        def close(self):
            pass

    monkeypatch.setattr(job, "Immich", Fake)
    names = []
    assert not each_user(Config(api_keys=["bad", "anna", "anna", "ben"]), lambda api: names.append(api.user.name))
    assert names == ["anna", "ben"]


def test_every_description_has_a_vector():
    clip = Clip()
    assert all(clip.text(t).shape == (768,) for t in all_texts())


@pytest.mark.parametrize(("bpm", "first"), [(92, 0.21), (120, 0.4), (128.5, 0.1)])
def test_beat(bpm, first):
    n = film.RATE * 40
    pcm = np.random.default_rng(0).normal(0, 0.002, n).astype(np.float32)
    for t in np.arange(first, 39, 60 / bpm):
        i = int(t * film.RATE)
        pcm[i : i + 600] += np.sin(np.arange(600) * 0.3) * np.exp(-np.arange(600) / 150)
    beat, phase = film.find_beat(pcm)
    assert 60 / beat == pytest.approx(bpm, abs=0.3) and phase == pytest.approx(first, abs=0.03)


def test_film(tmp_path):
    cards = []
    for i, (kind, color) in enumerate((("cover", "red"), ("collage", "green"), ("summary", "blue")), 1):
        cards.append(tmp_path / f"immich-recap-2026-{i:02}-{kind}.jpg")
        Image.new("RGB", (1440, 2560), color).save(cards[-1])
    out = tmp_path / "film.mp4"
    film.film(cards, out, "", 2026, datetime(2026, 12, 31, 23, 50), 3.8)
    video = cv2.VideoCapture(str(out))
    n = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
    assert 9 < n / 30 < 18 and video.get(cv2.CAP_PROP_FRAME_WIDTH) == 1080
    assert video.read()[1].mean(axis=(0, 1)).argmax() == 2  # BGR: red at first
    video.set(cv2.CAP_PROP_POS_FRAMES, n - 5)
    assert video.read()[1].mean(axis=(0, 1)).argmax() == 0
    assert unique(out.read_bytes()) != unique(out.read_bytes())


@pytest.mark.parametrize("beat", [0.4, 0.5, 0.66])
def test_seconds_per_card(beat):
    kinds = ["cover", *["matted"] * 10, "summary"]
    for seconds in (1, 3.8, 5.7, 12):
        lengths = film.schedule(kinds, beat, seconds)
        assert all(abs(n - max(seconds, 2 * beat)) < 2 * beat + 0.01 for n in lengths[1:-1])
        assert sum(lengths[1:-1]) / 10 == pytest.approx(max(seconds, 2 * beat), abs=0.2)
        assert lengths[0] <= max(lengths[1:-1]) <= lengths[-1]


def test_music_is_long_enough():
    lengths = {t.name[:2]: film._length(t) for t in (film.ASSETS / "music").glob("*.mp3")}
    assert lengths["03"] == pytest.approx(104, abs=1)
    assert film.pick_music("", 2027, 90).name[:2] == "03"
    assert film.pick_music("", 2027, 125).name[:2] == "01"  # the third one is too short
    assert film.pick_music("", 2027, 900).name[:2] == max(lengths, key=lengths.get)
    assert film.repeat(150, 0.2, 0.5, 120) == ""
    assert "atrim=end=144.0000,aloop=loop=-1:size=6912000" in film.repeat(150, 0.2, 0.5, 200)


def test_seconds_per_card_setting(monkeypatch):
    monkeypatch.setenv("IMMICH_URL", "http://immich:2283")
    monkeypatch.setenv("IMMICH_APIKEY", "key")
    for raw, value in (("", 5.7), ("8", 8), ("4.5", 4.5), ("4,5", 4.5)):
        monkeypatch.setenv("RECAP_CARD_SECONDS", raw)
        assert Config.from_env().card_seconds == value
    for raw in ("0", "-3", "61", "nan", "fast"):
        monkeypatch.setenv("RECAP_CARD_SECONDS", raw)
        with pytest.raises(SystemExit, match="RECAP_CARD_SECONDS"):
            Config.from_env()


def test_single_photo_never_cuts_people_off():
    def group(*xs):
        return shot(datetime(2026, 1, 1), width=3000, height=2000, look=Look(faces=[Face(x, 0.4, 0.06, 0.1) for x in xs]))

    assert photo_height(shot(datetime(2026, 1, 1), width=3000, height=2000, look=Look())) == 1150
    assert photo_height(group(0.05, 0.3, 0.6, 0.88)) == pytest.approx(720)
    assert 720 < photo_height(group(0.4, 0.5)) <= 1150


def test_a_stray_picture_does_not_split_a_trip():
    trip = stay(datetime(2026, 6, 3, 10), 9, LISBON)
    items = without(home_year(), datetime(2026, 6, 3), 9) + trip + [shot(datetime(2026, 6, 6, 23), MUNICH)]
    items.sort(key=lambda a: a.local)
    trips = find_trips(items, find_homes(items))
    assert len(trips) == 1 and len(trips[0].assets) == 45


def test_two_trips_stay_two_trips():
    assert len(trips_of(home_year() + stay(datetime(2026, 3, 3, 10), 4, LISBON) + stay(datetime(2026, 9, 3, 10), 4, LISBON))) == 2


def test_ai_judge_talks_to_an_openai_compatible_server():
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from recap.ai import Judge

    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.path, self.headers["Authorization"], json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            answer = {"choices": [{"message": {"content": '{"score": 7}'}}]} if len(seen) == 1 else {"error": "busy"}
            self.send_response(200 if len(seen) == 1 else 500)
            self.end_headers()
            self.wfile.write(json.dumps(answer).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    judge = Judge(Config(ai_url=f"http://127.0.0.1:{server.server_port}", ai_key="k", ai_model="m", ai_extra={"seed": 1}))
    assert judge.score(picture(1)) == 0.7
    path, auth, body = seen[0]
    assert (path, auth, body["model"], body["seed"]) == ("/v1/chat/completions", "Bearer k", "m", 1)
    assert body["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert [judge.score(picture(1)) for _ in range(5)] == [None] * 5
    assert len(seen) == 4 and not judge.active  # gives up after three failures in a row
    server.shutdown()


def test_one_failing_user_does_not_hold_up_the_others(monkeypatch, tmp_path):
    import recap.__main__ as main

    calls = []
    monkeypatch.setattr(main, "prepare", lambda cfg, year, day: calls.append("prepare") or len(calls) > 2)
    monkeypatch.setattr(main, "show", lambda cfg, year, day: calls.append(f"show {year} {day}") or True)
    monkeypatch.setattr(main, "_wait_until", lambda when: calls.append("wait"))
    monkeypatch.setattr(main, "wait_for_immich", lambda cfg: None)
    assert main.yearly(Config(data_dir=tmp_path), datetime(2026, 1, 1, 2))
    assert calls == ["prepare", "show 2025 2026-01-01", "wait", "prepare", "show 2025 2026-01-01"]


def test_videos_count_for_the_streak_but_not_as_photos():
    items = [shot(datetime(2026, 1, 1)), shot(datetime(2026, 1, 2)), shot(datetime(2026, 1, 2)), shot(datetime(2026, 1, 2))]
    items[2].video = items[3].video = True
    s = compute(2026, items, items)
    assert (s.photos, s.videos, s.active_days, s.busiest[1]) == (2, 2, 2, 1)


def test_every_upload_is_unique():
    exif, file = Image.Exif(), io.BytesIO()
    exif[0x010E] = "cover"
    Image.new("RGB", (32, 32), "red").save(file, "JPEG", exif=exif)
    a, b = unique(file.getvalue()), unique(file.getvalue())
    assert a != b
    copy, original = Image.open(io.BytesIO(a)), Image.open(file)
    assert copy.getexif()[0x010E] == "cover" and copy.tobytes() == original.tobytes()


def test_waits_until_immich_answers(monkeypatch):
    import recap.__main__ as main

    calls = []

    def ping(url, timeout):
        calls.append(url)
        if len(calls) < 3:
            raise httpx.ConnectError("refused")
        return httpx.Response(200)

    monkeypatch.setattr(main.httpx, "get", ping)
    monkeypatch.setattr(main.time, "sleep", lambda s: None)
    main.wait_for_immich(Config(immich_url="http://immich:2283"))
    assert calls == ["http://immich:2283/api/server/ping"] * 3


def test_notification(monkeypatch):
    monkeypatch.setenv("IMMICH_URL", "http://immich:2283")
    monkeypatch.setenv("IMMICH_APIKEY", "a")
    monkeypatch.setenv("NTFY_URL", "Ben@x.de=https://push.x.de/ntfy/ben,https://ntfy.sh/all")
    monkeypatch.setenv("NTFY_TOKEN", "tk_1")
    monkeypatch.setenv("RECAP_USER_LANGUAGES", "ben@x.de:de")
    sent, answers = [], [httpx.Response(502), httpx.Response(200), httpx.Response(200), httpx.Response(403)]
    monkeypatch.setattr(notify.httpx, "post", lambda url, **kw: sent.append((url, kw)) or answers[len(sent) - 1])
    monkeypatch.setattr(notify.time, "sleep", lambda s: None)
    cfg = Config.from_env()
    assert notify.notify(cfg, User("1", "ben@x.de", "Ben Müller"), 2026, "m1")  # works at the second attempt
    assert notify.notify(cfg, User("2", "anna@x.de", "Anna"), 2026)
    assert not notify.notify(cfg, User("2", "anna@x.de", "Anna"), 2026)  # refused: no exception, no further attempts
    assert [url for url, _ in sent] == ["https://push.x.de/ntfy", "https://push.x.de/ntfy", "https://ntfy.sh", "https://ntfy.sh"]
    german, english = sent[1][1]["json"], sent[2][1]["json"]
    assert german["topic"] == "ben" and german["title"] == "Dein Jahresrückblick 2026 ist da" and german["message"].startswith("Ben, dein Jahr")
    assert german["click"] == "immich://memory?id=m1" and english["title"] == "Your 2026 recap is ready"
    assert sent[0][1]["headers"] == {"Authorization": "Bearer tk_1"}


@pytest.mark.parametrize("failures", [0, 1, 99])
def test_card_without_preview_is_uploaded_again(failures):
    class Fake:
        user = SimpleNamespace(name="Anna")
        uploaded, deleted, memory = [], [], None

        def recap_memories(self, year):
            return []

        def recap_cards(self, year):
            return []

        def upload(self, path, when):
            self.uploaded.append((path.name, when))
            return f"id{len(self.uploaded)}"

        def wait_for_previews(self, ids):
            films = [n for n, _ in self.uploaded].count("film.mp4")
            return ids[:1] if films <= failures else []

        def delete_cards(self, ids):
            self.deleted += ids

        def create_memory(self, year, day, ids, first, days):
            self.memory = list(ids)
            return "memory"

        def create_stack(self, ids):
            assert ids == self.memory

    api = Fake()
    api.uploaded, api.deleted = [], []
    job.publish(Config(), api, 2026, [Path("film.mp4"), Path("summary.jpg")], date(2027, 1, 1))
    again = min(failures, 3)
    assert [n for n, _ in api.uploaded] == ["film.mp4", "summary.jpg"] + ["film.mp4"] * again
    assert len({t for n, t in api.uploaded if n == "film.mp4"}) == 1  # keeps its place
    assert api.memory == [f"id{2 + again}" if again else "id1", "id2"]
    assert not set(api.deleted) & set(api.memory) and len(api.deleted) == again
