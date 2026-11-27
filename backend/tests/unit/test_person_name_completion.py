"""Deriving an Apollo-censored surname from free signals must be STRICT: a
wrong surname stapled onto a real contact is worse than no surname, so every
ambiguous case answers None. The happy path is the user's own PROMESA data:
"Alfredo" + amontoya@promesa.com.ec + /in/alfredo-montoya-… → "Alfredo
Montoya"."""
from __future__ import annotations

import pytest

from app.domain.services.person_name_completion import (
    CONTRADICTION,
    NO_SIGNAL,
    VIA_EMAIL,
    VIA_LINKEDIN,
    derive,
    derive_full_name,
    extends_name,
)


# --- the literal evidence case (PROMESA roster) ---------------------------
def test_promesa_row_derives_the_surname_from_both_agreeing_signals():
    assert (
        derive_full_name(
            "Alfredo",
            linkedin_url="https://linkedin.com/in/alfredo-montoya-9a8b",
            email="amontoya@promesa.com.ec",
        )
        == "Alfredo Montoya"
    )


# --- LinkedIn slug: the preferred signal ----------------------------------
def test_linkedin_slug_alone_is_enough():
    assert (
        derive_full_name(
            "Alfredo", linkedin_url="https://www.linkedin.com/in/alfredo-montoya-1a2b3c/"
        )
        == "Alfredo Montoya"
    )


def test_linkedin_slug_keeps_a_compound_surname_whole():
    assert (
        derive_full_name(
            "Alfredo", linkedin_url="https://linkedin.com/in/alfredo-montoya-perez-12345678"
        )
        == "Alfredo Montoya Perez"
    )


def test_linkedin_slug_that_does_not_start_with_the_known_name_is_refused():
    # Could be another person's profile or a corporate slug — never guess.
    assert (
        derive_full_name("Alfredo", linkedin_url="https://linkedin.com/in/juan-montoya-9a8b")
        is None
    )


def test_linkedin_slug_with_only_the_first_name_yields_nothing():
    assert (
        derive_full_name("Alfredo", linkedin_url="https://linkedin.com/in/alfredo-1a2b3c")
        is None
    )


def test_linkedin_id_lookalike_tokens_are_not_mistaken_for_surnames():
    # Pure digits, digit-bearing hex and trailing 1-2 char scraps are LinkedIn
    # hash material, not names.
    assert (
        derive_full_name("Ana", linkedin_url="https://linkedin.com/in/ana-torres-123456-a1")
        == "Ana Torres"
    )


def test_accents_do_not_break_the_slug_anchor():
    # Slugs are ASCII; the accented first name on record must still anchor,
    # and the row's own spelling stays verbatim as the first token.
    assert (
        derive_full_name("María", linkedin_url="https://linkedin.com/in/maria-salazar-9f8e7d")
        == "María Salazar"
    )


# --- email: the fallback signal -------------------------------------------
def test_initial_plus_surname_email_derives_when_the_initial_matches():
    assert (
        derive_full_name("Alfredo", email="amontoya@promesa.com.ec")
        == "Alfredo Montoya"
    )


def test_first_dot_last_email_derives_when_the_first_segment_matches():
    assert (
        derive_full_name("Alfredo", email="alfredo.montoya@promesa.com.ec")
        == "Alfredo Montoya"
    )


def test_email_whose_initial_does_not_match_is_refused():
    assert derive_full_name("Pedro", email="amontoya@promesa.com.ec") is None


def test_free_mail_domains_are_never_trusted():
    # A personal mailbox follows no corporate naming convention.
    assert derive_full_name("Alfredo", email="amontoya@gmail.com") is None
    assert derive_full_name("Alfredo", email="alfredo.montoya@hotmail.com") is None


def test_bare_first_name_mailbox_carries_no_surname():
    assert derive_full_name("Alfredo", email="alfredo@promesa.com.ec") is None


def test_concatenated_local_part_is_too_ambiguous():
    # "anamaria@" for Ana: the rest may be a second GIVEN name — refuse.
    assert derive_full_name("Ana", email="anamaria@promesa.com.ec") is None


def test_too_short_or_non_alpha_surnames_are_refused():
    assert derive_full_name("Alfredo", email="amo@promesa.com.ec") is None
    assert derive_full_name("Alfredo", email="amontoya2@promesa.com.ec") is None


# --- the guardrails -------------------------------------------------------
def test_contradicting_signals_yield_nothing():
    # LinkedIn says Montoya, the email says Baquerizo: at least one of them
    # is not this person, and we cannot know which.
    outcome = derive(
        "Alfredo",
        linkedin_url="https://linkedin.com/in/alfredo-montoya-9a8b",
        email="abaquerizo@promesa.com.ec",
    )
    assert outcome.full_name is None
    assert outcome.via == CONTRADICTION


def test_a_name_with_two_tokens_is_never_rewritten():
    assert (
        derive_full_name(
            "Alfredo Montoya",
            linkedin_url="https://linkedin.com/in/alfredo-baquerizo-9a8b",
            email="abaquerizo@promesa.com.ec",
        )
        is None
    )


@pytest.mark.parametrize("name", [None, "", "   "])
def test_a_blank_name_gives_the_signals_nothing_to_anchor_to(name):
    assert (
        derive_full_name(name, linkedin_url="https://linkedin.com/in/alfredo-montoya-9a8b")
        is None
    )


def test_no_signals_at_all_yield_nothing():
    outcome = derive("Alfredo")
    assert outcome.full_name is None
    assert outcome.via == NO_SIGNAL


def test_the_via_labels_name_the_signal_that_answered():
    # The backfill's printed numbers hang off these labels.
    assert (
        derive("Alfredo", linkedin_url="https://linkedin.com/in/alfredo-montoya-9a8b").via
        == VIA_LINKEDIN
    )
    assert derive("Alfredo", email="amontoya@promesa.com.ec").via == VIA_EMAIL


