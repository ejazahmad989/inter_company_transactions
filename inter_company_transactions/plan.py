# Copyright (c) 2024-2026, Ejaz Tech and contributors
# For license information, please see license.txt

"""
3-Tier Frappe Cloud Marketplace Plan Detection & Server-Side Feature Gating
for Inter-Company Transactions.

Supported site_config.json keys:
    {"inter_company_transactions_plan": "Basic" | "Pro" | "Enterprise"}
    (also falls back to generic {"plan": "..."} if set)

If no plan key is configured:
    - Unit test environments (frappe.in_test / frappe.flags.in_test) default to "Enterprise"
      so existing test suites continue running unmodified.
    - Live self-hosted sites default safely to "Basic" without throwing errors.
"""

import base64
import ipaddress
import json
import socket
import time
from urllib.parse import urlparse

import frappe
from frappe import _

# Configure these two values after running `npm run keygen` inside your private `ict_plans` repo:
# - DEFAULT_LICENSE_PUBLIC_KEY: the base64 raw 32-byte Ed25519 public key (safe to commit in this repo).
# - DEFAULT_LICENSE_SERVER_URL: your HTTPS license server origin (e.g. "https://license.yourdomain.com").
# While DEFAULT_LICENSE_PUBLIC_KEY is empty (and ict_license_public_key is unset in site_config),
# live sites keep the backward-compatible site_config fallback (defaulting to "Basic").
# Once set, live sites strictly enforce Ed25519-signed tokens and ignore site_config plan overrides.
DEFAULT_LICENSE_PUBLIC_KEY = "OWW2WkZ+Xn5Ta18UKXbJIAMbQrNmZRLA21LKQobLAtc="
DEFAULT_LICENSE_SERVER_URL = "https://ict.ayperp.net"
_LICENSE_ISSUER = "ict_plans"
_LICENSE_CACHE_KEY = "ict_verified_license_plan"

PLAN_BASIC = "Basic"
PLAN_PRO = "Pro"
PLAN_ENTERPRISE = "Enterprise"

PLAN_RANK = {
	PLAN_BASIC: 1,
	PLAN_PRO: 2,
	PLAN_ENTERPRISE: 3,
}

_PLAN_ALIASES = {
	"basic": PLAN_BASIC,
	"starter": PLAN_BASIC,
	"free": PLAN_BASIC,
	"pro": PLAN_PRO,
	"professional": PLAN_PRO,
	"growth": PLAN_PRO,
	"standard": PLAN_PRO,
	"enterprise": PLAN_ENTERPRISE,
	"unlimited": PLAN_ENTERPRISE,
	"business": PLAN_ENTERPRISE,
}

BASIC_CORE_DOCTYPES = frozenset({
	"Sales Order",
	"Purchase Order",
	"Sales Invoice",
	"Purchase Invoice",
})

PLAN_FEATURES = {
	PLAN_BASIC: {
		"price_usd": 49,
		"max_linked_companies": 2,
		"multi_currency": False,
		"allowed_doctypes": BASIC_CORE_DOCTYPES,
		"transfer_pricing": False,
		"console": False,
		"reconciliation_reports": False,
		"netting": False,
		"elimination": False,
		"remote_sync": False,
		"role_replication": False,
	},
	PLAN_PRO: {
		"price_usd": 89,
		"max_linked_companies": 10,
		"multi_currency": True,
		"allowed_doctypes": None,
		"transfer_pricing": True,
		"console": True,
		"reconciliation_reports": True,
		"netting": False,
		"elimination": False,
		"remote_sync": False,
		"role_replication": False,
	},
	PLAN_ENTERPRISE: {
		"price_usd": 179,
		"max_linked_companies": None,
		"multi_currency": True,
		"allowed_doctypes": None,
		"transfer_pricing": True,
		"console": True,
		"reconciliation_reports": True,
		"netting": True,
		"elimination": True,
		"remote_sync": True,
		"role_replication": True,
	},
}

