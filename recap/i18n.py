"""Texts and formats. Babel covers dates, numbers, month and country names."""

from __future__ import annotations

from datetime import date

from babel import Locale
from babel.dates import format_date
from babel.numbers import format_decimal

from .concepts import Concept
from .places import code_of

EN = {
    "cover": "{name}'s year in photos", "cover_anon": "A year in photos",
    "photos": "photos", "photos_1": "photo",
    "numbers_sub": "That is {avg} every day.", "numbers_sub_low": "Taken on {days} different days.",
    "numbers_video": "Plus {n} videos, {min} minutes to watch.", "numbers_video_1": "Plus one video.",
    "month_title": "{month} was your month", "month_sub": "{n} photos, {share}% of the year.",
    "month_colors": "Every month has the colour that stands out most in its photos.",
    "push_title": "Your {year} recap is ready", "push_cards": "{name}, your year in photos is waiting for you in Immich.",
    "push_video": "{name}, the film of your year is waiting for you in Immich.",
    "push_test": "This is a test. This is how you will hear about your recap.",
    "countries_1": "One new stamp in the passport", "map_title": "You took photos in {n} countries",
    "map_title_1": "Your year in {country}", "map_sub": "At least {km} km with a camera in your pocket.",
    "top_places": "Most photos", "cities": "{n} places", "days": "{n} days", "days_1": "1 day",
    "trip_vacation": "A few impressions from your vacation in {place}", "trip_short": "A few impressions from {place}",
    "trip_meta": "{range} · {n} photos",
    "theme": "This year you focused on {theme}", "theme_2": "You also kept coming back to {theme}",
    "theme_sub": "{n} photos on {days} different days.", "theme_growth": "Last year it was {n}.",
    "people": "The people of your year", "people_1": "The person of your year", "people_sub": "{n} photos on {days} days",
    "together": "The group photo of the year", "view": "The view of the year", "birthdays": "Birthdays of your favourite people",
    "birthdays_1": "A birthday to remember",
    "turned": "turned {age}", "born": "was born", "bday_photos": "{n} photos that day", "bday_photos_1": "1 photo that day",
    "streak": "days in a row", "streak_sub": "Your longest streak ran from {a} to {b}.", "streak_total": "In total you took photos on {n} of {all} days.",
    "busiest": "{n} photos in one day", "busiest_sub": "{day} was your busiest day.",
    "clock_morning": "You are an early bird", "clock_golden": "You wait for the evening light", "clock_night": "You are a night owl",
    "clock_noon": "You like the middle of the day", "clock_day": "You shoot in broad daylight",
    "clock_sub": "Most photos were taken between {a}:00 and {b}:00.", "weekday": "{day} is your favourite day.",
    "camera": "Your camera of the year", "camera_share": "took {share}% of your photos", "camera_focal": "Favourite focal length: {f} mm",
    "camera_more": "Also in the bag",
    "trends": "Compared to {year}", "tr_photos": "Photos", "tr_videos": "Video minutes", "tr_days": "Days with photos",
    "tr_countries": "Countries", "tr_until": "Both years counted up to {day}.",
    "tr_new": "First photos ever from {places}.", "tr_theme": "More than before: {theme} ({a} → {b}).",
    "best": "The highlights", "best_fav": "Your favourites", "photo": "The photo of the year",
    "sum_photos": "photos", "sum_days": "days with photos", "sum_streak": "days in a row", "sum_countries": "countries",
    "sum_countries_1": "country", "sum_km": "km travelled", "sum_camera": "Camera", "sum_theme": "Focus", "sum_month": "Top month",
    "sum_title": "My year in photos", "sum_type": "Photographer type", "sum_cities": "places",
    "t_globe": "Globetrotter", "t_early": "Early bird", "t_golden": "Evening light hunter", "t_night": "Night owl", "t_daily": "Everyday chronicler",
    "t_people": "People person", "t_nature": "Nature lover", "t_burst": "Sprinter", "t_weekend": "Weekend photographer", "t_all": "All-rounder",
    "alt": "Immich Recap {year}",
}  # fmt: skip

