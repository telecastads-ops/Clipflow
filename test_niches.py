from app.services.niche_guide import PDF_NICHES_FILE, load_pdf_niches

LEGACY = {"Gaming", "Science & Engineering", "Technology & AI", "Psychology & Facts", "Education",
          "Business", "Entertainment", "History", "Gadgets", "Automobile Technology", "Animation",
          "Motivation", "General Science"}


def test_pdf_niche_guide_has_90_unique_entries_in_9_categories():
    rows = load_pdf_niches(PDF_NICHES_FILE)
    assert len(rows) == 90
    names = [n for _, n, _ in rows]
    assert len(set(names)) == 90
    assert len({c for c, _, _ in rows}) == 9


def test_every_niche_has_keywords_and_no_overlong_keyword():
    for _, name, kws in load_pdf_niches(PDF_NICHES_FILE):
        assert kws and kws[0] == name
        assert all(0 < len(k) <= 120 for k in kws)


def test_legacy_names_do_not_clash_with_guide_names_as_duplicates():
    guide = {n for _, n, _ in load_pdf_niches(PDF_NICHES_FILE)}
    assert len(LEGACY) == 13
    assert "Gaming" not in guide     # guide uses 'Gaming tutorials' etc.; legacy 'Gaming' is kept once
