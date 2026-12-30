"""Headlines from RSS feeds you choose (NEWS_FEEDS in .env, comma separated)."""
import xml.etree.ElementTree as ET
import requests
from .. import config as C


def parse(xml_text):
    """Titles from an RSS or Atom document."""
    root = ET.fromstring(xml_text)
    titles = [e.text for e in root.iter() if e.tag.split("}")[-1] == "title" and e.text]
    return [t.strip() for t in titles[1:]]        # first title is the feed's own name


def headlines(feeds=None, limit=40):
    """Returns (headlines, errors). A failing feed is reported, not raised."""
    out, errors = [], []
    for url in feeds if feeds is not None else C.NEWS_FEEDS:
        try:
            r = requests.get(url, timeout=10, headers={"User-Agent": "trading-desk/1.0"})
            r.raise_for_status()
            out += parse(r.text)
        except (requests.RequestException, ET.ParseError) as e:
            errors.append(f"{url}: {type(e).__name__}")
    return list(dict.fromkeys(out))[:limit], errors
