"""Константы приложения: пути, города, категории, статусы."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
DATA = Path(os.environ.get("ZNAHIDKA_DATA", ROOT / "data"))
TZ = ZoneInfo("Europe/Kyiv")

APP_NAME = "Знахідка"
# Честный User-Agent: без личных данных владельца.
USER_AGENT = "Mozilla/5.0 (compatible; ZnahidkaBot/1.0; website check)"


@dataclass(frozen=True)
class City:
    key: str
    ru: str
    uk: str
    lat: float
    lon: float
    radius_km: float


CITIES: dict[str, City] = {
    c.key: c
    for c in [
        City("kyiv", "Киев", "Київ", 50.4501, 30.5234, 17),
        City("lviv", "Львов", "Львів", 49.8397, 24.0297, 9),
        City("odesa", "Одесса", "Одеса", 46.4775, 30.7326, 13),
        City("dnipro", "Днепр", "Дніпро", 48.4647, 35.0462, 13),
        City("kharkiv", "Харьков", "Харків", 49.9935, 36.2304, 14),
        City("zaporizhzhia", "Запорожье", "Запоріжжя", 47.8388, 35.1396, 12),
        City("vinnytsia", "Винница", "Вінниця", 49.2331, 28.4682, 8),
        City("ivano-frankivsk", "Ивано-Франковск", "Івано-Франківськ", 48.9226, 24.7111, 6),
        City("ternopil", "Тернополь", "Тернопіль", 49.5535, 25.5948, 6),
        City("lutsk", "Луцк", "Луцьк", 50.7472, 25.3254, 6),
        City("rivne", "Ровно", "Рівне", 50.6199, 26.2516, 6),
        City("khmelnytskyi", "Хмельницкий", "Хмельницький", 49.4230, 26.9871, 7),
        City("zhytomyr", "Житомир", "Житомир", 50.2547, 28.6587, 7),
        City("chernivtsi", "Черновцы", "Чернівці", 48.2915, 25.9403, 7),
        City("uzhhorod", "Ужгород", "Ужгород", 48.6208, 22.2879, 5),
        City("mukachevo", "Мукачево", "Мукачево", 48.4392, 22.7178, 4),
        City("poltava", "Полтава", "Полтава", 49.5883, 34.5514, 8),
        City("kremenchuk", "Кременчуг", "Кременчук", 49.0658, 33.4100, 8),
        City("cherkasy", "Черкассы", "Черкаси", 49.4444, 32.0598, 7),
        City("chernihiv", "Чернигов", "Чернігів", 51.4982, 31.2893, 7),
        City("sumy", "Сумы", "Суми", 50.9077, 34.7981, 7),
        City("kropyvnytskyi", "Кропивницкий", "Кропивницький", 48.5079, 32.2623, 7),
        City("mykolaiv", "Николаев", "Миколаїв", 46.9750, 31.9946, 10),
        City("kherson", "Херсон", "Херсон", 46.6354, 32.6169, 7),
        City("kryvyi-rih", "Кривой Рог", "Кривий Ріг", 47.9105, 33.3918, 15),
        City("kamianske", "Каменское", "Кам'янське", 48.5110, 34.6021, 7),
        City("bila-tserkva", "Белая Церковь", "Біла Церква", 49.7968, 30.1311, 5),
        City("brovary", "Бровары", "Бровари", 50.5110, 30.7900, 4),
        City("irpin", "Ирпень и Буча", "Ірпінь", 50.5290, 30.2320, 5),
        City("boryspil", "Борисполь", "Бориспіль", 50.3527, 30.9550, 4),
        City("vyshhorod", "Вышгород", "Вишгород", 50.5848, 30.4897, 3),
        City("kamianets-podilskyi", "Каменец-Подольский", "Кам'янець-Подільський", 48.6845, 26.5853, 5),
        City("drohobych", "Дрогобыч и Трускавец", "Дрогобич", 49.3200, 23.5070, 7),
        City("stryi", "Стрый", "Стрий", 49.2620, 23.8560, 4),
        City("kovel", "Ковель", "Ковель", 51.2150, 24.7090, 4),
        City("uman", "Умань", "Умань", 48.7484, 30.2218, 5),
        City("kolomyia", "Коломыя", "Коломия", 48.5310, 25.0400, 4),
        City("yaremche", "Яремче и Буковель", "Яремче", 48.4000, 24.4800, 12),
        City("chornomorsk", "Черноморск", "Чорноморськ", 46.3010, 30.6550, 5),
        City("oleksandriia", "Александрия", "Олександрія", 48.6690, 33.1160, 5),
        City("lubny", "Лубны", "Лубни", 50.0160, 32.9970, 4),
        City("nizhyn", "Нежин", "Ніжин", 51.0480, 31.8860, 4),
    ]
}


@dataclass(frozen=True)
class Category:
    key: str
    ru: str
    uk: str            # как бизнес называется в единственном числе, для писем
    query_uk: str      # поисковый запрос
    primary: tuple[str, ...] = ()   # taxonomy.primary в Overture
    basic: tuple[str, ...] = ()     # basic_category в Overture


CATEGORIES: dict[str, Category] = {
    c.key: c
    for c in [
        Category("beauty", "Салоны красоты", "салон краси", "салон краси",
                 primary=("beauty_salon", "hair_salon", "nail_salon", "laser_hair_removal", "hair_removal",
                          "skin_care_and_makeup", "personal_or_beauty_service", "spa", "massage_therapy",
                          "tattoo_and_piercing", "tanning_salon")),
        Category("barber", "Барбершопы", "барбершоп", "барбершоп", primary=("barber", "barber_shop")),
        Category("food", "Рестораны и кафе", "заклад харчування", "ресторан кафе",
                 basic=("restaurant", "cafe", "coffee_shop", "casual_eatery", "bar", "fast_food_restaurant",
                        "food_service", "lounge", "brewery")),
        Category("shop", "Магазины", "магазин", "магазин",
                 basic=("fashion_and_apparel_store", "hardware_home_and_garden_store", "flowers_and_gifts_store",
                        "electronics_store", "personal_care_and_beauty_store", "books_music_and_video_store",
                        "sporting_goods_store", "arts_crafts_and_hobby_store", "animal_and_pet_store",
                        "toys_and_games_store", "food_and_beverage_store", "specialty_store", "shopping",
                        "office_supply_store", "musical_instrument_and_pro_audio_store")),
        Category("fitness", "Фитнес-клубы", "спортивний клуб", "фітнес клуб",
                 basic=("gym", "fitness_studio", "sport_or_fitness_facility", "swimming_pool",
                        "sport_or_recreation_club")),
        Category("dental", "Стоматологии", "стоматологія", "стоматологія", basic=("dental_clinic",)),
        Category("medical", "Медицинские центры", "медичний центр", "медичний центр",
                 basic=("health_care", "outpatient_care_facility", "diagnostics_imaging_or_lab_service",
                        "behavioral_or_mental_health_clinic", "medical_service", "vision_or_eye_care_clinic",
                        "physical_medicine_and_rehabilitation", "primary_care_or_general_clinic")),
        Category("hotel", "Гостиницы", "готель", "готель",
                 basic=("hotel", "lodging", "private_lodging", "bed_and_breakfast", "resort")),
        Category("auto", "Автосервисы", "автосервіс", "автосервіс СТО",
                 basic=("automotive_service", "vehicle_parts_store")),
        Category("home", "Ремонт и строительство", "компанія", "ремонт будівництво послуги",
                 basic=("home_service", "building_or_construction_service", "design_service", "laundry_service")),
        Category("education", "Курсы и школы", "навчальний центр", "курси навчальний центр",
                 basic=("specialty_school", "educational_service", "family_service"),
                 primary=("preschool",)),
        Category("events", "Праздники и фото", "студія", "організація свят фотостудія",
                 basic=("event_or_party_service", "media_service", "event_venue")),
        Category("other", "Другие компании", "компанія", "послуги для бізнесу",
                 basic=("professional_service", "legal_service", "attorney_or_law_firm", "real_estate_service",
                        "travel_service", "animal_or_pet_service", "printing_service", "manufacturer",
                        "rental_service", "financial_service", "b2b_service")),
    ]
}

STATUSES: dict[str, str] = {
    "new": "Новый клиент",
    "first_sent": "Первое сообщение отправлено",
    "waiting": "Ожидается ответ",
    "negotiating": "Ведутся переговоры",
    "interested": "Заинтересован",
    "declined": "Клиент отказался",
    "won": "Сделка заключена",
}

SITE_STATUSES: dict[str, str] = {
    "none": "Нет сайта",
    "social": "Только соцсети",
    "dead": "Сайт не открывается",
    "outdated": "Сайт устарел",
    "ok": "Сайт в порядке",
    "unknown": "Не проверен",
}
# Какие состояния сайта делают компанию потенциальным клиентом.
SITE_LEAD = ("none", "social", "dead", "outdated")

SOURCES: dict[str, str] = {
    "open": "Открытая база бизнесов",
    "google": "Google Maps",
    "web": "Поиск в интернете",
    "olx": "OLX",
    "instagram": "Instagram",
    "facebook": "Facebook",
    "catalogs": "Бизнес-каталоги",
    "manual": "Добавлен вручную",
}

CHANNELS: dict[str, str] = {
    "email": "Email",
    "telegram": "Telegram",
    "instagram": "Instagram",
    "facebook": "Facebook Messenger",
    "viber": "Viber",
    "whatsapp": "WhatsApp",
    "olx": "OLX",
}
