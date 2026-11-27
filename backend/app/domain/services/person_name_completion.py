"""Recover an Apollo-censored surname from signals the row already carries.

Apollo's bulk people SEARCH censors last names on locked rows, so rosters
fill with bare first names ("Alfredo"). The paid people/match unlocks the
full name but costs ~1 credit per person — yet the same row often spells the
surname out for free: the LinkedIn slug (/in/alfredo-montoya-9a8b) and the
corporate email (amontoya@promesa.com.ec) both encode it.

This module derives that surname under STRICT rules, because a wrong surname
stapled onto a real contact is worse than a missing one:

* only rows whose name is a single token are candidates — a 2+ token name is
  already an identity and is never rewritten;
* a signal must be anchored to the known first name (slug starts with it,
  email local-part starts with it or with its initial) or it is ignored;
* when LinkedIn and email both answer, they must agree on the surname —
  a disagreement means at least one of them is not this person, so neither
  can be trusted and the answer is None.

It is also the shared home of the name-extension logic the per-person match
uses (``extends_name``): both features are the same judgement — "does this
fuller name still name the same human?" — and keeping two copies would let
them drift apart.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import unquote

# Consumer mailbox providers. Corporate naming conventions (initial+surname,
# first.last) are what make an email local-part evidence of a surname; a
# personal mailbox follows no convention, so nothing can be derived from it.
# Kept deliberately short: an unknown domain is assumed corporate, which only
# matters when the local-part ALSO matches the person's first name.
_FREE_MAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "hotmail.com",
        "hotmail.es",
        "outlook.com",
        "outlook.es",
        "yahoo.com",
        "yahoo.es",
        "live.com",
        "icloud.com",
        "aol.com",
        "protonmail.com",
        "proton.me",
    }
)

_LINKEDIN_SLUG = re.compile(r"linkedin\.com/in/([^/?#]+)", re.IGNORECASE)
_HEX_CHARS = frozenset("0123456789abcdef")

# ``via`` values on NameDerivation — the backfill script tallies them.
VIA_LINKEDIN = "linkedin"
VIA_EMAIL = "email"
NO_SIGNAL = "none"
CONTRADICTION = "contradiction"


def name_tokens(name: str | None) -> list[str]:
    """Case/accent-insensitive tokens, so "María" extends to "Maria Salazar"."""
    normalized = unicodedata.normalize("NFKD", (name or "").casefold())
    stripped = "".join(c for c in normalized if not unicodedata.combining(c))
    return stripped.split()


def extends_name(current: str | None, candidate: str | None) -> bool:
    """Does ``candidate`` visibly EXTEND ``current`` (same leading tokens,
    more of them)? Apollo's people SEARCH censors last names on locked rows
    ("Alexandra"), while the paid people/match answers with the full name —
    extending is that unlock. A *different* name entirely is rejected: the
    weak name-fallback match can resolve a homonym, and renaming the row
    would staple someone else's identity onto a real contact."""
    cur, cand = name_tokens(current), name_tokens(candidate)
    if not cand or len(cand) <= len(cur):
        return False
    if not cur:
        return True  # nothing on record — any real name beats a blank
    return cand[: len(cur)] == cur


def _full_and_initials(name: str | None) -> tuple[set[str], list[str]]:
    """Split a name into its spelled-out tokens and its abbreviated ones
    ("Muñoz A." → {"munoz"}, ["a"])."""
    tokens = [t.strip(".,") for t in name_tokens(name)]
    return {t for t in tokens if len(t) > 1}, [t for t in tokens if len(t) == 1]


def same_person(a: str | None, b: str | None) -> bool:
    """Do two differently-written names on ONE company's roster name the same
    human?

    Channels disagree on form, not on identity: the registry files "DIAZ TORRES
    SANTIAGO JAVIER", a provider returns "Santiago Diaz", a press note writes
    "Santiago Díaz T.". So the test is order-free and set-based — every
    spelled-out token of one name must appear in the other, with at least two
    on each side. A single shared token is not an identity (half of Ecuador
    shares a "Maria"), so a row censored down to a bare first name never
    matches: a duplicate the user can see beats merging two people.

    An initial ("A.") must stand for one of the tokens the longer name adds;
    one that stands for none of them is a different surname, not a match.
    """
    full_a, init_a = _full_and_initials(a)
    full_b, init_b = _full_and_initials(b)
    if len(full_a) < 2 or len(full_b) < 2:
        return False
    if full_a <= full_b:
        short_initials, extra = init_a, full_b - full_a
    elif full_b <= full_a:
        short_initials, extra = init_b, full_a - full_b
    else:
        return False
    if not extra:
        return True
    return all(any(t.startswith(i) for t in extra) for i in short_initials)


