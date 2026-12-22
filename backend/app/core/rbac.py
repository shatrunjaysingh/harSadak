"""Who may do what. The same shape as Indicus (backend/app/core/rbac.py): permissions
and roles are fixed in code, not editable in the product, so every check can be read
and audited. Where Indicus scopes a role to a workspace, here it is scoped to an area
(state, district or zone): an officer's permissions apply only inside their own area.
"""

from __future__ import annotations

from enum import StrEnum


class Permission(StrEnum):
    CASE_READ = "case:read"
    CASE_DECIDE = "case:decide"          # plate, approve, reject, more evidence
    REPORT_READ = "report:read"
    REPORT_DECIDE = "report:decide"      # warning or not actionable
    RESULTS_READ = "results:read"
    PATROL_READ = "patrol:read"          # the confidential random plan
    OFFICER_READ = "officer:read"
    OFFICER_WRITE = "officer:write"      # create, change, reset, deactivate, within the area
    CAMERA_WRITE = "camera:write"
    AUDIT_READ = "audit:read"            # the audit log and the chain check
    FIELD_DUTY = "field:duty"            # go on duty: shift, vehicle GPS, marks. Sees no cases.
    # State-level only: these change the whole deployment.
    INTEGRATION_WRITE = "integration:write"  # government systems, SMS, Indicus
    FEATURE_WRITE = "feature:write"          # turn modules on or off


class Role(StrEnum):
    VIEWER = "viewer"          # e.g. Transport Department staff who follow results
    REVIEWER = "reviewer"      # traffic officer who decides cases
    SUPERVISOR = "supervisor"  # DSP / inspector: also the patrol plan and their team
    ADMIN = "admin"            # manages accounts and cameras in their area
    STATE_ADMIN = "state_admin"  # the deployment: connections and modules
    AUDITOR = "auditor"        # reads everything in the area, changes nothing
    FIELD = "field"            # patrol vehicle crew, body-camera staff: record, never decide


_VIEWER = {Permission.CASE_READ, Permission.REPORT_READ, Permission.RESULTS_READ}
_REVIEWER = _VIEWER | {Permission.CASE_DECIDE, Permission.REPORT_DECIDE, Permission.FIELD_DUTY}
# Field staff see no cases, owners or evidence: they only record what the cameras see.
_FIELD = {Permission.FIELD_DUTY}
_SUPERVISOR = _REVIEWER | {Permission.PATROL_READ, Permission.OFFICER_READ}
# Separation of duties: the people who create accounts do not decide cases, so nobody
# can make an account and then issue challans through it.
_ADMIN = _VIEWER | {Permission.PATROL_READ, Permission.OFFICER_READ, Permission.OFFICER_WRITE,
                    Permission.CAMERA_WRITE, Permission.AUDIT_READ}
_STATE_ADMIN = _ADMIN | {Permission.INTEGRATION_WRITE, Permission.FEATURE_WRITE}
_AUDITOR = _VIEWER | {Permission.AUDIT_READ, Permission.OFFICER_READ}

ROLE_PERMISSIONS: dict[Role, set[Permission]] = {
    Role.VIEWER: _VIEWER, Role.REVIEWER: _REVIEWER, Role.SUPERVISOR: _SUPERVISOR,
    Role.ADMIN: _ADMIN, Role.STATE_ADMIN: _STATE_ADMIN, Role.AUDITOR: _AUDITOR, Role.FIELD: _FIELD,
}

#: Nobody may grant a role ranked above their own: otherwise an admin could mint a
#: state admin, which is escalation by proxy.
ROLE_RANK: dict[Role, int] = {
    Role.VIEWER: 0, Role.AUDITOR: 0, Role.FIELD: 0, Role.REVIEWER: 1, Role.SUPERVISOR: 2, Role.ADMIN: 3, Role.STATE_ADMIN: 4,
}

ROLE_LABEL: dict[Role, str] = {
    Role.VIEWER: "Viewer: sees cases and results",
    Role.REVIEWER: "Reviewer: decides cases and citizen reports",
    Role.SUPERVISOR: "Supervisor: also the patrol plan and the team list",
    Role.ADMIN: "Administrator: accounts and cameras, does not decide cases",
    Role.STATE_ADMIN: "State administrator: also government connections and modules",
    Role.AUDITOR: "Auditor: reads everything and the audit log, changes nothing",
    Role.FIELD: "Field staff: goes on duty with a patrol vehicle or body camera; sees no cases",
}

#: Roles that only make sense for the whole state.
STATE_ONLY = {Role.STATE_ADMIN}


def permissions(role: str) -> set[Permission]:
    try:
        return ROLE_PERMISSIONS[Role(role)]
    except ValueError:
        return set()


def can(role: str, *perms: Permission) -> bool:
    owned = permissions(role)
    return all(p in owned for p in perms)


def rank(role: str) -> int:
    try:
        return ROLE_RANK[Role(role)]
    except ValueError:
        return -1
