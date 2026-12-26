# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""A map picture of each delivery zone, for the cashier without internet.

Map pictures from openstreetmap.org may not be stored for offline use, but its data may (ODbL,
"© OpenStreetMap contributors"). So the server asks Overpass for the zone's streets and buildings
once, draws its own picture of them (Web Mercator, so it sits exactly on the map), and keeps the
street names / building numbers apart (the cashier's screen writes them, Arabic included). It is
made again by itself whenever the zone is drawn again.
"""

import io
import json
import math

import frappe
from frappe import _
from frappe.utils import now_datetime

OVERPASS = "https://overpass-api.de/api/interpreter"
MAX_SIDE = 2600  # pixels of the longest side of the picture
MARGIN = 0.12  # around the zone (part of its size)

# Street widths in metres (drawn to scale, at least a couple of pixels).
ROAD_WIDTH = {
	"motorway": 18, "trunk": 16, "primary": 14, "secondary": 12, "tertiary": 10,
	"unclassified": 8, "residential": 8, "living_street": 6, "service": 5, "pedestrian": 4,
	"footway": 2, "path": 2, "track": 3,
}


def _zone_bounds(polygon: list[list[float]]) -> tuple[float, float, float, float]:
	lats = [p[0] for p in polygon]
	lngs = [p[1] for p in polygon]
	s, n, w, e = min(lats), max(lats), min(lngs), max(lngs)
	dy, dx = (n - s) * MARGIN or 0.001, (e - w) * MARGIN or 0.001
	return s - dy, w - dx, n + dy, e + dx


def _merc(lat: float, lng: float) -> tuple[float, float]:
	x = math.radians(lng)
	y = math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
	return x, y


def _overpass(s, w, n, e) -> list[dict]:
	import requests

	q = (
		f"[out:json][timeout:60];("
		f'way["highway"]({s},{w},{n},{e});'
		f'way["building"]({s},{w},{n},{e});'
		f'way["leisure"~"park|garden|pitch"]({s},{w},{n},{e});'
		f'way["landuse"~"grass|park"]({s},{w},{n},{e});'
		f'node["addr:housenumber"]({s},{w},{n},{e});'
		f'node["name"]["amenity"]({s},{w},{n},{e});'
		f'node["name"]["shop"]({s},{w},{n},{e});'
		f");out geom;"
	)
	r = requests.post(OVERPASS, data={"data": q}, timeout=90, headers={"User-Agent": "xpos-restaurant-pos/1.0"})
	r.raise_for_status()
	return r.json().get("elements") or []


def draw(polygon: list[list[float]], elements: list[dict]) -> tuple[bytes, list, list]:
	"""The picture (PNG) of the zone area, its corners [[s, w], [n, e]] and the names on it."""
	from PIL import Image, ImageDraw

	s, w, n, e = _zone_bounds(polygon)
	x0, y0 = _merc(s, w)
	x1, y1 = _merc(n, e)
	span_x, span_y = (x1 - x0) or 1e-9, (y1 - y0) or 1e-9
	if span_x >= span_y:
		width, height = MAX_SIDE, max(200, int(MAX_SIDE * span_y / span_x))
	else:
		width, height = max(200, int(MAX_SIDE * span_x / span_y)), MAX_SIDE

	def px(lat, lng):
		x, y = _merc(lat, lng)
		return (x - x0) / span_x * width, (y1 - y) / span_y * height

	# Metres per pixel (for streets drawn to scale).
	mpp = (span_x * 6378137 * math.cos(math.radians((s + n) / 2))) / width
	img = Image.new("RGB", (width, height), (229, 223, 211))
	d = ImageDraw.Draw(img)
	labels, numbers = [], []

	def pts(el):
		return [px(g["lat"], g["lon"]) for g in (el.get("geometry") or []) if "lat" in g]

	# Green first, then buildings, then the streets on top.
	for el in elements:
		t = el.get("tags") or {}
		if el.get("type") == "way" and (t.get("leisure") or t.get("landuse")):
			p = pts(el)
			if len(p) >= 3:
				d.polygon(p, fill=(205, 230, 190))
	for el in elements:
		t = el.get("tags") or {}
		if el.get("type") == "way" and t.get("building"):
			p = pts(el)
			if len(p) >= 3:
				d.polygon(p, fill=(201, 187, 172), outline=(160, 146, 132))
			num = t.get("addr:housenumber")
			if num and el.get("geometry"):
				g = el["geometry"]
				numbers.append([round(sum(q["lat"] for q in g) / len(g), 6), round(sum(q["lon"] for q in g) / len(g), 6), str(num)[:12]])
	roads = [el for el in elements if el.get("type") == "way" and (el.get("tags") or {}).get("highway")]
	roads.sort(key=lambda el: ROAD_WIDTH.get((el.get("tags") or {}).get("highway"), 3))
	for casing in (True, False):
		for el in roads:
			metres = ROAD_WIDTH.get(el["tags"]["highway"], 4)
			wdt = max(2, int(round(metres / mpp)))
			p = pts(el)
			if len(p) < 2:
				continue
			if casing:
				d.line(p, fill=(150, 142, 130), width=wdt + max(2, wdt // 4), joint="curve")
			else:
				d.line(p, fill=(255, 214, 120) if metres >= 12 else (255, 255, 255), width=wdt, joint="curve")
	for el in roads:
		name = (el.get("tags") or {}).get("name")
		g = el.get("geometry") or []
		if name and g:
			mid = g[len(g) // 2]
			labels.append([round(mid["lat"], 6), round(mid["lon"], 6), name[:60]])
	for el in elements:
		t = el.get("tags") or {}
		if el.get("type") == "node":
			if t.get("addr:housenumber"):
				numbers.append([round(el["lat"], 6), round(el["lon"], 6), str(t["addr:housenumber"])[:12]])
			elif t.get("name"):
				labels.append([round(el["lat"], 6), round(el["lon"], 6), t["name"][:60]])

	# Fewer colours: a small file for the cashier computers.
	buf = io.BytesIO()
	img.convert("P", palette=Image.ADAPTIVE, colors=32).save(buf, format="PNG", optimize=True)
	# One name per street (the middle of its longest piece is enough).
	seen, uniq = set(), []
	for row in labels:
		if row[2] in seen:
			continue
		seen.add(row[2])
		uniq.append(row)
	return buf.getvalue(), [[s, w], [n, e]], {"names": uniq[:600], "numbers": numbers[:3000]}


def build(zone: str) -> dict:
	"""Make (again) the map picture of one zone. Safe to run any time."""
	from xpos.api.zones import ZONE_DOCTYPE, _polygon

	doc = frappe.get_doc(ZONE_DOCTYPE, zone)
	polygon = _polygon(doc.xpos_zone)
	if len(polygon) < 3:
		return {"ok": False}
	try:
		elements = _overpass(*_zone_bounds(polygon))
		png, bounds, labels = draw(polygon, elements)
	except Exception as e:
		frappe.db.set_value(ZONE_DOCTYPE, zone, "xpos_map_error", str(e)[:500], update_modified=False)
		frappe.log_error(title="XPOS: zone map picture")
		return {"ok": False, "error": str(e)}
	old = doc.get("xpos_map_image")
	f = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"zone-map-{frappe.scrub(zone)[:40]}-{frappe.generate_hash(length=6)}.png",
			"content": png,
			"is_private": 0,
			"attached_to_doctype": ZONE_DOCTYPE,
			"attached_to_name": zone,
		}
	).insert(ignore_permissions=True)
	frappe.db.set_value(
		ZONE_DOCTYPE,
		zone,
		{
			"xpos_map_image": f.file_url,
			"xpos_map_bounds": json.dumps(bounds),
			"xpos_map_labels": json.dumps(labels, ensure_ascii=False),
			"xpos_map_at": now_datetime(),
			"xpos_map_error": None,
		},
	)
	if old and old != f.file_url:
		for name in frappe.get_all("File", filters={"file_url": old, "attached_to_name": zone}, pluck="name"):
			frappe.delete_doc("File", name, ignore_permissions=True)
	return {"ok": True, "image": f.file_url, "names": len(labels["names"]), "numbers": len(labels["numbers"])}


def queue(zone: str) -> None:
	"""After a zone is drawn: its picture is made in the background (it asks Overpass)."""
	try:
		frappe.enqueue("xpos.api.zone_maps.build", zone=zone, queue="long", timeout=300, enqueue_after_commit=True)
	except Exception:
		frappe.log_error(title="XPOS: zone map picture (queue)")


@frappe.whitelist(methods=["POST"])
def rebuild(zone: str | None = None) -> dict:
	"""Make the pictures again now (the zones page; all zones without a picture if none named)."""
	from xpos.api.zones import ZONE_DOCTYPE, _may_manage

	if not _may_manage():
		frappe.throw(_("Only a manager can change delivery zones."), frappe.PermissionError)
	names = [zone] if zone else frappe.get_all(ZONE_DOCTYPE, filters={"xpos_map_image": ["is", "not set"]}, pluck="name")
	return {n: build(n) for n in names}


@frappe.whitelist()
def get_branch_map(pos_profile: str) -> dict:
	"""The till's branch zones with their pictures and names (kept on the cashier computer)."""
	from xpos.api.profiles import user_may_use_profile
	from xpos.api.zones import ZONE_DOCTYPE, _polygon

	if not user_may_use_profile(pos_profile):
		frappe.throw(_("You are not allowed to use this POS Profile"), frappe.PermissionError)
	branch = frappe.db.get_value("POS Profile", pos_profile, "xpos_branch")
	if not branch:
		return {"zones": []}
	rows = frappe.get_all(
		ZONE_DOCTYPE,
		filters={"disabled": 0, "xpos_branch": branch, "xpos_archived": 0},
		fields=["name", "label", "default_rate", "xpos_zone", "xpos_color", "xpos_map_image", "xpos_map_bounds", "xpos_map_labels", "xpos_map_at"],
	)
	out = []
	for r in rows:
		poly = _polygon(r.xpos_zone)
		if len(poly) < 3:
			continue
		try:
			labels = json.loads(r.xpos_map_labels or "{}")
		except Exception:
			labels = {}
		out.append(
			{
				"name": r.name,
				"label": r.label,
				"fee": r.default_rate,
				"color": r.xpos_color or "#EB5C0D",
				"polygon": poly,
				"image": r.xpos_map_image or "",
				"bounds": json.loads(r.xpos_map_bounds) if r.xpos_map_bounds else None,
				"names": labels.get("names") or [],
				"numbers": labels.get("numbers") or [],
				"at": str(r.xpos_map_at or ""),
			}
		)
	return {"branch": branch, "zones": out}


@frappe.whitelist(methods=["POST"])
def save_customer_location(customer: str, location: str) -> dict:
	"""The customer's door on the map, kept for the next order."""
	from xpos.api.zones import parse_location

	loc = parse_location(location)
	if customer and loc and frappe.db.exists("Customer", customer):
		frappe.db.set_value("Customer", customer, "xpos_delivery_location", loc)
	return {"location": loc}
