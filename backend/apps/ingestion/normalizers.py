"""Source text → NormalizedProduct (docs/07 F5): category map, colour family, size, currency/price, dimensions.

`normalize` raises NormalizationError(reason_code, detail); the run turns it into a DeadLetterRecord.
"""

import html
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from django.utils.html import strip_tags
from price_parser import Price

from apps.catalog.enums import ColorFamily, DimensionKey, Gender
from apps.catalog.schemas import NormalizedProduct
from apps.localization import selectors as l10n

from .enums import DeadLetterReason
from .models import CategoryMapping, MerchantSource
from .schemas import RawProductItem


class NormalizationError(Exception):
    def __init__(self, reason_code: str, detail: str = ""):
        self.reason_code, self.detail = reason_code, detail
        super().__init__(f"{reason_code}: {detail}")


def _fold(text: str) -> str:
    """Lower-case, accents removed, single spaces: 'Négro  Mate' → 'negro mate'."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", text).strip().lower()


# --- Category: the source's own text, mapped by staff in Import → Sources → Category mapping


def _category_key(text: str) -> str:
    return re.sub(r"\s*[>/|›»]\s*", " > ", _fold(text))


def category_path(source: MerchantSource, raw: str) -> str:
    wanted = _category_key(raw)
    if wanted:
        for mapping in CategoryMapping.objects.filter(source=source).select_related("category"):
            if _category_key(mapping.source_category) == wanted:
                return mapping.category.path
    raise NormalizationError(DeadLetterReason.UNKNOWN_CATEGORY, raw[:255])


# --- Colour family (multilingual vocabulary; anything else is OTHER)

_COLOURS: dict[ColorFamily, tuple[str, ...]] = {
    ColorFamily.BLACK: ("black", "noir", "schwarz", "negro", "nero", "preto", "zwart", "onyx", "jet", "ebony"),
    ColorFamily.WHITE: ("white", "blanc", "weiss", "blanco", "bianco", "branco", "ivory", "cream", "ecru", "off white"),
    ColorFamily.GREY: (
        "grey",
        "gray",
        "gris",
        "grau",
        "grigio",
        "cinza",
        "charcoal",
        "anthracite",
        "graphite",
        "slate",
    ),
    ColorFamily.BROWN: (
        "brown",
        "marron",
        "braun",
        "marrone",
        "cafe",
        "chocolate",
        "havana",
        "havane",
        "tortoise",
        "cognac",
        "tan",
        "mocha",
    ),  # fmt: skip
    ColorFamily.BEIGE: ("beige", "nude", "sand", "camel", "khaki", "taupe", "stone", "oatmeal"),
    ColorFamily.RED: (
        "red",
        "rouge",
        "rot",
        "rojo",
        "rosso",
        "vermelho",
        "burgundy",
        "bordeaux",
        "wine",
        "maroon",
        "cherry",
        "crimson",
    ),  # fmt: skip
    ColorFamily.PINK: ("pink", "rose", "rosa", "fuchsia", "magenta", "blush", "coral"),
    ColorFamily.ORANGE: ("orange", "naranja", "arancione", "laranja", "rust", "terracotta", "apricot"),
    ColorFamily.YELLOW: ("yellow", "jaune", "gelb", "amarillo", "giallo", "amarelo", "mustard", "lemon"),
    ColorFamily.GREEN: ("green", "vert", "grun", "verde", "olive", "khaki green", "mint", "emerald", "sage"),
    ColorFamily.BLUE: (
        "blue",
        "bleu",
        "blau",
        "azul",
        "blu",
        "navy",
        "marine",
        "denim",
        "teal",
        "turquoise",
        "cobalt",
        "indigo",
    ),  # fmt: skip
    ColorFamily.PURPLE: ("purple", "violet", "lila", "lilac", "morado", "viola", "roxo", "lavender", "plum", "mauve"),
    ColorFamily.GOLD: ("gold", "golden", "dore", "oro", "dourado", "brass"),
    ColorFamily.SILVER: ("silver", "argent", "silber", "plata", "argento", "prata", "chrome", "gunmetal", "steel"),
    ColorFamily.MULTI: ("multi", "multicolor", "multicolour", "multicolore", "print", "pattern", "rainbow"),
}


def color_family(raw: str) -> ColorFamily:
    """The colour word that comes last wins ('rose gold' → GOLD, 'khaki green' → GREEN); two colours joined by
    '/', '&', ',' or 'and' are MULTI."""
    text = " ".join(re.findall(r"[a-z]+", _fold(raw)))
    hits: list[tuple[int, ColorFamily]] = []
    for family, names in _COLOURS.items():
        for name in names:
            hits += [(match.end(), family) for match in re.finditer(rf"\b{re.escape(name)}\b", text)]
    families = {family for _, family in hits}
    if not families:
        return ColorFamily.OTHER
    if len(families) > 1 and re.search(r"/|&|,|\band\b|\+", _fold(raw)):
        return ColorFamily.MULTI
    return max(hits)[1]


# --- Size

_ONE_SIZE = {"one size", "onesize", "os", "o/s", "taille unique", "einheitsgrosse", "talla unica", "unica"}
_LETTER = re.compile(r"^(x{0,3}s|m|x{0,4}l|\d?xl|\d?xs)$")


def size_label(raw: str) -> str:
    folded = _fold(raw)
    if not folded:
        return ""
    if folded in _ONE_SIZE:
        return "ONE SIZE"
    compact = folded.replace(" ", "")
    if _LETTER.match(compact):
        match = re.match(r"^(\d)(x[sl])$", compact)  # 2xl → XXL
        return ("X" * (int(match.group(1)) - 1) + match.group(2)).upper() if match else compact.upper()
    return raw.strip()[:20]


# --- Gender

_GENDERS = (
    (
        Gender.KIDS,
        (
            "kid",
            "kids",
            "child",
            "children",
            "girl",
            "girls",
            "boy",
            "boys",
            "junior",
            "enfant",
            "kinder",
            "nino",
            "nina",
            "bambino",
            "baby",
        ),
    ),  # fmt: skip
    (Gender.UNISEX, ("unisex", "mixte", "unisexe")),
    (
        Gender.WOMEN,
        (
            "women",
            "woman",
            "womens",
            "female",
            "ladies",
            "lady",
            "femme",
            "femmes",
            "damen",
            "mujer",
            "donna",
            "feminino",
        ),
    ),  # fmt: skip
    (Gender.MEN, ("men", "man", "mens", "male", "homme", "hommes", "herren", "hombre", "uomo", "masculino")),
)


def gender(*texts: str) -> Gender:
    words = set(re.findall(r"[a-z]+", _fold(" ".join(texts))))
    for value, names in _GENDERS:
        if words & set(names):
            return value
    return Gender.UNISEX


# --- Money

_SYMBOLS = {"€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR", "₩": "KRW", "₺": "TRY", "zł": "PLN", "kr": "SEK"}


def money(price: str | None, currency: str) -> tuple[Decimal, str]:
    """'1.299,00 €' → (1299.00, 'EUR'). The code must be a currency known to the site (enabled or not)."""
    parsed = Price.fromstring(price or "")
    if parsed.amount is None:
        raise NormalizationError(DeadLetterReason.MISSING_PRICE, price or "")
    code = currency.strip().upper() or _SYMBOLS.get((parsed.currency or "").strip(), "")
    if not code and (parsed.currency or "").strip().upper() in l10n.currencies():
        code = (parsed.currency or "").strip().upper()
    if code not in l10n.currencies():
        raise NormalizationError(DeadLetterReason.UNKNOWN_CURRENCY, currency or parsed.currency or "")
    minor = l10n.currencies()[code].minor_units
    return parsed.amount.quantize(Decimal(1).scaleb(-minor)), code


# --- Dimensions (millimetres)

# "52□18-145", "52[]18 145", "52-18-145": lens width, bridge, temple (eyewear convention)
_EYEWEAR = re.compile(r"(?<!\d)(\d{2})\s*(?:□|◻|▢|\[\s*\]|\||x|×|-|–)\s*(\d{2})\s*(?:-|–|x|×|\s)\s*(\d{3})(?!\d)", re.I)
_KEYS = (  # first match wins, so specific names come first
    (DimensionKey.LENS_HEIGHT_MM, ("lens height", "lens h")),
    (DimensionKey.LENS_WIDTH_MM, ("lens width", "lens", "eye size", "glass width")),
    (DimensionKey.BRIDGE_MM, ("bridge",)),
    (DimensionKey.TEMPLE_MM, ("temple", "arm length", "arm")),
    (DimensionKey.FRAME_WIDTH_MM, ("frame width", "total width", "frame")),
    (DimensionKey.CASE_THICKNESS_MM, ("case thickness", "thickness")),
    (DimensionKey.CASE_DIAMETER_MM, ("case diameter", "case size", "diameter", "dial size")),
    (DimensionKey.LUG_WIDTH_MM, ("lug width", "lug")),
    (DimensionKey.STRAP_WIDTH_MM, ("strap width", "band width", "bracelet width")),
    (DimensionKey.EARRING_DROP_MM, ("drop", "earring length")),
)
_UNITS = {"mm": Decimal(1), "cm": Decimal(10), "in": Decimal("25.4"), "inch": Decimal("25.4"), '"': Decimal("25.4")}
_MEASURE = re.compile(r'(\d+(?:[.,]\d+)?)\s*(mm|cm|inch|in|")?', re.I)


def _millimetres(text: str) -> Decimal | None:
    match = _MEASURE.search(text)
    if not match:
        return None
    try:
        value = Decimal(match.group(1).replace(",", ".")) * _UNITS[(match.group(2) or "mm").lower()]
    except InvalidOperation:
        return None
    return value.quantize(Decimal("0.01")) if Decimal(0) < value < Decimal(1000) else None


def eyewear_measurements(text: str) -> dict[DimensionKey, Decimal]:
    for lens, bridge, temple in _EYEWEAR.findall(text):
        values = Decimal(lens), Decimal(bridge), Decimal(temple)
        if 30 <= values[0] <= 75 and 10 <= values[1] <= 30 and 100 <= values[2] <= 165:
            keys = (DimensionKey.LENS_WIDTH_MM, DimensionKey.BRIDGE_MM, DimensionKey.TEMPLE_MM)
            return dict(zip(keys, (value.quantize(Decimal("0.01")) for value in values), strict=True))
    return {}


def dimensions(raw: dict[str, str], *texts: str) -> dict[DimensionKey, Decimal]:
    found: dict[DimensionKey, Decimal] = {}
    for name, value in raw.items():
        found |= eyewear_measurements(value)
        label = _fold(name).replace("_", " ")
        key = next((key for key, names in _KEYS if any(alias in label for alias in names)), None)
        if key and key not in found and (mm := _millimetres(value)) is not None:
            found[key] = mm
    for text in texts:
        for measured, mm_value in eyewear_measurements(text).items():
            found.setdefault(measured, mm_value)
    return found


# --- Text and URLs


def plain_text(value: str, limit: int) -> str:
    text = html.unescape(strip_tags(value.replace("<br>", "\n").replace("</p>", "\n")))
    lines = (re.sub(r"[ \t ]+", " ", line).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)[:limit]


def allowed_url(source: MerchantSource, url: str) -> bool:
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    return parts.scheme in ("http", "https") and any(
        host == domain or host.endswith("." + domain) for domain in source.allowed_domains
    )


# --- Entry point


def normalize(*, source: MerchantSource, raw: RawProductItem) -> NormalizedProduct:
    title = plain_text(raw.title, 255)
    if not title:
        raise NormalizationError(DeadLetterReason.SCHEMA_INVALID, "title missing")
    if not allowed_url(source, raw.url):
        raise NormalizationError(DeadLetterReason.BAD_URL, raw.url[:500])
    amount, currency = money(raw.price, raw.currency)
    compare = None
    if raw.compare_at_price:
        try:
            compare_amount, compare_currency = money(raw.compare_at_price, raw.currency or currency)
            compare = compare_amount if compare_currency == currency and compare_amount > amount else None
        except NormalizationError:
            compare = None
    description = plain_text(raw.description, 20000)
    images = list(dict.fromkeys(url for url in raw.image_urls if urlsplit(url).scheme in ("http", "https")))
    return NormalizedProduct(
        source_product_id=raw.source_product_id,
        source_variant_id=raw.source_variant_id,
        product_url=raw.url,
        affiliate_url=raw.affiliate_url if raw.affiliate_url and allowed_url(source, raw.affiliate_url) else "",
        title=title,
        description=description,
        category_path=category_path(source, raw.category_path_raw),
        gender=gender(raw.gender_raw) if raw.gender_raw else gender(raw.category_path_raw, title),
        sku=raw.sku[:80],
        gtin=re.sub(r"\D", "", raw.gtin)[:14],
        color_name=raw.color_raw[:60],
        color_family=color_family(raw.color_raw),
        size_label=size_label(raw.size_raw),
        amount=amount,
        currency=currency,
        compare_at_amount=compare,
        in_stock=raw.in_stock,
        ship_countries=sorted({code.upper() for code in raw.ship_countries if l10n.country_exists(code.upper())})
        or None,
        image_urls=images,
        dimensions=dimensions(raw.dimensions_raw, title, description),
        fetched_at=raw.fetched_at,
    )
