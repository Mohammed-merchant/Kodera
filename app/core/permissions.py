"""Who may do what. Every /api/v1 route declares one permission with `require("...")`, and a
test checks that every route does (tests/test_api_permissions.py).

Platform roles act across tenants. While a platform user views a tenant (impersonation) they
get the tenant permissions of IMPERSONATION_ROLE[role].
"""

PLATFORM_PERMISSIONS = frozenset(
    {
        "platform:read",  # overview, health, audit log, usage
        "tenants:read",
        "tenants:write",  # create, edit, suspend tenants; their users and numbers
        "numbers:write",
        "templates:write",  # base prompt and industry templates
        "plans:write",
        "team:manage",  # super admin users
        "settings:write",  # feature flags, global settings
        "calls:control",  # end a live call
        "impersonate",
    }
)

TENANT_PERMISSIONS = frozenset(
    {
        "tenant:read",  # overview, analytics
        "calls:read",
        "calls:write",  # review, tags
        "appointments:read",
        "appointments:write",
        "contacts:read",
        "contacts:write",
        "contacts:delete",
        "agent:read",
        "agent:write",
        "agent:publish",
        "members:read",
        "members:write",
        "billing:read",
        "integrations:read",
        "integrations:write",
        "profile:write",
        "access_log:read",  # who viewed patient data (owners only; app/services/audit.viewed)
        "patient_data:delete",  # erase everything about one patient (owners only)
        "campaigns:read",  # outbound calling campaigns (app/services/campaigns.py)
        "campaigns:write",  # create, pause, cancel; the do-not-call list
    }
)

_READ_TENANT = frozenset(
    p for p in TENANT_PERMISSIONS if p.endswith(":read") and p != "access_log:read"
)

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "super_admin": PLATFORM_PERMISSIONS,
    "support": frozenset({"platform:read", "tenants:read", "impersonate"}),
    "tenant_owner": TENANT_PERMISSIONS,
    "tenant_manager": TENANT_PERMISSIONS
    - {
        "members:write",
        "contacts:delete",
        "integrations:write",
        "profile:write",
        "access_log:read",
        "patient_data:delete",
    },
    "tenant_viewer": _READ_TENANT,
}

IMPERSONATION_ROLE = {"super_admin": "tenant_owner", "support": "tenant_viewer"}

ALL_ROLES = tuple(ROLE_PERMISSIONS)
PLATFORM_ROLES = ("super_admin", "support")
TENANT_ROLES = ("tenant_owner", "tenant_manager", "tenant_viewer")


def allowed(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, frozenset())
