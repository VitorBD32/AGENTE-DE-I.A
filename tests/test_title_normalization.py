from app.pipelines.nlp_pipeline import normalize_extracted_text, format_section_title


def test_normalize_glued_portuguese_title():
    raw = (
        "NoCap\u00edtulo3\u00e9apresentadaaabordagem"
        "demodelagemdeconte\u00fadoeducacionalpara"
    )
    fixed = normalize_extracted_text(raw)
    assert " " in fixed
    assert "3" in fixed
    lower = fixed.lower()
    assert "cap\u00edtulo" in lower or "capitulo" in lower
    assert "abordagem" in lower
    assert "modelagem" in lower
    assert "para" in lower.split()


def test_format_section_title_truncates_long_runon():
    raw = (
        "NoCap\u00edtulo3\u00e9apresentadaaabordagem"
        "demodelagemdeconte\u00fadoeducacionalparaaplicativosmoveis"
    )
    title = format_section_title(raw, max_chars=70)
    assert len(title) <= 75
    assert " " in title
