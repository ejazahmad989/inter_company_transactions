import frappe
from frappe import _

from inter_company_transactions.transaction_mapping import get_valid_mappings


def validate_intercompany_data(doc, method):
    """Validate inter-company data during import"""
    try:
        if doc.doctype == "Intercompany Transaction Link":
            # Validate companies exist
            if not frappe.db.exists("Company", doc.main_company):
                frappe.throw(_("Main Company {0} does not exist").format(doc.main_company))

            # Validate linked companies
            for linked_company in doc.linked_companies:
                if not frappe.db.exists("Company", linked_company.company):
                    frappe.throw(_("Linked Company {0} does not exist").format(linked_company.company))

            # Validate transaction types against the full bidirectional mapping matrix
            valid_mappings = get_valid_mappings()
            for trans_type in doc.transaction_types:
                if trans_type.target_type not in valid_mappings.get(trans_type.source_type, []):
                    frappe.throw(
                        _("Invalid mapping: {0} to {1}").format(trans_type.source_type, trans_type.target_type)
                    )

    except frappe.ValidationError:
        raise
    except Exception as e:
        err_msg = str(e)
        frappe.log_error(f"Error validating inter-company data: {err_msg}", "Data Import Validation")
        frappe.throw(_("Validation failed: {0}").format(err_msg))
