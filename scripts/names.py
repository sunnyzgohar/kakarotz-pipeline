"""Dragon Ball names, shared by the script writer (GitHub) and the demand check (PC). No third-party imports."""
import re

# Every Dragon Ball name the writer might drop. A name in the script must be one the title or the arc allows.
# Case-sensitive on purpose ("Pan", "Cell" as names); "Hit" is left out - too common as a plain word.
DB_NAMES = ["Goku", "Vegeta", "Gohan", "Goten", "Trunks", "Piccolo", "Krillin", "Bulma", "Chi-Chi", "Videl", "Pan",
            "Bra", "Yamcha", "Tien", "Chiaotzu", "Master Roshi", "Roshi", "Android 17", "Android 18", "Android 16",
            "Frieza", "Cooler", "Cell", "Cell Max", "Buu", "Majin Buu", "Kid Buu", "Babidi", "Dabura", "Raditz",
            "Nappa", "Bardock", "Broly", "Paragus", "Cheelai", "Beerus", "Whis", "Champa", "Vados", "Zeno", "Jiren",
            "Toppo", "Belmod", "Dyspo", "Kefla", "Caulifla", "Kale", "Cabba", "Zamasu", "Goku Black", "Hearts",
            "Moro", "Granolah", "Gas", "Gamma", "Gamma 1", "Gamma 2", "Magenta", "Hedo", "Gogeta", "Vegito",
            "Gotenks", "Shenron", "King Kai", "Supreme Kai", "Mr. Satan", "Hercule", "Uub", "Omega Shenron",
            "Baby", "Janemba", "Hirudegarn", "Glorio", "Gomah", "Masked Majin", "Yamcha", "Launch", "Oolong"]
JP_NAMES = {"悟空": "Goku", "ベジータ": "Vegeta", "悟飯": "Gohan", "ピッコロ": "Piccolo", "ビルス": "Beerus",
            "ウイス": "Whis", "ブルマ": "Bulma", "フリーザ": "Frieza", "ブロリー": "Broly", "ジレン": "Jiren",
            "トランクス": "Trunks", "悟天": "Goten", "クリリン": "Krillin", "セル": "Cell", "ブウ": "Buu",
            "ザマス": "Zamasu", "ゴクウブラック": "Goku Black", "パン": "Pan", "ゴマー": "Gomah",
            "人造人間17号": "Android 17", "人造人間18号": "Android 18", "ゴテンクス": "Gotenks", "ゴジータ": "Gogeta",
            "ベジット": "Vegito", "神龍": "Shenron", "シェンロン": "Shenron", "トッポ": "Toppo", "ケフラ": "Kefla",
            "魔人ブウ": "Majin Buu", "未来トランクス": "Trunks"}
# plain English words too: only counted as names when written with a capital letter, even in ignore-case mode
AMBIGUOUS = {"Pan", "Bra", "Cell", "Gas", "Baby", "Launch", "Hearts", "Kale", "Gamma", "Magenta", "Moro"}


def names_in(text, ignore_case=False):
    """Dragon Ball names in a piece of text (longest first, so 'Goku Black' is not also counted as 'Goku').
    ignore_case is for search phrases and fan titles ("goku vs jiren", "VEGETA vs ANDROID 18")."""
    found, rest = set(), text
    for n in sorted(DB_NAMES, key=len, reverse=True):
        flags = re.I if ignore_case and n not in AMBIGUOUS else 0
        pat = rf"(?<![\w-]){re.escape(n)}(?![\w-])"
        if re.search(pat, rest, flags):
            found.add(n)
            rest = re.sub(pat, " ", rest, flags=flags)
    return found