def match_person(name: str | None, roster: list[str | None]) -> int | None:
    """Index of the roster name that is this same human, or None.

    The same spelling wins outright. Otherwise the looser ``same_person`` test
    must point at exactly ONE row: "Pablo Salazar" beside both "Pablo Salazar
    Egas" and "Pablo Salazar Mora" is ambiguous, and guessing would staple one
    person's data onto the other."""
    tokens = name_tokens(name)
    if not tokens:
        return None
    for i, other in enumerate(roster):
        if name_tokens(other) == tokens:
            return i
    hits = [i for i, other in enumerate(roster) if same_person(name, other)]
    return hits[0] if len(hits) == 1 else None


def fuller_name(current: str, other: str, *, current_is_registry: bool = False) -> str:
    """Which of two spellings of the same person to show.

    The one that spells out more wins ("José Luis Muñoz Alarcón" over "Jose
    Luis Muñoz A."). On a tie the row keeps its own, unless its own is the
    registry's surnames-first filing ("Ribadeneira Jaramillo Alejandro"): any
    other channel writes the name the way the person is addressed."""
    mine, theirs = len(_full_and_initials(current)[0]), len(_full_and_initials(other)[0])
    if theirs > mine or (theirs == mine and current_is_registry):
        return other
    return current


@dataclass(frozen=True)
class NameDerivation:
    """Outcome of one derivation attempt. ``via`` says which signal answered
    (or why none did), so the backfill can report real numbers instead of a
    bare changed/unchanged."""

    full_name: str | None
    via: str  # VIA_LINKEDIN | VIA_EMAIL | NO_SIGNAL | CONTRADICTION


def _norm(token: str) -> str:
    """Accent/case-insensitive form of ONE token (matching name_tokens)."""
    normalized = unicodedata.normalize("NFKD", token.casefold())
    return "".join(c for c in normalized if not unicodedata.combining(c))


def _looks_like_slug_id(token: str) -> bool:
    """LinkedIn appends a hash to non-vanity slugs (alfredo-montoya-9a8b).
    Pure digits, or hex of 4+ chars, is that id — but a purely alphabetic
    hex-looking token ("abad", "cede") is indistinguishable from a short
    surname, so hex only counts when at least one digit is present (real
    LinkedIn hashes always mix digits in)."""
    low = token.lower()
    if low.isdigit():
        return True
    return len(low) >= 4 and set(low) <= _HEX_CHARS and any(c.isdigit() for c in low)


def _surname_tokens_from_linkedin(
    first_norm: str, linkedin_url: str | None
) -> list[str] | None:
    """Surname tokens read off the profile slug, or None when the slug cannot
    be anchored to the known first name."""
    m = _LINKEDIN_SLUG.search(linkedin_url or "")
    if not m:
        return None
    tokens = [t for t in unquote(m.group(1)).split("-") if t]
    tokens = [t for t in tokens if not _looks_like_slug_id(t)]
    # Trailing 1-2 char tokens are id leftovers or initials, never a usable
    # surname; the SAME length in the middle can be a real name particle
    # ("maria-de-lourdes"), so only the tail is trimmed.
    while tokens and len(tokens[-1]) <= 2:
        tokens.pop()
    if len(tokens) < 2:
        return None
    # Anchor the slug to the known first name. It is usually token 0, but a
    # short honorific/abbreviated given name may precede it — real case:
    # "Fernanda" with slug ma-fernanda-coronel (María Fernanda). Skipping is
    # allowed for exactly ONE leading token of <=2 letters, nothing looser.
    start = 0
    if (
        _norm(tokens[0]) != first_norm
        and len(_norm(tokens[0])) <= 2
        and len(tokens) >= 3
        and _norm(tokens[1]) == first_norm
    ):
        start = 1
    if _norm(tokens[start]) != first_norm:
        # The slug does not carry the name we know: it may be another person
        # entirely or a corporate/vanity slug. Refusing beats guessing.
        return None
    surname = tokens[start + 1 :]
    if not surname:
        return None
    if not all(t.isalpha() for t in surname):
        return None  # digits inside a "surname" token mean we misread the slug
    return [t.lower() for t in surname]


