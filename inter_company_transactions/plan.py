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

import frappe
from frappe import _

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


def get_active_plan():
	"""Return normalized active plan: 'Basic', 'Pro', or 'Enterprise'."""
	raw_plan = _read_raw_plan_from_conf()
	if raw_plan:
		return normalize_plan_name(raw_plan)
	return PLAN_ENTERPRISE if _is_test_runtime() else PLAN_BASIC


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


@frappe.whitelist()
def get_plan_info():
	"""Return active plan and feature summary for authenticated Desk users."""
	if getattr(getattr(frappe, "session", None), "user", None) == "Guest":
		perm_exc = getattr(frappe, "PermissionError", Exception)
		frappe.throw(_("Authentication required."), exc=perm_exc)
	plan = get_active_plan()
	limits = get_plan_limits(plan)
	allowed = limits.get("allowed_doctypes")
	return {
		"plan": plan,
		"price_usd": limits["price_usd"],
		"max_linked_companies": limits["max_linked_companies"],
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