_FEATURE_REQUIRED_PLAN = {
	"multi_currency": PLAN_PRO,
	"transfer_pricing": PLAN_PRO,
	"console": PLAN_PRO,
	"reconciliation_reports": PLAN_PRO,
	"netting": PLAN_ENTERPRISE,
	"elimination": PLAN_ENTERPRISE,
	"remote_sync": PLAN_ENTERPRISE,
	"role_replication": PLAN_ENTERPRISE,
}


def _read_raw_plan_from_conf():
	"""Read plan key from frappe.conf or frappe.local.conf without failing."""
	for conf_obj in (
		getattr(frappe, "conf", None),
		getattr(getattr(frappe, "local", None), "conf", None),
	):
		if not conf_obj:
			continue
		for key in ("inter_company_transactions_plan", "plan"):
			val = None
			if hasattr(conf_obj, "get"):
				val = conf_obj.get(key)
			elif hasattr(conf_obj, key):
				val = getattr(conf_obj, key)
			if val is not None and str(val).strip():
				return str(val).strip()
	return None


def _is_test_runtime():
	if getattr(frappe, "in_test", False):
		return True
	flags = getattr(frappe, "flags", None)
	return bool(flags and getattr(flags, "in_test", False))


def normalize_plan_name(raw_plan):
	"""Normalize arbitrary plan string into 'Basic', 'Pro', or 'Enterprise'."""
	if raw_plan is None:
		return None
	cleaned = str(raw_plan).strip().lower()
	if not cleaned:
		return None
	if cleaned in _PLAN_ALIASES:
		return _PLAN_ALIASES[cleaned]
	if "enterprise" in cleaned or "unlimited" in cleaned:
		return PLAN_ENTERPRISE
	if "pro" in cleaned or "growth" in cleaned:
		return PLAN_PRO
	if "basic" in cleaned or "starter" in cleaned:
		return PLAN_BASIC
	return PLAN_BASIC


def _b64url_decode(segment):
	padded = segment + "=" * ((4 - len(segment) % 4) % 4)
	return base64.urlsafe_b64decode(padded.encode("ascii"))


def _normalize_site_origin(raw_url):
	if not raw_url or not isinstance(raw_url, str):
		return ""
	parsed = urlparse(raw_url.strip())
	if parsed.scheme not in ("http", "https") or not parsed.netloc:
		return ""
	if parsed.username or parsed.password:
		return ""
	return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _get_current_site_origin():
	try:
		if hasattr(frappe, "utils") and callable(getattr(frappe.utils, "get_url", None)):
			return _normalize_site_origin(frappe.utils.get_url())
	except Exception:
		pass
	site = getattr(getattr(frappe, "local", None), "site", None)
	if site and isinstance(site, str):
		return _normalize_site_origin(f"https://{site}")
	return ""


def get_license_public_key():
	"""Return configured Ed25519 public key (base64 raw 32 bytes or PEM)."""
	conf = getattr(frappe, "conf", None)
	if conf and hasattr(conf, "get"):
		val = conf.get("ict_license_public_key")
		if val and str(val).strip():
			return str(val).strip()
	return DEFAULT_LICENSE_PUBLIC_KEY.strip()


def get_license_server_url(settings_doc=None):
	"""Return configured ict_plans license server URL (auto-adds https:// for bare domains)."""
	candidates = []
	if settings_doc is not None:
		val = getattr(settings_doc, "license_server_url", None) or (
			settings_doc.get("license_server_url") if hasattr(settings_doc, "get") else None
		)
		if val and str(val).strip():
			candidates.append(str(val).strip())
	conf = getattr(frappe, "conf", None)
	if conf and hasattr(conf, "get"):
		val = conf.get("ict_license_server_url")
		if val and str(val).strip():
			candidates.append(str(val).strip())
	default_server_url = DEFAULT_LICENSE_SERVER_URL.strip() if isinstance(DEFAULT_LICENSE_SERVER_URL, str) else ""
	if default_server_url:
		candidates.append(default_server_url)

	for raw in candidates:
		candidate = raw if "://" in raw else f"https://{raw}"
		origin = _normalize_site_origin(candidate)
		if origin:
			return origin
	return ""


