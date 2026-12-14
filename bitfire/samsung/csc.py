"""Samsung CSC (sales/region) codes, for the searchable picker.

BitFire works with **any** 3-character CSC, so a code missing here can still be typed in.
The phone reports its own CSC over USB; you can also find it under
Settings › About phone › Software information › Service provider software version.
"""

CSC_CODES: dict[str, str] = {
    # Europe - multi-CSC
    "EUX": "Europe (multi-CSC, Exynos/Snapdragon)", "EUY": "Europe - Balkans (multi-CSC)",
    "BTU": "United Kingdom", "EVR": "United Kingdom (EE)", "O2U": "United Kingdom (O2)",
    "VOD": "United Kingdom (Vodafone)", "H3G": "United Kingdom (Three)", "XEU": "United Kingdom / Ireland",
    "DBT": "Germany", "DTM": "Germany (Telekom)", "VD2": "Germany (Vodafone)", "EPL": "Germany (E-Plus)",
    "XEF": "France", "FTM": "France (Orange)", "SFR": "France (SFR)", "BOG": "France (Bouygues)",
    "ITV": "Italy", "TIM": "Italy (TIM)", "OMN": "Italy (Vodafone)", "WIN": "Italy (Wind Tre)",
    "PHE": "Spain", "XEC": "Spain (Movistar)", "AMN": "Spain (Orange)", "ATL": "Spain (Vodafone)",
    "TPH": "Portugal", "TMN": "Portugal (MEO)", "PHN": "Netherlands", "VDF": "Netherlands (Vodafone)",
    "LUX": "Belgium / Luxembourg", "PRO": "Belgium (Proximus)", "AUT": "Switzerland", "SWC": "Switzerland (Swisscom)",
    "ATO": "Austria", "MOT": "Austria (A1)", "NEE": "Nordic countries", "TNO": "Norway (Telenor)",
    "TDC": "Denmark", "TEN": "Norway", "VDS": "Sweden", "ELS": "Finland",
    "XEO": "Poland", "PLS": "Poland (Plus)", "TPL": "Poland (T-Mobile)", "PRT": "Poland (Play)",
    "XEZ": "Czech Republic", "ORX": "Slovakia", "XEH": "Hungary", "ROM": "Romania", "CNX": "Romania (Vodafone)",
    "BGL": "Bulgaria", "CRO": "Croatia", "SIO": "Slovenia", "SEB": "Baltics", "EUR": "Greece",
    "CYV": "Cyprus", "SEK": "Ukraine", "SER": "Russia", "CAU": "Caucasus", "SKZ": "Kazakhstan",
    "MKD": "North Macedonia", "TOP": "Serbia", "TRA": "Bosnia", "MBM": "Malta / Montenegro", "TUR": "Turkey",
    "ILO": "Israel", "PTR": "Israel (Partner)", "CEL": "Israel (Cellcom)", "PCL": "Israel (Pelephone)",
    # Middle East & Africa
    "MID": "Middle East / Iraq", "XSG": "United Arab Emirates", "KSA": "Saudi Arabia", "ARB": "Arabic countries",
    "EGY": "Egypt", "TUN": "Tunisia", "MWD": "Morocco", "ECT": "Nigeria / West Africa", "AFR": "East Africa",
    "XFA": "South Africa", "XFE": "South Africa", "XFV": "South Africa (Vodacom)", "LEV": "Levant",
    "AFG": "Afghanistan", "THR": "Iran", "PAK": "Pakistan",
    # Asia
    "INS": "India", "INU": "India (unbranded)", "SLK": "Sri Lanka", "BNG": "Bangladesh", "NPL": "Nepal",
    "XID": "Indonesia", "XME": "Malaysia", "XSP": "Singapore", "SIN": "Singapore (SingTel)", "STH": "Singapore (StarHub)",
    "XTC": "Philippines (open)", "GLB": "Philippines (Globe)", "SMA": "Philippines (Smart)",
    "THL": "Thailand", "XXV": "Vietnam", "CAM": "Cambodia", "MYM": "Myanmar", "LAO": "Laos",
    "TGY": "Hong Kong", "BRI": "Taiwan", "CHC": "China (open)", "CHN": "China", "CHM": "China (China Mobile)",
    "KOO": "Korea (open)", "SKC": "Korea (SKT)", "KTC": "Korea (KT)", "LUC": "Korea (LG U+)",
    "DCM": "Japan (docomo)", "KDI": "Japan (au/KDDI)", "SBM": "Japan (SoftBank)", "RKT": "Japan (Rakuten)",
    "XJP": "Japan (open)",
    # Oceania
    "XSA": "Australia", "TEL": "Australia (Telstra)", "OPS": "Australia (Optus)", "VAU": "Australia (Vodafone)",
    "XNZ": "New Zealand", "NZC": "New Zealand (2degrees)", "VNZ": "New Zealand (One NZ)",
    # Americas
    "XAA": "USA (unlocked)", "ATT": "USA (AT&T)", "AIO": "USA (Cricket)", "TMB": "USA (T-Mobile)",
    "SPR": "USA (Sprint)", "VZW": "USA (Verizon)", "USC": "USA (US Cellular)", "TFN": "USA (TracFone)",
    "DSH": "USA (Boost / DISH)", "CHA": "USA (Spectrum)", "CCT": "USA (Comcast / Xfinity)",
    "XAC": "Canada (unlocked)", "BMC": "Canada (Bell)", "BWA": "Canada (Rogers)", "TLS": "Canada (Telus)",
    "VMC": "Canada (Virgin)", "FMC": "Canada (Fido)", "KDO": "Canada (Koodo)", "ESK": "Canada (EastLink)",
    "VTR": "Canada (Videotron)", "MTA": "Canada (Freedom)", "SPC": "Canada (Sasktel)",
    "ZTO": "Brazil", "ZVV": "Brazil (Vivo)", "ZTM": "Brazil (TIM)", "ZTA": "Brazil (Claro)",
    "MXO": "Mexico (open)", "TCE": "Mexico (Telcel)", "UNE": "Mexico (AT&T)",
    "ARO": "Argentina", "UFN": "Argentina (Movistar)", "CTI": "Argentina (Claro)", "PSN": "Argentina (Personal)",
    "CHO": "Chile", "CHE": "Chile (Entel)", "CHL": "Chile (Claro)", "CHT": "Chile (Movistar)",
    "COO": "Colombia", "COM": "Colombia (Movistar)", "COB": "Colombia (Tigo)", "PEO": "Peru",
    "PET": "Peru (Movistar)", "PBS": "Peru (Bitel)", "PNT": "Peru (Entel)", "UYO": "Uruguay",
    "UYA": "Uruguay (Antel)", "PGU": "Guatemala", "TPA": "Panama", "TTT": "Trinidad & Tobago",
    "JDI": "Jamaica (Digicel)", "EON": "Ecuador", "BVO": "Bolivia",
}


def label(code: str) -> str:
    code = code.upper()
    name = CSC_CODES.get(code)
    return f"{code}  —  {name}" if name else code
