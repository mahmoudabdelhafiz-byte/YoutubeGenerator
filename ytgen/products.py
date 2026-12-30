"""The products the daily Shorts promote, one a day in turn.

products.json is the only source of product claims: the writer is told to use nothing else. Keep it to
facts that are already public on each product's own page.
"""
import json

REQUIRED = ("name", "url", "audience", "facts")


def load(path):
    if not path.exists():
        return []
    items = json.loads(path.read_text(encoding="utf-8"))
    for p in items:
        missing = [k for k in REQUIRED if not p.get(k)]
        if missing:
            raise ValueError(f"{path}: {p.get('name', 'a product')} is missing {', '.join(missing)}")
    return items


def pick(items, jobs, name=None):
    """The product that has waited longest; ones never used go first, in file order."""
    if name:
        for p in items:
            if p["name"].lower() == name.strip().lower():
                return p
        raise ValueError(f"no product called '{name}'; have: " + ", ".join(p["name"] for p in items))
    last = {j.product.get("name"): i for i, j in enumerate(jobs) if j.product and j.daily}
    return min(items, key=lambda p: last.get(p["name"], -1))


def brief(product):
    if not product:
        return ""
    return (f"\nThis video is for {product['name']}, made by our own company. Its verified facts:\n- "
            + "\n- ".join(product["facts"])
            + "\nSay nothing about the product beyond these facts: no numbers, customers, awards, prices, "
              "guarantees or comparisons with named competitors.\n")


def spoken_name(product, text):
    for written, said in (product.get("say") or {}).items():
        text = text.replace(written, said)
    return text
