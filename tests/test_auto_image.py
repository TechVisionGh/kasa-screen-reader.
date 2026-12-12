from kasa_sr.ai.auto_image import DescriptionCache, needs_description, ocr_sentence, tidy_description
from kasa_sr.speech.earcons import START_NOTES, chime


def test_images_without_useful_labels_get_described():
    for label in ("", "image", "IMG_2041.JPG", "photo", "WhatsApp Image 2026-12-01 at 10.15.22", "12", "graphic"):
        assert needs_description(label), label


def test_real_alt_text_is_left_alone():
    for label in ("May be an image of 2 people and people smiling", "Kofi at the Accra office party",
                  "Company logo: Kasa"):
        assert not needs_description(label), label


def test_tidy_description_is_one_sentence_with_prefix():
    assert tidy_description("Two people at a desk. Extra words.") == "Image may contain two people at a desk."
    assert tidy_description("Image may contain a red car.") == "Image may contain a red car."
    assert tidy_description("") == ""


def test_ocr_fallback_and_cache():
    assert ocr_sentence("SALE 50% off") == "Image contains text: SALE 50% off"
    assert ocr_sentence("  ") == ""
    c = DescriptionCache(size=2)
    c.put("a", "1"); c.put("b", "2"); c.get("a"); c.put("c", "3")
    assert c.get("b") is None and c.get("a") == "1"


def test_start_chime_is_a_short_wav():
    data = chime(START_NOTES)
    assert data[:4] == b"RIFF" and 30000 < len(data) < 60000