def _surname_from_email(first_norm: str, email: str | None) -> str | None:
    """Surname read off a corporate email local-part, or None."""
    if not email or "@" not in email:
        return None
    local, _, domain = email.strip().lower().rpartition("@")
    if not local or domain in _FREE_MAIL_DOMAINS:
        return None
    local = local.split("+", 1)[0]  # plus-tags are routing, not identity
    if any(sep in local for sep in "._-"):
        # first.last convention. Exactly two segments, and the first must BE
        # the known first name — anything else (three segments, initials,
        # somebody else's mailbox) is ambiguous and yields nothing.
        parts = [p for p in re.split(r"[._-]", local) if p]
        if len(parts) != 2 or _norm(parts[0]) != first_norm:
            return None
        surname = parts[1]
    else:
        plain = _norm(local)
        if plain == first_norm:
            return None  # bare first-name mailbox carries no surname
        if plain.startswith(first_norm):
            # "anamaria@" for Ana: the rest may be a second GIVEN name, not a
            # surname — there is no separator to tell, so refuse. This also
            # keeps the initial rule below from misreading "alfredomontoya@"
            # as initial 'a' + surname "lfredomontoya".
            return None
        if plain[:1] != first_norm[:1]:
            return None
        surname = plain[1:]  # initial+surname convention: amontoya@ → montoya
    if len(surname) < 3 or not surname.isalpha():
        return None  # too short / non-alphabetic to be a trustworthy surname
    return surname


def _email_agrees_with_slug(em: str, li: list[str]) -> bool:
    """Do the two signals name the same surname? The email encodes at most ONE
    surname token while the slug can carry the person's full compound name, so
    equality against the slug's FIRST token is too strict — real cases:
    atorre@ vs gómez-de-la-torre (email holds the LAST piece of a compound
    surname) and atzambrano@ vs zambrano-armijos (double-initial convention:
    A. T. Zambrano). Agreement = the email surname equals any slug token, or
    ends with one — the endswith arm absorbs extra leading initials. Short
    particle tokens ("de", "la") are excluded from the endswith check so
    "avila" can never agree via its "-la" tail."""
    em_n = _norm(em)
    for t in li:
        t_n = _norm(t)
        if em_n == t_n or (len(t_n) >= 3 and em_n.endswith(t_n)):
            return True
    return False


def derive(
    current_name: str | None, *, linkedin_url: str | None = None, email: str | None = None
) -> NameDerivation:
    """Full derivation outcome. Prefer ``derive_full_name`` unless the caller
    needs to report WHY a row was (not) completed."""
    current = (current_name or "").strip()
    tokens = name_tokens(current)
    if len(tokens) != 1:
        # Blank, or already a full name: never rewrite an existing identity.
        return NameDerivation(None, NO_SIGNAL)
    first_norm = tokens[0]
    li = _surname_tokens_from_linkedin(first_norm, linkedin_url)
    em = _surname_from_email(first_norm, email)
    if li and em and not _email_agrees_with_slug(em, li):
        # Both signals answered with different surnames: at least one is not
        # this person, and we cannot know which — so neither is trusted.
        return NameDerivation(None, CONTRADICTION)
    if li:
        # LinkedIn is preferred: it can carry the full compound surname where
        # the email encodes only one token of it.
        surname = " ".join(t.capitalize() for t in li)
        via = VIA_LINKEDIN
    elif em:
        surname = em.capitalize()
        via = VIA_EMAIL
    else:
        return NameDerivation(None, NO_SIGNAL)
    # The current name is kept VERBATIM as the first token — its spelling and
    # capitalization are the one part of the identity already on record.
    return NameDerivation(f"{current} {surname}", via)


def derive_full_name(
    current_name: str | None, *, linkedin_url: str | None = None, email: str | None = None
) -> str | None:
    """The derived full name, or None when no signal is trustworthy enough."""
    return derive(current_name, linkedin_url=linkedin_url, email=email).full_name