def _validate_license_server_url(raw_url):
	"""Validate license server URL against SSRF (https required, blocks loopback/private/metadata IPs)."""
	origin = _normalize_site_origin(raw_url)
	if not origin:
		frappe.throw(_("Invalid License Server URL. Please use a valid https:// domain."))
	parsed = urlparse(origin)
	allow_insecure = False
	conf = getattr(frappe, "conf", None)
	if conf and hasattr(conf, "get"):
		allow_insecure = bool(conf.get("ict_allow_insecure_license_url"))
	if parsed.scheme != "https" and not allow_insecure:
		frappe.throw(_("License Server URL must use HTTPS."))
	host = (parsed.hostname or "").strip().lower()
	if not host:
		frappe.throw(_("License Server URL is missing a hostname."))
	if not allow_insecure:
		if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
			frappe.throw(_("License Server URL cannot point to a local address."))
		try:
			infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
		except OSError:
			return origin
		for info in infos:
			ip_str = info[4][0]
			ip_obj = ipaddress.ip_address(ip_str)
			if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
				frappe.throw(_("License Server URL cannot resolve to a private or internal IP address."))
	return origin


def _load_ed25519_public_key(raw_key):
	from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
	from cryptography.hazmat.primitives.serialization import load_pem_public_key

	cleaned = str(raw_key or "").strip().replace("\\n", "\n")
	if not cleaned:
		return None
	if "BEGIN PUBLIC KEY" in cleaned:
		key = load_pem_public_key(cleaned.encode("utf-8"))
		if not isinstance(key, Ed25519PublicKey):
			return None
		return key
	raw_bytes = base64.b64decode(cleaned)
	if len(raw_bytes) != 32:
		return None
	return Ed25519PublicKey.from_public_bytes(raw_bytes)


def verify_license_token(token, public_key_raw=None, expected_site=None, now_ts=None):
	"""Verify an Ed25519-signed license token issued by ict_plans. Returns payload dict or None."""
	if not token or not isinstance(token, str):
		return None
	pub_raw = public_key_raw if public_key_raw is not None else get_license_public_key()
	if not pub_raw:
		return None
	parts = token.strip().split(".")
	if len(parts) != 2 or not parts[0] or not parts[1]:
		return None
	payload_b64, sig_b64 = parts
	try:
		pub = _load_ed25519_public_key(pub_raw)
		if pub is None:
			return None
		sig = _b64url_decode(sig_b64)
		if len(sig) != 64:
			return None
		pub.verify(sig, payload_b64.encode("ascii"))
		payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
	except Exception:
		return None
	if not isinstance(payload, dict):
		return None
	if payload.get("iss") != _LICENSE_ISSUER or payload.get("status") != "Active":
		return None
	plan = normalize_plan_name(payload.get("plan"))
	if not plan:
		return None
	now = int(now_ts if now_ts is not None else time.time())
	grace_until = int(payload.get("grace_until") or payload.get("exp") or 0)
	if not grace_until or now > grace_until:
		return None
	site_check = _normalize_site_origin(expected_site if expected_site is not None else _get_current_site_origin())
	token_site = _normalize_site_origin(payload.get("site") or "")
	if not token_site or not site_check or token_site != site_check:
		return None
	payload["plan"] = plan
	return payload


def _clear_license_cache():
	if callable(getattr(frappe, "cache", None)):
		try:
			frappe.cache().delete_value(_LICENSE_CACHE_KEY)
		except Exception:
			pass


def _read_stored_license_token():
	"""Read signed license token from Inter Company Settings safely."""
	if not (hasattr(frappe, "db") and frappe.db):
		return None
	try:
		if not frappe.db.exists("DocType", "Inter Company Settings"):
			return None
		return frappe.db.get_single_value("Inter Company Settings", "license_token")
	except Exception:
		return None


