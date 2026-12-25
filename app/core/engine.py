"""Central Operational Orchestrator for SOUNDARYA Assistant."""

from __future__ import annotations
import uuid
import logging
from typing import Callable, Dict, Any, Optional
from app.core.state import AssistantState, ActionRequest, ExecutionResult, PermissionLevel
from app.core.security import security_engine
from app.core.i18n import get_message, normalize_language
from app.ai.hybrid_router import hybrid_router
from app.ai.intent_engine import intent_engine, ParsedIntent
from app.agent.device_agent import device_agent
from app.agent.task_planner import is_emergency_stop_command, plan_compound_command
from app.memory.memory_manager import memory_manager
from app.voice.tts import tts_engine
from app.voice.voice_controller import voice_controller
from app.plugins import plugin_registry
from app.database.repositories import ConversationRepository, UserProfileRepository
from app.system.app_launcher import app_launcher

logger = logging.getLogger("Soundarya.Core")


class SoundaryaEngine:
    """The central brain linking UI, AI reasoning, voice, database, and system automation."""

    def __init__(self) -> None:
        self.state = AssistantState.IDLE
        self.session_id = str(uuid.uuid4())[:8]
        self.conv_repo = ConversationRepository()
        self.profile_repo = UserProfileRepository()
        self.state_listeners: list[Callable[[AssistantState], None]] = []
        self.response_listeners: list[Callable[[str, str], None]] = []

        # Auto scan apps on startup
        try:
            app_launcher.scan_installed_applications()
        except Exception as e:
            logger.warning(f"Initial application scan error: {e}")

    def get_language(self) -> str:
        """Read active response language from user profile (defaults to English)."""
        try:
            profile = self.profile_repo.get_profile()
            return normalize_language(profile.get("preferred_language", "English"))
        except Exception:
            return "English"

    def set_language(self, language: str) -> str:
        """Persist active response language in user profile."""
        normalized = normalize_language(language)
        profile = self.profile_repo.get_profile()
        self.profile_repo.update_profile(
            name=profile.get("preferred_name", "User"),
            language=normalized,
            voice_rate=int(profile.get("voice_rate", 175)),
        )
        voice_controller.set_language(normalized)
        return normalized

    def add_state_listener(self, listener: Callable[[AssistantState], None]) -> None:
        self.state_listeners.append(listener)

    def add_response_listener(self, listener: Callable[[str, str], None]) -> None:
        self.response_listeners.append(listener)

    def set_state(self, new_state: AssistantState) -> None:
        self.state = new_state
        logger.info(f"Assistant state transition: [{new_state.value.upper()}]")
        for listener in self.state_listeners:
            try:
                listener(new_state)
            except Exception as e:
                logger.error(f"Error in state listener: {e}")

    def process_command(self, user_text: str, speak_output: bool = True, source: str = "desktop") -> str:
        """Process natural language command from text chat, voice, or paired mobile client."""
        if not user_text.strip():
            return ""

        lang = self.get_language()

        # 0. Emergency STOP kill switch always takes highest priority
        if is_emergency_stop_command(user_text):
            security_engine.trigger_emergency_stop()
            stop_msg = get_message("emergency_stopped", language=lang)
            self.set_state(AssistantState.IDLE)
            return stop_msg

        self.set_state(AssistantState.PROCESSING)

        # 1. Check for multi-step or Local Device Agent plans first
        plan = plan_compound_command(user_text)
        reply_text = ""
        tool_used = "ai_chat"
        intent_label = "chat:respond"

        if plan:
            intent_label = "agent:plan"
            tool_used = plan[0]["action"] if len(plan) == 1 else "agent:multi_step"
            self.set_state(AssistantState.EXECUTING)
            plan_result = device_agent.execute_plan(plan, source=source)
            reply_text = plan_result.message
            if not plan_result.success:
                self.set_state(AssistantState.ERROR)
        else:
            # 2. Parse single-step intent & extract entities
            parsed: ParsedIntent = intent_engine.parse(user_text)
            intent_label = parsed.action_name
            logger.info(f"Parsed intent: category={parsed.intent_category}, action={parsed.action_name}")

            plugin = plugin_registry.get(parsed.action_name)
            if plugin:
                tool_used = plugin.name
                action_req = ActionRequest(
                    action_id=str(uuid.uuid4())[:8],
                    action_name=plugin.name,
                    category=parsed.intent_category,
                    parameters={**parsed.parameters, "language": lang},
                    permission_level=plugin.required_permission,
                )

                is_authorized, reason = security_engine.validate_and_authorize(action_req, source=source)
                if not is_authorized:
                    reply_text = reason or get_message("access_denied", language=lang)
                    self.set_state(AssistantState.ERROR)
                else:
                    self.set_state(AssistantState.EXECUTING)
                    try:
                        result: ExecutionResult = plugin.execute(action_req.parameters)
                        reply_text = result.message
                        security_engine.record_execution_result(
                            action_req, result.success, result.success, reply_text, source=source
                        )
                    except Exception as e:
                        logger.error(f"Execution error in plugin '{plugin.name}': {e}", exc_info=True)
                        reply_text = f"An error occurred while executing {plugin.name}: {e}"
                        security_engine.record_execution_result(action_req, False, False, reply_text, source=source)
                        self.set_state(AssistantState.ERROR)
            else:
                try:
                    # Pass recent conversation history and local-only RAG context
                    recent_rows = self.conv_repo.get_recent(session_id=self.session_id, limit=6)
                    history = [{"role": r["role"], "content": r["content"]} for r in recent_rows if r.get("role") in ("user", "assistant")]
                    rag_context = memory_manager.build_rag_context(parsed.cleaned_query, max_items=3)
                    reply_text, provider_used = hybrid_router.respond(
                        prompt=parsed.cleaned_query,
                        language=lang,
                        history=history,
                        rag_context=rag_context,
                        allow_cloud_rag=False,  # Never upload personal docs/notes to cloud without permission
                    )
                    tool_used = f"ai:{provider_used}"
                except Exception as e:
                    logger.error(f"AI response generation error: {e}")
                    reply_text = get_message("ai_error", language=lang, error=e)

        # 5. Persist to Conversation History
        try:
            self.conv_repo.log_message(
                session_id=self.session_id,
                role="user",
                content=user_text,
                intent=intent_label,
            )
            self.conv_repo.log_message(
                session_id=self.session_id,
                role="assistant",
                content=reply_text,
                intent=intent_label,
                tool_used=tool_used,
            )
        except Exception as e:
            logger.error(f"Failed to log conversation message: {e}")

        # 6. Notify UI response listeners
        for listener in self.response_listeners:
            try:
                listener(user_text, reply_text)
            except Exception as e:
                logger.error(f"Error in response listener: {e}")

        # 7. Voice output (if enabled)
        if speak_output:
            self.set_state(AssistantState.SPEAKING)
            tts_engine.speak(reply_text, non_blocking=True)

        self.set_state(AssistantState.IDLE)
        return reply_text


# Global engine instance
core_engine = SoundaryaEngine()
