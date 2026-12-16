"""QQ 官方机器人纯文本发送插件。

按「机器人 ID + 会话类型」配置，把指定会话里的文本消息强制标记为纯文本
(use_markdown_=False -> 适配器用 msg_type=0/content 发送)，用于解决手表、TIM
等客户端显示「暂不支持该消息类型」的问题。
"""

from __future__ import annotations

import functools

from astrbot.api import AstrBotConfig, logger
from astrbot.api.star import Context, Star

# 模块级状态：类/实例方法补丁的原始引用与当前生效的插件实例。
_ACTIVE: "QQOfficialPlaintextPlugin | None" = None
_ORIGINALS: dict[str, object] = {}
_PLATFORM_PATCHES: list[tuple[object, str, object]] = []


def _force_plain(chain) -> None:
    """给消息链标记强制纯文本；兼容 MessageChain 与 MessageEventResult。"""
    if chain is None:
        return
    try:
        if hasattr(chain, "use_markdown"):
            chain.use_markdown(False)
        else:
            setattr(chain, "use_markdown_", False)
    except Exception:
        pass


def _event_scene(event) -> str:
    """根据 QQ 事件原始消息类型判断会话类型。"""
    raw = getattr(getattr(event, "message_obj", None), "raw_message", None)
    try:
        import botpy.message as bp

        if isinstance(raw, bp.GroupMessage):
            return "group"
        if isinstance(raw, bp.C2CMessage):
            return "friend"
        if isinstance(raw, bp.Message):
            return "channel"
        if isinstance(raw, bp.DirectMessage):
            return "friend"
    except Exception:
        pass
    try:
        from botpy.interaction import Interaction

        if isinstance(raw, Interaction):
            scene = str(getattr(raw, "scene", "") or "").lower()
            if scene in ("group", "guild"):
                return "group" if scene == "group" else "channel"
            if scene == "c2c":
                return "friend"
    except Exception:
        pass
    try:
        from astrbot.core.platform.message_type import MessageType

        if event.get_message_type() == MessageType.GROUP_MESSAGE:
            return "group"
        return "friend"
    except Exception:
        return "friend"


def _platform_scene(platform, session) -> str:
    """根据平台实例记录的 scene 与 MessageSesion 判断会话类型。"""
    scene_map = getattr(platform, "_session_scene", None)
    scene = None
    if isinstance(scene_map, dict):
        scene = scene_map.get(getattr(session, "session_id", ""))
    if scene in ("group", "friend", "channel"):
        return scene
    try:
        from astrbot.core.platform.message_type import MessageType

        if getattr(session, "message_type", None) == MessageType.FRIEND_MESSAGE:
            return "friend"
    except Exception:
        pass
    return "group"


def _event_platform_id(event) -> str:
    try:
        return str(event.get_platform_id() or "")
    except Exception:
        return ""


def _platform_id(platform) -> str:
    try:
        meta = platform.meta()
        return str(getattr(meta, "id", "") or "")
    except Exception:
        return str(getattr(platform, "config", {}).get("id", "") or "")


def _wrap_generator(generator):
    async def wrapped():
        async for chain in generator:
            _force_plain(chain)
            yield chain

    return wrapped()


def _patch_event_classes() -> None:
    """补丁 QQ 官方事件类的 send / send_streaming。"""
    try:
        from astrbot.core.platform.sources.qqofficial.qqofficial_message_event import (
            QQOfficialMessageEvent,
        )
    except Exception as exc:
        logger.warning(f"[qqofficial_plaintext] 无法导入 QQOfficialMessageEvent: {exc}")
        return

    if "event_send" not in _ORIGINALS:
        orig_send = QQOfficialMessageEvent.send

        @functools.wraps(orig_send)
        async def patched_send(self, message, *args, **kwargs):
            plugin = _ACTIVE
            if plugin is not None and plugin.should_force_plain(
                _event_platform_id(self),
                _event_scene(self),
                getattr(self, "unified_msg_origin", ""),
            ):
                _force_plain(message)
            return await orig_send(self, message, *args, **kwargs)

        _ORIGINALS["event_send"] = orig_send
        QQOfficialMessageEvent.send = patched_send

    if "event_stream" not in _ORIGINALS:
        orig_stream = QQOfficialMessageEvent.send_streaming

        @functools.wraps(orig_stream)
        async def patched_stream(self, generator, *args, **kwargs):
            plugin = _ACTIVE
            if plugin is not None and plugin.should_force_plain(
                _event_platform_id(self),
                _event_scene(self),
                getattr(self, "unified_msg_origin", ""),
            ):
                generator = _wrap_generator(generator)
            return await orig_stream(self, generator, *args, **kwargs)

        _ORIGINALS["event_stream"] = orig_stream
        QQOfficialMessageEvent.send_streaming = patched_stream


