"""Проверка сообщений перед отправкой.

Два уровня:
  1. Локальный: словарь украинского языка (без интернета), словарь русского для поиска русизмов,
     правила пунктуации и правила содержания (цены, подстановки, представление, право отказаться).
  2. AI-редактор: грамматика, логика, естественность. Исправляет текст, после чего локальный
     уровень проверяет исправленный вариант ещё раз.

Сообщение с ошибками отправить нельзя: канал сверяет отпечаток проверенного текста.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Literal

import pymorphy3
from pydantic import BaseModel

from . import config

CHECKS = ("spelling", "grammar", "punctuation", "logic", "naturalness", "policy")

WORD = re.compile(r"[А-Яа-яЁёЄєІіЇїҐґ]+(?:['’ʼ`‘][А-Яа-яЁёЄєІіЇїҐґ]+)*(?:-[А-Яа-яЄєІіЇїҐґ'’ʼ]+)*")
APOSTROPHES = str.maketrans({"’": "'", "ʼ": "'", "`": "'", "‘": "'"})
LATIN_TWINS = str.maketrans("aceiopxyABCEHIKMOPTX", "асеіорхуАВСЕНІКМОРТХ")

# Термины, которых нет в словаре 2022 года, но которые нормальны в деловой переписке.
IT_WORDS = {
    "лендінг", "лендінгу", "лендінги", "лендінгів", "лендінгом", "лендінгах", "вебстудія", "вебстудії", "вебстудію",
    "вебсторінка", "вебсторінки", "вебсторінку", "вебдизайн", "вебдизайну", "веброзробка", "веброзробки",
    "веброзробкою", "веброзробку", "вебдизайнер", "вебадреса", "месенджер", "месенджера", "месенджері", "месенджери",
    "месенджерах", "інстаграм", "інстаграмі", "інстаграму", "фейсбук", "фейсбуці", "фейсбуку", "телеграм", "телеграмі",
    "вайбер", "вайбері", "ватсап", "гугл", "гуглі", "дзвінок-знайомство", "онлайн-запис", "онлайн-запису", "хостинг",
    "хостингу", "неактуальна", "неактуально", "неактуальний", "неактуальне", "портфоліо", "юзабіліті", "бекенд", "фронтенд",
}

# Частые слова, пропущенные в словаре. Найдены сверкой с 24 тысячами слов украинских статей.
COMMON = {"ще", "вже", "теж", "уже", "немає", "нема", "немаємо", "неначе", "їм", "ім"}

# Русизмы и канцеляризмы, которые словарь пропускает. Шаблон -> правильный вариант.
CALQUES: list[tuple[str, str]] = [
    (r"прийма\w+ участь", "брати участь"), (r"прийня\w+ участь", "взяти участь"),
    (r"на протязі", "протягом"), (r"слідуюч\w+", "наступний"), (r"в якості", "як"),
    (r"по крайній мірі", "принаймні"), (r"у?в? ?залежності від", "залежно від"), (r"так як", "оскільки"),
    (r"являється", "є"), (r"являються", "є"), (r"співпада\w+", "збігатися"), (r"вибачаюсь|вибачаюся", "перепрошую"),
    (r"сам(?:ий|а|е|і) (?:кращ|краш|дешев|дорог|популярн)\w+", "найкращий, найдешевший"),
    (r"більш (?:кращ|гірш|дешевш|дорожч)\w+", "кращий, дешевший (без «більш»)"),
    (r"заказ\w*", "замовлення, замовити"), (r"скидк\w+", "знижка"), (r"получ\w+", "отримати"),
    (r"конечно", "звичайно"), (r"міроприємств\w+", "захід"), (r"на рахунок (?:вашого|сайту|ціни|вартості)", "щодо"),
    (r"любий (?:сайт|час|день|момент|варіант)", "будь-який"), (r"любе питання", "будь-яке питання"),
    (r"дякую вас", "дякую вам"), (r"прошу вибачення", "перепрошую"), (r"задава\w+ питання", "ставити запитання"),
    (r"задати питання", "поставити запитання"), (r"відправля\w+ на пошту", "надсилати на пошту"),
    (r"має місце бути", "є"), (r"включа\w+ в себе", "містити, охоплювати"), (r"з приводу", "щодо"),
    (r"не дивлячись на", "незважаючи на"), (r"у відповідності з", "відповідно до"), (r"на сьогоднішній день", "сьогодні, нині"),
    (r"відміт\w+, що", "зазначити, що"), (r"окрім цього", "крім цього"), (r"рахую, що", "вважаю, що"),
]
CALQUES_RE = [(re.compile(rf"(?<!\w)(?:{p})(?!\w)", re.I), fix) for p, fix in CALQUES]

ABBR = {"грн", "тис", "млн", "год", "хв", "вул", "просп", "обл", "напр", "тощо", "ін", "шт", "дн", "тел", "ст", "ооо", "тов", "фоп", "сто", "км", "дол"}
ALPHABET = "абвгґдеєжзиіїйклмнопрстуфхцчшщьюя'"


@lru_cache(maxsize=1)
def _uk():
    return pymorphy3.MorphAnalyzer(lang="uk")


@lru_cache(maxsize=1)
def _ru():
    return pymorphy3.MorphAnalyzer(lang="ru")


def warm_up() -> None:
    known("сайт")
    _ru()


@lru_cache(maxsize=20000)
def known(word: str) -> bool:
    return bool(_uk().dictionary.word_is_known(word))


@lru_cache(maxsize=5000)
def _known_ru(word: str) -> bool:
    return bool(_ru().dictionary.word_is_known(word))


# Словарь знает и «звязок», и «зв'язок», поэтому частые ошибки перечислены явно:
# общее правило ложно срабатывает на «бюджет», «бюро», «духмяний».
NO_APOSTROPHE = re.compile(
    r"^(?:.{0,6}?(?:в(?=яз)|в(?=яж)|об(?=єк)|об(?=єдн)|об(?=їзд)|об(?=єм)|суб(?=єк)|з(?=єдн)|з(?=ясу)|з(?=явл)|з(?=явит)|з(?=їзд)"
    r"|п(?=ютер)|п(?=ят(?:ь|и|о|н|у|і|е|д|с))|дев(?=ят)|пам(?=ят)|від(?=їзд)|під(?=їзд)|в(?=їзд)|роз(?=їзд)|роз(?=єм))"
    r"|ім(?=я$|ені$|ям$)|сім(?=я$|ї$|ю$|єю$|ям|ях|ї)|здоров(?=я)|подвір(?=я)|м(?=як|яс|яч|ят)|інтерв(?=ю)|кав(?=яр)|кар(?=єр)|прем(?=єр)|матір(?=ю)|кур(?=єр)|бар(?=єр))"
)


def _missing_apostrophe(word: str) -> str | None:
    m = NO_APOSTROPHE.match(word)
    if not m or "'" in word:
        return None
    candidate = word[: m.end()] + "'" + word[m.end():]
    return candidate if known(candidate) else None


@lru_cache(maxsize=2000)
def suggest(word: str) -> tuple[str, ...]:
    """Варианты на расстоянии одной правки, частые словоформы вперёд."""
    out: list[str] = []
    splits = [(word[:i], word[i:]) for i in range(len(word) + 1)]
    variants = (
        [a + b[1] + b[0] + b[2:] for a, b in splits if len(b) > 1]
        + [a + c + b[1:] for a, b in splits if b for c in ALPHABET]
        + [a + b[1:] for a, b in splits if b]
        + [a + c + b for a, b in splits for c in ALPHABET]
    )
    for v in dict.fromkeys(variants):
        if v != word and known(v):
            out.append(v)
    out.sort(key=lambda w: -max((p.score for p in _uk().parse(w)[:1]), default=0))
    return tuple(out[:3])


class Issue(BaseModel):
    check: Literal["spelling", "grammar", "punctuation", "logic", "naturalness", "policy"]
    level: Literal["error", "warning"]
    fragment: str
    message: str
    suggestion: str = ""


@dataclass
class Context:
    """Что проверяющий знает о сообщении."""
    kind: str = "reply"                       # first | followup | reply | manual
    names: set[str] = field(default_factory=set)   # слова, которые нельзя считать опечаткой
    company_name: str = ""
    sender_name: str = ""
    min_price: int = 0
    max_price: int = 0
    currency: str = "UAH"


class Report(BaseModel):
    ok: bool
    engine: Literal["dictionary", "ai"]
    checks: dict[str, Literal["pass", "warn", "fail", "skipped"]]
    issues: list[Issue]
    fixed: list[Issue] = []      # что исправлено автоматически
    text: str


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.strip().encode()).hexdigest()


def tokens(*texts: str) -> set[str]:
    out: set[str] = set()
    for text in texts:
        for w in WORD.findall(text or ""):
            w = w.translate(APOSTROPHES).lower()
            out.add(w)
            out.update(w.split("-"))
    return out


# --- автоисправление безусловных ошибок --------------------------------------
def tidy(text: str) -> tuple[str, list[Issue]]:
    fixed: list[Issue] = []

    def sub(pattern: str, repl, src: str, message: str, check: str = "punctuation", flags: int = 0) -> str:
        found = re.search(pattern, src, flags)
        if not found:
            return src
        new = re.sub(pattern, repl, src, flags=flags)
        if new != src:
            changed = next((m.group(0) for m in re.finditer(pattern, src, flags)
                            if (repl(m) if callable(repl) else None) != m.group(0)), found.group(0))
            fixed.append(Issue(check=check, level="warning", fragment=changed.strip()[:40] or "␣", message=message))
        return new

    t = text.replace("\r\n", "\n").replace("\u00a0", " ").strip()

    def twins(m: re.Match) -> str:
        w = m.group(0)
        if re.search(r"[A-Za-z]", w) and re.search(r"[А-Яа-яЄєІіЇїҐґ]", w):
            swapped = w.translate(LATIN_TWINS)
            if not re.search(r"[A-Za-z]", swapped):
                return swapped
        return w

    t = sub(r"[A-Za-zА-Яа-яЄєІіЇїҐґ']+", twins, t, "латинские буквы внутри украинского слова", "spelling")
    t = sub(r"[ \t]{2,}", " ", t, "двойной пробел")
    t = sub(r"[ \t]+\n", "\n", t, "пробел в конце строки")
    t = sub(r"\n{3,}", "\n\n", t, "лишние пустые строки")
    t = sub(r" +([,.;:!?…])(?!\w)", r"\1", t, "пробел перед знаком препинания")
    t = sub(r"(?<=[А-Яа-яЄєІіЇїҐґ]),(?=[А-Яа-яЄєІіЇїҐґ])", ", ", t, "нет пробела после запятой")
    t = sub(r"([!?])\1+", r"\1", t, "повтор знака")
    t = sub(r",{2,}", ",", t, "повтор запятой")
    t = sub(r"(?<!\w)\"([^\"\n]+)\"(?!\w)", r"«\1»", t, "кавычки «ёлочки» вместо прямых")
    t = sub(r"(?<=\w) - (?=\w)", " — ", t, "тире вместо дефиса")
    return t, fixed


# --- локальная проверка -------------------------------------------------------
def check_local(text: str, ctx: Context) -> list[Issue]:
    issues: list[Issue] = []

    def add(check: str, level: str, fragment: str, message: str, suggestion: str = "") -> None:
        if not any(i.fragment == fragment and i.check == check for i in issues):
            issues.append(Issue(check=check, level=level, fragment=fragment, message=message, suggestion=suggestion))

    if not text.strip():
        add("logic", "error", "", "Пустое сообщение")
        return issues

    masked = re.sub(r"(https?://\S+|\S+@\S+\.\S+|@\w+)", lambda m: " " * len(m.group(0)), text)
    allowed = {n.translate(APOSTROPHES).lower() for n in ctx.names} | IT_WORDS | COMMON

    # Названия в кавычках не проверяем: это имена собственные.
    quoted = tokens(*re.findall(r"«([^»]+)»", masked))

    for m in WORD.finditer(masked):
        raw = m.group(0)
        word = raw.translate(APOSTROPHES).lower()
        if len(word) == 1 or word in allowed or word in quoted:
            continue
        if re.search(r"[ыъэё]", word):
            add("spelling", "error", raw, "Русская буква в слове")
            continue
        fix = _missing_apostrophe(word)
        if fix:
            add("spelling", "error", raw, "Пропущен апостроф", fix)
            continue
        parts = [p for p in word.split("-") if len(p) > 1]
        unknown = [p for p in (parts if "-" in word and not known(word) else [word]) if not known(p) and p not in allowed]
        if not unknown:
            continue
        before = masked[: m.start()].rstrip()
        sentence_start = not before or before[-1] in ".!?…\n:«" or masked[: m.start()].endswith("\n")
        if raw[0].isupper() and not sentence_start:
            add("spelling", "warning", raw, "Слова нет в словаре, похоже на имя или название")
            continue
        if all(_known_ru(u) for u in unknown):
            add("spelling", "error", raw, "Русское слово", ", ".join(suggest(unknown[0])))
        elif masked[m.end(): m.end() + 1] == "." and word in ABBR:
            continue
        else:
            level = "warning" if raw[0].isupper() else "error"
            add("spelling", level, raw, "Слова нет в словаре украинского языка", ", ".join(suggest(unknown[0])))

    for pattern, fix in CALQUES_RE:
        m = pattern.search(masked)
        if m:
            add("naturalness", "error", m.group(0), "Русизм или калька", fix)

    # Пунктуация
    for m in re.finditer(r"\s([,;:!?])", masked):
        add("punctuation", "error", m.group(0), "Пробел перед знаком препинания")
    for m in re.finditer(r"(\w+),(?=[А-Яа-яЄєІіЇїҐґ])", masked):
        add("punctuation", "error", m.group(0), "Нет пробела после запятой")
    if masked.count("«") != masked.count("»") or masked.count("(") != masked.count(")"):
        add("punctuation", "error", "« » ( )", "Незакрытые кавычки или скобки")
    last = text.strip().splitlines()[-1].strip()
    if last and last[-1] not in ".!?…)»" and not re.search(r"(https?://\S+|\d)$", last) and ctx.kind != "manual":
        add("punctuation", "error", last[-20:], "Нет знака в конце последнего предложения")
    for m in re.finditer(r"([.!?…])\s+([а-яєіїґ]\w*)", masked):
        prev = re.search(r"(\w+)[.!?…]$", masked[: m.start() + 1])
        if not (prev and (prev.group(1).lower() in ABBR or prev.group(1).isdigit())):
            add("punctuation", "error", m.group(0).strip(), "Предложение начинается с маленькой буквы")
    for m in re.finditer(r"([а-яєіїґ']+) (але|щоб|якщо|який|яка|яке|які|тому що|оскільки|адже)\b", masked, re.I):
        if m.group(1).lower() not in {"і", "й", "та", "а", "або", "чи", "навіть", "тільки", "лише", "саме", "для", "до", "у", "в",
                                      "на", "про", "з", "із", "за", "що", "по", "від", "без", "через", "під", "над", "при", "тоді"}:
            add("punctuation", "warning", m.group(0), "Вероятно, нужна запятая перед союзом")

    # Содержание
    for ph in re.findall(r"\{[^{}]*\}|\[[^\]]*\]", text):
        add("policy", "error", ph, "Незаполненная подстановка")
    if text.count("!") > 3:
        add("naturalness", "warning", "!", "Слишком много восклицательных знаков")
    caps = [w for w in re.findall(r"\b[А-ЯЄІЇҐ]{4,}\b", masked) if w.lower() not in allowed and w.lower() not in quoted]
    if len(caps) > 1:
        add("naturalness", "warning", caps[0], "Слова заглавными буквами читаются как крик")
    if ctx.kind in ("first", "followup"):
        limit = 1100 if ctx.kind == "first" else 600
        if len(text) > limit:
            add("naturalness", "warning", f"{len(text)} знаков", f"Для такого сообщения лучше не больше {limit}")
        if ctx.company_name and not (tokens(ctx.company_name) <= tokens(text) or ctx.company_name.lower() in text.lower()):
            add("policy", "error", ctx.company_name, "Не указано, какую компанию вы представляете")
        if not re.search(r"не (?:актуальн|цікав|турбуват|турбу|писат)\w*|неактуальн\w*|відмов\w+|відписа\w+", text, re.I):
            add("policy", "error", "", "Нет фразы, что можно отказаться от сообщений (этого требует закон)")

    if ctx.max_price:
        for value, fragment in prices(text, ctx.currency):
            if value < ctx.min_price or value > ctx.max_price:
                add("policy", "error", fragment, f"Цена вне ваших границ {ctx.min_price}–{ctx.max_price}")
    return issues


CURRENCY = {"UAH": r"грн|гривень|гривні|гривня|₴|uah", "USD": r"\$|usd|долар\w*|дол", "EUR": r"€|eur|євро"}


def prices(text: str, currency: str) -> list[tuple[int, str]]:
    """Все суммы в валюте проекта: «15 000 грн», «15–30 тис. грн», «$500»."""
    cur = CURRENCY[currency]
    num = r"(\d[\d  .,]*\d|\d)"
    out: list[tuple[int, str]] = []

    def value(raw: str, thousand: bool) -> int:
        clean = re.sub(r"[  ]", "", raw)
        if re.fullmatch(r"\d{1,3}([.,]\d{3})+", clean):
            clean = re.sub(r"[.,]", "", clean)
        number = float(clean.replace(",", ".")) if clean.replace(",", ".").count(".") <= 1 else 0
        return int(number * (1000 if thousand else 1))

    pattern = re.compile(rf"(?:{num}\s*(тис\.?|тисяч\w*)?\s*(?:[-–—]|до)\s*)?{num}\s*(тис\.?|тисяч\w*)?\s*(?:{cur})(?!\w)", re.I)
    for m in pattern.finditer(text):
        thousand = bool(m.group(4))
        out.append((value(m.group(3), thousand), m.group(0)))
        if m.group(1):
            out.append((value(m.group(1), thousand or bool(m.group(2))), m.group(0)))
    if currency in ("USD", "EUR"):
        for m in re.finditer(rf"[{'$' if currency == 'USD' else '€'}]\s*{num}", text):
            out.append((value(m.group(1), False), m.group(0)))
    return out


def summarize(text: str, issues: list[Issue], fixed: list[Issue], engine: str) -> Report:
    checks: dict[str, str] = {}
    for c in CHECKS:
        mine = [i for i in issues if i.check == c]
        if any(i.level == "error" for i in mine):
            checks[c] = "fail"
        elif mine:
            checks[c] = "warn"
        else:
            # Без AI грамматику и логику никто не проверял: говорим об этом честно.
            checks[c] = "skipped" if engine == "dictionary" and c in ("grammar", "logic") else "pass"
    return Report(ok="fail" not in checks.values(), engine=engine, checks=checks, issues=issues, fixed=fixed, text=text)


def review_local(text: str, ctx: Context) -> Report:
    cleaned, fixed = tidy(text)
    return summarize(cleaned, check_local(cleaned, ctx), fixed, "dictionary")


async def review(text: str, ctx: Context, *, rewrite: bool = True) -> Report:
    """Полная проверка. rewrite=False: только показать замечания, текст пользователя не менять."""
    from . import ai

    base = review_local(text, ctx)
    if not ai.available():
        return base
    current, fixed = base.text, list(base.fixed)
    pending = base.issues
    for _ in range(2):
        edit = await ai.proofread(current, pending, ctx)
        if edit is None:                       # AI недоступен: остаёмся на локальной проверке
            return summarize(current, check_local(current, ctx), fixed, "dictionary")
        if not rewrite:
            found = [Issue(check=i.check, level="error", fragment=i.fragment, message=i.message, suggestion=i.suggestion)
                     for i in edit.issues]
            local = check_local(current, ctx)
            return summarize(current, _merge(local, found, edit.confirmed_words), fixed, "ai")
        fixed += [Issue(check=i.check, level="warning", fragment=i.fragment, message=i.message, suggestion=i.suggestion)
                  for i in edit.issues]
        current, more = tidy(edit.corrected_text)
        fixed += more
        pending = _merge(check_local(current, ctx), [], edit.confirmed_words)
        if not any(i.level == "error" for i in pending):
            break
    return summarize(current, pending, fixed, "ai")


def _merge(local: list[Issue], ai_issues: list[Issue], confirmed: list[str]) -> list[Issue]:
    """Слово, которого нет в словаре, но которое редактор подтвердил, становится предупреждением."""
    ok_words = tokens(*confirmed)
    out: list[Issue] = []
    for i in local:
        if i.check == "spelling" and i.level == "error" and i.message.startswith("Слова нет") and tokens(i.fragment) <= ok_words:
            i = i.model_copy(update={"level": "warning", "message": "Нет в словаре, но редактор подтвердил написание"})
        out.append(i)
    return out + ai_issues