def _get_verified_plan_from_license():
	pub_key = get_license_public_key()
	if not pub_key:
		return None
	token = _read_stored_license_token()
	if not token:
		return None
	payload = verify_license_token(token, public_key_raw=pub_key)
	return payload["plan"] if payload else None


def get_active_plan():
	"""Return normalized active plan: 'Basic', 'Pro', or 'Enterprise'."""
	if _is_test_runtime():
		raw_plan = _read_raw_plan_from_conf()
		return normalize_plan_name(raw_plan) if raw_plan else PLAN_ENTERPRISE

	pub_key = get_license_public_key()
	if pub_key:
		verified_plan = _get_verified_plan_from_license()
		return verified_plan or PLAN_BASIC

	raw_plan = _read_raw_plan_from_conf()
	if raw_plan:
		return normalize_plan_name(raw_plan)
	return PLAN_BASIC


def get_plan_limits(plan=None):
	"""Return feature and quota limits dict for the active or specified plan."""
	resolved = normalize_plan_name(plan) if plan else get_active_plan()
	return dict(PLAN_FEATURES.get(resolved, PLAN_FEATURES[PLAN_BASIC]))


def has_plan_at_least(required_plan, current_plan=None):
	"""Return True if current plan rank is >= required plan rank."""
	cur = normalize_plan_name(current_plan) if current_plan else get_active_plan()
	req = normalize_plan_name(required_plan) or PLAN_ENTERPRISE
	return PLAN_RANK.get(cur, 1) >= PLAN_RANK.get(req, 3)


def has_feature(feature_key, current_plan=None):
	"""Return True if a named feature flag is enabled on the current plan."""
	limits = get_plan_limits(current_plan)
	return bool(limits.get(feature_key, False))


def _throw_upgrade_required(required_plan, feature_label, current_plan=None):
	cur = normalize_plan_name(current_plan) if current_plan else get_active_plan()
	req = normalize_plan_name(required_plan) or PLAN_ENTERPRISE
	price = PLAN_FEATURES[req]["price_usd"]
	perm_exc = getattr(frappe, "PermissionError", getattr(frappe, "ValidationError", Exception))
	frappe.throw(
		_(
			"<b>{0}</b> is not available on the <b>{1}</b> plan. "
			"Please upgrade to the <b>{2} (${3}/mo)</b> plan or higher to unlock this feature."
		).format(feature_label, cur, req, price),
		exc=perm_exc,
		title=_("Plan Upgrade Required"),
	)


def require_plan(required_plan, feature_label):
	"""Block execution on the backend if the active plan is below required_plan."""
	current_plan = get_active_plan()
	if not has_plan_at_least(required_plan, current_plan):
		_throw_upgrade_required(required_plan, feature_label, current_plan)


def require_feature(feature_key, feature_label=None):
	"""Block execution on the backend if the named feature is disabled for the active plan."""
	current_plan = get_active_plan()
	if has_feature(feature_key, current_plan):
		return
	required_plan = _FEATURE_REQUIRED_PLAN.get(feature_key, PLAN_ENTERPRISE)
	label = feature_label or feature_key.replace("_", " ").title()
	_throw_upgrade_required(required_plan, label, current_plan)


def validate_doctype_for_plan(doctype):
	"""Ensure the mirrored DocType is permitted on the active plan."""
	current_plan = get_active_plan()
	allowed = get_plan_limits(current_plan).get("allowed_doctypes")
	if allowed is not None and doctype and doctype not in allowed:
		_throw_upgrade_required(
			PLAN_PRO,
			_("Inter-company mirroring for {0}").format(doctype),
			current_plan,
		)


