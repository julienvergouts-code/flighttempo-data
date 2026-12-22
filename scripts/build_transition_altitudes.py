#!/usr/bin/env python3
"""Build data/transition_altitudes.json, the planning table of transition altitudes (TA).

The table below is the source of truth. It was compiled by hand from state AIPs (ENR 1.7 and
AD 2 pages) and, where no AIP page could be read, from secondary references. Nothing here
is fetched at run time and nothing is copied from proprietary chart or database products.

Status of each row (how well the value is backed):
  confirmed_aip  the maintainer read the value on an official AIP / regulatory page
  listed_aip     credited to an official AIP in the compiled list, page not read by the maintainer
  reference      secondary, community or chart reference: use as a hint only
  see_chart      no reliable figure; the TA is on the approach chart

The app shows the value as planning information only, with "verify on chart".
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "transition_altitudes.json"

C, L, R, S = "confirmed_aip", "listed_aip", "reference", "see_chart"
FIXED, DEFAULT, TYPICAL, NONE = "fixed", "default", "typical", "none"
UF, DE, PT, FM, PD = "uniform_fir", "default_with_exceptions", "per_tma_or_ad", "elevation_formula", "pending"


def row(rid, name, region, prefixes, kind, ta, scope, status, *, tl=None, notes="", url="", edition="",
        recheck=False, exceptions=None, min_ta=None, formula=None):
    r = {"id": rid, "name": name, "region": region, "icaoPrefixes": prefixes, "taKind": kind,
         "taFt": ta, "scope": scope, "status": status}
    if tl is not None:
        r["tlFl"] = tl
    if min_ta is not None:
        r["minTaFt"] = min_ta
    if formula:
        r["formula"] = formula
    if exceptions:
        r["exceptions"] = exceptions
    if notes:
        r["notes"] = notes
    if url:
        r["sourceUrl"] = url
    if edition:
        r["edition"] = edition
    if recheck:
        r["recheck"] = True
    return r


def ex(where, ta, status, icao="", note=""):
    e = {"where": where, "taFt": ta, "status": status}
    if icao:
        e["icao"] = icao
    if note:
        e["notes"] = note
    return e


def pending(rid, name, region, prefixes, notes=""):
    return row(rid, name, region, prefixes, NONE, None, PD, S, notes=notes)


ROWS = [
    # ---------------------------------------------------------------- Europe
    row("AL", "Albania", "Europe", ["LA"], FIXED, 10000, UF, R, notes="Tirana FIR. Official eAIP page not found."),
    row("AD", "Andorra", "Europe", ["LESU"], FIXED, 8000, PT, C, notes="La Seu d'Urgell, from the Spanish AIP (ENAIRE).",
        url="https://aip.enaire.es/AIP/contenido_AMDT/LE_Amdt_2026_403_ENR_1_7_en.pdf", edition="AMDT 2026/403"),
    row("AT", "Austria", "Europe", ["LO"], FIXED, 10000, UF, L, edition="effective 2026-12-24",
        notes="Value effective from the 24 Dec 2026 cycle; the prior cycle's value was not read."),
    row("BE", "Belgium", "Europe", ["EB"], FIXED, 4500, UF, R, notes="Brussels FIR. skeyes portal is gated."),
    row("BA", "Bosnia and Herzegovina", "Europe", ["LQ"], FIXED, 10000, UF, L, edition="2026-11-26",
        url="https://eaip.bhansa.gov.ba/2026-11-26-AIRAC/html/eAIP/LQ-ENR-1.7-en-GB.html"),
    row("BG", "Bulgaria", "Europe", ["LB"], NONE, None, PT, S),
    row("HR", "Croatia", "Europe", ["LD"], FIXED, 9500, UF, R, notes="Zagreb FIR. ENR 1.7.2.1.1 cited, PDF not read."),
    row("CY", "Cyprus", "Europe", ["LC"], FIXED, 9000, UF, R, notes="Nicosia FIR."),
    row("CZ", "Czech Republic", "Europe", ["LK"], DEFAULT, 5000, DE, C, edition="live eAIP",
        notes="All FIR 5,000 ft AMSL. Outside a TMA the TA rises to the minimum flight altitude on ATS routes above 5,000 ft, and in terrain above 4,000 ft to 1,000 ft AGL.",
        url="https://aim.rlp.cz/eaip/html/eAIP/LK-ENR-1.7-en-GB.html"),
    row("DK", "Denmark", "Europe", ["EK"], DEFAULT, 3000, DE, C, edition="2026-04-16",
        notes="Kobenhavn FIR 3,000 ft MSL, except the Copenhagen Area, 5,000 ft MSL.",
        url="https://aim.naviair.dk/media/4nwhmutu/20260416_ek_chart_enr_6_anc_denmark_reverse_en_version-16_apr_2026.pdf",
        exceptions=[ex("Copenhagen Kastrup", 5000, C, icao="EKCH", note="AD 2 EKCH section 17, page dated 27 NOV 25."),
                    ex("Roskilde", 5000, C, icao="EKRK", note="AD 2 EKRK section 17, AIRAC AMDT 01/26."),
                    ex("Copenhagen Area", 5000, C, note="Airspace, not an aerodrome: its airports are listed by code above.")]),
    row("EE", "Estonia", "Europe", ["EE"], FIXED, 5000, UF, C, edition="2025-06-12 (same text in 2026-05-14)",
        url="https://eaip.eans.ee/2025-06-12/html/eAIP/EE-ENR-1.7-en-GB.html"),
    row("FO", "Faroe Islands", "Europe", ["EKVG"], FIXED, 7500, PT, R, notes="Vagar (EKVG)."),
    row("FI", "Finland", "Europe", ["EF"], DEFAULT, 5000, DE, L, edition="2022-12-29", recheck=True,
        url="https://www.ais.fi/eaip/006-2022_2022_12_29/eAIP/EF-ENR%201.7-en-GB.html",
        exceptions=[ex("Kirkenes TMA (as listed)", 7000, R, note="Kirkenes is Norwegian airspace; check against the Norwegian row.")]),
    row("FR", "France", "Europe", ["LF"], TYPICAL, 5000, PT, C, edition="2022 PAC-N text; 2021 mainland edition",
        notes="A TA is set per TMA and published on the IAC; 5,000 ft is the reference value (the VFR chart shows it only when different).",
        url="https://www.sia.aviation-civile.gouv.fr/documents/download/f/d/14625283",
        exceptions=[ex("Paris Charles de Gaulle", 5000, L, icao="LFPG", note="Paris TMA, 2026-11-26 listed.")]),
    row("DE", "Germany", "Europe", ["ED", "ET"], FIXED, 5000, UF, R, notes="From a EUROCONTROL harmonisation document, not an AIP. Verify local exceptions."),
    row("GR", "Greece", "Europe", ["LG"], TYPICAL, 9000, PT, R, notes="Athens."),
    row("GL", "Greenland", "Americas", ["BG"], NONE, None, PT, R, notes="6,000 to 10,000 ft by aerodrome.",
        exceptions=[ex("Nuuk", 7000, R, icao="BGGH"), ex("Narsarsuaq", 9000, R, icao="BGBW")]),
    row("HU", "Hungary", "Europe", ["LH"], FIXED, 10000, UF, C, edition="2021 read; 2025-02-20 listed", recheck=True),
    row("IS", "Iceland", "Europe", ["BI"], FIXED, 7000, UF, R, notes="Reykjavik FIR; cited from VATSIM Scandinavia documents."),
    row("IE", "Ireland", "Europe", ["EI"], TYPICAL, 5000, PT, C, edition="2024-05-16",
        notes="Published per ATC aerodrome.",
        url="https://www.airnav.ie/getattachment/5fe173bf-4146-43e5-9f44-9554e3f0de76/EI_ENR_1_7_EN-(1).pdf?lang=en-IE",
        exceptions=[ex(n, 5000, C, icao=i) for n, i in [("Dublin", "EIDW"), ("Donegal", "EIDL"), ("Galway", "EICM"), ("Sligo", "EISG"), ("Waterford", "EIWF")]]),
    row("IT", "Italy", "Europe", ["LI"], NONE, None, PT, R, notes="Per aerodrome.",
        exceptions=[ex("Rome Fiumicino", 6000, R, icao="LIRF")]),
    row("XK", "Kosovo", "Europe", ["BK"], NONE, None, PT, S,
        notes="The only figure found (13,000 ft) comes from a proprietary chart product and is not used."),
    row("LV", "Latvia", "Europe", ["EV"], FIXED, 5000, UF, C, edition="2021-09-09", recheck=True,
        url="https://ais.lgs.lv/aixm_eaip/2021-09-09-AIRAC/html/eAIP/EV-ENR-1.7-en-GB.html"),
    row("LT", "Lithuania", "Europe", ["EY"], FIXED, 5000, UF, L, edition="2026-10-29",
        url="https://www.ans.lt/a1/aip/04_29Oct2026/2026-10-29-000000/html/eAIP/EY-ENR-1.7-en-US.html"),
    row("LU", "Luxembourg", "Europe", ["EL"], TYPICAL, 5000, PT, R),
    row("MT", "Malta", "Europe", ["LM"], TYPICAL, 5000, PT, R, notes="Luqa."),
    pending("MD", "Moldova", "Europe", ["LU"]),
    pending("MC", "Monaco", "Europe", ["LN"]),
    row("ME", "Montenegro", "Europe", ["LY"], FIXED, 10000, UF, L, edition="2026-11-26",
        notes="Shared SMATSA AIP with Serbia. Podgorica and Tivat pages listed but not read; Serbia is confirmed.",
        url="https://smatsa.rs/upload/aip/published/26-Nov-2026-A/2026-11-26-AIRAC/html/eAIP/LY-AD-2.LYPG-en-GB.html"),
    row("NL", "Netherlands", "Europe", ["EH"], FIXED, 3000, UF, C, edition="2026-04 eAIP",
        notes="3,000 ft for IFR and 3,500 ft for VFR, whole Amsterdam FIR."),
    row("MK", "North Macedonia", "Europe", ["LW"], FIXED, 11000, UF, R, notes="Skopje FIR."),
    row("NO", "Norway", "Europe", ["EN"], NONE, None, PT, L, edition="2026-11-26",
        exceptions=[ex("Kirkenes and offshore QNH areas", 7000, L, icao="ENKR")]),
    row("PL", "Poland", "Europe", ["EP"], FIXED, 6500, UF, C, notes="FIR EPWW 6,500 ft QNH, from the official Polish legal text (Dz.U. 2024 poz. 88), not the AIP page.",
        url="https://eli.gov.pl/api/acts/DU/2024/88/text/I/D20240088.pdf"),
    row("PT", "Portugal", "Europe", ["LP"], NONE, None, PT, R, notes="Per aerodrome; NAV Portugal portal is gated.",
        exceptions=[ex(n, 4000, R, icao=i) for n, i in [("Lisbon", "LPPT"), ("Porto", "LPPR"), ("Faro", "LPFR"), ("Cascais", "LPCS"), ("Beja", "LPBJ"), ("Evora", "LPEV"), ("Santa Maria", "LPAZ")]]
        + [ex("Madeira", 5000, R, icao="LPMA"), ex("Porto Santo", 5000, R, icao="LPPS"), ex("Ponta Delgada", 6000, R, icao="LPPD"),
           ex("Vila Real", 8000, R, icao="LPVR"), ex("Braganca", 8000, R, icao="LPBG")]),
    row("RO", "Romania", "Europe", ["LR"], NONE, None, PT, L, edition="2026-10-29",
        notes="No national value; published per aerodrome in AD 2.17.",
        url="https://www.aisro.ro/aip/2026-10-29/DOCS/AIP/ENR/ENR1/LR_ENR_1_7_en.pdf"),
    row("RS", "Serbia", "Europe", ["LY"], FIXED, 10000, UF, C, edition="2024-2026 SMATSA pages",
        notes="10,000 ft AMSL (3,050 m) on the Belgrade, Kraljevo, Nis, Kostolac, Zrenjanin and Sremska Mitrovica pages read.",
        url="https://smatsa.rs/upload/aip/published/13-Jun-2025-NA/2025-06-13/graphics/eAIP/6530078_LY_AD_2_LYBT_2-24-12-9_en.pdf"),
    row("SK", "Slovakia", "Europe", ["LZ"], FIXED, 10000, UF, L, edition="2026-11-26",
        url="https://aim.lps.sk/web/eAIP_SR/AIP_SR_EFF_26NOV2026_amdt/pdf/aip/LZ_ENR_1_7_en.pdf"),
    pending("SI", "Slovenia", "Europe", ["LJ"]),
    row("ES", "Spain", "Europe", ["LE", "GC"], DEFAULT, 6000, DE, C, edition="AMDT 2026/403",
        notes="6,000 ft general. ENR 1.7 AMDT 2026/403 reads Granada at 7,000 ft; a later amendment (413/26) is credited with 13,000 ft. Verify.",
        url="https://aip.enaire.es/AIP/contenido_AMDT/LE_Amdt_2026_403_ENR_1_7_en.pdf",
        exceptions=[ex("Andorra-La Seu d'Urgell", 8000, C, icao="LESU"),
                    ex("Madrid-Barajas", 13000, C, icao="LEMD"), ex("Getafe", 13000, C, icao="LEGT"),
                    ex("Cuatro Vientos", 13000, C, icao="LECU"), ex("Torrejon", 13000, C, icao="LETO"),
                    ex("Malaga", 13000, C, icao="LEMG"),
                    ex("Granada-Jaen (LEGR)", 13000, L, icao="LEGR", note="Read as 7,000 ft in AMDT 2026/403; 13,000 ft credited to a later amendment.")]),
    row("SE", "Sweden", "Europe", ["ES"], NONE, None, PT, R, notes="Generally the higher of 5,000 ft or 3,000 ft AGL."),
    row("CH", "Switzerland", "Europe", ["LS"], NONE, None, PT, R, exceptions=[ex("Zurich", 7000, R, icao="LSZH")]),
    row("TR", "Turkiye", "Europe", ["LT"], NONE, None, PT, C, notes="Per aerodrome, 10,000 to 15,000 ft.",
        url="https://dhmi.gov.tr/AIPDocuments/LT_AD_2_LTCF_en.pdf",
        exceptions=[ex("Kars", 12000, C, icao="LTCF"), ex("Zafer", 10000, C, icao="LTBZ"), ex("Gazipasa", 15000, C, icao="LTFG"),
                    ex("Dalaman", 12000, C, icao="LTBS"),
                    ex("Istanbul", 12000, L, icao="LTFM", note="Credited to AD 2 LTFM (2026-06-11); page not read.")]),
    row("UA", "Ukraine", "Europe", ["UK"], NONE, None, UF, S,
        notes="The only figure found (10,000 ft) comes from a proprietary chart product and is not used."),
    row("GB", "United Kingdom", "Europe", ["EG"], NONE, None, PT, R, notes="3,000 ft outside controlled airspace; 4,000 to 6,000 ft in TMAs.",
        exceptions=[ex("London Heathrow", 6000, R, icao="EGLL")]),
    # ----------------------------------------------------------- Middle East
    row("AF", "Afghanistan", "Middle East", ["OA"], TYPICAL, 14000, PT, R, notes="Kabul."),
    row("BH", "Bahrain", "Middle East", ["OB"], FIXED, 13000, UF, C, tl=150, edition="2023-10-05", recheck=True,
        url="https://aim.mtt.gov.bh/eAIP/2023-10-05-AIRAC/html/eAIP/OB-ENR-1.7-en-BH.html"),
    row("IR", "Iran", "Middle East", ["OI"], TYPICAL, 9000, PT, R, notes="Tehran TMA; not necessarily nationwide."),
    row("IQ", "Iraq", "Middle East", ["OR"], NONE, None, PD, R, notes="Transition level FL160 (FL170 below 980 hPa); TA not stated."),
    row("IL", "Israel", "Middle East", ["LL"], FIXED, 18000, UF, R, tl=200,
        notes="Only a virtual-ATC wiki was found: 18,000 ft over the sea and 35,000 ft over land. A listing also cites a regional-QNH rule below FL330. The official LL-ENR-1.7 page was not read.",
        url="https://e-aip.azurefd.net/2026-08-06-AIRAC/html/eAIP/LL-ENR-1.7-en-GB.html", recheck=True),
    row("JO", "Jordan", "Middle East", ["OJ"], FIXED, 13000, UF, R, notes="Current AIP is not indexed; the 2007 ENR 1.7 does not show the value."),
    row("KW", "Kuwait", "Middle East", ["OK"], FIXED, 13000, UF, R, notes="Full AIP PDF not read."),
    pending("LB", "Lebanon", "Middle East", ["OL"]),
    row("OM", "Oman", "Middle East", ["OO"], FIXED, 13000, UF, C, tl=150, edition="2025-05-15", recheck=True,
        url="https://aim.caa.gov.om/eAIP_AMDT_02-25/final/2025-05-15-Non-AIRAC/html/eAIP/ENR-1.7-en-GB.html"),
    row("QA", "Qatar", "Middle East", ["OT"], FIXED, 13000, UF, L, tl=150, edition="2026-08-06", recheck=True,
        url="https://aim.gov.qa/AIP/11-JUN-2026/AIP-29/2026-08-06-000000/pdf/QA-ENR-1.7.pdf"),
    row("SA", "Saudi Arabia", "Middle East", ["OE"], FIXED, 13000, UF, L, tl=150, edition="2026-04-16",
        url="https://aimss.sans.com.sa/assets/FileManagerFiles/AIRAC%20AIP%20AMDT%2004_26_2026_04_16/eAIP/ENR%201.7-en-GB.html"),
    row("SY", "Syria", "Middle East", ["OS"], FIXED, 13000, UF, R, notes="Damascus FIR."),
    row("AE", "United Arab Emirates", "Middle East", ["OM"], FIXED, 13000, UF, R, notes="GCAA portal is gated."),
    row("YE", "Yemen", "Middle East", ["OY"], FIXED, 13000, UF, R),
    # ------------------------------------------------------------------ Asia
    row("BD", "Bangladesh", "Asia", ["VG"], FIXED, 6000, UF, R),
    row("BT", "Bhutan", "Asia", ["VQ"], FIXED, 18000, UF, L, tl=200, edition="2018 (2nd edition)", recheck=True,
        notes="Paro. Flight levels are not authorised below 18,000 ft.",
        url="https://www.doat.gov.bt/aipp/wp-content/uploads/2018/11/ENR1_7-Altimeter-Setting-Procedure.pdf?ver=1793762964"),
    row("BN", "Brunei", "Asia", ["WB"], FIXED, 11000, UF, C, edition="2026-03 Singapore AIP",
        notes="Stated in the Singapore AIP as common for Brunei, Malaysia and Singapore, except 10 NM around Mount Kinabalu."),
    row("CN", "China (mainland)", "Asia", ["Z"], NONE, None, PT, R, notes="Metric; typically 3,000 m (about 9,850 ft), varies by aerodrome."),
    row("GE", "Georgia", "Asia", ["UG"], NONE, None, PT, R,
        exceptions=[ex("Tbilisi", 11000, R, icao="UGTB"), ex("Kutaisi", 7000, R, icao="UGKO"), ex("Batumi", 7000, R, icao="UGSB")]),
    row("HK", "Hong Kong", "Asia", ["VH"], FIXED, 9000, PT, C, tl=110, edition="2026 ENR 1.7 and VHHH charts"),
    row("IN", "India", "Asia", ["VA", "VE", "VI", "VO"], NONE, None, PT, L, min_ta=4000, edition="2018 archive", recheck=True,
        notes="No national value; a TA is set per aerodrome, never below 4,000 ft.",
        url="https://aim-india.aai.aero.in/eAIP_Archive/11-10-2018/eAIP/IN-ENR%201.7-en-GB.html"),
    row("ID", "Indonesia", "Asia", ["WI", "WA"], TYPICAL, 11000, PT, R, notes="Verify national applicability."),
    row("JP", "Japan", "Asia", ["RJ", "RO"], FIXED, 14000, UF, R, notes="AIS Japan portal is gated."),
    row("KZ", "Kazakhstan", "Asia", ["UA"], FIXED, 10000, UF, R),
    row("MY", "Malaysia", "Asia", ["WM", "WB"], FIXED, 11000, UF, C, edition="2026-03 Singapore AIP",
        notes="Stated in the Singapore AIP as common for Brunei, Malaysia and Singapore, except 10 NM around Mount Kinabalu. CAAM's own page was not read."),
    row("MV", "Maldives", "Asia", ["VR"], TYPICAL, 11000, PT, R, notes="Male."),
    row("MM", "Myanmar", "Asia", ["VY"], NONE, None, PT, L, min_ta=3000, edition="2016-2018", recheck=True,
        notes="At least 3,000 ft above the aerodrome, rounded up to the next 1,000 ft; fixed values are tabulated in ENR 1.7-4 (6,000 to 13,000 ft listed).",
        url="https://www.ais.gov.mm/eAIP/2018-03-01-AIRAC/pdf/ENR-1.7.pdf"),
    row("NP", "Nepal", "Asia", ["VN"], NONE, None, UF, S, tl=150,
        notes="Listed as 13,500 ft, but the only 13,500 ft found is a TMA ceiling, not a TA. Left unset until the page is read."),
    row("PH", "Philippines", "Asia", ["RP"], TYPICAL, 11000, PT, R, notes="Manila chart (2024); CAAP page not read."),
    row("SG", "Singapore", "Asia", ["WS"], FIXED, 11000, UF, C, tl=130, edition="2026-03",
        url="https://aim-sg.caas.gov.sg/aim-content/uploads/aip/31-MAR-2026/AIP/2026-03-19-000000/html/eAIP/SG-ENR-1.7-en-GB.html"),
    row("KR", "South Korea", "Asia", ["RK"], FIXED, 14000, UF, C, tl=140, edition="2022-02-10", recheck=True,
        url="https://aim.koca.go.kr/eaipPub/Package/2022-02-10/html/eAIP/KR-ENR-1.7-en-GB.html"),
    row("LK", "Sri Lanka", "Asia", ["VC"], TYPICAL, 11000, PT, L, edition="2024-2025",
        notes="Anuradhapura (VCCA) and Colombo (VCBI) pages list 11,000 ft.",
        url="https://www.airport.lk/aasl/AIS/AMDT%20WEB/AIP%20FROM%2011%20MAR%202025/htm/124.htm"),
    row("TW", "Taiwan", "Asia", ["RC"], FIXED, 11000, UF, L, tl=130, edition="2024-05-16", recheck=True,
        url="https://ais.caa.gov.tw/eaip/AIRAC%20AIP%20AMDT%2003-24_2024_05_16/documents/PDF/RC-ENR%201.7.pdf"),
    row("TH", "Thailand", "Asia", ["VT"], FIXED, 11000, UF, L, tl=130, edition="2022-04-21", recheck=True,
        url="https://aip.caat.or.th/2022-04-21-AIRAC/html/eAIP/VT-ENR-1.7-en-GB.html"),
    row("UZ", "Uzbekistan", "Asia", ["UTT", "UTS", "UTF"], FIXED, 13000, UF, R),
    row("VN", "Vietnam", "Asia", ["VV"], NONE, None, PT, L, edition="2023-01", recheck=True,
        notes="Published per aerodrome on the instrument approach charts.",
        url="https://aim.vatm.vn/images/stories/vnaic.vn/SanPhamDichVu/AIPVietNam/Related%20Links/2023-01-AMDT/html/eAIP/ENR-1.7-en-GB.html"),
    pending("AM", "Armenia", "Asia", ["UD"]),
    pending("AZ", "Azerbaijan", "Asia", ["UB"]),
    pending("KH", "Cambodia", "Asia", ["VD"]),
    pending("KG", "Kyrgyzstan", "Asia", ["UC"]),
    pending("LA", "Laos", "Asia", ["VL"]),
    pending("PK", "Pakistan", "Asia", ["OP"]),
    pending("TJ", "Tajikistan", "Asia", ["UTD"]),
    pending("TM", "Turkmenistan", "Asia", ["UTA"]),
    # ---------------------------------------------------------------- Africa
    row("DZ", "Algeria", "Africa", ["DA"], NONE, None, PT, L, edition="2026-02-19",
        notes="Metric, per aerodrome.", url="https://www.sia-enna.dz/PDF/AIP/AD/AD2/DAAG/IAC2.pdf",
        exceptions=[ex("Algiers, 1,200 m", 3937, L, icao="DAAG"), ex("Ghardaia, 1,380 m", 4528, L, icao="DAUG")]),
    row("AO", "Angola", "Africa", ["FN"], NONE, None, PT, R,
        exceptions=[ex("Huambo", 3000, R, icao="FNHU"), ex("Saurimo", 6600, R, icao="FNSO")]),
    row("CV", "Cabo Verde", "Africa", ["GV"], NONE, None, PT, L, min_ta=1500, edition="2022-2024",
        notes="At least 1,500 ft above the aerodrome; published in AD 2.17 and on the charts.",
        url="https://eaip.asa.cv/2024-02-22-AIRAC/pdf/GV-aip-en-GB.pdf"),
    row("CM", "Cameroon", "Africa", ["FK"], NONE, None, PT, R, exceptions=[ex("Maroua-Salak", 4500, R, icao="FKKL")]),
    row("EG", "Egypt", "Africa", ["HE"], NONE, None, PT, R, notes="Older AIP extracts.",
        exceptions=[ex("Cairo", 4000, R, icao="HECA"), ex("Sharm El Sheikh", 9500, R, icao="HESH")]),
    row("ET", "Ethiopia", "Africa", ["HA"], NONE, None, PT, R, min_ta=1500, notes="At least 1,500 ft AGL.",
        exceptions=[ex("Addis Ababa", 14000, R, icao="HAAB")]),
    row("GN", "Guinea", "Africa", ["GU"], NONE, None, FM, R,
        formula={"type": "elevation_formula", "offsetFt": 3000, "roundUpToFt": None, "appliesTo": "uncontrolled aerodromes"}),
    row("KE", "Kenya", "Africa", ["HK"], NONE, None, PT, L, edition="2024-10-03", notes="Per aerodrome in AD 2.",
        exceptions=[ex("Malindi", 5000, L, icao="HKML")]),
    row("MW", "Malawi", "Africa", ["FW"], NONE, None, FM, R,
        formula={"type": "elevation_formula", "offsetFt": 3000, "roundUpToFt": None, "appliesTo": "aerodromes"}),
    row("MU", "Mauritius", "Africa", ["FI"], FIXED, 4000, PT, L, edition="2026-07-23",
        notes="Sir Seewoosagur Ramgoolam (FIMP). Transition level FL060 at QNH 980 hPa or more, FL070 at 945 to 979.9 hPa.",
        url="https://civil-aviation.govmu.org/eAIP/eAIPMauritius/final/2026-07-23-Extended/html/eAIP/ENR-1.7-en-GB.html"),
    row("MA", "Morocco", "Africa", ["GM"], NONE, None, PT, R, exceptions=[ex("Casablanca", 4000, R, icao="GMMN")]),
    row("RW", "Rwanda", "Africa", ["HR"], NONE, None, PT, R, notes="Individual aerodrome values."),
    row("SL", "Sierra Leone", "Africa", ["GF"], NONE, None, FM, R,
        formula={"type": "elevation_formula", "offsetFt": 3000, "roundUpToFt": None, "appliesTo": "uncontrolled aerodromes"}),
    row("SO", "Somalia", "Africa", ["HC"], NONE, None, FM, L, min_ta=None,
        notes="3,000 ft above aerodrome elevation, rounded up to the next 1,000 ft; never less than 450 m above an aerodrome.",
        url="https://aip.scaa.gov.so/eAIP/HC-ENR-1.7-en-GB.html",
        formula={"type": "elevation_formula", "offsetFt": 3000, "roundUpToFt": 1000, "appliesTo": "all other aerodromes in Somalia"}),
    row("ZA", "South Africa", "Africa", ["FA"], NONE, None, PT, C, edition="2022", recheck=True,
        notes="Per aerodrome, 3,500 to 9,500 ft. Within 25 NM of a listed aerodrome its value applies; beyond that in VMC the TA is 2,000 ft above ground.",
        exceptions=[ex(n, t, C, icao=i) for n, t, i in [
            ("Alexander Bay", 6000, "FAAB"), ("Bhisho", 7000, "FABE"), ("Bram Fischer (Bloemfontein)", 8000, "FABL"),
            ("Cape Town", 7500, "FACT"), ("East London", 7000, "FAEL"), ("George", 8000, "FAGG"),
            ("George Dick Montshioa", 7000, "FAMM"), ("Giyani", 5500, "FAGY"), ("Rand", 8000, "FAGM")]]
        + [ex("OR Tambo", 8000, L, icao="FAOR"), ex("Lanseria", 8000, L, icao="FALA"), ex("King Shaka (Durban)", 5500, L, icao="FALE")]),
    row("SS", "South Sudan", "Africa", ["HJ"], DEFAULT, 6000, DE, R, notes="Unless otherwise stated."),
    row("UG", "Uganda", "Africa", ["HU"], NONE, None, FM, R,
        notes="12,000 ft at Entebbe; 3,000 ft above elevation, rounded up, at other aerodromes.",
        formula={"type": "elevation_formula", "offsetFt": 3000, "roundUpToFt": None, "appliesTo": "aerodromes other than Entebbe"},
        exceptions=[ex("Entebbe", 12000, R, icao="HUEN")]),
    # ------------------------------------------------------------- Americas
    row("AR", "Argentina", "Americas", ["SA"], NONE, None, PT, R),
    row("BS", "Bahamas", "Americas", ["MY"], FIXED, 18000, UF, R, notes="Nassau, US system; the Bahamas AIP page was not read."),
    row("BO", "Bolivia", "Americas", ["SL"], NONE, None, PT, R,
        exceptions=[ex("La Paz El Alto", 18000, R, icao="SLLP"), ex("Palos Blancos", 5000, R, icao="SLPB")]),
    row("BR", "Brazil", "Americas", ["SB", "SD", "SI", "SJ", "SN", "SS", "SW"], NONE, None, PT, L,
        notes="Harmonisation to 10,000 ft is under way; check the chart."),
    row("CA", "Canada", "Americas", ["CY", "CZ"], FIXED, 18000, UF, L),
    row("CL", "Chile", "Americas", ["SC"], NONE, None, PT, R, notes="Some charts say by ATC."),
    row("CO", "Colombia", "Americas", ["SK"], FIXED, 18000, UF, R, notes="For example Medellin."),
    row("CU", "Cuba", "Americas", ["MU"], NONE, None, PT, R,
        exceptions=[ex("Havana", 3000, R, icao="MUHA"), ex("Cayo Coco", 3000, R, icao="MUCC"), ex("Santiago de Cuba", 6000, R, icao="MUCU")]),
    row("DO", "Dominican Republic", "Americas", ["MD"], FIXED, 17000, PT, L, edition="2026-11-26",
        notes="Santo Domingo FIR; Punta Cana (MDPC) AD 2.17 also lists 17,000 ft.",
        url="https://aip.sna.gob.do/Datos/AMDT_AIRAC/AMDT_AIRAC_10-26/AMDT_AIRAC_10-26.pdf"),
    row("EC", "Ecuador", "Americas", ["SE"], NONE, None, PT, R),
    row("GF", "French Guiana", "Americas", ["SO"], FIXED, 3000, PT, L, edition="2026-10-01",
        notes="Cayenne TMA.", url="https://www.sia.aviation-civile.gouv.fr/media/dvd/eAIP_26_NOV_2026/CAR-SAM-NAM/AIRAC-2026-10-01/html/eAIP/FR-AD-2.SOCA-fr-FR.html"),
    row("GY", "Guyana", "Americas", ["SY"], FIXED, 3000, PT, R, notes="Georgetown (SYCJ)."),
    row("JM", "Jamaica", "Americas", ["MK"], FIXED, 17000, PT, R, notes="Kingston (MKJP)."),
    row("MX", "Mexico", "Americas", ["MM"], FIXED, 18500, UF, R,
        notes="From a regulatory filing; the live AIP check is pending. 20,000 ft is mentioned for high-terrain FIRs."),
    row("PY", "Paraguay", "Americas", ["SG"], FIXED, 3000, UF, R),
    row("PE", "Peru", "Americas", ["SP"], NONE, None, PT, R),
    row("PR", "Puerto Rico", "Americas", ["TJ"], FIXED, 18000, UF, L, notes="US system."),
    row("SR", "Suriname", "Americas", ["SM"], FIXED, 3000, PT, R, notes="Paramaribo (SMJP)."),
    row("US", "United States", "Americas", ["K", "PA", "PH"], FIXED, 18000, UF, L),
    row("UY", "Uruguay", "Americas", ["SU"], FIXED, 3000, UF, R),
    row("VE", "Venezuela", "Americas", ["SV"], NONE, None, PT, R),
    # --------------------------------------------------------------- Oceania
    row("AS", "American Samoa", "Oceania", ["NSTU"], FIXED, 18000, UF, L, notes="US system."),
    row("AU", "Australia", "Oceania", ["Y"], FIXED, 10000, UF, L, notes="AIP ENR 1.7; the Airservices page was not read."),
    row("CK", "Cook Islands", "Oceania", ["NC"], FIXED, 13000, UF, L, edition="2018 read; 2024-06-13 listed",
        url="https://www.transport.gov.ck/wp-content/uploads/2024/06/aip_cookislands_master_13jun24_bkmk.pdf"),
    row("FJ", "Fiji", "Oceania", ["NF"], FIXED, 11000, UF, R, tl=130, notes="Nadi FIR."),
    row("PF", "French Polynesia", "Oceania", ["NT"], FIXED, 9000, PT, L, edition="2026-10-29",
        notes="Tahiti TMA (NTAA). The AIP page was not readable here, so treat as unverified."),
    row("GU", "Guam", "Oceania", ["PG"], FIXED, 18000, UF, L, notes="US system."),
    row("NC", "New Caledonia", "Oceania", ["NW"], FIXED, 11000, UF, C, edition="SIA AIC 07/18", recheck=True,
        notes="New Caledonia QNH area.", url="https://www.sia.aviation-civile.gouv.fr/documents/download/f/d/535903"),
    row("NZ", "New Zealand", "Oceania", ["NZ"], FIXED, 13000, UF, L),
    row("PG", "Papua New Guinea", "Oceania", ["AY"], FIXED, 20000, UF, R, tl=210),
    row("SB", "Solomon Islands", "Oceania", ["AG"], FIXED, 11000, UF, R),
    pending("KI", "Kiribati", "Oceania", ["NG"]),
    pending("MH", "Marshall Islands", "Oceania", ["PK"]),
    pending("FM", "Micronesia", "Oceania", ["PT"]),
    pending("NR", "Nauru", "Oceania", ["AN"]),
    pending("PW", "Palau", "Oceania", ["PTRO"]),
    pending("WS", "Samoa", "Oceania", ["NSFA"]),
    pending("TO", "Tonga", "Oceania", ["NFTF"]),
    pending("TV", "Tuvalu", "Oceania", ["NGFU"]),
    pending("VU", "Vanuatu", "Oceania", ["NV"]),
]


def build() -> dict:
    ids = [r["id"] for r in ROWS]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate row id")
    counts: dict[str, int] = {}
    for r in ROWS:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {
        "schemaVersion": 1,
        "dataset": "transition_altitudes",
        "purpose": "Planning information only. Not for operational use: always verify the transition altitude on the current approach or terminal chart.",
        "units": "feet AMSL unless a note says otherwise",
        "statusKey": {
            "confirmed_aip": "Value read on an official AIP, eAIP or regulatory page by the maintainer.",
            "listed_aip": "Credited to an official AIP in the compiled list; the page was not read by the maintainer.",
            "reference": "Secondary, community or chart reference. Use as a hint only.",
            "see_chart": "No reliable figure. The TA is on the chart.",
        },
        "taKindKey": {
            "fixed": "One value for the whole scope.",
            "default": "Default value with the listed exceptions.",
            "typical": "A typical or reference value; the real TA varies by TMA or aerodrome.",
            "none": "No single value: use exceptions, the formula or the chart.",
        },
        "scopeKey": {
            "uniform_fir": "Same TA across the FIR or state.",
            "default_with_exceptions": "A default plus listed exceptions.",
            "per_tma_or_ad": "Set per TMA or aerodrome.",
            "elevation_formula": "Computed from aerodrome elevation (offsetFt above it, rounded up to roundUpToFt when stated). Do not compute it for aerodromes outside appliesTo.",
            "pending": "Not known.",
        },
        "lookup": "Match the aerodrome ICAO code first against exceptions[].icao, then the longest icaoPrefixes entry. Prefixes are a best-effort hint.",
        "coverageNote": "States and territories not listed (other African and Caribbean states, for example) have no value here: use the chart.",
        "license": "Facts compiled from state AIPs and secondary references; commercial reuse of the compiled table has not been reviewed.",
        "statusCounts": counts,
        "records": ROWS,
    }


def main() -> None:
    data = build()
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(data['records'])} rows written to {OUT.relative_to(ROOT)}: {data['statusCounts']}")


if __name__ == "__main__":
    main()
