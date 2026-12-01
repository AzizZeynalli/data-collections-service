VALID_ROLES = {"analyst", "experimentalist", "admin"}

CREATE_COLLECTION = "create_collection"
READ_VALUE = "read_value"
LIST_DESCENDANTS = "list_descendants"
REPLACE_REFERENCES = "replace_references"
UPDATE_VALUE = "update_value"

# Each action is allowed if the user holds at least one of the listed roles.
# The admin role alone does not grant access to values.
ALLOWED_ROLES = {
    CREATE_COLLECTION: {"experimentalist", "admin"},
    READ_VALUE: {"analyst", "experimentalist"},
    LIST_DESCENDANTS: {"analyst", "experimentalist", "admin"},
    REPLACE_REFERENCES: {"admin"},
    UPDATE_VALUE: {"experimentalist"},
}


def require_role(user_roles, action):
    if not set(user_roles) & ALLOWED_ROLES[action]:
        raise PermissionError(f"User is not permitted to {action.replace('_', ' ')}.")