def validate_currency_pair_for_plan(source_company, target_company):
	"""Block cross-currency inter-company sync on Basic plan."""
	if not source_company or not target_company or source_company == target_company:
		return
	current_plan = get_active_plan()
	if has_feature("multi_currency", current_plan):
		return
	if not (hasattr(frappe, "db") and frappe.db):
		return
	src_ccy = frappe.db.get_value("Company", source_company, "default_currency")
	tgt_ccy = frappe.db.get_value("Company", target_company, "default_currency")
	if src_ccy and tgt_ccy and str(src_ccy).strip().upper() != str(tgt_ccy).strip().upper():
		_throw_upgrade_required(
			PLAN_PRO,
			_("Multi-currency inter-company sync ({0} to {1})").format(src_ccy, tgt_ccy),
			current_plan,
		)


def _collect_distinct_linked_companies(doc=None, exclude_name=None):
	"""Collect unique company names across saved links plus the candidate document."""
	companies = set()

	def _add(name):
		cleaned = (name or "").strip() if isinstance(name, str) else ""
		if cleaned:
			companies.add(cleaned)

	if hasattr(frappe, "db") and frappe.db and frappe.db.exists("DocType", "Intercompany Transaction Link"):
		filters = {}
		if exclude_name:
			filters["name"] = ["!=", exclude_name]
		try:
			existing_links = frappe.get_all(
				"Intercompany Transaction Link",
				filters=filters,
				fields=["name", "main_company"],
			)
		except Exception:
			existing_links = []
		parent_names = []
		for lnk in (existing_links or []):
			_add(lnk.get("main_company"))
			if lnk.get("name"):
				parent_names.append(lnk.get("name"))
		if parent_names:
			try:
				child_rows = frappe.get_all(
					"Intercompany Linked Company",
					filters={"parent": ["in", parent_names]},
					fields=["company"],
				)
			except Exception:
				child_rows = []
			for row in (child_rows or []):
				_add(row.get("company"))

	if doc is not None:
		_add(getattr(doc, "main_company", None) or (doc.get("main_company") if hasattr(doc, "get") else None))
		rows = getattr(doc, "linked_companies", None) or (doc.get("linked_companies") if hasattr(doc, "get") else None) or []
		for row in rows:
			comp = getattr(row, "company", None) if not isinstance(row, dict) else row.get("company")
			_add(comp)

	return companies


def validate_company_link_limit(doc=None, extra_companies=None):
	"""Enforce max linked company quotas (Basic: 2, Pro: 10, Enterprise: unlimited)."""
	current_plan = get_active_plan()
	max_companies = get_plan_limits(current_plan).get("max_linked_companies")
	if max_companies is None:
		return

	exclude_name = None
	if doc is not None:
		exclude_name = getattr(doc, "name", None) or (doc.get("name") if hasattr(doc, "get") else None)

	companies = _collect_distinct_linked_companies(doc=doc, exclude_name=exclude_name)
	for comp in (extra_companies or []):
		cleaned = (comp or "").strip() if isinstance(comp, str) else ""
		if cleaned:
			companies.add(cleaned)

	if len(companies) > max_companies:
		next_plan = PLAN_PRO if current_plan == PLAN_BASIC else PLAN_ENTERPRISE
		_throw_upgrade_required(
			next_plan,
			_("Linking more than {0} companies (found {1})").format(max_companies, len(companies)),
			current_plan,
		)


def validate_settings_for_plan(doc):
	"""Enforce plan limits when saving Inter Company Settings."""
	current_plan = get_active_plan()

	remote_sites = getattr(doc, "remote_sites", None) or (doc.get("remote_sites") if hasattr(doc, "get") else None) or []
	deployment_mode = str(getattr(doc, "deployment_mode", None) or (doc.get("deployment_mode") if hasattr(doc, "get") else "") or "")
	if (remote_sites or "remote" in deployment_mode.lower() or "federated" in deployment_mode.lower()) and not has_feature("remote_sync", current_plan):
		_throw_upgrade_required(PLAN_ENTERPRISE, _("Federated Remote Multi-Site Sync"), current_plan)

	tp_rule = str(getattr(doc, "default_transfer_pricing_rule", None) or (doc.get("default_transfer_pricing_rule") if hasattr(doc, "get") else "") or "").strip()
	if tp_rule and tp_rule != "Source Document Rate" and not has_feature("transfer_pricing", current_plan):
		_throw_upgrade_required(PLAN_PRO, _("Transfer Pricing Rules ({0})").format(tp_rule), current_plan)