DE = {
    "cover": "Das Jahr von {name} in Bildern", "cover_anon": "Ein Jahr in Bildern",
    "photos": "Fotos", "photos_1": "Foto",
    "numbers_sub": "Das sind {avg} an jedem einzelnen Tag.", "numbers_sub_low": "Aufgenommen an {days} verschiedenen Tagen.",
    "numbers_video": "Dazu {n} Videos mit {min} Minuten Laufzeit.", "numbers_video_1": "Dazu ein Video.",
    "month_title": "Der {month} war dein Monat", "month_sub": "{n} Fotos, {share} % des Jahres.",
    "month_colors": "Jeder Monat hat die Farbe, die in seinen Fotos am stärksten heraussticht.",
    "push_title": "Dein Jahresrückblick {year} ist da", "push_cards": "{name}, dein Jahr in Fotos wartet in Immich auf dich.",
    "push_video": "{name}, der Film deines Jahres wartet in Immich auf dich.",
    "push_test": "Das ist ein Test. So erfährst du, wenn dein Rückblick fertig ist.",
    "map_title": "Du hast in {n} Ländern fotografiert",
    "map_title_1": "Dein Jahr {in_country}", "map_sub": "Mindestens {km} km mit der Kamera im Gepäck.",
    "top_places": "Die meisten Fotos", "cities": "{n} Orte", "days": "{n} Tage", "days_1": "1 Tag",
    "trip_vacation": "Ein paar Eindrücke aus deinem Urlaub {in_place}", "trip_short": "Ein paar Eindrücke {from_place}",
    "trip_meta": "{range} · {n} Fotos",
    "theme": "Dein Motiv des Jahres: {theme}", "theme_2": "Und immer wieder: {theme}",
    "theme_sub": "{n} Fotos an {days} verschiedenen Tagen.", "theme_growth": "Letztes Jahr waren es {n}.",
    "people": "Die Menschen deines Jahres", "people_1": "Der Mensch deines Jahres", "people_sub": "{n} Fotos an {days} Tagen",
    "together": "Das Gruppenfoto des Jahres", "view": "Die Aussicht des Jahres", "birthdays": "Geburtstage deiner Lieblingsmenschen",
    "birthdays_1": "Ein Geburtstag zum Erinnern",
    "turned": "wurde {age}", "born": "kam zur Welt", "bday_photos": "{n} Fotos an diesem Tag", "bday_photos_1": "1 Foto an diesem Tag",
    "streak": "Tage in Folge", "streak_sub": "Deine längste Serie ging vom {a} bis zum {b}.", "streak_total": "Insgesamt hast du an {n} von {all} Tagen fotografiert.",
    "busiest": "{n} Fotos an einem Tag", "busiest_sub": "Der {day} war dein fleißigster Tag.",
    "clock_morning": "Du bist früh unterwegs", "clock_golden": "Du wartest auf das Abendlicht", "clock_night": "Du bist eine Nachteule",
    "clock_noon": "Du magst die Mitte des Tages", "clock_day": "Du fotografierst am helllichten Tag",
    "clock_sub": "Die meisten Fotos entstanden zwischen {a} und {b} Uhr.", "weekday": "Dein Lieblingstag ist der {day}.",
    "camera": "Deine Kamera des Jahres", "camera_share": "hat {share} % deiner Fotos gemacht", "camera_focal": "Liebste Brennweite: {f} mm",
    "camera_more": "Auch dabei",
    "trends": "Im Vergleich zu {year}", "tr_photos": "Fotos", "tr_videos": "Videominuten", "tr_days": "Tage mit Fotos",
    "tr_countries": "Länder", "tr_until": "Beide Jahre bis zum {day} gezählt.",
    "tr_new": "Zum ersten Mal überhaupt: Fotos aus {places}.", "tr_theme": "Mehr als früher: {theme} ({a} → {b}).",
    "best": "Die Highlights", "best_fav": "Deine Favoriten", "photo": "Das Foto des Jahres",
    "sum_photos": "Fotos", "sum_days": "Tage mit Fotos", "sum_streak": "Tage in Folge", "sum_countries": "Länder",
    "sum_countries_1": "Land", "sum_km": "km unterwegs", "sum_camera": "Kamera", "sum_theme": "Motiv", "sum_month": "Top-Monat",
    "sum_title": "Mein Jahr in Bildern", "sum_type": "Fototyp", "sum_cities": "Orte",
    "t_globe": "Immer unterwegs", "t_early": "Früh auf den Beinen", "t_golden": "Abendlicht-Fan", "t_night": "Nachteule", "t_daily": "Jeden Tag dabei",
    "t_people": "Am liebsten Menschen", "t_nature": "Naturfan", "t_burst": "Alles auf einmal", "t_weekend": "Wochenend-Fan", "t_all": "Von allem etwas",
    "alt": "Immich Recap {year}",
}  # fmt: skip

