"""账号归属校验。

多用户接口里「这个闲鱼账号是不是当前登录用户的」被复制了一百多处，
漏掉的几处就会改写别人的 Cookie。新接口走这里，不再各写一遍。
"""

from typing import Any, Dict

from fastapi import HTTPException


def require_owned_cookie(cookie_id: str, current_user: Dict[str, Any]) -> Dict[str, Any]:
    """返回账号详情。不存在或不属于当前用户时统一 403。"""
    from app.db_manager import db_manager

    details = db_manager.get_cookie_details(cookie_id)
    owner_id = details.get("user_id") if details else None
    try:
        same_owner = owner_id is not None and int(owner_id) == int(current_user["user_id"])
    except (TypeError, ValueError, KeyError):
        same_owner = False
    if not same_owner:
        raise HTTPException(status_code=403, detail="无权操作该账号")
    return details
