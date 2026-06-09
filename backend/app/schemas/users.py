from pydantic import BaseModel, Field


class UserListItem(BaseModel):
    id: str
    username: str
    display_name: str
    email: str | None = None
    department: str | None = None
    status: str
    role: str
    roles: list[str] = Field(default_factory=list)


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    display_name: str = Field(min_length=1, max_length=64)
    email: str | None = None
    department: str | None = Field(default=None, max_length=128)
    role_codes: list[str] = Field(default_factory=lambda: ["normal_user"], min_length=1)


class UserUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=64)
    email: str | None = None
    department: str | None = Field(default=None, max_length=128)
    status: str | None = Field(default=None, pattern="^(active|disabled)$")
    role_codes: list[str] | None = Field(default=None, min_length=1)


class PasswordResetRequest(BaseModel):
    password: str = Field(min_length=6, max_length=128)
