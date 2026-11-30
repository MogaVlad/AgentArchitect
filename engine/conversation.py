from typing import List, Optional, Dict, Callable

from models.agent_definition import AgentDefinition
from models.chat import ChatMessage
from engine.cache import ResponseCache
from engine.prompt_builder import check_followup_relevance, _build_refusal
from llm.gemini_client import GeminiClient

_RELEVANCE_PROMPT = (
    "You are a strict topic classifier. Answer ONLY with the single word YES or NO.\n"
    "Is the following user message related to civil engineering, building analysis, "
    "fire safety, structural engineering, floor plans, building codes, "
    "or a reasonable follow-up about analysis results from a civil-engineering agent?\n\n"
    "Agent purpose: {goal}\n"
    "User message: \"{message}\"\n\n"
    "Answer YES or NO:"
)


class ConversationManager:
    """Multi-turn conversation manager for an agent session.

    Maintains chat history and context so the agent can have coherent
    follow-up conversations after the initial run. Falls back to cached
    responses when the API is unavailable.
    """

    MAX_TURNS = 10

    def __init__(
        self,
        definition: AgentDefinition,
        gemini_client: Optional[GeminiClient] = None,
    ):
        self.definition = definition
        self.client = gemini_client or GeminiClient()
        self.history: List[ChatMessage] = []
        self.system_prompt = ""
        self.tool_results: Dict[str, str] = {}
        self._inputs: Dict[str, str] = {}
        self._last_user_message: Optional[str] = None
        # How the last follow-up went: "ok", "saved" (the model failed and a saved answer
        # to a similar question was used) or "failed" (nothing to show). last_error holds
        # the model's raw error for "saved" and "failed".
        self.last_outcome = "ok"
        self.last_error: Optional[str] = None
        self.cache = ResponseCache()

    def initialize(
        self,
        system_prompt: str,
        initial_response: str,
        tool_results: Optional[Dict[str, str]] = None,
        inputs: Optional[Dict[str, str]] = None,
    ):
        """Initialize the conversation with the agent's first response."""
        self.system_prompt = system_prompt
        self.tool_results = tool_results or {}
        self._inputs = inputs or {}
        self.history.clear()
        self.history.append(ChatMessage(role="agent", content=initial_response))

    def followup(
        self,
        user_message: str,
        status_callback: Optional[Callable[[str], None]] = None,
    ) -> str:
        """Send a follow-up message and get the agent's response.

        Falls back to cached follow-up responses when the API fails (last_outcome
        "saved"). With no cached response it returns the "[Error ...]" text and keeps
        nothing (last_outcome "failed"): the attempt isn't one of the MAX_TURNS and
        retry_last_followup sends it again.
        Enforces max conversation depth to keep context coherent.
        """
        self.last_outcome, self.last_error = "ok", None
        if self.turn_count >= self.MAX_TURNS:
            limit_msg = (
                f"We have reached the conversation limit ({self.MAX_TURNS} follow-ups). "
                f"Please start a new session if you have more questions."
            )
            self.history.append(ChatMessage(role="user", content=user_message))
            self.history.append(ChatMessage(role="agent", content=limit_msg))
            return limit_msg

        self.history.append(ChatMessage(role="user", content=user_message))
        self._last_user_message = user_message

        verdict, refusal = check_followup_relevance(
            user_message, self.definition.goal,
        )
        if verdict == "block":
            self.history.append(ChatMessage(role="agent", content=refusal))
            return refusal
        if verdict == "uncertain":
            if not self._classify_relevant(user_message):
                refusal = _build_refusal(self.definition.goal)
                self.history.append(ChatMessage(role="agent", content=refusal))
                return refusal

        history_dicts = [
            {"role": m.role, "content": m.content}
            for m in self.history[:-1]
        ]

        response = self.client.send_with_context(
            self.system_prompt,
            user_message,
            history_dicts,
            status_callback=status_callback,
            timeout_seconds=GeminiClient.REQUEST_TIMEOUT_SECONDS,
        )

        if response.startswith("[Error"):
            self.last_error = response
            cached = self.cache.get_cached_followup(
                self.definition.id, self._inputs, user_message
            )
            if not cached:
                self.last_outcome = "failed"
                self.history.pop()  # the question goes back out: a failed exchange isn't kept
                return response
            self.last_outcome, response = "saved", cached

        self.history.append(ChatMessage(role="agent", content=response))
        return response

    def retry_last_followup(
        self,
        status_callback: Optional[Callable[[str], None]] = None,
    ) -> Optional[str]:
        """Send the last follow-up again. A failed one was never kept; any other
        answer to it is replaced."""
        if not self._last_user_message:
            return None
        if self.last_outcome != "failed" and len(self.history) >= 2:
            second_last = self.history[-2]
            if second_last.role == "user" and second_last.content == self._last_user_message:
                self.history.pop()
                self.history.pop()
        return self.followup(self._last_user_message, status_callback=status_callback)

    def _classify_relevant(self, user_message: str) -> bool:
        """Ask the LLM whether a message is on-topic. Used for ambiguous cases only."""
        prompt = _RELEVANCE_PROMPT.format(
            goal=self.definition.goal,
            message=user_message,
        )
        try:
            response = self.client.send_prompt(prompt, timeout_seconds=10)
            if response.startswith("[Error"):
                return True
            first_word = response.strip().split()[0].upper().rstrip(".,!;:")
            return first_word == "YES"
        except Exception:
            return True

    def get_history(self) -> List[ChatMessage]:
        return list(self.history)

    def get_history_dicts(self) -> List[dict]:
        return [m.to_dict() for m in self.history]

    def clear(self):
        self.history.clear()
        self.system_prompt = ""
        self.tool_results = {}
        self._inputs = {}
        self._last_user_message = None
        self.last_outcome, self.last_error = "ok", None

    @property
    def turn_count(self) -> int:
        return sum(1 for m in self.history if m.role == "user")

    @property
    def is_active(self) -> bool:
        return len(self.history) > 0 and self.system_prompt != ""

    @property
    def last_user_message(self) -> Optional[str]:
        return self._last_user_message
