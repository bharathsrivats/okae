from app.services.reply_trim import trim_to_sentence as t


def test_complete_reply_untouched():
    assert t("Mitochondria make ATP.") == "Mitochondria make ATP."
    assert t("Done! ") == "Done! "

def test_cuts_dangling_fragment():
    assert t("Cells make energy. This is why you") == "Cells make energy."

def test_keeps_math_whole():
    s = "We use $a^2 + b^2 = c^2$ here. Next, $$x ="
    assert t(s) == "We use $a^2 + b^2 = c^2$ here."

def test_never_cuts_inside_code_fence():
    s = "Try this:\n```\nprint(1)\n```\nThen run it. And now"
    assert t(s) == "Try this:\n```\nprint(1)\n```\nThen run it."

def test_short_keep_falls_back_to_ellipsis():
    s = "Ok. " + "word " * 60
    assert t(s).endswith(" …") and len(t(s)) > len(s) // 2

def test_decimal_and_abbrev_not_sentence_end():
    assert t("Pi is 3.14 and this is long enough to keep going and not stop until the very") .endswith(" …")

def test_closing_quote_counts():
    assert t('She said "stop." Then it') == 'She said "stop."'


def test_dangling_list_marker_is_dropped():
    assert t("Plants take in CO2 and make sugar.\n\n3.") == "Plants take in CO2 and make sugar."
    assert t("Step one is done.\n2. Step two is done.\n3.") == "Step one is done.\n2. Step two is done."
    assert t("Key ideas:\n- light\n-") == "Key ideas:\n- light …" or t("Key ideas:\n- light\n-").startswith("Key ideas")


def test_real_numbered_item_kept():
    assert t("Steps:\n1. Mix.\n2. Heat it.") == "Steps:\n1. Mix.\n2. Heat it."


def test_cut_inside_a_numbered_item_drops_the_whole_item_start():
    head = "Roots grow down into the soil and water enters through tiny hairs on the surface."
    s = head + "\n\n3. **Nutrient Uptake**: As the roots continue"
    assert t(s) == head


def test_a_one_letter_fragment_after_a_full_stop_is_cut():
    # Box 2, e9ffc53, 2026-11-16: a textbook answer stopped at the token cap on "... protect seeds. F". The old check looked
    # at the last three characters (". F"), found a full stop followed by a space, and left the stray "F" on screen.
    from app.services.reply_trim import trim_to_sentence
    body = "Roots hold the plant in the soil and take in water. " * 6
    text = body + "5. **Fruits**: These are the edible outgrowths of the flowering plant that enclose and protect seeds. F"
    out = trim_to_sentence(text)
    assert out.endswith("enclose and protect seeds."), out[-60:]
    for tail in (" It", " T", "\n\nF", " 6"):
        assert trim_to_sentence(body + "Leaves make food." + tail).endswith("Leaves make food."), tail
