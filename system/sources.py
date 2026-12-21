"""Fetch and parse the rating sources for the college football prediction model.

Each parser returns {espn_team_id: {...values...}} plus a list of names it could not match.
Raw pages are saved under data/ratings/raw/<date>/ so every week's inputs are kept.
"""
import html, json, os, re, sys, urllib.request
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "scraper"))
import build as b

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
URLS = {
    "sagarin": "http://sagarin.com/sports/cfsend.htm",
    "fpi": "https://site.web.api.espn.com/apis/fitt/v3/sports/football/college-football/powerindex?region=us&lang=en&limit=300",
    "fei": "https://www.bcftoys.com/{year}-fei/",
    "sp": "https://cfbupdate.com/sp-ratings",
    "ncaa_fbs": "https://www.ncaa.com/stats/football/fbs/current/team/21",
    "ncaa_fcs": "https://www.ncaa.com/stats/football/fcs/current/team/21",
}
# source spellings that the fuzzy matcher can't work out on its own
NAME_FIX = {
    "miami-florida": "Miami Hurricanes", "miami-ohio": "Miami (OH) RedHawks", "miami (fl)": "Miami Hurricanes",
    "miami (oh)": "Miami (OH) RedHawks", "ole miss": "Ole Miss Rebels", "mississippi": "Ole Miss Rebels",
    "nc state": "NC State Wolfpack", "north carolina st.": "NC State Wolfpack", "uconn": "UConn Huskies",
    "connecticut": "UConn Huskies", "southern miss": "Southern Miss Golden Eagles", "southern mississippi": "Southern Miss Golden Eagles",
    "app state": "App State Mountaineers", "appalachian st.": "App State Mountaineers", "appalachian state": "App State Mountaineers",
    "louisiana": "Louisiana Ragin' Cajuns", "louisiana-lafayette": "Louisiana Ragin' Cajuns", "ul lafayette": "Louisiana Ragin' Cajuns",
    "ul monroe": "UL Monroe Warhawks", "louisiana-monroe": "UL Monroe Warhawks", "la.-monroe": "UL Monroe Warhawks",
    "usc": "USC Trojans", "southern california": "USC Trojans", "ucf": "UCF Knights", "central florida": "UCF Knights",
    "byu": "BYU Cougars", "smu": "SMU Mustangs", "tcu": "TCU Horned Frogs", "lsu": "LSU Tigers", "utsa": "UTSA Roadrunners",
    "utep": "UTEP Miners", "unlv": "UNLV Rebels", "uab": "UAB Blazers", "fiu": "Florida International Panthers",
    "fau": "Florida Atlantic Owls", "umass": "Massachusetts Minutemen", "massachusetts": "Massachusetts Minutemen",
    "hawaii": "Hawai'i Rainbow Warriors", "hawai'i": "Hawai'i Rainbow Warriors", "san jose state": "San José State Spartans",
    "san jose st.": "San José State Spartans", "texas a&m": "Texas A&M Aggies", "pitt": "Pittsburgh Panthers",
    "army west point": "Army Black Knights", "army": "Army Black Knights", "navy": "Navy Midshipmen",
    "central florida(ucf)": "UCF Knights", "louisianamonroe(ulm)": "UL Monroe Warhawks", "monmouth-nj": "Monmouth Hawks",
    "utrgv": "UT Rio Grande Valley Vaqueros", "ut rio grande valley": "UT Rio Grande Valley Vaqueros", "mcneese state": "McNeese Cowboys",
    "mcneese": "McNeese Cowboys", "cal poly-slo": "Cal Poly Mustangs", "st. thomas-mn.": "St. Thomas Tommies", "st. thomas (mn)": "St. Thomas Tommies",
    "grambling state": "Grambling Tigers", "grambling": "Grambling Tigers", "stonehill college": "Stonehill Skyhawks",
    "nicholls state": "Nicholls Colonels", "nicholls": "Nicholls Colonels", "presbyterian college": "Presbyterian Blue Hose",
    "fla. atlantic": "Florida Atlantic Owls", "albany-ny": "UAlbany Great Danes", "albany": "UAlbany Great Danes", "ualbany": "UAlbany Great Danes",
}


ABBR = {"Ill.": "Illinois", "Ark.": "Arkansas", "Caro.": "Carolina", "Wash.": "Washington", "Mich.": "Michigan",
        "Ky.": "Kentucky", "Ala.": "Alabama", "Ga.": "Georgia", "Tenn.": "Tennessee", "La.": "Louisiana", "Fla.": "Florida",
        "Ariz.": "Arizona", "Colo.": "Colorado", "Ind.": "Indiana", "Miss.": "Mississippi", "Mo.": "Missouri", "Va.": "Virginia",
        "N.C.": "North Carolina", "Conn.": "Connecticut", "Ore.": "Oregon", "Ky": "Kentucky", "Okla.": "Oklahoma", "Tex.": "Texas",
        "N.M.": "New Mexico", "Cal": "California", "So.": "Southern", "Val.": "Valley", "Int'l": "International"}