def enforce_transfer_pricing_policy(doc, method=None):
	require_feature("transfer_pricing", _("Transfer Pricing Policies"))


def enforce_netting_cycle(doc, method=None):
	require_feature("netting", _("Multilateral Netting Cycles"))


def enforce_elimination_run(doc, method=None):
	require_feature("elimination", _("Consolidation Elimination Runs"))


def enforce_remote_site(doc, method=None):
	require_feature("remote_sync", _("Federated Remote Multi-Site Sync"))


def enforce_role_replication(doc, method=None):
	require_feature("role_replication", _("Role Replication"))


def enforce_settings(doc, method=None):
	validate_settings_for_plan(doc)


def enforce_transaction_link(doc, method=None):
	validate_company_link_limit(doc=doc)
	main_company = getattr(doc, "main_company", None) or (doc.get("main_company") if hasattr(doc, "get") else None)
	for row in (getattr(doc, "linked_companies", None) or (doc.get("linked_companies") if hasattr(doc, "get") else None) or []):
		comp = getattr(row, "company", None) if not isinstance(row, dict) else row.get("company")
		if main_company and comp:
			validate_currency_pair_for_plan(main_company, comp)
	for row in (getattr(doc, "transaction_types", None) or (doc.get("transaction_types") if hasattr(doc, "get") else None) or []):
		src = getattr(row, "source_type", None) if not isinstance(row, dict) else row.get("source_type")
		tgt = getattr(row, "target_type", None) if not isinstance(row, dict) else row.get("target_type")
		if src:
			validate_doctype_for_plan(src)
		if tgt:
			validate_doctype_for_plan(tgt)


def _perform_license_refresh():
	settings = frappe.get_single("Inter Company Settings")
	license_key = settings.get_password("license_key", raise_exception=False)
	if not license_key:
		frappe.throw(_("Please enter and save a License Key before verifying."))

	server_url = get_license_server_url(settings)
	if not server_url:
		frappe.throw(_("Please configure the License Server URL (or default server URL in plan.py)."))
	origin = _validate_license_server_url(server_url)
	site_origin = _get_current_site_origin()
	if not site_origin:
		frappe.throw(_("Could not determine the current site URL for license activation."))

	import requests

	try:
		resp = requests.post(
			f"{origin}/api/license/verify",
			json={"license_key": license_key.strip(), "site_url": site_origin},
			timeout=10,
			allow_redirects=False,
			headers={"Accept": "application/json"},
		)
	except requests.RequestException as exc:
		err_msg = str(exc)
		frappe.throw(_("Could not reach the license server: {0}").format(err_msg))

	try:
		data = resp.json()
	except Exception:
		data = {}

	now_dt = frappe.utils.now_datetime() if hasattr(frappe, "utils") else None
	if resp.status_code != 200 or not data.get("valid") or not data.get("token"):
		status_label = str(data.get("status") or "Invalid")
		reason = str(data.get("error") or _("License verification failed."))
		settings.db_set("license_status", status_label, update_modified=False)
		if now_dt:
			settings.db_set("license_last_checked", now_dt, update_modified=False)
		if resp.status_code in (403, 404):
			settings.db_set("license_token", "", update_modified=False)
			settings.db_set("license_plan", PLAN_BASIC, update_modified=False)
		_clear_license_cache()
		return {
			"valid": False,
			"plan": get_active_plan(),
			"status": status_label,
			"message": reason,
		}

	token = str(data["token"])
	pub_key = get_license_public_key()
	if pub_key:
		payload = verify_license_token(token, public_key_raw=pub_key, expected_site=site_origin)
		if not payload:
			frappe.throw(_("License server returned a token that failed signature verification."))
		verified_plan = payload["plan"]
	else:
		verified_plan = normalize_plan_name(data.get("plan")) or PLAN_BASIC

	expires_at = str(data.get("expires_at") or "")[:10]
	settings.db_set("license_token", token, update_modified=False)
	settings.db_set("license_plan", verified_plan, update_modified=False)
	settings.db_set("license_status", "Active", update_modified=False)
	if expires_at:
		settings.db_set("license_expires_on", expires_at, update_modified=False)
	if now_dt:
		settings.db_set("license_last_checked", now_dt, update_modified=False)
	_clear_license_cache()

	return {
		"valid": True,
		"plan": verified_plan,
		"status": "Active",
		"expires_on": expires_at,
		"message": _("License verified and activated successfully."),
	}


