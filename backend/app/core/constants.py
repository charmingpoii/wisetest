# Menu permission actions
class PermissionAction:
    VIEW = "view"
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    EXPORT = "export"
    IMPORT = "import"


# Default roles
class DefaultRole:
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    USER = "user"


# Document status
class DocumentStatus:
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