NAME_FIX.update({"liu post": "Long Island University Sharks", "liu": "Long Island University Sharks", "ut san antonio": "UTSA Roadrunners", "fl atlantic": "Florida Atlantic Owls", "kennesaw": "Kennesaw State Owls", "coastal car": "Coastal Carolina Chanticleers", "florida intl": "Florida International Panthers", "cs sacramento": "Sacramento State Hornets", "monmouth nj": "Monmouth Hawks", "suny albany": "UAlbany Great Danes", "mcneese st": "McNeese Cowboys", "st thomas mn": "St. Thomas Tommies", "houston chr": "Houston Christian Huskies", "citadel": "The Citadel Bulldogs", "central conn": "Central Connecticut Blue Devils", "nicholls st": "Nicholls Colonels", "southern univ": "Southern Jaguars", "mississippi val.": "Mississippi Valley State Delta Devils", "southeastern la.": "SE Louisiana Lions", "alcorn": "Alcorn State Braves", "alcorn state": "Alcorn State Braves", "lamar university": "Lamar Cardinals", "lamar": "Lamar Cardinals"})


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read().decode("utf-8", "replace")


class Teams:
    def __init__(self):
        T = json.load(open(os.path.join(ROOT, "docs", "data", "teams.json")))["teams"]
        self.t = T
        self.comps = [{"id": i, "name": v["name"], "short": v["short"], "abbr": v["abbr"],
                       "loc": v["name"].rsplit(" ", 1)[0], "nick": v["name"].rsplit(" ", 1)[-1]} for i, v in T.items()]
        self.by_name = {v["name"].lower(): i for i, v in T.items()}

    def level(self, tid):
        return self.t[tid]["level"]

    def find(self, name, level=None):
        n = html.unescape(name).strip()
        fix = NAME_FIX.get(n.lower().replace("  ", " "))
        if fix and fix.lower() in self.by_name:
            return self.by_name[fix.lower()]
        n2 = n.replace("St.", "State").replace(" University", "")
        for a, full in ABBR.items():
            n2 = re.sub(rf"\b{re.escape(a)}(?=\s|$)", full, n2)
        best = (0, None)
        for c in self.comps:
            if level and self.t[c["id"]]["level"] != level:
                continue
            s = max(b.sim(n, c), b.sim(n2, c))
            if s > best[0]:
                best = (s, c["id"])
        return best[1] if best[0] >= 0.86 else None


def parse_sagarin(text, teams):
    pre = html.unescape(re.sub(r"<[^>]+>", "", text))
    out, miss = {}, []
    m = re.search(r"through games of ([^\n]+)", pre)
    asof = m.group(1).strip() if m else None
    for line in pre.splitlines():
        r = re.match(r"\s*(\d+)\s+(.+?)\s+(A|AA)\s+=\s+([\d.-]+)\s+\d+\s+\d+.*?\|.*?\|\s*([\d.-]+)\s+\d+\s*\|", line)
        if not r:
            continue
        name, div, pred = r.group(2).strip(), r.group(3), float(r.group(5))
        tid = teams.find(name, "FBS" if div == "A" else "FCS")
        if tid and tid not in out:
            out[tid] = {"predictor": pred, "name": name}
        elif not tid and name not in miss:
            miss.append(name)
    return out, miss, asof


def parse_fpi(text, teams):
    d = json.loads(text)
    out = {}
    for t in d.get("teams") or []:
        tid = str(t["team"]["id"])
        cat = next((c for c in t.get("categories") or [] if c.get("name") == "fpi"), None)
        if cat and cat.get("values"):
            out[tid] = {"fpi": float(cat["values"][0]), "name": t["team"].get("displayName")}
    return out, [], None


def parse_fei(text, teams):
    out, miss = {}, []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S):
        tds = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        tds = [x for x in tds if x != ""]
        if len(tds) < 5 or not tds[0].isdigit():
            continue
        name = tds[1]
        try:
            fei = float(tds[4])
        except ValueError:
            continue
        tid = teams.find(name, "FBS")
        if tid:
            out[tid] = {"fei": fei, "name": name}
        else:
            miss.append(name)
    return out, miss, None


def parse_ncaa(pages, teams, level):
    out, miss = {}, []
    for text in pages:
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S):
            tds = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            tds = [x for x in tds if x != ""]
            if len(tds) < 4 or not tds[0].isdigit():
                continue
            name, g, plays = tds[1], tds[2], tds[3].replace(",", "")
            if not (g.isdigit() and plays.isdigit()):
                continue
            tid = teams.find(name, level) or teams.find(name)
            if tid:
                out[tid] = {"games": int(g), "plays": int(plays), "name": name}
            else:
                miss.append(name)
    return out, miss, None


def parse_sp(text, teams):
    """SP+ overall / offense / defense from cfbupdate.com's SP+ table."""
    out, miss = {}, []
    for tbl in re.findall(r"<table.*?</table>", text, re.S):
        heads = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", h))).strip() for h in re.findall(r"<th[^>]*>(.*?)</th>", tbl, re.S)]
        if heads[:4] != ["Team", "SP+ Rating", "Offense", "Defense"]:
            continue
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tbl, re.S):
            c = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", x))).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            if len(c) < 4:
                continue
            m = re.match(r"\d+\.\s+(.+?)\s+\(\d+-\d+(?:-\d+)?\)$", c[0])
            name = m.group(1) if m else c[0]
            num = lambda x: float(x.split()[0])
            tid = teams.find(name, "FBS")
            if tid:
                out[tid] = {"sp": num(c[1]), "off": num(c[2]), "def": num(c[3]), "name": name}
            else:
                miss.append(name)
    return out, miss, None