@frappe.whitelist()
def refresh_license():
	"""Verify the stored license key with ict_plans server and cache the signed token."""
	frappe.only_for("System Manager")
	return _perform_license_refresh()


def _has_active_paid_license(settings):
	"""Return True if settings currently hold a valid non-trial Ed25519-signed license token."""
	token = _read_stored_license_token()
	if not token:
		return False
	pub_key = get_license_public_key()
	if not pub_key:
		return False
	payload = verify_license_token(token, public_key_raw=pub_key)
	if not payload:
		return False
	return not bool(payload.get("trial"))


@frappe.whitelist()
def start_free_trial(silent: int | bool = 0):
	"""Request a one-time, Ed25519-signed 14-day Enterprise Free Trial token from ict_plans."""
	frappe.only_for("System Manager")
	is_silent = bool(int(silent or 0)) if str(silent).isdigit() else bool(silent)

	settings = frappe.get_single("Inter Company Settings")
	if _has_active_paid_license(settings):
		return {
			"valid": True,
			"trial": False,
			"plan": get_active_plan(),
			"status": "Active",
			"message": _("A paid license is already active on this site."),
		}

	existing_token = _read_stored_license_token()
	pub_key = get_license_public_key()
	if existing_token and pub_key:
		existing_payload = verify_license_token(existing_token, public_key_raw=pub_key)
		if existing_payload and existing_payload.get("trial"):
			expires_on = str(settings.get("license_expires_on") or "")[:10]
			return {
				"valid": True,
				"trial": True,
				"plan": existing_payload["plan"],
				"status": "Trial Active",
				"expires_on": expires_on,
				"message": _("Your 14-day free trial is already active."),
			}

	server_url = get_license_server_url(settings)
	if not server_url:
		if is_silent:
			return {"valid": False, "trial": True, "plan": get_active_plan(), "status": "Not Configured", "message": ""}
		frappe.throw(_("Please configure the License Server URL (or default server URL in plan.py)."))
	origin = _validate_license_server_url(server_url)
	site_origin = _get_current_site_origin()
	if not site_origin:
		if is_silent:
			return {"valid": False, "trial": True, "plan": get_active_plan(), "status": "Site Unknown", "message": ""}
		frappe.throw(_("Could not determine the current site URL for trial activation."))

	import requests

	try:
		resp = requests.post(
			f"{origin}/api/license/trial",
			json={"site_url": site_origin},
			timeout=10,
			allow_redirects=False,
			headers={"Accept": "application/json"},
		)
	except requests.RequestException as exc:
		err_msg = str(exc)
		if is_silent:
			return {"valid": False, "trial": True, "plan": get_active_plan(), "status": "Unreachable", "message": err_msg}
		frappe.throw(_("Could not reach the license server to start your free trial: {0}").format(err_msg))

	try:
		data = resp.json()
	except Exception:
		data = {}

	now_dt = frappe.utils.now_datetime() if hasattr(frappe, "utils") else None
	if resp.status_code != 200 or not data.get("valid") or not data.get("token"):
		status_label = str(data.get("status") or ("Trial Used" if resp.status_code in (403, 409) else "Unavailable"))
		reason = str(data.get("error") or _("Free trial could not be activated on this site."))
		if resp.status_code in (403, 409):
			settings.db_set("license_status", status_label, update_modified=False)
			if now_dt:
				settings.db_set("license_last_checked", now_dt, update_modified=False)
		return {
			"valid": False,
			"trial": True,
			"plan": get_active_plan(),
			"status": status_label,
			"message": reason,
		}

	token = str(data["token"])
	if pub_key:
		payload = verify_license_token(token, public_key_raw=pub_key, expected_site=site_origin)
		if not payload:
			if is_silent:
				return {"valid": False, "trial": True, "plan": get_active_plan(), "status": "Invalid Signature", "message": ""}
			frappe.throw(_("License server returned a trial token that failed signature verification."))
		verified_plan = payload["plan"]
	else:
		verified_plan = normalize_plan_name(data.get("plan")) or PLAN_ENTERPRISE

	expires_at = str(data.get("expires_at") or "")[:10]
	settings.db_set("license_token", token, update_modified=False)
	settings.db_set("license_plan", verified_plan, update_modified=False)
	settings.db_set("license_status", "Trial Active", update_modified=False)
	if expires_at:
		settings.db_set("license_expires_on", expires_at, update_modified=False)
	if now_dt:
		settings.db_set("license_last_checked", now_dt, update_modified=False)
	_clear_license_cache()

	return {
		"valid": True,
		"trial": True,
		"plan": verified_plan,
		"status": "Trial Active",
		"expires_on": expires_at,
		"message": _("Your 14-day {0} free trial is now active!").format(verified_plan),
	}