EN_THE = {"US", "NL", "GB", "PH", "AE", "BS", "MV", "DO", "SC", "GM", "CD", "CG", "CF", "KY", "FO", "MH", "SB"}

# country code -> (dative after "in", dative after "aus"); everything else has no article
DE_ARTICLE = {
    "CH": "der Schweiz", "TR": "der Türkei", "SK": "der Slowakei", "UA": "der Ukraine", "MN": "der Mongolei",
    "DO": "der Dominikanischen Republik", "CF": "der Zentralafrikanischen Republik", "CD": "der Demokratischen Republik Kongo",
    "NL": "den Niederlanden", "US": "den USA", "AE": "den Vereinigten Arabischen Emiraten", "PH": "den Philippinen",
    "MV": "den Malediven", "BS": "den Bahamas", "SC": "den Seychellen", "FO": "den Färöern", "KM": "den Komoren",
    "IR": "dem Iran", "IQ": "dem Irak", "LB": "dem Libanon", "YE": "dem Jemen", "SD": "dem Sudan", "VA": "dem Vatikan",
    "NE": "dem Niger", "TD": "dem Tschad", "SN": "dem Senegal", "OM": "dem Oman", "XK": "dem Kosovo",
}  # fmt: skip
SHORT_NAMES = {
    "en": {"US": "United States", "GB": "United Kingdom", "CZ": "Czechia", "TR": "Türkiye"},
    "de": {"US": "USA", "GB": "Großbritannien", "AE": "Emirate", "BA": "Bosnien und Herzegowina"},
}

# Immich stores English names; these are the ones German readers would trip over
DE_PLACES = {
    "Bavaria": "Bayern", "Baden-Wurttemberg": "Baden-Württemberg", "Hesse": "Hessen", "Lower Saxony": "Niedersachsen",
    "North Rhine-Westphalia": "Nordrhein-Westfalen", "Rheinland-Pfalz": "Rheinland-Pfalz", "Rhineland-Palatinate": "Rheinland-Pfalz",
    "Saxony": "Sachsen", "Saxony-Anhalt": "Sachsen-Anhalt", "Thuringia": "Thüringen", "Mecklenburg-Western Pomerania": "Mecklenburg-Vorpommern",
    "Tyrol": "Tirol", "Carinthia": "Kärnten", "Styria": "der Steiermark", "Lower Austria": "Niederösterreich", "Upper Austria": "Oberösterreich",
    "Munich": "München", "Cologne": "Köln", "Nuremberg": "Nürnberg", "Hanover": "Hannover", "Vienna": "Wien", "Zurich": "Zürich",
    "Zürich": "Zürich", "Geneva": "Genf", "Lucerne": "Luzern", "Rome": "Rom", "Milan": "Mailand", "Venice": "Venedig", "Florence": "Florenz",
    "Naples": "Neapel", "Turin": "Turin", "Tuscany": "der Toskana", "Sicily": "Sizilien", "Sardinia": "Sardinien", "Lombardy": "der Lombardei",
    "Trentino-Alto Adige": "Südtirol", "Lisbon": "Lissabon", "Prague": "Prag", "Warsaw": "Warschau", "Krakow": "Krakau", "Kraków": "Krakau",
    "Copenhagen": "Kopenhagen", "Brussels": "Brüssel", "Antwerp": "Antwerpen", "The Hague": "Den Haag", "Athens": "Athen", "Strasbourg": "Straßburg",
    "Nice": "Nizza", "Moscow": "Moskau", "Bucharest": "Bukarest", "Belgrade": "Belgrad", "Crete": "Kreta", "Balearic Islands": "den Balearen",
    "Canary Islands": "den Kanaren", "Catalonia": "Katalonien", "Andalusia": "Andalusien", "Brittany": "der Bretagne", "Normandy": "der Normandie",
    "Cairo": "Kairo", "Tokyo": "Tokio", "Singapore": "Singapur", "Havana": "Havanna", "Reykjavík": "Reykjavik",
}  # fmt: skip


