"""
刮刮乐远程控制 API 路由
提供 WebSocket 和 HTTP 接口用于远程操作滑块验证

所有接口要求登录态，且 session_id（账号 ID）必须属于当前用户。
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from loguru import logger
from pydantic import BaseModel

from utils.captcha_remote_control import captcha_controller

router = APIRouter(prefix="/api/captcha", tags=["captcha"])
_security = HTTPBearer(auto_error=False)


class MouseEvent(BaseModel):
    session_id: str
    event_type: str  # down, move, up
    x: int
    y: int


class SessionCheckRequest(BaseModel):
    session_id: str


def _resolve_token_user(token: Optional[str]) -> Optional[Dict[str, Any]]:
    """从会话表解析用户；过期则剔除。延迟导入 reply_server 避免循环依赖。"""
    if not token:
        return None
    from app import reply_server as rs

    if token not in rs.SESSION_TOKENS:
        return None
    token_data = rs.SESSION_TOKENS[token]
    if time.time() - token_data["timestamp"] > rs.TOKEN_EXPIRE_TIME:
        del rs.SESSION_TOKENS[token]
        return None
    return token_data


def require_captcha_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_security),
) -> Dict[str, Any]:
    token = credentials.credentials if credentials else None
    user = _resolve_token_user(token)
    if not user:
        raise HTTPException(status_code=401, detail="未授权访问")
    return user


def require_owned_session(session_id: str, current_user: Dict[str, Any]) -> None:
    from app.access import require_owned_cookie

    require_owned_cookie(session_id, current_user)


@router.websocket("/ws/{session_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    session_id: str,
    token: Optional[str] = Query(None),
):
    """WebSocket：?token= 校验登录态与账号归属后再 accept。"""
    user = _resolve_token_user(token)
    if not user:
        await websocket.close(code=1008)
        return

    try:
        require_owned_session(session_id, user)
    except HTTPException:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    logger.info(f"🔌 WebSocket 连接建立: {session_id} (user={user.get('username')})")
    captcha_controller.websocket_connections[session_id] = websocket

    try:
        if session_id not in captcha_controller.active_sessions:
            wait_deadline = time.monotonic() + 30
            while time.monotonic() < wait_deadline:
                await asyncio.sleep(1)
                if session_id in captcha_controller.active_sessions:
                    break
            else:
                await websocket.send_json({
                    "type": "error",
                    "message": "会话创建超时，可能是服务器繁忙或浏览器启动失败，请稍后重试",
                })
                await websocket.close()
                return

        if session_id in captcha_controller.active_sessions:
            session_data = captcha_controller.active_sessions[session_id]
            await websocket.send_json({
                "type": "session_info",
                "screenshot": session_data["screenshot"],
                "captcha_info": session_data["captcha_info"],
                "viewport": session_data["viewport"],
            })
        else:
            await websocket.send_json({"type": "error", "message": "会话不存在"})
            await websocket.close()
            return

        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "mouse_event":
                event_type = data.get("event_type")
                x = data.get("x")
                y = data.get("y")
                success = await captcha_controller.handle_mouse_event(
                    session_id, event_type, x, y
                )
                if not success:
                    continue

                if event_type == "up":
                    await asyncio.sleep(1.0)
                    completed = await captcha_controller.check_completion(session_id)
                    if completed:
                        await asyncio.sleep(0.5)
                        completed = await captcha_controller.check_completion(session_id)
                    if completed:
                        await websocket.send_json({
                            "type": "completed",
                            "message": "验证成功！",
                        })
                        logger.success(f"✅ 验证完成: {session_id}")
                        break
                    screenshot = await captcha_controller.update_screenshot(session_id)
                    if screenshot:
                        await websocket.send_json({
                            "type": "screenshot_update",
                            "screenshot": screenshot,
                        })
                elif event_type in {"down", "move"}:
                    screenshot = await captcha_controller.update_screenshot(
                        session_id, quality=30
                    )
                    if screenshot:
                        await websocket.send_json({
                            "type": "screenshot_update",
                            "screenshot": screenshot,
                        })

            elif msg_type == "check_completion":
                completed = await captcha_controller.check_completion(session_id)
                await websocket.send_json({
                    "type": "completion_status",
                    "completed": completed,
                })
                if completed:
                    break

            elif msg_type == "ping":
                await websocket.send_json({"type": "pong"})

    except WebSocketDisconnect:
        logger.info(f"🔌 WebSocket 连接断开: {session_id}")
    except Exception as e:
        logger.error(f"❌ WebSocket 错误: {e}")
        import traceback
        logger.error(traceback.format_exc())
    finally:
        captcha_controller.websocket_connections.pop(session_id, None)
        logger.info(f"🔒 WebSocket 会话结束: {session_id}")


@router.get("/sessions")
async def get_active_sessions(current_user: Dict[str, Any] = Depends(require_captcha_user)):
    """返回当前用户拥有的活跃验证会话；管理员可见全部。"""
    from app.db_manager import db_manager
    from app import reply_server as rs

    is_admin = bool(current_user.get("is_admin")) or current_user.get("username") == rs.ADMIN_USERNAME
    sessions = []
    for session_id, data in captcha_controller.active_sessions.items():
        if not is_admin:
            details = db_manager.get_cookie_details(session_id)
            owner_id = details.get("user_id") if details else None
            try:
                same_owner = owner_id is not None and int(owner_id) == int(current_user["user_id"])
            except (TypeError, ValueError, KeyError):
                same_owner = False
            if not same_owner:
                continue
        sessions.append({
            "session_id": session_id,
            "completed": data.get("completed", False),
            "has_websocket": session_id in captcha_controller.websocket_connections,
        })

    return {"count": len(sessions), "sessions": sessions}


@router.get("/session/{session_id}")
async def get_session_info(
    session_id: str,
    current_user: Dict[str, Any] = Depends(require_captcha_user),
):
    require_owned_session(session_id, current_user)
    if session_id not in captcha_controller.active_sessions:
        raise HTTPException(status_code=404, detail="会话不存在")

    session_data = captcha_controller.active_sessions[session_id]
    return {
        "session_id": session_id,
        "screenshot": session_data["screenshot"],
        "captcha_info": session_data["captcha_info"],
        "viewport": session_data["viewport"],
        "completed": session_data.get("completed", False),
    }


@router.get("/screenshot/{session_id}")
async def get_screenshot(
    session_id: str,
    current_user: Dict[str, Any] = Depends(require_captcha_user),
):
    require_owned_session(session_id, current_user)
    screenshot = await captcha_controller.update_screenshot(session_id)
    if not screenshot:
        raise HTTPException(status_code=404, detail="无法获取截图")
    return {"screenshot": screenshot}


@router.post("/mouse_event")
async def handle_mouse_event(
    event: MouseEvent,
    current_user: Dict[str, Any] = Depends(require_captcha_user),
):
    require_owned_session(event.session_id, current_user)
    success = await captcha_controller.handle_mouse_event(
        event.session_id, event.event_type, event.x, event.y
    )
    if not success:
        raise HTTPException(status_code=400, detail="处理失败")
    completed = await captcha_controller.check_completion(event.session_id)
    return {"success": True, "completed": completed}


@router.post("/check_completion")
async def check_completion(
    request: SessionCheckRequest,
    current_user: Dict[str, Any] = Depends(require_captcha_user),
):
    require_owned_session(request.session_id, current_user)
    completed = await captcha_controller.check_completion(request.session_id)
    return {"session_id": request.session_id, "completed": completed}


@router.delete("/session/{session_id}")
async def close_session(
    session_id: str,
    current_user: Dict[str, Any] = Depends(require_captcha_user),
):
    require_owned_session(session_id, current_user)
    await captcha_controller.close_session(session_id)
    return {"success": True}


@router.get("/status/{session_id}")
async def get_captcha_status(
    session_id: str,
    current_user: Dict[str, Any] = Depends(require_captcha_user),
):
    require_owned_session(session_id, current_user)
    try:
        return {
            "success": True,
            "completed": captcha_controller.is_completed(session_id),
            "session_exists": captcha_controller.session_exists(session_id),
            "session_id": session_id,
        }
    except Exception as e:
        logger.error(f"获取验证状态失败: {e}")
        return {
            "success": False,
            "completed": False,
            "session_exists": False,
            "session_id": session_id,
            "error": str(e),
        }