def test_agreeing_signals_prefer_linkedin_for_the_fuller_surname():
    # The email encodes one surname token, the slug both — LinkedIn wins.
    assert (
        derive_full_name(
            "Alfredo",
            linkedin_url="https://linkedin.com/in/alfredo-montoya-perez-12345678",
            email="amontoya@promesa.com.ec",
        )
        == "Alfredo Montoya Perez"
    )


# --- compound surnames and multi-initial emails (literal rows from the
# --- user's own DB that the first cut wrongly refused) ---------------------
def test_email_holding_the_last_piece_of_a_compound_surname_agrees():
    # atorre@ = A. Torre, and the slug carries the FULL compound surname
    # "Gómez de la Torre" (percent-encoded by LinkedIn). "torre" appears in
    # the slug, so the signals agree and the fuller LinkedIn form wins.
    assert (
        derive_full_name(
            "Andres",
            linkedin_url="http://www.linkedin.com/in/andres-g%c3%b3mez-de-la-torre-94ba6465",
            email="atorre@favorita.com",
        )
        == "Andres Gómez De La Torre"
    )


def test_double_initial_email_agrees_via_its_surname_tail():
    # atzambrano@ = A. T. Zambrano (first + middle initial), a common LATAM
    # convention: "tzambrano" ENDS WITH the slug's "zambrano", so it agrees.
    assert (
        derive_full_name(
            "Angela",
            linkedin_url="http://www.linkedin.com/in/angela-zambrano-armijos-64a0679a",
            email="atzambrano@favorita.com",
        )
        == "Angela Zambrano Armijos"
    )


def test_slug_anchors_past_one_short_leading_token():
    # ma-fernanda-coronel: "ma" abbreviates María; the known name sits at
    # position 1. One <=2-letter leading token may be skipped, nothing looser.
    assert (
        derive_full_name(
            "Fernanda",
            linkedin_url="http://www.linkedin.com/in/ma-fernanda-coronel-001085b5",
        )
        == "Fernanda Coronel"
    )


def test_slug_with_second_given_name_agrees_with_initial_email():
    # agil@ = A. Gil; the slug spells "Fernando Gil Maridueña" (second given
    # name + compound surname, ñ percent-encoded). "gil" is a slug token.
    assert (
        derive_full_name(
            "Andres",
            linkedin_url="http://www.linkedin.com/in/andres-fernando-gil-maridue%c3%b1a-563961108",
            email="agil@promesa.com.ec",
        )
        == "Andres Fernando Gil Maridueña"
    )


def test_particle_tokens_never_agree_via_endswith():
    # "avila" ends with the particle "la" of gómez-de-la-cruz, but a 2-letter
    # token is excluded from the endswith arm: this is a real contradiction.
    outcome = derive(
        "Juan",
        linkedin_url="https://linkedin.com/in/juan-gomez-de-la-cruz-12345678",
        email="javila@acme.com.ec",
    )
    assert outcome.full_name is None
    assert outcome.via == CONTRADICTION


def test_a_long_leading_token_still_blocks_the_anchor():
    # Skipping is for 2-letter scraps only: a full different given name in
    # front means this slug may belong to someone else.
    assert (
        derive_full_name(
            "Fernanda",
            linkedin_url="https://linkedin.com/in/maria-fernanda-coronel-001085b5",
        )
        is None
    )


# --- extends_name moved here (shared with the per-person match) -----------
def test_extends_name_accepts_the_unlock_and_rejects_a_different_person():
    assert extends_name("Alexandra", "Alexandra Villota Paredes")
    assert extends_name("María", "Maria Fernanda Salazar")  # accents unify
    assert not extends_name("Kevin", "John Smith")
    assert not extends_name("Alexandra Villota", "Alexandra")


# --- same human, written differently ---------------------------------------
def test_same_person_ignores_order_accents_and_abbreviated_surnames():
    from app.domain.services.person_name_completion import same_person

    assert same_person("RIBADENEIRA JARAMILLO ALEJANDRO", "Alejandro Ribadeneira Jaramillo")
    assert same_person("Jose Luis Muñoz A.", "José Luis Muñoz Alarcón")
    assert same_person("Santiago Diaz", "Diaz Torres Santiago Javier")
    # An initial that stands for none of the extra tokens is another surname.
    assert not same_person("Jose Luis Muñoz B.", "José Luis Muñoz Alarcón")
    # One shared token is not an identity; neither are two different surnames.
    assert not same_person("Maria", "Maria Salazar")
    assert not same_person("Pablo Salazar Egas", "Pablo Salazar Mora")


def test_match_person_refuses_to_guess_between_two_candidates():
    from app.domain.services.person_name_completion import match_person

    roster = ["Pablo Salazar Egas", "Pablo Salazar Mora", "Ana Ruiz"]
    assert match_person("Pablo Salazar", roster) is None
    assert match_person("pablo salazar mora", roster) == 1
    assert match_person("Ruiz Ana", roster) == 2


def test_fuller_name_prefers_more_detail_and_natural_order_over_registry():
    from app.domain.services.person_name_completion import fuller_name

    assert fuller_name("Jose Luis Muñoz A.", "José Luis Muñoz Alarcón") == "José Luis Muñoz Alarcón"
    assert (
        fuller_name(
            "Ribadeneira Jaramillo Alejandro",
            "Alejandro Ribadeneira Jaramillo",
            current_is_registry=True,
        )
        == "Alejandro Ribadeneira Jaramillo"
    )
    assert fuller_name("Ana Ruiz", "Ruiz Ana") == "Ana Ruiz"