class Texts:
    def __init__(self, lang: str):
        self.lang = lang
        self.table = DE if lang == "de" else EN
        self.locale = Locale(lang)

    def __call__(self, key: str, **kw) -> str:
        """Numbers are formatted for the locale; `n=1` picks the `_1` variant if there is one."""
        if kw.get("n") == 1 and f"{key}_1" in self.table:
            key += "_1"
        return self.table[key].format(**{k: self.num(v) if isinstance(v, int | float) and k != "year" else v for k, v in kw.items()})

    def pct(self, n: int, sign: bool = False) -> str:
        text = f"{n:+d}" if sign else str(n)
        return text.replace("-", "−") + (" %" if self.lang == "de" else "%")

    def num(self, n: float) -> str:
        return format_decimal(round(n) if abs(n) >= 10 or n == round(n) else round(n, 1), locale=self.locale)

    def month(self, m: int, style: str = "wide") -> str:
        return self.locale.months["stand-alone"][style][m].rstrip(".")

    def weekday(self, d: int) -> str:
        return self.locale.days["stand-alone"]["wide"][d]

    def day(self, d: date, year: bool = False) -> str:
        fmt = {"de": "d. MMMM", "en": "MMMM d"}[self.lang] + ({"de": " y", "en": ", y"}[self.lang] if year else "")
        return format_date(d, fmt, locale=self.locale)

    def span(self, a: date, b: date) -> str:
        if a == b:
            return self.day(a)
        if self.lang == "de":
            return f"{a.day}. bis {self.day(b)}" if a.month == b.month else f"{self.day(a)} bis {self.day(b)}"
        return f"{self.day(a)}–{b.day}" if a.month == b.month else f"{self.day(a)} – {self.day(b)}"

    def country(self, name: str) -> str:
        code = code_of(name)
        return SHORT_NAMES[self.lang].get(code) or self.locale.territories.get(code) or name

    def join(self, items: list[str]) -> str:
        word = {"de": "und", "en": "and"}[self.lang]
        return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {word} {items[-1]}"

    def place(self, name: str) -> str:
        """Name on its own, without an article."""
        if self.lang != "de":
            return name
        return DE_PLACES.get(name, name).removeprefix("der ").removeprefix("den ")

    def where(self, names: list[str], countries: bool) -> dict[str, str]:
        """Inflected forms for headlines: {place}, {in_place}, {from_place}."""
        if self.lang == "en":
            shown = [("the " if code_of(n) in EN_THE else "") + self.country(n) for n in names] if countries else names
            return {"place": self.join(shown)}
        if countries:
            shown = [DE_ARTICLE.get(code_of(n)) or self.country(n) for n in names]
        else:
            shown = [DE_PLACES.get(n, n) for n in names]
        text = self.join(shown)
        return {"place": text, "in_place": f"in {text}", "in_country": f"in {text}", "from_place": f"aus {text}"}

    def theme(self, c: Concept) -> str:
        return c.de if self.lang == "de" else c.en
