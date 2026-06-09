from pydantic import BaseModel, Field


class PermissionItem(BaseModel):
    id: str
    code: str
    name: str
    module: str
    description: str | None = None


class RoleItem(BaseModel):
    id: str
    code: str
    name: str
    description: str | None = None
    permissions: list[str] = Field(default_factory=list)


class RoleCreateRequest(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=64)
    description: str | None = None
    permission_codes: list[str] = Field(default_factory=list)


class RoleUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = None
    permission_codes: list[str] | None = None
