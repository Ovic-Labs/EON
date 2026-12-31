class ERSError(Exception):
    """Public error with a stable machine-readable representation."""

    code: str

    def as_dict(self) -> dict[str, str]:
        return dict(
            schema_version="1.0.0",
            category=type(self).__name__,
            code=self.code,
            message=str(self),
        )


class InvalidInputError(ERSError):
    code = "ERS_001"


class ConfigurationError(ERSError):
    code = "ERS_002"


class InitializationError(ERSError):
    code = "ERS_003"


class ResourceError(ERSError):
    code = "ERS_004"


class ModelUnavailableError(ERSError):
    code = "ERS_005"


class UnsupportedOperationError(ERSError):
    code = "ERS_006"


class RuntimeError(ERSError):
    code = "ERS_007"


class InternalError(ERSError):
    code = "ERS_008"
