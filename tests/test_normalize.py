import pytest

from legwarehouse.normalize import (
    centroid_key_to_district_name,
    normalize_committee,
    normalize_district,
    normalize_legislator,
    normalize_member_id,
)


class TestNormalizeLegislator:
    def test_basic_lowercased_input(self):
        assert normalize_legislator("michael barrett") == "Michael Barrett"

    def test_already_correct(self):
        assert normalize_legislator("Michael Barrett") == "Michael Barrett"

    def test_idempotent(self):
        name = "Michael Barrett"
        assert normalize_legislator(normalize_legislator(name)) == normalize_legislator(name)

    def test_all_caps(self):
        assert normalize_legislator("WILLIAM BROWNSBERGER") == "William Brownsberger"

    def test_extra_whitespace(self):
        assert normalize_legislator("  Michael   Barrett  ") == "Michael Barrett"

    def test_accent_stripping(self):
        assert normalize_legislator("José González") == "Jose Gonzalez"

    # --- Suffix stripping ---

    def test_strips_jr_with_period(self):
        assert normalize_legislator("William Driscoll Jr.") == "William Driscoll"

    def test_strips_jr_without_period(self):
        assert normalize_legislator("William Driscoll Jr") == "William Driscoll"

    def test_strips_jr_with_comma(self):
        assert normalize_legislator("William Driscoll, Jr.") == "William Driscoll"

    def test_strips_sr(self):
        assert normalize_legislator("John Smith Sr.") == "John Smith"

    def test_strips_roman_ii(self):
        assert normalize_legislator("John Barrett II") == "John Barrett"

    def test_strips_roman_iii(self):
        assert normalize_legislator("John Barrett III") == "John Barrett"

    def test_strips_roman_iv(self):
        assert normalize_legislator("John Barrett IV") == "John Barrett"

    def test_title_flattens_di_prefix(self):
        # "DiZoglio" -> "Dizoglio" is the canonical form
        assert normalize_legislator("Diana DiZoglio") == "Diana Dizoglio"

    def test_title_flattens_mc_prefix(self):
        # "McGonagle" -> "Mcgonagle" is the canonical form
        assert normalize_legislator("Paul McMurtry") == "Paul Mcmurtry"

    def test_apostrophe_preserved_as_word_boundary(self):
        # title() capitalizes after apostrophe, so O'Day stays O'Day
        assert normalize_legislator("James O'Day") == "James O'Day"

    def test_hyphen_preserved_as_word_boundary(self):
        # title() capitalizes after hyphen
        assert normalize_legislator("Kate Lipper-Garabedian") == "Kate Lipper-Garabedian"

    def test_suffix_then_accent(self):
        # Suffix stripped before accent normalization doesn't matter -- order is
        # accents first, then suffix, then whitespace, then title().
        assert normalize_legislator("José Smith Jr.") == "Jose Smith"


class TestNormalizeDistrict:
    def test_basic_lowercased(self):
        assert normalize_district("third middlesex") == "Third Middlesex"

    def test_already_correct(self):
        assert normalize_district("Third Middlesex") == "Third Middlesex"

    def test_idempotent(self):
        d = "Third Middlesex"
        assert normalize_district(normalize_district(d)) == normalize_district(d)

    def test_extra_whitespace(self):
        assert normalize_district("  First Suffolk  ") == "First Suffolk"

    def test_accent_stripping(self):
        assert normalize_district("Île District") == "Ile District"

    def test_compound_with_and(self):
        assert normalize_district("Hampshire, Franklin and Worcester") == (
            "Hampshire, Franklin And Worcester"
        )

    def test_senate_district_passthrough(self):
        assert normalize_district("Cape and Islands") == "Cape And Islands"

    def test_numeric_ordinal_th(self):
        assert normalize_district("11th Suffolk") == "11th Suffolk"

    def test_numeric_ordinal_nd(self):
        assert normalize_district("2nd Middlesex") == "2nd Middlesex"

    def test_numeric_ordinal_st(self):
        assert normalize_district("1st Norfolk") == "1st Norfolk"

    def test_numeric_ordinal_rd(self):
        assert normalize_district("3rd Bristol") == "3rd Bristol"

    def test_numeric_ordinal_idempotent(self):
        d = "11th Suffolk"
        assert normalize_district(normalize_district(d)) == normalize_district(d)

    def test_numeric_ordinal_from_lowercase(self):
        assert normalize_district("34th middlesex") == "34th Middlesex"


