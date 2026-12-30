"""What the tool can recognise in pictures. Run tools/build_concepts.py after changing any text.

Every picture is assigned to its best matching concept, so the list also needs plain everyday subjects:
they keep "sunset" from swallowing everything that is merely orange.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Concept:
    key: str
    prompts: tuple[str, ...]
    en: str = ""  # noun used in headlines; empty = never becomes a theme
    de: str = ""
    nature: bool = False
    junk: bool = False
    appeal: float = 1.0  # how much a focus on this says about a year


def _c(key, prompts, en="", de="", **kw) -> Concept:
    return Concept(key, tuple(prompts.split("|")), en, de, **kw)


CONCEPTS: list[Concept] = [
    _c("sunset", "a sunset|the sky at sunset over the horizon|a sunrise with orange sky", "sunsets", "Sonnenuntergänge", nature=True, appeal=1.4),
    _c("beach", "a beach with sand and sea|waves on the shore", "beaches", "Strände", nature=True, appeal=1.2),
    _c("sea", "the open sea|a rocky coast by the ocean", "the sea", "das Meer", nature=True, appeal=1.2),
    _c("lake", "a lake|a river in the countryside", "lakes and rivers", "Seen und Flüsse", nature=True, appeal=1.2),
    _c("waterfall", "a waterfall", "waterfalls", "Wasserfälle", nature=True, appeal=1.4),
    _c("mountain", "mountains|a mountain landscape with peaks|a view from a mountain summit", "mountains", "Berge", nature=True, appeal=1.3),
    _c("forest", "a forest|a path through the woods|tall trees", "forests", "Wälder", nature=True, appeal=1.2),
    _c("autumn", "colourful autumn leaves|trees with orange foliage in fall", "autumn colours", "Herbstfarben", nature=True, appeal=1.3),
    _c("snow", "a snowy winter landscape|snow covered trees", "snowy days", "Schneetage", nature=True, appeal=1.3),
    _c("fields", "fields and meadows in the countryside|a green rural landscape", "open countryside", "weite Landschaften", nature=True),
    _c("flowers", "a close-up of a flower|blooming flowers in a garden", "flowers", "Blumen", nature=True, appeal=1.2),
    _c("insect", "a macro photo of an insect|a butterfly|a bee on a flower", "insects up close", "Insekten ganz nah", nature=True, appeal=1.4),
    _c("sky", "clouds in the sky|a rainbow", "clouds and skies", "Wolken und Himmel", nature=True, appeal=1.1),
    _c("stars", "the night sky with stars|the milky way|northern lights|the moon in the night sky", "the night sky", "der Nachthimmel", nature=True, appeal=1.5),
    _c("desert", "a desert with sand dunes|a canyon", "deserts", "Wüsten", nature=True, appeal=1.4),
    _c("dog", "a dog|a puppy", "dogs", "Hunde", appeal=1.3),
    _c("cat", "a cat|a kitten", "cats", "Katzen", appeal=1.3),
    _c("bird", "a bird|a bird in flight", "birds", "Vögel", nature=True, appeal=1.4),
    _c("horse", "a horse|a person riding a horse", "horses", "Pferde", appeal=1.3),
    _c("wildlife", "a wild animal|an animal in a zoo|cows or sheep on a pasture", "animals", "Tiere", nature=True, appeal=1.2),
    _c("fish", "fish in an aquarium|an underwater photo of a coral reef", "life underwater", "die Unterwasserwelt", nature=True, appeal=1.4),
    _c("food", "a plate of food|a meal in a restaurant|homemade food", "good food", "gutes Essen"),
    _c("cake", "a cake|a dessert|pastries and cookies", "cakes and sweets", "Kuchen und Süßes", appeal=1.1),
    _c("drinks", "a cup of coffee|a cocktail|a glass of beer or wine", "coffee and drinks", "Kaffee und Drinks"),
    _c("city", "a city street|a city skyline|a town square with buildings", "city streets", "Städte"),
    _c("citynight", "a city at night with lights|a street at night", "cities at night", "Städte bei Nacht", appeal=1.3),
    _c("architecture", "the facade of a building|modern architecture|a historic building", "architecture", "Architektur", appeal=1.1),
    _c("church", "a church|a cathedral interior|a temple", "churches and temples", "Kirchen und Tempel", appeal=1.2),
    _c("castle", "a castle|ancient ruins", "castles and ruins", "Burgen und Ruinen", appeal=1.3),
    _c("bridge", "a bridge", "bridges", "Brücken", appeal=1.2),
    _c("art", "a painting in a museum|a sculpture|street art graffiti", "art", "Kunst", appeal=1.2),
    _c("concert", "a concert with stage lights|a band playing on stage", "live music", "Livemusik", appeal=1.4),
    _c("fireworks", "fireworks in the night sky", "fireworks", "Feuerwerk", appeal=1.2),
    _c("christmas", "a decorated christmas tree|a christmas market", "Christmas", "Weihnachten"),
    _c("wedding", "a wedding|a bride and groom", "weddings", "Hochzeiten", appeal=1.3),
    _c("party", "people celebrating at a party|people dancing", "parties", "Partys", appeal=1.1),
    _c("sport", "people doing sports|a football match|athletes in a race", "sport", "Sport", appeal=1.2),
    _c("bicycle", "a bicycle|a person riding a bike", "bike rides", "Radtouren", appeal=1.3),
    _c("hiking", "people hiking with backpacks|a hiking trail", "hikes", "Wanderungen", nature=True, appeal=1.3),
    _c("skiing", "people skiing|a ski slope", "days on skis", "Skitage", appeal=1.3),
    _c("camping", "a tent at a campsite|a campfire", "camping", "Camping", appeal=1.3),
    _c("boat", "a boat on the water|sailing boats in a harbour", "boats", "Boote", appeal=1.2),
    _c("train", "a train|a railway station|a tram", "trains", "Züge", appeal=1.4),
    _c("plane", "an airplane|the view from an airplane window", "flying", "Flugzeuge", appeal=1.2),
    _c("car", "a car|a motorcycle", "cars", "Autos", appeal=1.2),
    _c("baby", "a baby|a newborn child"),
    _c("child", "a child playing|kids on a playground"),
    _c("portrait", "a portrait of a person|a person smiling at the camera"),
    _c("selfie", "a selfie|a person taking a selfie at arm's length"),
    _c("group", "a group of people posing together|friends or family together"),
    _c("people", "people sitting at a table indoors|people talking"),
    _c("indoor", "a living room|the interior of a house"),
    _c("plants", "a houseplant|vegetables in a garden bed", "the garden", "der Garten"),
    _c("craft", "a handmade craft project|a workbench with tools", "making things", "Selbstgemachtes", appeal=1.3),
    _c("object", "a photo of an object on a table|a product photo", junk=False),
    _c("screenshot", "a screenshot of a phone app|a screenshot of a website|a computer screen with text", junk=True),
    _c("document", "a photo of a paper document with text|a handwritten note|a page of a book", junk=True),
    _c("receipt", "a receipt|an invoice|a price tag|a barcode or qr code", junk=True),
    _c("card", "an identity card|a passport|a credit card|a ticket", junk=True),
    _c("whiteboard", "a whiteboard with writing|a presentation slide|a diagram", junk=True),
    _c("meme", "a meme with text|a cartoon image with a caption|a greeting card image with text", junk=True),
    _c("label", "a product label with small print|an electricity meter|a cable or electronic part|a serial number", junk=True),
    _c("accident", "an accidental photo of the floor|a completely black photo|a finger covering the lens", junk=True),
    _c("medical", "a wound or skin rash|a medical x-ray|a hospital bed", junk=True),
    _c("nude", "a naked person|a person in underwear", junk=True),
]  # fmt: skip

BY_KEY = {c.key: c for c in CONCEPTS}
PEOPLE_KEYS = {"baby", "child", "portrait", "selfie", "group", "people", "party", "wedding"}
GROUP_KEYS = {"group", "party", "wedding", "people"}

# Pairs (good, bad); the picture is scored by which side it is closer to.
BEAUTY = [
    ("a beautiful, professional photograph", "a bad amateur snapshot"),
    ("a sharp, well-lit photo", "a blurry, dark photo"),
    ("a stunning award-winning picture with great composition", "a boring, cluttered, badly framed picture"),
    ("a photo worth framing", "a photo to delete"),
]
WEATHER = [
    ("a photo taken outdoors on a sunny day with blue sky", "a photo taken outdoors on a rainy, grey, overcast day"),
    ("bright sunshine", "gloomy bad weather"),
]
