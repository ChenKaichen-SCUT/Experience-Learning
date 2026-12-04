"""Mandatory engineering behavior shared by control, candidate, learner tests and evaluators."""


class PendingCallsFirst:
    async def route(self, state, text, calls):
        if self.r.last_choice["finish_reason"] == "tool_calls" and calls:
            if text:
                state.steps.append({"type": "output_text", "output": [text]})
                state.raw_response = text
            # Reuse the original dispatcher: one pre-batch visibility snapshot, original
            # call order, one reply per ID, original budget denials and stop boundaries.
            await self._run_tools(state, calls)
            return True
        if self.r.assets.get("workflow"):
            return await super().route(state, text, calls)
        return False