class TestCentroidKeyToDistrictName:
    def test_senate_passthrough(self):
        assert centroid_key_to_district_name("Senate", "First Suffolk") == "First Suffolk"

    def test_senate_compound(self):
        assert centroid_key_to_district_name(
            "Senate", "Hampshire, Franklin and Worcester"
        ) == "Hampshire, Franklin and Worcester"

    def test_house_th_suffix(self):
        assert centroid_key_to_district_name("House", "SUFFOLK11") == "11th Suffolk"

    def test_house_nd_suffix(self):
        assert centroid_key_to_district_name("House", "MIDDLE02") == "2nd Middlesex"

    def test_house_st_suffix(self):
        assert centroid_key_to_district_name("House", "NORFOLK01") == "1st Norfolk"

    def test_house_rd_suffix(self):
        assert centroid_key_to_district_name("House", "BRISTOL03") == "3rd Bristol"

    def test_house_bdn_special_case(self):
        assert centroid_key_to_district_name("House", "BDN") == (
            "Barnstable, Dukes and Nantucket"
        )

    def test_house_unknown_key_raises(self):
        with pytest.raises(ValueError, match="Unknown"):
            centroid_key_to_district_name("House", "INVALID99")

    def test_roundtrip_through_normalize(self):
        # Key -> raw name -> normalize -> must match what members.json produces
        pairs = [
            ("SUFFOLK11", "11th Suffolk"),
            ("MIDDLE02",  "2nd Middlesex"),
            ("NORFOLK01", "1st Norfolk"),
        ]
        for key, expected_raw in pairs:
            raw = centroid_key_to_district_name("House", key)
            assert raw == expected_raw
            assert normalize_district(raw) == expected_raw  # ordinal fix in effect


class TestNormalizeCommittee:
    def test_basic(self):
        assert normalize_committee("joint committee on education") == (
            "Joint Committee On Education"
        )

    def test_already_correct(self):
        assert normalize_committee("Joint Committee On Education") == (
            "Joint Committee On Education"
        )

    def test_idempotent(self):
        c = "Joint Committee On Education"
        assert normalize_committee(normalize_committee(c)) == normalize_committee(c)

    def test_extra_whitespace(self):
        assert normalize_committee("  Ways   and Means  ") == "Ways And Means"

    def test_accent_stripping(self):
        assert normalize_committee("Élite Committee") == "Elite Committee"


class TestNormalizeMemberId:
    def test_standard_already_correct(self):
        assert normalize_member_id("MJB0") == "MJB0"

    def test_uppercase_lowercase(self):
        # Real cases: jml0 (Jason Lewis), djh1 (Daniel Hunt),
        # jwm1 (Joseph McGonagle), djr1 (Daniel Ryan)
        assert normalize_member_id("jml0") == "JML0"
        assert normalize_member_id("djh1") == "DJH1"
        assert normalize_member_id("jwm1") == "JWM1"
        assert normalize_member_id("djr1") == "DJR1"

    def test_url_encoded_space(self):
        # Real case: L%20M0 (Liz Miranda) -- space encoded in API URL
        assert normalize_member_id("L%20M0") == "L_M0"

    def test_underscore_passthrough(self):
        # Existing underscore codes are already canonical
        assert normalize_member_id("N_C0") == "N_C0"
        assert normalize_member_id("A_G0") == "A_G0"

    def test_no_trailing_digit(self):
        # Real case: PMO (Patrick O'Connor) -- 3-char code, stored as-is
        assert normalize_member_id("PMO") == "PMO"

    def test_idempotent(self):
        for code in ("MJB0", "jml0", "L%20M0", "PMO", "N_C0"):
            normalized = normalize_member_id(code)
            assert normalize_member_id(normalized) == normalized

    def test_strips_whitespace(self):
        assert normalize_member_id("  MJB0  ") == "MJB0"
