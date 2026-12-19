from geodacat.extract.documents import parse


def content(xml: str) -> tuple[str, dict[str, list[str]]] | None:
    found = parse("x.xml", xml.encode())
    return (found.standard, found.content) if found else None


def test_fgdc() -> None:
    assert content(
        """<metadata><idinfo><citation><citeinfo><origin>USGS</origin><pubdate>2001</pubdate>
        <title>Rivers</title></citeinfo></citation><descript><abstract>All rivers.</abstract>
        </descript><keywords><theme><themekey>water</themekey><themekey>rivers</themekey></theme>
        </keywords></idinfo></metadata>"""
    ) == (
        "FGDC",
        {"title": ["Rivers"], "abstract": ["All rivers."], "keywords": ["water", "rivers"],
         "organisations": ["USGS"], "dates": ["2001"]},
    )  # fmt: skip


def test_esri_descriptions_lose_their_html() -> None:
    found = content(
        """<metadata><Esri/><dataIdInfo><idCitation><resTitle>Parcels</resTitle></idCitation>
        <idAbs>&lt;DIV&gt;&lt;P&gt;First &amp;amp; best&lt;/P&gt;
        &lt;P&gt;Second&lt;/P&gt;&lt;/DIV&gt;</idAbs><searchKeys><keyword>cadastre</keyword></searchKeys></dataIdInfo></metadata>"""
    )
    assert found == (
        "Esri",
        {"title": ["Parcels"], "abstract": ["First & best\nSecond"], "keywords": ["cadastre"]},
    )


def test_iso_codes_and_a_record_inside_an_answer() -> None:
    found = content(
        """<csw:GetRecordByIdResponse xmlns:csw="c" xmlns:gmd="g" xmlns:gco="o"><gmd:MD_Metadata>
        <gmd:language><gmd:LanguageCode codeListValue="por"/></gmd:language>
        <gmd:abstract><gco:CharacterString>Solos</gco:CharacterString></gmd:abstract>
        </gmd:MD_Metadata></csw:GetRecordByIdResponse>"""
    )
    assert found == ("ISO 19115", {"abstract": ["Solos"], "language": ["por"]})


def test_other_xml_is_not_metadata() -> None:
    assert content("<StyledLayerDescriptor/>") is None
    assert content("<metadata><other/></metadata>") is None
    assert content("not xml at all") is None
    # An "entity bomb" must not fill the memory.
    bomb = (
        "<!DOCTYPE a [<!ENTITY x 'ha'>"
        + "".join(f"<!ENTITY x{i} '{f'&x{i - 1 if i else str()};' * 20}'>" for i in range(12))
        + "]><metadata><idinfo><descript><abstract>&x11;</abstract></descript></idinfo></metadata>"
    )
    assert content(bomb) is None
