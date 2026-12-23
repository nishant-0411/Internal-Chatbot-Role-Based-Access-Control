"""Collection grants are ceilings. Each document must also grant the role."""
COLLECTIONS = frozenset({
    "finance", "hr", "marketing", "engineering", "general", "sales",
    "data_science", "it_support", "product", "legal", "operations", "security",
})
ALLOWED = {
    "finance": {"finance", "general"},
    "hr": {"hr", "general"},
    "marketing": {"marketing", "sales", "general"},
    "engineering": {"engineering", "data_science", "it_support", "product", "security", "general"},
    "legal": {"legal", "general"},
    "operations": {"operations", "general"},
    "employee": {"general"},
    "c-level": COLLECTIONS,
}


def normalize_role(value):
    return value.strip().casefold() if isinstance(value, str) else ""


def document_roles(value):
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list) or not value or not all(map(normalize_role, value)):
        return frozenset()
    return frozenset(map(normalize_role, value)).intersection(ALLOWED)

# Only trusted provisioning uses this mapping. Registration always starts at Employee.
DEPARTMENT_ROLES = {
    department: role
    for role, departments in ALLOWED.items() if role != "c-level"
    for department in departments if department != "general"
}
DEPARTMENT_ROLES.update({
    "technology": "engineering", "data": "engineering", "quality_assurance": "engineering",
    "risk": "finance", "compliance": "legal", "design": "marketing",
})


def map_department_to_role(department):
    key = "_".join(normalize_role(department).split())
    return DEPARTMENT_ROLES.get(key, "employee")