def _patch_platform_classes() -> None:
    """补丁两个 QQ 官方平台适配器的 send_by_session（转发/主动消息路径）。"""
    candidates: list[tuple[str, str]] = [
        (
            "astrbot.core.platform.sources.qqofficial.qqofficial_platform_adapter",
            "QQOfficialPlatformAdapter",
        ),
        (
            "astrbot.core.platform.sources.qqofficial_webhook.qo_webhook_adapter",
            "QQOfficialWebhookPlatformAdapter",
        ),
    ]
    import importlib

    for module_name, class_name in candidates:
        key = f"platform_send:{module_name}"
        if key in _ORIGINALS:
            continue
        try:
            module = importlib.import_module(module_name)
            cls = getattr(module, class_name)
            orig = cls.send_by_session
        except Exception as exc:
            logger.warning(
                f"[qqofficial_plaintext] 无法导入 {module_name}.{class_name}: {exc}"
            )
            continue

        @functools.wraps(orig)
        async def patched(self, session, message_chain, *args, _orig=orig, **kwargs):
            plugin = _ACTIVE
            if plugin is not None and plugin.should_force_plain(
                _platform_id(self),
                _platform_scene(self, session),
                str(session),
            ):
                _force_plain(message_chain)
            return await _orig(self, session, message_chain, *args, **kwargs)

        _ORIGINALS[key] = orig
        cls.send_by_session = patched


def _restore() -> None:
    try:
        from astrbot.core.platform.sources.qqofficial.qqofficial_message_event import (
            QQOfficialMessageEvent,
        )

        if "event_send" in _ORIGINALS:
            QQOfficialMessageEvent.send = _ORIGINALS.pop("event_send")
        if "event_stream" in _ORIGINALS:
            QQOfficialMessageEvent.send_streaming = _ORIGINALS.pop("event_stream")
    except Exception:
        pass

    import importlib

    for key in list(_ORIGINALS.keys()):
        if not key.startswith("platform_send:"):
            continue
        module_name = key.split(":", 1)[1]
        try:
            module = importlib.import_module(module_name)
            for class_name in ("QQOfficialPlatformAdapter", "QQOfficialWebhookPlatformAdapter"):
                cls = getattr(module, class_name, None)
                if cls is not None and hasattr(cls, "send_by_session"):
                    cls.send_by_session = _ORIGINALS.pop(key)
                    break
            else:
                _ORIGINALS.pop(key, None)
        except Exception:
            _ORIGINALS.pop(key, None)
    _PLATFORM_PATCHES.clear()


class QQOfficialPlaintextPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig | None = None):
        super().__init__(context)
        self.config = config if config is not None else {}

    async def initialize(self) -> None:
        global _ACTIVE
        _restore()
        _ACTIVE = self
        _patch_event_classes()
        _patch_platform_classes()
        logger.info("[qqofficial_plaintext] 插件已启用")

    async def terminate(self) -> None:
        global _ACTIVE
        if _ACTIVE is self:
            _ACTIVE = None
        _restore()
        logger.info("[qqofficial_plaintext] 插件已卸载，补丁已恢复")

    @staticmethod
    def _umo_list(rule: dict) -> list[str]:
        """把规则里可能以 list / text / str 形式存的会话列表归一化为字符串列表。"""
        val = rule.get("match_umo")
        if not val:
            return []
        if isinstance(val, str):
            return [x.strip() for x in val.splitlines() if x.strip()]
        if isinstance(val, (list, tuple)):
            return [str(x).strip() for x in val if str(x).strip()]
        return []

    def should_force_plain(
        self,
        platform_id: str,
        scene: str,
        umo: str = "",
    ) -> bool:
        """判断给定机器人 ID、会话类型和会话 UMO 是否命中任一启用规则。

        规则里填了「指定会话」时只按 UMO 精确匹配；没填时按机器人 ID + 会话类型匹配。
        """
        if not bool(self.config.get("enabled", True)):
            return False
        platform_id = str(platform_id or "").strip()
        scene = str(scene or "").strip().lower()
        umo = str(umo or "").strip()
        for rule in self.config.get("rules", []) or []:
            if not isinstance(rule, dict):
                continue
            if not bool(rule.get("enabled", True)):
                continue
            umos = self._umo_list(rule)
            if umos:
                if umo and umo in umos:
                    return True
                continue
            bot_umo = str(rule.get("bot_umo") or "").strip()
            if bot_umo:
                bot_pid = bot_umo.split(":", 1)[0].strip()
                if bot_pid and platform_id != bot_pid:
                    continue
            pids_raw = str(rule.get("platform_id") or "").strip()
            if pids_raw and pids_raw != "*":
                pids = [
                    x.strip()
                    for x in pids_raw.replace("，", ",").split(",")
                    if x.strip()
                ]
                if platform_id not in pids:
                    continue
            scenes = rule.get("scene") or []
            if isinstance(scenes, str):
                scenes = [scenes]
            scenes = [str(s).strip().lower() for s in scenes if str(s).strip()]
            if scenes and "all" not in scenes and scene not in scenes:
                continue
            return True
        return False