def scheduled_license_refresh():
	"""Daily background refresh of stored license token. Fails softly during server outages."""
	if not (hasattr(frappe, "db") and frappe.db and frappe.db.exists("DocType", "Inter Company Settings")):
		return
	try:
		settings = frappe.get_single("Inter Company Settings")
		if not settings.get_password("license_key", raise_exception=False):
			return
		if not get_license_server_url(settings):
			return
		_perform_license_refresh()
	except Exception as exc:
		err_msg = str(exc)
		if callable(getattr(frappe, "logger", None)):
			frappe.logger().warning(f"[ICT] Scheduled license refresh failed: {err_msg}")


@frappe.whitelist()
def get_plan_info():
	"""Return active plan and feature summary for authenticated Desk users."""
	if getattr(getattr(frappe, "session", None), "user", None) == "Guest":
		perm_exc = getattr(frappe, "PermissionError", Exception)
		frappe.throw(_("Authentication required."), exc=perm_exc)
	plan = get_active_plan()
	limits = get_plan_limits(plan)
	allowed = limits.get("allowed_doctypes")
	is_trial = False
	license_status = ""
	license_expires_on = ""
	try:
		token = _read_stored_license_token()
		pub_key = get_license_public_key()
		if token and pub_key:
			payload = verify_license_token(token, public_key_raw=pub_key)
			is_trial = bool(payload and payload.get("trial"))
		if hasattr(frappe, "db") and frappe.db and frappe.db.exists("DocType", "Inter Company Settings"):
			license_status = str(frappe.db.get_single_value("Inter Company Settings", "license_status") or "")
			license_expires_on = str(frappe.db.get_single_value("Inter Company Settings", "license_expires_on") or "")[:10]
	except Exception:
		pass
	return {
		"plan": plan,
		"price_usd": limits["price_usd"],
		"max_linked_companies": limits["max_linked_companies"],
		"license_enforced": bool(get_license_public_key()),
		"is_trial": is_trial,
		"license_status": license_status,
		"license_expires_on": license_expires_on,
		"features": {
			"multi_currency": limits["multi_currency"],
			"transfer_pricing": limits["transfer_pricing"],
			"console": limits["console"],
			"reconciliation_reports": limits["reconciliation_reports"],
			"netting": limits["netting"],
			"elimination": limits["elimination"],
			"remote_sync": limits["remote_sync"],
			"role_replication": limits["role_replication"],
		},
		"allowed_doctypes": sorted(allowed) if allowed is not None else "all",
	}
