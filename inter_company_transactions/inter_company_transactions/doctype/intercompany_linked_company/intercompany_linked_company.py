import frappe
from frappe import _
from frappe.model.document import Document


class IntercompanyLinkedCompany(Document):
    def validate(self):
        self.validate_company()
        self.validate_parties()
        self.validate_accounts()

    def validate_company(self):
        """Validate company settings"""
        if not frappe.db.exists("Company", self.company):
            frappe.throw(_("Company {0} does not exist").format(self.company))

    def validate_parties(self):
        """Validate customers and suppliers"""
        # Main company parties
        if self.main_company_customer and not frappe.db.exists("Customer", self.main_company_customer):
            frappe.throw(_("Customer {0} does not exist").format(self.main_company_customer))

        if self.main_company_supplier and not frappe.db.exists("Supplier", self.main_company_supplier):
            frappe.throw(_("Supplier {0} does not exist").format(self.main_company_supplier))

        # Other company parties
        if self.other_company_customer and not frappe.db.exists("Customer", self.other_company_customer):
            frappe.throw(_("Customer {0} does not exist").format(self.other_company_customer))

        if self.other_company_supplier and not frappe.db.exists("Supplier", self.other_company_supplier):
            frappe.throw(_("Supplier {0} does not exist").format(self.other_company_supplier))

    def validate_accounts(self):
        """Validate accounts"""
        if not self.parent or not frappe.db.exists("Intercompany Transaction Link", self.parent):
            return

        parent = frappe.get_doc("Intercompany Transaction Link", self.parent)

        if not self.main_company_account or not self.other_company_account:
            frappe.throw(
                _("Both Main Company Account and Other Company Account are required for {0}").format(self.company)
            )

        # Validate main company account
        account = frappe.get_doc("Account", self.main_company_account)
        if account.company != parent.main_company:
            frappe.throw(
                _("Account {0} does not belong to main company {1}").format(
                    self.main_company_account, parent.main_company
                )
            )
        if getattr(account, "is_group", 0):
            frappe.throw(_("Account {0} cannot be a group account").format(self.main_company_account))

        # Validate other company account
        account = frappe.get_doc("Account", self.other_company_account)
        if account.company != self.company:
            frappe.throw(
                _("Account {0} does not belong to company {1}").format(self.other_company_account, self.company)
            )
        if getattr(account, "is_group", 0):
            frappe.throw(_("Account {0} cannot be a group account").format(self.other_company_account))
