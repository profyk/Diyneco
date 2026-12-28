import type { IconName } from "@diyneco/shared-ui";

// The panel's screens and the permission each needs. Hiding a screen is a courtesy: the API
// refuses the same people (D127).

export type Entry = { href: string; label: string; icon: IconName; perm?: string; about?: string };

export const NAV: { title?: string; items: Entry[] }[] = [
  {
    items: [
      { href: "/", label: "Overview", icon: "home" },
      { href: "/insights", label: "Insights", icon: "trend", perm: "platform.metrics", about: "Adoption, activation, conversion and churn" },
    ],
  },
  {
    title: "Customers",
    items: [
      { href: "/hotels", label: "Hotels", icon: "building", perm: "platform.tenants.read", about: "Every property, its plan and its status" },
      { href: "/owners", label: "Owners", icon: "users", perm: "platform.tenants.read", about: "Who runs which properties" },
      { href: "/verification", label: "Verification", icon: "shield", perm: "platform.verification.read", about: "Documents waiting for a decision" },
      { href: "/support", label: "Support", icon: "inbox", perm: "platform.support", about: "Questions and cases from hotels and travellers" },
      { href: "/reviews", label: "Review reports", icon: "flag", perm: "platform.listings.moderate", about: "Reviews someone reported" },
      { href: "/feedback", label: "Feedback", icon: "chart", perm: "platform.metrics", about: "What people say about Diyneco" },
    ],
  },
  {
    title: "Revenue",
    items: [
      { href: "/plans", label: "Plans & Pricing", icon: "tag", perm: "platform.billing.read", about: "What hotels can buy and at what price" },
      { href: "/billing", label: "Billing & Invoices", icon: "receipt", perm: "platform.billing.read", about: "Invoices, payments and collections" },
      { href: "/tips", label: "Service & tips", icon: "sparkle", perm: "platform.billing.manage", about: "Default service and tip rules" },
      { href: "/online-payments", label: "Online payments", icon: "card", perm: "platform.metrics", about: "Guest payments into hotels' own accounts" },
    ],
  },
  {
    title: "Growth",
    items: [
      { href: "/website", label: "Website", icon: "layout", perm: "platform.website.manage", about: "Pages, blog and media of the public site" },
      { href: "/countries", label: "Countries", icon: "globe", perm: "platform.countries.manage", about: "Where Diyneco is offered" },
      { href: "/markets", label: "Markets", icon: "flag", perm: "platform.countries.manage", about: "Where the marketplace is live" },
      { href: "/marketplace", label: "Marketplace", icon: "bed", perm: "platform.metrics", about: "Bookings, value and commission" },
    ],
  },
  {
    title: "Platform",
    items: [
      { href: "/health", label: "Health", icon: "pulse", perm: "platform.metrics", about: "Services, queues and incidents" },
      { href: "/flags", label: "Feature flags", icon: "flag", perm: "platform.flags.manage", about: "Turn features on for a hotel or everyone" },
      { href: "/legal", label: "Legal documents", icon: "file", perm: "platform.legal.manage", about: "Terms, privacy and consent" },
      { href: "/company", label: "Company & tax", icon: "briefcase", perm: "platform.company.manage", about: "Legal name, tax and bank details" },
      { href: "/staff", label: "Diyneco staff", icon: "users", perm: "platform.staff.manage", about: "Who works here and what they may do" },
      { href: "/audit", label: "Audit trail", icon: "clipboard", perm: "platform.audit.read", about: "What Diyneco staff did, and why" },
    ],
  },
];

export const ROLE_NAMES: Record<string, string> = {
  platform_super_admin: "Owner",
  "Platform Super Admin": "Owner", // the session carries role names, the staff list codes
  platform_support: "Support",
  platform_website_editor: "Website editor",
  platform_operations_admin: "Operations admin",
  platform_verification_officer: "Verification officer",
  platform_finance_admin: "Finance admin",
  platform_content_moderator: "Content moderator",
  platform_compliance_officer: "Compliance officer",
  platform_auditor: "Auditor",
  platform_billing_manager: "Billing manager",
  platform_customer_success: "Customer success",
  platform_sales: "Sales",
  platform_country_manager: "Country manager",
  platform_legal_officer: "Legal officer",
  platform_technical_operator: "Technical operator",
};
