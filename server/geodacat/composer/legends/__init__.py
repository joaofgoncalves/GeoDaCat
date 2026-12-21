"""Class codes and sRGB colours. Sources and credits in scripts/third_party.py."""

CORINE = {
    111: ("#e6004d", "Continuous urban fabric"),
    112: ("#ff0000", "Discontinuous urban fabric"),
    121: ("#cc4df2", "Industrial or commercial units"),
    122: ("#cc0000", "Road and rail networks and associated land"),
    123: ("#e6cccc", "Port areas"),
    124: ("#e6cce6", "Airports"),
    131: ("#a600cc", "Mineral extraction sites"),
    132: ("#a64dcc", "Dump sites"),
    133: ("#ff4dff", "Construction sites"),
    141: ("#ffa6ff", "Green urban areas"),
    142: ("#ffe6ff", "Sport and leisure facilities"),
    211: ("#ffffa8", "Non-irrigated arable land"),
    212: ("#ffff00", "Permanently irrigated land"),
    213: ("#e6e600", "Rice fields"),
    221: ("#e68000", "Vineyards"),
    222: ("#f2a64d", "Fruit trees and berry plantations"),
    223: ("#e6a600", "Olive groves"),
    231: ("#e6e64d", "Pastures"),
    241: ("#ffe6a6", "Annual crops associated with permanent crops"),
    242: ("#ffe64d", "Complex cultivation patterns"),
    243: ("#e6cc4d", "Agriculture with natural vegetation"),
    244: ("#f2cca6", "Agro-forestry areas"),
    311: ("#80ff00", "Broad-leaved forest"),
    312: ("#00a600", "Coniferous forest"),
    313: ("#4dff00", "Mixed forest"),
    321: ("#ccf24d", "Natural grasslands"),
    322: ("#a6ff80", "Moors and heathland"),
    323: ("#a6e64d", "Sclerophyllous vegetation"),
    324: ("#a6f200", "Transitional woodland-shrub"),
    331: ("#e6e6e6", "Beaches, dunes, sands"),
    332: ("#cccccc", "Bare rocks"),
    333: ("#ccffcc", "Sparsely vegetated areas"),
    334: ("#000000", "Burnt areas"),
    335: ("#a6e6cc", "Glaciers and perpetual snow"),
    411: ("#a6a6ff", "Inland marshes"),
    412: ("#4d4dff", "Peat bogs"),
    421: ("#ccccff", "Salt marshes"),
    422: ("#e6e6ff", "Salines"),
    423: ("#a6a6e6", "Intertidal flats"),
    511: ("#00ccf2", "Water courses"),
    512: ("#80f2e6", "Water bodies"),
    521: ("#00ffa6", "Coastal lagoons"),
    522: ("#a6ffe6", "Estuaries"),
    523: ("#e6f2ff", "Sea and ocean"),
}

WORLDCOVER = {
    10: ("#006400", "Tree cover"),
    20: ("#ffbb22", "Shrubland"),
    30: ("#ffff4c", "Grassland"),
    40: ("#f096ff", "Cropland"),
    50: ("#fa0000", "Built-up"),
    60: ("#b4b4b4", "Bare / sparse vegetation"),
    70: ("#f0f0f0", "Snow and ice"),
    80: ("#0064c8", "Permanent water bodies"),
    90: ("#0096a0", "Herbaceous wetland"),
    95: ("#00cf75", "Mangroves"),
    100: ("#fae6a0", "Moss and lichen"),
}


def official(values: list[int]) -> dict[int, tuple[str, str]]:
    for legend in (CORINE, WORLDCOVER):
        if values and set(values) <= legend.keys():
            return legend
    return {}
